"""Phone access: extra exact host names, and nothing looser."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from idea_factory.api.app import LOCAL_HOSTS, allowed_hosts, create_app

TS = "desktop-0dh5b96.tail1234.ts.net"


def test_extra_hosts_are_exact_lowercase_names() -> None:
    assert allowed_hosts("") == LOCAL_HOSTS
    assert allowed_hosts(f" {TS.upper()}. , ") == LOCAL_HOSTS | {TS}


@pytest.mark.parametrize(
    "bad", ["*.ts.net", "https://x.ts.net", "x.ts.net:443", "x.ts.net/app", "0.0.0.0/0", "nodot"]
)
def test_wildcards_ports_and_urls_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="exact host name"):
        allowed_hosts(bad)


def test_configured_host_is_served_and_others_are_not(tmp_path: Path) -> None:
    app = create_app(ui_dir=tmp_path / "no-ui", hosts=allowed_hosts(TS))
    with TestClient(app, base_url=f"https://{TS}") as c:
        # The UI is not built here, so / answers 503 from the app: the host check passed.
        assert c.get("/").status_code == 503
        assert c.get("/", headers={"Host": "evil.example"}).status_code == 403
        assert c.get("/", headers={"Host": f"evil.{TS}"}).status_code == 403
        write = {"X-Factory-Client": "command-center"}
        # Writes from the phone's page (Origin = the Tailscale name) pass the origin check
        # (and then reach routing, which has no such path), other origins are refused.
        ok = c.post("/api/nothing-here", headers={**write, "Origin": f"https://{TS}"})
        assert ok.status_code != 403
        bad = c.post("/api/nothing-here", headers={**write, "Origin": "https://evil.example"})
        assert bad.status_code == 403
        assert c.post("/api/nothing-here", headers={"Origin": f"https://{TS}"}).status_code == 403


def test_without_configuration_only_this_computer_is_served(tmp_path: Path) -> None:
    app = create_app(ui_dir=tmp_path / "no-ui", hosts=allowed_hosts(""))
    with TestClient(app, base_url="http://127.0.0.1") as c:
        assert c.get("/").status_code == 503
        assert c.get("/", headers={"Host": TS}).status_code == 403


def test_navigation_segment_files_are_served(tmp_path: Path) -> None:
    """Regression: Next 16 asks for /logs/__next.logs.__PAGE__.txt while the export stores
    logs/__next.logs/__PAGE__.txt. A 404 there left the main panel blank after in-app
    navigation (Brand Incubator, Activity Log)."""
    ui = tmp_path / "out"
    (ui / "_next").mkdir(parents=True)
    (ui / "index.html").write_text("home")
    (ui / "404.html").write_text("missing")
    (ui / "__next.__PAGE__.txt").write_text("root page")
    (ui / "logs" / "__next.logs").mkdir(parents=True)
    (ui / "logs" / "__next.logs" / "__PAGE__.txt").write_text("logs page")
    (ui / "logs" / "__next._tree.txt").write_text("logs tree")
    (ui / "ideas" / "view" / "__next.ideas" / "view").mkdir(parents=True)
    (ui / "ideas" / "view" / "__next.ideas" / "view" / "__PAGE__.txt").write_text("view page")
    with TestClient(create_app(ui_dir=ui), base_url="http://127.0.0.1") as c:
        for url, body in [
            ("/logs/__next.logs.__PAGE__.txt?_rsc=x", "logs page"),
            ("/__next.__PAGE__.txt", "root page"),
            ("/logs/__next._tree.txt", "logs tree"),
            ("/ideas/view/__next.ideas.view.__PAGE__.txt", "view page"),
        ]:
            r = c.get(url)
            assert (r.status_code, r.text) == (200, body), url
        assert c.get("/logs/__next.brands.__PAGE__.txt").status_code == 404
        assert c.get("/logs/__next..txt").status_code == 404
        assert c.get("/__next.x/../../etc.txt").status_code == 404
