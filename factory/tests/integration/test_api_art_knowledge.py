"""Art knowledge library, "Why it works" and pipeline settings endpoints (ADR 0032)."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration


def test_library_lists_seeds_with_provenance_and_people_can_edit(client: TestClient) -> None:  # noqa: F811
    r = client.get("/api/art-knowledge")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) >= 150
    assert sum(body["counts"].values()) == len(body["items"])
    ns = next(i for i in body["items"] if i["key"] == "negative_space")
    assert ns["provenance"] == "Curated by Claude from cited literature, not checked by a person"
    assert ns["sources"] >= 1
    d = client.get("/api/art-knowledge/negative_space").json()
    assert d["why_it_works"]
    assert d["sources"][0]["title"]
    assert any(lk["direction"] == "out" for lk in d["links"])
    # Filters.
    pit = client.get("/api/art-knowledge", params={"kind": "pitfall"}).json()["items"]
    assert pit
    assert {i["kind"] for i in pit} == {"pitfall"}
    assert client.get("/api/art-knowledge", params={"q": "hatching"}).json()["items"]
    # A person adds an entry, cites a source, relates it, reviews a seed, retires one.
    assert client.post("/api/art-knowledge", json={"actor": "Mallory", "name": "X"},
                       headers=H).status_code == 403  # fmt: skip
    r = client.post(
        "/api/art-knowledge",
        json={"actor": "Stephan", "kind": "illustration", "name": "Chalk dust tone",
              "summary": "Chalk dust drawn as stipple to show effort without sweat.",
              "why_it_works": "Insiders read chalk as work; it prints in one ink."},
        headers=H,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["key"] == "chalk_dust_tone"
    assert new["provenance"] == "Added by Stephan"
    r = client.post(
        "/api/art-knowledge/chalk_dust_tone/sources",
        json={"actor": "Stephan", "kind": "observation", "title": "Garage gym visits, 2026"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["sources"][0]["title"] == "Garage gym visits, 2026"
    r = client.post(
        "/api/art-knowledge/chalk_dust_tone/links",
        json={"actor": "Stephan", "to": "stippling", "kind": "uses"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["links"][0]["key"] == "stippling"
    assert (
        client.post(
            "/api/art-knowledge/chalk_dust_tone/links",
            json={"actor": "Stephan", "to": "chalk_dust_tone", "kind": "related"},
            headers=H,
        ).status_code
        == 400
    )
    r = client.post("/api/art-knowledge/negative_space/review", json={"actor": "Dani"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["provenance"] == "Reviewed by Dani"
    r = client.put(
        "/api/art-knowledge/negative_space",
        json={"actor": "Dani", "how_to_use": "Leave at least a third of the frame empty."},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["how_to_use"] == "Leave at least a third of the frame empty."
    r = client.post("/api/art-knowledge/stippling/status",
                    json={"actor": "Stephan", "status": "retired"}, headers=H)  # fmt: skip
    assert r.json()["status"] == "retired"
    keys = {i["key"] for i in client.get("/api/art-knowledge").json()["items"]}
    assert "stippling" not in keys
    assert "chalk_dust_tone" in keys
    # A later seed run never overwrites a person's edit or a retirement.
    again = client.get("/api/art-knowledge/negative_space").json()
    assert again["how_to_use"] == "Leave at least a third of the frame empty."
    assert client.get("/api/art-knowledge/stippling").json()["status"] == "retired"


def test_why_it_works_and_pipeline_settings(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    client.get("/api/art-knowledge")  # seeds the knowledge
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Chalk cloud", style="woodcut")
        batch = "k/concepts"
        conn.execute(
            """INSERT INTO creative_study (business_id, batch_key, understanding, research,
                   version) VALUES (%s, %s, %s, %s, 'study-v1')""",
            (setup_db, batch,
             Jsonb({"intent": "Make solitary early training feel dignified.",
                    "audience": "people who lift alone", "culture": "", "must_have": [],
                    "must_avoid": [], "open_questions": [], "success": "They wear it."}),
             Jsonb({"influences": [{"key": "negative_space", "why": "silence = privacy"}],
                    "directions": [], "pitfalls": [{"key": "ai_generic_epic", "why": "x"}],
                    "proposed_knowledge": []})),
        )  # fmt: skip
        cid = conn.execute(
            """INSERT INTO creative_concept (business_id, batch_key, ref, output_type, intent,
                   quality_mode, title, strategy, concept, fingerprint, version, artwork_id)
               VALUES (%s, %s, 0, 'artwork', 'standalone_art', 'balanced', 'Chalk',
                       'visual_metaphor', %s, '{}', 'concepts-v2', %s) RETURNING id""",
            (setup_db, batch,
             Jsonb({"core_idea": "Effort is quiet.", "influences": ["figure_ground"],
                    "rule_breaks": [{"key": "rule_of_thirds", "why": "dead centre = stillness"}],
                    "direction": "Quiet object"}), art),
        ).fetchone()[0]  # type: ignore[index]  # fmt: skip
        conn.execute(
            """UPDATE artwork SET brief = brief || %s WHERE id = %s""",
            (Jsonb({"engine": "v2", "concept_id": str(cid), "decisions": [
                {"aspect": "space", "choice": "two thirds empty",
                 "purpose": "silence makes the effort private", "knowledge": ["negative_space"]}
            ]}), art),
        )  # fmt: skip
        conn.execute(
            """INSERT INTO artwork_evaluation (artwork_id, business_id, kind, scores, overall,
                   evaluator) VALUES (%s, %s, 'visual_quality', %s, NULL,
                   'critique-v2@codex_cli')""",
            (art, setup_db, Jsonb({
                "seen": "A chalk cloud over a bar.", "summary": "Quiet and clear.",
                "findings": [{"dimension": "composition", "observation": "The cloud sits high.",
                              "assessment": "strong", "why": "space", "knowledge":
                              ["negative_space"], "improvement": ""}],
                "preserve": ["the empty space"], "counts": {"strong": 1}, "overall": None})),
        )  # fmt: skip
    w = client.get(f"/api/artwork/{art}/why").json()
    assert w["engine"] == "v2"
    assert w["study"]["understanding"]["intent"].startswith("Make solitary")
    assert w["concept"]["rule_breaks"][0]["key"] == "rule_of_thirds"
    assert w["decisions"][0]["purpose"] == "silence makes the effort private"
    assert w["critique"]["findings"][0]["assessment"] == "strong"
    assert w["critique"]["evaluator"] == "critique-v2@codex_cli"
    for k in ("negative_space", "figure_ground", "rule_of_thirds", "ai_generic_epic"):
        assert k in w["knowledge"], k
    assert w["knowledge"]["negative_space"]["provenance"].startswith("Curated by Claude")
    assert "no score" in w["note"]
    s = client.get("/api/creative/pipeline").json()
    assert (s["engine"], s["critic"]) == ("v2", "codex_cli")
    r = client.put("/api/creative/pipeline", json={"actor": "Stephan", "critic": "claude_cli"},
                   headers=H)  # fmt: skip
    assert r.status_code == 400
    assert "vision check" in r.json()["detail"]
    r = client.put("/api/creative/pipeline", json={"actor": "Stephan", "engine": "v1"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["engine"] == "v1"


def test_sources_whose_names_slug_alike_keep_their_own_citations(client: TestClient) -> None:  # noqa: F811
    client.get("/api/art-knowledge")  # seeds the knowledge
    url = "/api/art-knowledge/negative_space/sources"
    a = {"actor": "Stephan", "title": "留白", "locator": "p. 12"}
    b = {"actor": "Stephan", "title": "空間", "locator": "p. 40"}
    assert client.post(url, json=a, headers=H).status_code == 200
    assert client.post(url, json=b, headers=H).status_code == 200
    # The same source again is the same source; its citation is updated in place.
    detail = client.post(url, json={**a, "locator": "p. 13"}, headers=H).json()
    cited = {x["title"]: x for x in detail["sources"] if x["title"] in ("留白", "空間")}
    assert set(cited) == {"留白", "空間"}
    assert cited["留白"]["key"] != cited["空間"]["key"]
    assert (cited["留白"]["locator"], cited["空間"]["locator"]) == ("p. 13", "p. 40")
