"""Sign-in: passphrases, sessions, and that every API request needs one once it is on."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from idea_factory import cli
from idea_factory.api import auth
from idea_factory.api.app import create_app
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures

pytestmark = pytest.mark.integration

PASS = "correct horse battery"  # noqa: S105 - test passphrase


def _other(tmp_path: Path) -> TestClient:
    return TestClient(create_app(ui_dir=tmp_path / "no-ui"), base_url="http://127.0.0.1")


def _turn_on(client: TestClient) -> None:  # noqa: F811
    r = client.post(
        "/api/auth/passphrase",
        headers=H,
        json={"actor": "Stephan", "operator": "Stephan", "passphrase": PASS},
    )
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True
    assert r.json()["operator"] == "Stephan"
    auth.CONFIG.clear()


def test_off_by_default(client: TestClient) -> None:  # noqa: F811
    s = client.get("/api/auth/status").json()
    assert (s["enabled"], s["operator"], s["with_passphrase"]) == (False, None, [])
    assert client.get("/api/status").status_code == 200


def test_turning_on_needs_your_own_long_passphrase(client: TestClient) -> None:  # noqa: F811
    body = {"actor": "Stephan", "operator": "Stephan", "passphrase": "short"}
    assert client.post("/api/auth/passphrase", headers=H, json=body).status_code == 422
    body = {"actor": "Stephan", "operator": "Dani", "passphrase": PASS}
    assert client.post("/api/auth/passphrase", headers=H, json=body).status_code == 403
    _turn_on(client)
    # This browser stays signed in; the setting row holds a hash, never the passphrase.
    assert client.get("/api/status").status_code == 200


def test_requests_need_a_session_once_on(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    with _other(tmp_path) as phone:
        assert phone.get("/api/status").status_code == 401
        assert phone.get("/api/ideas").status_code == 401
        assert phone.post("/api/control", headers=H, json={}).status_code == 401
        assert phone.get("/api/auth/status").json()["enabled"] is True
        bad = {"operator": "Stephan", "passphrase": "wrong passphrase"}
        assert phone.post("/api/auth/login", headers=H, json=bad).status_code == 401
        good = {"operator": "Stephan", "passphrase": PASS}
        r = phone.post("/api/auth/login", headers=H, json=good)
        assert r.status_code == 200
        assert r.json()["operator"] == "Stephan"
        assert "httponly" in r.headers["set-cookie"].lower()
        assert "samesite=strict" in r.headers["set-cookie"].lower()
        assert phone.get("/api/status").status_code == 200
        # Changes are recorded under the signed-in name only.
        body = {"actor": "Dani", "action": "pause", "reason": "x"}
        r = phone.post("/api/control", headers=H, json=body)
        assert r.status_code == 403
        assert "signed in as Stephan" in r.json()["detail"]
        phone.post("/api/auth/logout", headers=H)
        assert phone.get("/api/status").status_code == 401


def test_forged_or_tampered_cookies_are_refused(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    token = client.cookies.get(auth.COOKIE)
    assert token
    body, sig = token.split(".")
    forged = auth._b64(auth._unb64(body).replace(b"Stephan", b"Dani"))
    with _other(tmp_path) as other:
        for value in (f"{forged}.{sig}", "nonsense", f"{body}.{auth._b64(b'x' * 32)}"):
            other.cookies.set(auth.COOKIE, value)
            assert other.get("/api/status").status_code == 401


def test_passphrase_changes_end_other_sessions(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    with _other(tmp_path) as phone:
        phone.post("/api/auth/login", headers=H, json={"operator": "Stephan", "passphrase": PASS})
        assert phone.get("/api/status").status_code == 200
        change = {"actor": "Stephan", "operator": "Stephan", "passphrase": "a new long one"}
        r = client.post("/api/auth/passphrase", headers=H, json=change | {"current": "nope"})
        assert r.status_code == 403
        r = client.post("/api/auth/passphrase", headers=H, json=change | {"current": PASS})
        assert r.status_code == 200
        auth.CONFIG.clear()
        assert phone.get("/api/status").status_code == 401
        assert client.get("/api/status").status_code == 200  # this browser got a new cookie


def test_a_second_operator(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    _turn_on(client)
    dani = {"actor": "Stephan", "operator": "Dani", "passphrase": "dani's own phrase"}
    r = client.post("/api/auth/passphrase", headers=H, json=dani)
    assert r.status_code == 200
    assert r.json()["with_passphrase"] == ["Dani", "Stephan"]
    # Once Dani has one, only Dani can change it.
    again = dani | {"passphrase": "stephan's choice", "current": "dani's own phrase"}
    assert client.post("/api/auth/passphrase", headers=H, json=again).status_code == 403
    auth.CONFIG.clear()
    with _other(tmp_path) as d:
        login = {"operator": "Dani", "passphrase": "dani's own phrase"}
        assert d.post("/api/auth/login", headers=H, json=login).json()["operator"] == "Dani"


def test_wrong_passphrases_lock_for_a_while(client: TestClient) -> None:  # noqa: F811
    _turn_on(client)
    bad = {"operator": "Stephan", "passphrase": "wrong passphrase"}
    codes = [client.post("/api/auth/login", headers=H, json=bad).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    good = {"operator": "Stephan", "passphrase": PASS}
    assert client.post("/api/auth/login", headers=H, json=good).status_code == 429


def test_removing_the_last_passphrase_turns_sign_in_off(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    r = client.post("/api/auth/remove", headers=H, json={"actor": "Stephan", "current": "no"})
    assert r.status_code == 403
    r = client.post("/api/auth/remove", headers=H, json={"actor": "Stephan", "current": PASS})
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    auth.CONFIG.clear()
    with _other(tmp_path) as other:
        assert other.get("/api/status").status_code == 200


def test_sign_out_everywhere(client: TestClient) -> None:  # noqa: F811
    _turn_on(client)
    old = client.cookies.get(auth.COOKIE)
    r = client.post("/api/auth/sign-out-everywhere", headers=H, json={"actor": "Stephan"})
    assert r.status_code == 200
    auth.CONFIG.clear()
    client.cookies.set(auth.COOKIE, old or "")
    assert client.get("/api/status").status_code == 401


def test_command_line_reset(client: TestClient, setup_db: UUID) -> None:  # noqa: F811
    _turn_on(client)
    cli.main(["signin-reset", "--all", "--by", "Stephan at the PC"])
    auth.CONFIG.clear()
    client.cookies.clear()
    assert client.get("/api/status").status_code == 200
    assert client.get("/api/auth/status").json()["enabled"] is False


def test_hashes_verify() -> None:
    stored = auth.hash_passphrase(PASS)
    assert stored.startswith("scrypt$")
    assert PASS not in stored
    assert auth.verify_passphrase(PASS, stored)
    assert not auth.verify_passphrase("other", stored)
    assert not auth.verify_passphrase(PASS, "garbage")


def test_recreated_passphrase_does_not_revive_old_sessions(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    old = client.cookies.get(auth.COOKIE) or ""
    client.post("/api/auth/remove", headers=H, json={"actor": "Stephan", "current": PASS})
    auth.CONFIG.clear()
    _turn_on(client)
    with _other(tmp_path) as other:
        other.cookies.set(auth.COOKIE, old)
        assert other.get("/api/status").status_code == 401
    # Same after a command-line reset.
    old = client.cookies.get(auth.COOKIE) or ""
    cli.main(["signin-reset", "--operator", "Stephan"])
    auth.CONFIG.clear()
    _turn_on(client)
    with _other(tmp_path) as other:
        other.cookies.set(auth.COOKIE, old)
        assert other.get("/api/status").status_code == 401


def test_removed_operators_cannot_sign_in(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    dani = {"actor": "Stephan", "operator": "Dani", "passphrase": "dani's own phrase"}
    assert client.post("/api/auth/passphrase", headers=H, json=dani).status_code == 200
    auth.CONFIG.clear()
    with _other(tmp_path) as d:
        login = {"operator": "Dani", "passphrase": "dani's own phrase"}
        assert d.post("/api/auth/login", headers=H, json=login).status_code == 200
        r = client.put(
            "/api/settings", headers=H, json={"actor": "Stephan", "operators": ["Stephan"]}
        )
        assert r.status_code == 200, r.text
        auth.CONFIG.clear()
        assert d.get("/api/status").status_code == 401
        assert d.post("/api/auth/login", headers=H, json=login).status_code == 401
