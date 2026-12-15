"""Creative Projects and Generation Control Center endpoints on a real database (ADR 0020).

Engine behaviour (references, exclusions, quarantine, brand development) is covered end to
end in test_creative_projects.py; these tests cover what the app adds: projects and their
members, presets, rules made by a person, previews with conflicts, runs started as jobs,
quarantine release, development paths, and recovery after a restart.
"""

from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.types.json import Jsonb

from idea_factory.api.app import create_app
from idea_factory.api.models import Job
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration
ME = {"actor": "Stephan"}


@pytest.fixture
def arts(setup_db: UUID, db_url: str) -> list[UUID]:  # noqa: F811 - fixture
    with psycopg.connect(db_url, autocommit=True) as conn:
        return [_artwork(conn, setup_db, t) for t in ("Lantern keeper", "Night harbour", "Owl")]


def _project(client: TestClient, name: str, arts: list[UUID]) -> dict[str, Any]:  # noqa: F811
    r = client.post(
        "/api/projects",
        headers=H,
        json={**ME, "name": name, "items": [{"kind": "artwork", "id": str(a)} for a in arts]},
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_projects_share_items_without_copies_and_survive_restart(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
    tmp_path: Path,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        assets_before = conn.execute("SELECT count(*) FROM asset").fetchone()
    p1 = _project(client, "Night sea", arts[:2])
    p2 = _project(client, "Lanterns", arts[:1])  # P10: one artwork in two projects
    assert [m["title"] for m in p1["members"]] == ["Lantern keeper", "Night harbour"]
    assert p1["preview_asset_ids"]
    assert p1["member_count"] == 2
    lantern = next(m for m in p2["members"] if m["item_id"] == str(arts[0]))
    assert lantern["other_projects"] == 1
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM asset").fetchone() == assets_before

    # Reference roles, strength, order, a written direction and an uploaded reference.
    mid = p1["members"][0]["id"]
    r = client.put(
        f"/api/projects/{p1['id']}/members/{mid}",
        headers=H,
        json={**ME, "role": "style", "strength": 0.9},
    )
    assert r.status_code == 200
    ids = [m["id"] for m in r.json()["members"]][::-1]
    r = client.post(f"/api/projects/{p1['id']}/order", headers=H, json={**ME, "member_ids": ids})
    assert [m["id"] for m in r.json()["members"]] == ids
    r = client.post(
        f"/api/projects/{p1['id']}/notes",
        headers=H,
        json={**ME, "text": "Quiet, lonely, gold on black.", "role": "primary"},
    )
    assert any(m["kind"] == "note" for m in r.json()["members"])
    buf = io.BytesIO()
    Image.new("RGB", (12, 9), (10, 200, 30)).save(buf, format="PNG")
    r = client.post(
        f"/api/projects/{p1['id']}/uploads",
        headers=H,
        json={**ME, "filename": "mood.png", "description": "mood board",
              "data_base64": base64.b64encode(buf.getvalue()).decode()},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    upload = next(m for m in r.json()["members"] if m["kind"] == "asset")
    assert (upload["title"], upload["role"]) == ("Uploaded reference", "style")
    bad = client.post(
        f"/api/projects/{p1['id']}/uploads",
        headers=H,
        json={**ME, "filename": "x.png", "data_base64": base64.b64encode(b"not an image").decode()},
    )
    assert bad.status_code == 422
    # Work derived from an upload needs a rights review (IP is inherited from references).
    from idea_factory.knowledge.projects import inherited_ip, references

    with psycopg.connect(db_url, autocommit=True) as conn:
        refs = references(conn, UUID(p1["id"]))
        assert inherited_ip(refs) is not None
        assert inherited_ip(refs)["commercial_status"] == "needs_rights_review"  # type: ignore[index]

    # Removing a member removes the membership only.
    r = client.post(
        f"/api/projects/{p2['id']}/members/{p2['members'][0]['id']}/remove", headers=H, json=ME
    )
    assert r.json()["member_count"] == 0
    assert client.get(f"/api/artwork/{arts[0]}").status_code == 200

    # P12: a fresh app (a restart) sees the projects, roles and relationships unchanged.
    with TestClient(create_app(ui_dir=tmp_path / "x"), base_url="http://127.0.0.1") as again:
        p = again.get(f"/api/projects/{p1['id']}").json()
        assert [m["id"] for m in p["members"] if m["kind"] == "artwork"] == [
            m for m in ids if m in {x["id"] for x in p["members"] if x["kind"] == "artwork"}
        ]
        style = next(m for m in p["members"] if m["id"] == mid)
        assert (style["role"], style["strength"]) == ("style", 0.9)
        names = {x["name"] for x in again.get("/api/projects").json()}
        assert {"Night sea", "Lanterns"} <= names
    # Export carries members, profile and hashes.
    exp = client.get(f"/api/projects/{p1['id']}/export")
    assert exp.status_code == 200
    assert "attachment" in exp.headers["content-disposition"]
    assert exp.json()["asset_hashes"]
    # Names in any script download (ASCII fallback plus the encoded full name).
    jp = _project(client, "日本画", arts[:1])
    exp = client.get(f"/api/projects/{jp['id']}/export")
    assert exp.status_code == 200
    assert "filename*=UTF-8''project-%E6%97%A5" in exp.headers["content-disposition"]


def test_project_profile_edits_are_new_versions(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
) -> None:
    p = _project(client, "Lamps", arts[:1])
    profile = {
        "summary": "Lone figures with lanterns on dark water, gold light on black.",
        "subject_matter": ["lanterns"], "styles": ["ink"], "composition": "centered",
        "color_palette": ["black", "gold"], "emotional_tone": "quiet",
        "visual_identity": "gold on black", "recurring_symbols": ["lantern"],
        "themes": ["solitude"], "design_language": "bold ink",
        "commercial_applications": ["posters"],
    }  # fmt: skip
    for summary in (profile["summary"], profile["summary"] + " Edited."):
        r = client.put(
            f"/api/projects/{p['id']}/profile",
            headers=H,
            json={**ME, "profile": {**profile, "summary": summary}},
        )
        assert r.status_code == 200, r.text
    d = r.json()
    assert (d["profile"]["version"], d["profile"]["source"], d["profile_versions"]) == (
        2,
        "edited",
        2,
    )
    bad = client.put(f"/api/projects/{p['id']}/profile", headers=H, json={**ME, "profile": {}})
    assert bad.status_code == 422
    # An analyzed profile comes back with what analysis measured: saving it still works and
    # the measurements are carried over from the stored version, not from the request.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO creative_profile (business_id, collection_id, subject_key, version,
                   profile, source, visual, created_by)
               SELECT business_id, collection_id, subject_key, 3, profile || %s, 'analysis',
                   true, 'test'
               FROM creative_profile WHERE subject_key = %s AND version = 2""",
            (Jsonb({"measured": {"colors": ["#000000"]}, "visual_analysis": {"seen": True}}),
             f"project:{p['id']}"),
        )  # fmt: skip
    r = client.put(
        f"/api/projects/{p['id']}/profile",
        headers=H,
        json={**ME, "profile": {**profile, "measured": {"colors": ["#ffffff"]},
                                "visual_analysis": {}}},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["profile"]["profile"]["measured"] == {"colors": ["#000000"]}


def test_rules_are_a_persons_and_the_factory_cannot_lift_them(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    r = client.post("/api/rules", headers=H, json={**ME, "scope": "global", "area": "horror"})
    assert r.status_code == 200, r.text
    rule = next(x for x in r.json() if x["area"] == "horror")
    assert (rule["created_by_kind"], rule["scope_label"]) == ("person", "Global")
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = conn.execute("SELECT business_id FROM area_rule LIMIT 1").fetchone()
        assert biz is not None
        # E10: neither the app role nor the owner can remove or weaken it without a person.
        for role in ("SET ROLE factory_app", "RESET ROLE"):
            conn.execute(role)
            conn.execute("SELECT set_config('app.business_id', %s, false)", (str(biz[0]),))
            for sql in (
                "DELETE FROM area_rule WHERE id = %s",
                "UPDATE area_rule SET state = 'suspended' WHERE id = %s",
            ):
                with pytest.raises(psycopg.errors.RaiseException):
                    conn.execute(sql, (rule["id"],))
        conn.execute("RESET ROLE")
        # ...nor create a global exclusion in its own name.
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute(
                """INSERT INTO area_rule (business_id, scope, effect, keyword, created_by,
                       created_by_kind, updated_by)
                   VALUES (%s, 'global', 'exclude', 'gore', 'factory', 'factory', 'factory')""",
                (biz[0],),
            )
    # A person can suspend and remove it.
    r = client.put(f"/api/rules/{rule['id']}", headers=H, json={**ME, "state": "suspended"})
    assert next(x for x in r.json() if x["id"] == rule["id"])["state"] == "suspended"
    r = client.post(f"/api/rules/{rule['id']}/remove", headers=H, json=ME)
    assert all(x["id"] != rule["id"] for x in r.json())
    # Scoped rules need a real target.
    r = client.post(
        "/api/rules", headers=H, json={**ME, "scope": "project", "scope_ref": "nope",
                                       "keyword": "skull"}
    )  # fmt: skip
    assert r.status_code == 422


def test_preview_reports_inherited_exclusions_and_conflicts(
    client: TestClient,  # noqa: F811
) -> None:
    client.post("/api/rules", headers=H, json={**ME, "scope": "global", "area": "horror"})
    r = client.post(
        "/api/generation/preview", headers=H,
        json={"config": {"output_types": ["artwork"], "quantity": 4, "exploration": "hybrid",
                         "areas": [{"area": "dark_fantasy", "state": "include"},
                                   {"area": "horror", "state": "include"}]}},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    pv = r.json()
    assert not pv["blocked"]
    assert any(c["kind"] == "included_but_excluded" for c in pv["conflicts"])  # E9
    assert pv["effective"]["excluded"]["horror"][0]["scope"] == "global"
    assert "horror" not in pv["effective"]["included"]
    assert pv["estimated_calls"] > 0
    # Only an excluded area asked for: nothing can be made without breaking the exclusion.
    r = client.post(
        "/api/generation/preview", headers=H,
        json={"config": {"exploration": "focused",
                         "areas": [{"area": "horror", "state": "include"}]}},
    )  # fmt: skip
    assert r.json()["blocked"]


def test_area_art_modes_bring_their_mode_rules(client: TestClient) -> None:  # noqa: F811
    # Including fine art runs artwork in the fine_art mode: that mode's exclusions apply.
    r = client.post(
        "/api/rules", headers=H,
        json={**ME, "scope": "mode", "scope_ref": "fine_art", "area": "horror"},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/generation/preview", headers=H,
        json={"config": {"output_types": ["artwork"], "exploration": "focused",
                         "areas": [{"area": "fine_art", "state": "include"}]}},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["effective"]["excluded"]["horror"][0]["scope"] == "mode"


def test_presets_keep_exclusions_and_schedules_need_authorization(
    client: TestClient,  # noqa: F811
) -> None:
    cfg = {
        "output_types": ["apparel"], "exploration": "focused", "quantity": 4,
        "areas": [{"area": "gym_apparel", "state": "include"},
                  {"area": "horror", "state": "exclude"}],
        "keywords": [{"keyword": "skull", "state": "exclude", "strength": "soft"}],
    }  # fmt: skip
    r = client.post(
        "/api/presets", headers=H, json={**ME, "name": "Dark fantasy gym apparel", "config": cfg}
    )
    assert r.status_code == 200, r.text
    preset = r.json()[0]
    assert {a["area"]: a["state"] for a in preset["config"]["areas"]} == {
        "gym_apparel": "include",
        "horror": "exclude",
    }  # E8
    assert preset["config"]["keywords"][0]["strength"] == "soft"
    r = client.put(f"/api/presets/{preset['id']}", headers=H, json={**ME, "schedule_enabled": True})
    assert r.status_code == 422
    r = client.put(
        f"/api/presets/{preset['id']}",
        headers=H,
        json={**ME, "schedule": "daily", "schedule_enabled": True},
    )
    p = r.json()[0]
    assert (p["schedule"], p["schedule_enabled"], p["schedule_authorized_by"]) == (
        "daily",
        True,
        "Stephan",
    )
    # P7: the preset is reused by a run; its exclusions are part of the run's rules.
    pv = client.post(
        "/api/generation/preview", headers=H, json={"config": cfg, "preset_id": preset["id"]}
    ).json()
    assert "horror" in pv["effective"]["excluded"]


def test_presets_keep_the_contextual_action_they_were_saved_from(
    client: TestClient,  # noqa: F811
) -> None:
    """Saved from "Generate related artwork": the preset holds the artwork configuration
    and the action, and a run from it makes artwork with that action."""
    r = client.post(
        "/api/presets", headers=H,
        json={**ME, "name": "Related art", "config": {"quantity": 2}, "action": "related_artwork"},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    preset = next(p for p in r.json() if p["name"] == "Related art")
    assert (preset["action"], preset["config"]["output_types"]) == ("related_artwork", ["artwork"])
    r = client.post(
        "/api/generation/runs", headers=H,
        json={**ME, "config": preset["config"], "preset_id": preset["id"], "start": False},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert (run["action"], run["output_types"]) == ("related_artwork", ["artwork"])
    # Removing a used preset with a long name keeps it within the name limit.
    long = "x" * 80
    assert (
        client.post(
            "/api/presets", headers=H, json={**ME, "name": long, "config": {"quantity": 1}}
        ).status_code
        == 200
    )
    lp = next(p for p in client.get("/api/presets").json() if p["name"] == long)
    r = client.post(
        "/api/generation/runs", headers=H,
        json={**ME, "config": lp["config"], "preset_id": lp["id"], "start": False},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    r = client.post(f"/api/presets/{lp['id']}/remove", headers=H, json=ME)
    assert r.status_code == 200, r.text
    retired = next(p for p in r.json() if p["id"] == lp["id"])
    assert len(retired["name"]) <= 80
    assert "(retired" in retired["name"]


class _FakeJobs:
    def __init__(self) -> None:
        self.argv: list[str] = []

    def start(
        self, kind: str, count: int, actor: str, argv: list[str], what: str | None = None
    ) -> Job:
        from datetime import UTC, datetime

        self.argv = argv
        self.what = what
        self.actor = actor
        return Job(
            id="abc123abc123", kind=kind, count=count, actor=actor, state="running",
            started_at=datetime.now(UTC), finished_at=None, exit_code=None, log_tail=[],
        )  # fmt: skip

    def shutdown(self, timeout: float = 30.0) -> None:
        """The app closing stops nothing here (no real workers)."""


def test_runs_are_recorded_then_started_as_jobs(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from idea_factory.api import generation

    fake = _FakeJobs()
    monkeypatch.setattr(generation, "JOBS", fake)
    p = _project(client, "Night sea", arts[:2])
    r = client.post(
        "/api/generation/runs",
        headers=H,
        json={**ME, "action": "related_artwork",
              "config": {"project_id": p["id"], "quantity": 2}},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    run = body["run"]
    assert (run["status"], run["action"], run["output_types"]) == (
        "queued",
        "related_artwork",
        ["artwork"],
    )
    assert run["config"]["exploration"] == "project"
    assert body["job"]["kind"] == "create_run"
    assert fake.argv[:3] == ["create", "--run", run["id"]]
    assert (
        client.get("/api/generation/runs", params={"project": p["id"]}).json()[0]["id"] == run["id"]
    )
    # An interrupted (partial) run can be resumed from the app; a finished one cannot.
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE generation_run SET status = 'partial' WHERE id = %s", (run["id"],))
    fake.argv = []
    r = client.post(f"/api/generation/runs/{run['id']}/start", headers=H, json=ME)
    assert r.status_code == 200, r.text
    assert fake.argv[:3] == ["create", "--run", run["id"]]
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE generation_run SET status = 'done' WHERE id = %s", (run["id"],))
    r = client.post(f"/api/generation/runs/{run['id']}/start", headers=H, json=ME)
    assert r.status_code == 409
    # A blocked run is recorded with its conflict and never started.
    client.post("/api/rules", headers=H, json={**ME, "scope": "global", "area": "horror"})
    fake.argv = []
    r = client.post(
        "/api/generation/runs",
        headers=H,
        json={**ME, "config": {"exploration": "focused",
                               "areas": [{"area": "horror", "state": "include"}]}},
    )  # fmt: skip
    assert r.json()["run"]["status"] == "blocked"
    assert r.json()["job"] is None
    assert r.json()["run"]["violations"][0]["action"] == "blocked_run"
    assert fake.argv == []
    # While the factory is stopped a run is recorded but not started.
    client.post("/api/control", headers=H, json={**ME, "action": "stop", "reason": "test"})
    r = client.post("/api/generation/runs", headers=H, json={**ME, "config": {"quantity": 1}})
    assert r.json()["job"] is None
    assert "stopped" in r.json()["message"]


def test_quarantine_hides_and_release_restores_without_deleting(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
    setup_db: UUID,  # noqa: F811
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (arts[2],))
        conn.execute(
            """INSERT INTO exclusion_violation (business_id, artwork_id, subject, rule, stage,
                   severity, detail, action)
               VALUES (%s, %s, 'Owl', '{"area": "horror"}', 'visual', 'core', 'skulls',
                       'quarantined')""",
            (setup_db, arts[2]),
        )
    listed = {a["id"] for a in client.get("/api/artwork").json()["items"]}
    assert str(arts[2]) not in listed
    assert str(arts[0]) in listed
    q = client.get("/api/quarantine").json()
    assert [(x["title"], x["violations"][0]["stage"]) for x in q] == [("Owl", "visual")]
    r = client.post(
        "/api/quarantine/release",
        headers=H,
        json={**ME, "kind": "artwork", "id": str(arts[2]), "reason": "fine after all"},
    )
    assert r.json() == []
    assert client.get(f"/api/artwork/{arts[2]}").json()["status"] == "draft"


def test_excluding_an_area_keeps_existing_work(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
    setup_db: UUID,  # noqa: F811
) -> None:
    # E6: artwork already filed under an area stays in the library after it is excluded.
    client.get("/api/taxonomy")  # seeds the areas
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO area_assignment (area_id, business_id, artwork_id, assigned_by)
               SELECT id, %s, %s, 'test' FROM creative_area WHERE slug = 'horror'""",
            (setup_db, arts[0]),
        )
    client.post("/api/rules", headers=H, json={**ME, "scope": "global", "area": "horror"})
    assert str(arts[0]) in {a["id"] for a in client.get("/api/artwork").json()["items"]}
    tax = client.get("/api/taxonomy").json()["areas"]
    assert next(a for a in tax if a["slug"] == "horror")["assigned"] == 1
    # A custom area can be added under an existing one.
    r = client.post(
        "/api/taxonomy/areas", headers=H, json={**ME, "name": "Lantern art", "parent": "fine_art"}
    )
    assert any(a["slug"] == "lantern_art" and a["origin"] == "custom" for a in r.json()["areas"])


def test_development_paths_and_adding_to_an_existing_brand(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
    setup_db: UUID,  # noqa: F811
    tmp_path: Path,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        ws = conn.execute("SELECT workspace_id FROM business WHERE id = %s", (setup_db,)).fetchone()
        assert ws is not None
        brand = conn.execute(
            """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
               VALUES (%s, %s, 'Lamplight', 'concept') RETURNING id""",
            (ws[0], setup_db),
        ).fetchone()
        assert brand is not None
        # Give the master a real file so "unchanged" can be checked against its hash.
        sha, rel = conn.execute(
            "SELECT a.sha256, a.storage_path FROM artwork w JOIN asset a "
            "ON a.id = w.master_asset_id WHERE w.id = %s",
            (arts[0],),
        ).fetchone()  # type: ignore[misc]
    root = tmp_path / "assets"
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(b"x")
    r = client.post(
        f"/api/brands/{brand[0]}/sources",
        headers=H,
        json={**ME, "kind": "artwork", "id": str(arts[0])},
    )
    assert r.status_code == 200, r.text
    dev = r.json()
    assert [(s["title"], s["relation"]) for s in dev["sources"]] == [("Lantern keeper", "added")]
    assert dev["workspace_project_id"]
    assert "The brand name has not been screened yet." in dev["gaps"]
    ws_project = client.get(f"/api/projects/{dev['workspace_project_id']}").json()
    assert {m["kind"] for m in ws_project["members"]} == {"brand", "artwork"}
    paths = client.get(f"/api/development/artwork/{arts[0]}").json()
    assert [b["title"] for b in paths["brands"]] == ["Lamplight"]
    assert paths["projects"]
    assert paths["unchanged"] is (hashlib.sha256(b"x").hexdigest() == sha)


def test_capabilities_are_honest(client: TestClient) -> None:  # noqa: F811
    caps = {c["parameter"]: c["supported"] for c in client.get(
        "/api/generation/capabilities").json()["parameters"]}  # fmt: skip
    assert caps["image model"] == "no"
    assert caps["resolution"] == "no"
    assert caps["aspect ratio"] == "partial"
    assert caps["seed / exact repeatability"] == "no"


def test_accepted_relationship_proposals_show_both_projects_as_related(
    client: TestClient,  # noqa: F811
    arts: list[UUID],
    db_url: str,
) -> None:
    a = _project(client, "Tides", arts[:1])
    b = _project(client, "Lanterns at dusk", arts[1:2])
    assert not client.get(f"/api/projects/{a['id']}").json()["related_projects"]
    with psycopg.connect(db_url, autocommit=True) as c:
        (pid,) = c.execute(
            """INSERT INTO project_proposal (business_id, kind, collection_id,
                   related_collection_id, title, rationale, signature)
               SELECT business_id, 'related_projects', %s, %s, 'Related', 'Shared tags', 'rel:t'
               FROM collection WHERE id = %s RETURNING id""",
            (a["id"], b["id"], a["id"]),
        ).fetchone()  # type: ignore[misc]
    r = client.post(f"/api/proposals/{pid}/accept", headers=H, json=ME)
    assert r.status_code == 200, r.text
    assert [p["id"] for p in client.get(f"/api/projects/{a['id']}").json()["related_projects"]] == [
        b["id"]
    ]
    assert [p["id"] for p in client.get(f"/api/projects/{b['id']}").json()["related_projects"]] == [
        a["id"]
    ]
