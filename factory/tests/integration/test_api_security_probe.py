"""Security probes: with sign-in on, no API route answers without a session, however the
request is dressed up; private files are API routes too (ADR 0023 security review)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from idea_factory.api.app import create_app
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_auth import _turn_on

pytestmark = pytest.mark.integration


def _routes(app: object) -> list[tuple[str, str]]:
    paths = app.openapi()["paths"]  # type: ignore[attr-defined]
    out = [(m.upper(), p) for p, ops in paths.items() for m in ops]
    return [*out, ("GET", "/api/openapi.json"), ("GET", "/api/docs")]


def test_every_api_route_needs_a_session_once_sign_in_is_on(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    _turn_on(client)
    app = create_app(ui_dir=tmp_path / "no-ui")
    open_paths = {"/api/auth/status", "/api/auth/login", "/api/auth/logout"}
    checked = 0
    with TestClient(app, base_url="http://127.0.0.1") as anon:
        for method, path in _routes(app):
            if not path.startswith("/api/") or path in open_paths:
                continue
            url = path.replace("{", "").replace("}", "")  # any value: refused before routing
            r = anon.request(method, url, headers=H, json={})
            assert r.status_code == 401, (method, path, r.status_code)
            checked += 1
        # Dressed-up paths: case, double slashes, encoding, dot segments, trailing slash.
        for url in (
            "/API/ideas",
            "//api/ideas",
            "/api//ideas",
            "/api/%69deas",
            "/api/./ideas",
            "/x/../api/ideas",
            "/api/ideas/",
            "/api/ideas?operator=Stephan",
        ):
            r = anon.get(url)
            assert r.status_code != 200 or "items" not in r.text, (url, r.status_code)
        # HEAD and OPTIONS don't slip through either.
        assert anon.head("/api/ideas").status_code in (401, 405)
        assert anon.options("/api/ideas").status_code in (401, 405)
    assert checked > 100


def test_writes_need_the_client_header_and_a_local_origin(
    client: TestClient,  # noqa: F811
) -> None:
    body = {"actor": "Stephan", "action": "pause", "reason": "x"}
    assert client.post("/api/control", json=body).status_code == 403
    r = client.post("/api/control", headers={**H, "Origin": "https://evil.example"}, json=body)
    assert r.status_code == 403
    # Without sign-in, a name that is not an operator still can't act.
    r = client.post("/api/control", headers=H, json={**body, "actor": "Mallory"})
    assert r.status_code == 403
