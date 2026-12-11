"""Creative Intelligence Engine endpoints (ADR 0030): quality view, Creative DNA, blind
benchmark voting."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration


def test_creative_dna_feedback_and_profile(client: TestClient, setup_db: UUID, db_url: str) -> None:  # noqa: F811
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Fox at dusk", style="woodcut")
    url = f"/api/artwork/{art}/taste"
    assert client.post(url, json={"actor": "Mallory", "aspect": "style", "verdict": "like"},
                       headers=H).status_code == 403  # fmt: skip
    r = client.post(url, json={"actor": "Stephan", "aspect": "style", "verdict": "like"}, headers=H)
    assert r.status_code == 200, r.text
    assert [(m["aspect"], m["verdict"], m["value"]) for m in r.json()["marks"]] == [
        ("style", "like", "woodcut")
    ]
    client.post(url, json={"actor": "Stephan", "aspect": "subject", "verdict": "dislike"},
                headers=H)  # fmt: skip
    # Pressing the same verdict again is handled by the page ("clear" takes it back).
    r = client.post(url, json={"actor": "Stephan", "aspect": "subject", "verdict": "clear"},
                    headers=H)  # fmt: skip
    assert [m["aspect"] for m in r.json()["marks"]] == ["style"]
    p = client.get("/api/creative/taste", params={"actor": "Stephan"}).json()
    assert p["signals"] == 1
    assert p["enough"] is False
    assert p["aspects"]["style"]["like"] == [["woodcut", 1]]
    assert "not a measure of what customers will buy" in p["note"]
    # Dani's taste is separate.
    assert client.get("/api/creative/taste", params={"actor": "Dani"}).json()["signals"] == 0
    # Feedback on a piece in a project counts toward that project's Creative DNA, though
    # the buttons send no project.
    with psycopg.connect(db_url, autocommit=True) as conn:
        proj = conn.execute(
            """INSERT INTO collection (business_id, name, concept, created_by, kind)
               VALUES (%s, 'P', 'p', 'Stephan', 'project') RETURNING id""",
            (setup_db,),
        ).fetchone()[0]  # type: ignore[index]
        conn.execute(
            "INSERT INTO collection_member (collection_id, business_id, artwork_id) "
            "VALUES (%s, %s, %s)",
            (proj, setup_db, art),
        )
    pp = client.get("/api/creative/taste", params={"project_id": str(proj)}).json()
    assert pp["aspects"]["style"]["like"] == [["woodcut", 1]]
    q = client.get(f"/api/artwork/{art}/quality").json()
    assert q["visual_quality"] is None
    assert "separately" in q["note"]


def test_blind_votes(client: TestClient, setup_db: UUID, db_url: str) -> None:  # noqa: F811
    """Blind benchmark votes never show which system made which piece."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        base = _artwork(conn, setup_db, "Old gym tee")
        eng = _artwork(conn, setup_db, "New gym tee")
        bid = conn.execute(
            """INSERT INTO creative_benchmark (business_id, name, categories, per_arm,
                   engine_mode, created_by)
               VALUES (%s, 'b', %s, 1, 'balanced', 'Stephan') RETURNING id""",
            (setup_db, Jsonb(["gym_apparel"])),
        ).fetchone()[0]  # type: ignore[index]
        for arm, art in (("baseline", base), ("engine", eng)):
            conn.execute(
                """INSERT INTO creative_benchmark_item (benchmark_id, business_id, category, arm,
                       artwork_id, calls) VALUES (%s, %s, 'gym_apparel', %s, %s, 2)""",
                (bid, setup_db, arm, art),
            )
    pair = client.get(f"/api/benchmarks/{bid}/pair", params={"actor": "Stephan"}).json()
    assert {pair["left_id"], pair["right_id"]} == {str(base), str(eng)}
    assert "arm" not in pair
    assert "baseline" not in str(pair)
    side = "left" if pair["left_id"] == str(eng) else "right"
    r = client.post(
        f"/api/benchmarks/{bid}/vote",
        json={"actor": "Stephan", "left_id": pair["left_id"], "right_id": pair["right_id"],
              "choice": side},
        headers=H,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json() is None  # nothing left to judge
    rep = client.get(f"/api/benchmarks/{bid}").json()
    assert rep["overall"]["engine"]["votes_won"] == 1
    assert rep["overall"]["engine"]["preference"] == 1.0
    assert rep["overall"]["baseline"]["preference"] == 0.0
    assert rep["overall"]["engine"]["calls_per_piece"] == 2.0
    listed = client.get("/api/benchmarks").json()
    assert listed[0]["votes"] == 1
