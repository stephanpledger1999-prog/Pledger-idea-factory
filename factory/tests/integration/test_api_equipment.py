"""Equipment endpoints (ADR 0021) on a real database: the registry, My Equipment, rules,
presets, compatibility, comparisons, opportunities, readiness and production guards."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration


def _overview(c: TestClient) -> dict[str, Any]:
    r = c.get("/api/equipment")
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


def _model(data: dict[str, Any], text: str) -> dict[str, Any]:
    return next(m for m in data["models"] if text in m["name"])


def test_browse_register_and_verify(client: TestClient) -> None:  # noqa: F811
    data = _overview(client)
    slugs = {c["slug"] for c in data["categories"]}
    assert {"laser_processing", "dtf_printing", "embroidery_equipment", "design_software"} <= slugs
    assert len(data["models"]) >= 10
    assert data["holdings"] == []
    assert {m["ownership"] for m in data["models"]} == {"registry"}
    p2s = _model(data, "P2S")
    detail = client.get(f"/api/equipment/models/{p2s['id']}").json()
    assert detail["specs"]["working_area"]["evidence"] == "sourced"
    assert any(r["verdict"] == "prohibited" for r in detail["material_rules"])
    assert "opportunity" in detail
    # register a machine; verifying a spec records who verified it
    body = {
        "actor": "Stephan",
        "type": "dtf_printer",
        "manufacturer": "Shop",
        "model": "DTF One",
        "processes": ["dtf_transfer"],
        "specs": {"max_print_width": {"value": "300 mm", "evidence": "estimate"}},
    }
    r = client.post("/api/equipment/models", json=body, headers=H)
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    assert client.post("/api/equipment/models", json=body, headers=H).status_code == 422
    r = client.put(
        f"/api/equipment/models/{mid}/specs",
        json={
            "actor": "Stephan",
            "changes": {
                "max_print_width": {
                    "value": "300 mm",
                    "evidence": "verified",
                    "source": "https://example.com/spec",
                }
            },
        },
        headers=H,
    )
    assert r.status_code == 200, r.text
    spec = r.json()["specs"]["max_print_width"]
    assert (spec["evidence"], spec["verified_by"]) == ("verified", "Stephan")
    assert r.json()["history"]
    bad = {"actor": "Nobody", "changes": {}}
    assert client.put(f"/api/equipment/models/{mid}/specs", json=bad, headers=H).status_code == 403
    cmp = client.get(f"/api/equipment/compare?ids={p2s['id']}&ids={mid}").json()
    assert "working_area" in cmp["fields"]


def test_my_equipment_needs_a_person_and_verification(client: TestClient) -> None:  # noqa: F811
    data = _overview(client)
    f13 = _model(data, "F13")
    own = {"actor": "Stephan", "model_id": f13["id"], "label": "Shop DTF",
           "capability_class": "current"}  # fmt: skip
    r = client.post("/api/equipment/inventory", json=own, headers=H)
    assert r.status_code == 422  # owned must be confirmed
    r = client.post("/api/equipment/inventory", json={**own, "verified": True}, headers=H)
    assert r.status_code == 200, r.text
    h = r.json()["holdings"][0]
    assert (h["capability_class"], h["verified_by"]) == ("current", "Stephan")
    assert _model(r.json(), "F13")["ownership"] == "current"
    out = {"actor": "Stephan", "type": "embroidery_equipment", "label": "Partner embroidery",
           "capability_class": "outsourced"}  # fmt: skip
    assert client.post("/api/equipment/inventory", json=out, headers=H).status_code == 422
    r = client.post("/api/equipment/inventory", json={**out, "supplier": "Local shop"}, headers=H)
    assert r.status_code == 200, r.text
    hid = h["id"]
    r = client.post(f"/api/equipment/inventory/{hid}/remove", json={"actor": "Stephan"}, headers=H)
    assert r.status_code == 200
    assert len(r.json()["holdings"]) == 1


def test_rules_presets_compatibility_and_research_record(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    data = _overview(client)
    f1 = _model(data, "F1 Ultra")
    r = client.post(
        "/api/equipment/rules",
        json={"actor": "Stephan", "scope": "global", "effect": "exclude", "model_id": f1["id"]},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()[0]["model_name"].startswith("xTool")
    # Changing a rule's effect updates it instead of failing on the unique rule
    r = client.post(
        "/api/equipment/rules",
        json={"actor": "Stephan", "scope": "global", "effect": "include", "model_id": f1["id"]},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert [x["effect"] for x in r.json() if x["model_id"] == f1["id"]] == ["include"]
    r = client.post(
        "/api/equipment/rules",
        json={"actor": "Stephan", "scope": "global", "effect": "exclude"},
        headers=H,
    )
    assert r.status_code == 422
    # A preset round-trips an Equipment Selection
    sel = {"strategy": "combined", "picks": [{"kind": "type", "ref": "dtf_printer"}]}
    r = client.post(
        "/api/equipment/presets",
        json={"actor": "Stephan", "name": "DTF combos", "selection": sel},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["presets"][0]["selection"]["strategy"] == "combined"
    # Compatibility: PVC on a CO2 laser is prohibited, with its source
    rules = client.get("/api/equipment/compatibility?material=pvc").json()["rules"]
    laser = [x for x in rules if x["verdict"] == "prohibited"]
    assert laser
    assert laser[0]["source_url"].startswith("https://")
    # A person adds a rule; verifying it names them
    r = client.post(
        "/api/equipment/material-rules",
        json={"actor": "Stephan", "process": "dtf_transfer", "material": "cork",
              "verdict": "conditional", "reason": "test on a scrap first",
              "evidence": "assumption"},
        headers=H,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    rid = next(x["id"] for x in r.json()["rules"] if x["material_slug"] == "cork")
    r = client.post(
        f"/api/equipment/material-rules/{rid}/verify", json={"actor": "Stephan"}, headers=H
    )
    assert r.status_code == 200, r.text
    cork_rule = next(x for x in r.json()["rules"] if x["id"] == rid)
    assert (cork_rule["evidence"], cork_rule["verified_by"]) == ("verified", "Stephan")
    # Opportunities are labelled as a heuristic, not demand
    opp = client.get("/api/equipment/opportunities").json()
    assert "not" in opp["note"]
    assert opp["opportunities"]
    # Research is recorded even when the factory can't start the job here
    r = client.post(
        "/api/equipment/research", json={"actor": "Stephan", "query": "Acme Puffer"}, headers=H
    )
    assert r.status_code == 200, r.text
    with psycopg.connect(db_url, autocommit=True) as c:
        row = c.execute(
            "SELECT query FROM equipment_research WHERE id = %s", (UUID(r.json()["research_id"]),)
        ).fetchone()
        assert row is not None
        assert row[0] == "Acme Puffer"


def test_preview_shows_equipment_and_blocks_owned_only_without_equipment(
    client: TestClient,  # noqa: F811
) -> None:
    cfg = {"output_types": ["ideas"], "quantity": 2, "equipment": {"strategy": "current"}}
    r = client.post("/api/generation/preview", json={"config": cfg}, headers=H)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["blocked"] is True
    cfg["equipment"] = {"strategy": "individual", "picks": [{"kind": "type", "ref": "co2_laser"}]}
    body = client.post("/api/generation/preview", json={"config": cfg}, headers=H).json()
    assert body["blocked"] is False
    assert "CO2 laser" in body["direction_preview"]
    assert [u["key"] for u in body["equipment"]["units"]] == ["type:co2_laser"]


def test_recheck_authorize_and_readiness_use_the_registry_as_it_is_now(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    from psycopg.types.json import Jsonb

    p2s = _model(_overview(client), "P2S")
    idea_id = client.get("/api/ideas").json()["items"][0]["id"]
    plan = {
        "primary_equipment": [{"ref": f"model:{p2s['id']}", "name": p2s["name"],
                               "requirement": "required"}],
        "supporting_equipment": [],
        "processes": ["laser_engraving"],
        "sequence": [{"order": 1, "process": "laser_engraving",
                      "equipment": f"model:{p2s['id']}", "materials": ["Hardwood"]},
                     {"order": 2, "process": "embroidery", "equipment": "Ricoma EM-1010",
                      "materials": ["Cotton"]}],
        "materials": ["Hardwood"],
    }  # fmt: skip
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = c.execute("SELECT business_id FROM idea WHERE id = %s", (idea_id,)).fetchone()
        assert biz is not None
        # A stale plan that was once checked compatible (P2S was owned then)
        row = c.execute(
            """INSERT INTO manufacturing_plan (business_id, idea_id, version, strategy, plan,
                   checks, status, created_by)
               VALUES (%s, %s, 1, 'individual', %s, '{"findings": [], "uses": []}',
                       'compatible_verified', 'test') RETURNING id""",
            (biz[0], idea_id, Jsonb(plan)),
        ).fetchone()
        assert row is not None
        plan_id = row[0]
        art = (_artwork(c, biz[0], "Fox at dusk"),)
    # The plan list says the old verdict is stale (P2S is not in My Equipment now)
    shown = client.get(f"/api/equipment/plans/{idea_id}").json()["plans"]
    stale = next(p for p in shown if p["id"] == str(plan_id))
    assert stale["status"] == "compatible_verified"
    assert stale["stale"] is True
    assert stale["current_status"] != "compatible_verified"
    # Authorization checks again: P2S isn't in My Equipment now
    r = client.post(f"/api/equipment/plans/{plan_id}/authorize", json={"actor": "Stephan"},
                    headers=H)  # fmt: skip
    assert r.status_code == 409, r.text
    # Rechecking (as the app role) replaces the idea's plan links
    for _ in range(2):
        r = client.post(f"/api/equipment/plans/{plan_id}/recheck", json={"actor": "Stephan"},
                        headers=H)  # fmt: skip
        assert r.status_code == 200, r.text
    # Readiness moves forward on the same record
    body = {"actor": "Stephan", "artwork_id": str(art[0]), "process": "laser_engraving",
            "level": "concept"}  # fmt: skip
    assert client.post("/api/equipment/readiness", json=body, headers=H).status_code == 200
    r = client.post("/api/equipment/readiness", json={**body, "level": "adapted"}, headers=H)
    assert r.status_code == 200, r.text
    items = [x for x in r.json()["readiness"] if x["process"] == "laser_engraving"]
    assert [x["level"] for x in items] == ["adapted"]


def test_process_areas_stay_creative_and_rechecks_keep_global_exclusions(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    from psycopg.types.json import Jsonb

    # Focusing a run on a process area (laser engraving) is still a creative focus
    cfg = {"output_types": ["ideas"], "quantity": 2,
           "areas": [{"area": "laser_engraving", "state": "include"}]}  # fmt: skip
    body = client.post("/api/generation/preview", json={"config": cfg}, headers=H).json()
    assert body["blocked"] is False, body
    # A global exclusion of laser equipment holds on a recheck
    p2s = _model(_overview(client), "P2S")
    idea_id = client.get("/api/ideas").json()["items"][0]["id"]
    plan = {
        "primary_equipment": [{"ref": f"model:{p2s['id']}", "name": p2s["name"],
                               "requirement": "required"}],
        "supporting_equipment": [], "processes": ["laser_engraving"],
        "sequence": [{"order": 1, "process": "laser_engraving",
                      "equipment": f"model:{p2s['id']}", "materials": ["Hardwood"]}],
        "materials": ["Hardwood"],
    }  # fmt: skip
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = c.execute("SELECT business_id FROM idea WHERE id = %s", (idea_id,)).fetchone()
        assert biz is not None
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        c.execute(
            """INSERT INTO area_rule (business_id, scope, effect, area_id, strength, created_by,
                   created_by_kind, updated_by)
               VALUES (%s, 'global', 'exclude',
                       (SELECT id FROM creative_area WHERE slug = 'laser_processing'),
                       'strict', 'Stephan', 'person', 'Stephan')""",
            (biz[0],),
        )
        row = c.execute(
            """INSERT INTO manufacturing_plan (business_id, idea_id, version, strategy, plan,
                   checks, status, created_by)
               VALUES (%s, %s, 1, 'individual', %s, '{"findings": [], "uses": []}',
                       'compatible_unverified', 'test') RETURNING id""",
            (biz[0], idea_id, Jsonb(plan)),
        ).fetchone()
        assert row is not None
    r = client.post(f"/api/equipment/plans/{row[0]}/recheck", json={"actor": "Stephan"},
                    headers=H)  # fmt: skip
    assert r.status_code == 200, r.text
    latest = max(r.json()["plans"], key=lambda p: p["version"])
    assert latest["status"] == "outside_selection", latest
