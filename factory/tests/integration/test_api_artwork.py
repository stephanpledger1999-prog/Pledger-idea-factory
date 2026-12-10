"""Artwork Library endpoints against a real database."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures

pytestmark = pytest.mark.integration


def _asset(conn: psycopg.Connection, biz: UUID, kind: str, sha: str) -> UUID:
    row = conn.execute(
        """INSERT INTO asset (business_id, kind, sha256, storage_path, mime, bytes, brief,
               prompt, prompt_version, provider, license_terms, created_by)
           VALUES (%s, %s, %s, %s, 'image/png', 1, 'b', 'p', 'v1', 'codex_cli', 'plan', 't')
           RETURNING id""",
        (biz, kind, sha, f"{sha}.png"),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def _artwork(conn: psycopg.Connection, biz: UUID, title: str, **kw: Any) -> UUID:
    master = _asset(conn, biz, "artwork", f"m-{title}")
    row = conn.execute(
        """INSERT INTO artwork (business_id, title, description, mode, style, subject,
               master_asset_id, prompt, brief, provider, ip_basis, ip_references,
               parent_artwork_id, relation_to_parent, created_by)
           VALUES (%s, %s, 'desc', %s, %s, 'a fox', %s, 'prompt', %s, 'codex_cli', %s, %s,
                   %s, %s, 'art-workflow') RETURNING id""",
        (
            biz,
            title,
            kw.get("mode", "art_only"),
            kw.get("style", "linocut"),
            master,
            Jsonb({"intent": "x"}),
            kw.get("ip_basis", "original"),
            Jsonb(kw.get("refs", [])),
            kw.get("parent"),
            "variation" if kw.get("parent") else None,
        ),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


@pytest.fixture
def art(setup_db: UUID, db_url: str) -> dict[str, UUID]:  # noqa: F811 - fixture
    biz = setup_db
    with psycopg.connect(db_url, autocommit=True) as conn:
        fox = _artwork(conn, biz, "Fox at dusk")
        fan = _artwork(
            conn,
            biz,
            "Hero tribute",
            mode="fan_art",
            style="anime",
            ip_basis="fan_art",
            refs=[{"work": "Some Series", "owner": "Some Studio", "elements": ["hero"]}],
        )
        variant = _artwork(conn, biz, "Fox at dawn", parent=fox)
        conn.execute(
            """INSERT INTO artwork_tag (artwork_id, business_id, kind, value, assigned_by)
               VALUES (%s, %s, 'style', 'linocut', 'model'),
                      (%s, %s, 'theme', 'nature', 'model')""",
            (fox, biz, fox, biz),
        )
        conn.execute(
            """INSERT INTO artwork_evaluation (artwork_id, business_id, kind, scores, overall,
                   evaluator) VALUES (%s, %s, 'artistic', %s, 8.5, 'critic'),
                                     (%s, %s, 'commercial', %s, 4.0, 'analyst')""",
            (fox, biz, Jsonb({"composition": 9}), fox, biz, Jsonb({"demand": 4})),
        )
        mock = _asset(conn, biz, "adaptation", "mock-1")
        conn.execute(
            """INSERT INTO product_adaptation (business_id, artwork_id, product_kind, placement,
                   method, purpose, asset_id, created_by)
               VALUES (%s, %s, 'tote', 'front', 'screen print', 'mockup', %s, 't')""",
            (biz, fox, mock),
        )
        coll = conn.execute(
            """INSERT INTO collection (business_id, name, concept, created_by)
               VALUES (%s, 'Woodland', 'foxes', 't') RETURNING id""",
            (biz,),
        ).fetchone()
        assert coll is not None
        conn.execute(
            """INSERT INTO collection_member (collection_id, business_id, artwork_id)
               VALUES (%s, %s, %s)""",
            (coll[0], biz, fox),
        )
    return {"fox": fox, "fan": fan, "variant": variant, "collection": UUID(str(coll[0]))}


def test_library_lists_filters_and_facets(client: TestClient, art: dict[str, UUID]) -> None:  # noqa: F811
    page = client.get("/api/artwork").json()
    assert page["total"] == 3
    fan = next(i for i in page["items"] if i["title"] == "Hero tribute")
    assert fan["ip_basis"] == "fan_art"
    assert fan["ip_reference_count"] == 1
    assert fan["commercial_status"] == "exploration_only"

    def titles(**params: str) -> set[str]:
        return {i["title"] for i in client.get("/api/artwork", params=params).json()["items"]}

    assert titles(ip_basis="fan_art") == {"Hero tribute"}
    assert titles(tag="style:linocut") == {"Fox at dusk"}
    assert titles(q="dawn") == {"Fox at dawn"}
    assert titles(collection=str(art["collection"])) == {"Fox at dusk"}
    assert client.get("/api/artwork", params={"tag": "linocut"}).status_code == 422

    facets = client.get("/api/artwork-facets").json()
    assert facets["total"] == 3
    assert {f["value"]: f["count"] for f in facets["ip_bases"]} == {"original": 2, "fan_art": 1}
    assert facets["tags"]["style"] == [{"value": "linocut", "count": 1}]
    assert facets["collections"] == [{"id": str(art["collection"]), "name": "Woodland", "count": 1}]


def test_detail_keeps_artistic_and_commercial_apart(
    client: TestClient,  # noqa: F811
    art: dict[str, UUID],
) -> None:
    d = client.get(f"/api/artwork/{art['fox']}").json()
    assert d["artistic_score"] == 8.5
    assert d["commercial_score"] == 4.0
    assert {e["kind"] for e in d["evaluations"]} == {"artistic", "commercial"}
    assert d["adaptations"][0]["purpose"] == "mockup"
    assert d["collections"] == ["Woodland"]
    assert {(r["title"], r["relation"]) for r in d["related"]} == {("Fox at dawn", "variation")}
    child = client.get(f"/api/artwork/{art['variant']}").json()
    assert child["related"] == [
        {"id": str(art["fox"]), "title": "Fox at dusk", "relation": "variation of"}
    ]
    assert client.get(f"/api/artwork/{UUID(int=1)}").status_code == 404


def test_detail_links_art_made_in_a_run_from_a_source(
    client: TestClient,  # noqa: F811
    art: dict[str, UUID],
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    biz = setup_db
    with psycopg.connect(db_url, autocommit=True) as conn:
        before = conn.execute("SELECT * FROM artwork WHERE id = %s", (art["fox"],)).fetchone()
        brand_art = _artwork(conn, biz, "Fox emblem")
        for novelty in ("new_concept", "collection_piece"):  # two runs, one link
            run = conn.execute(
                """INSERT INTO generation_run (business_id, action, config, status, requested_by)
                   VALUES (%s, 'develop_brand', %s, 'done', 'Stephan') RETURNING id""",
                (biz, Jsonb({"source": {"kind": "artwork", "id": str(art["fox"])}})),
            ).fetchone()
            assert run is not None
            conn.execute(
                """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id,
                       novelty, source_ids) VALUES (%s, %s, 'artwork', %s, %s, %s)""",
                (run[0], biz, brand_art, novelty, Jsonb([str(art["fox"]), str(UUID(int=7))])),
            )
    made = client.get(f"/api/artwork/{brand_art}").json()
    assert made["related"] == [
        {"id": str(art["fox"]), "title": "Fox at dusk", "relation": "made from"}
    ]
    source = client.get(f"/api/artwork/{art['fox']}").json()
    assert [(r["title"], r["relation"]) for r in source["related"]] == [
        ("Fox at dawn", "variation"),
        ("Fox emblem", "made in a run from it"),
    ]
    with psycopg.connect(db_url) as conn:
        after = conn.execute("SELECT * FROM artwork WHERE id = %s", (art["fox"],)).fetchone()
    assert after == before


def test_status_and_feedback_never_touch_clearance(
    client: TestClient,  # noqa: F811
    art: dict[str, UUID],
) -> None:
    fan = art["fan"]
    r = client.post(
        f"/api/artwork/{fan}/status",
        json={"actor": "Stephan", "status": "favorite", "note": "love it"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "favorite"
    assert r.json()["commercial_status"] == "exploration_only"
    r = client.post(
        f"/api/artwork/{fan}/feedback",
        json={"actor": "Stephan", "rating": 4, "note": "strong linework"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rating"] == 4.0
    assert [f["note"] for f in body["feedback"]] == ["strong linework", "Marked favorite: love it"]
    empty = client.post(f"/api/artwork/{fan}/feedback", json={"actor": "Stephan"}, headers=H)
    assert empty.status_code == 422
    # There is no clearance endpoint, and a status outside the list is refused.
    bad = client.post(
        f"/api/artwork/{fan}/status", json={"actor": "Stephan", "status": "cleared"}, headers=H
    )
    assert bad.status_code == 422
    # Rejected and archived artwork are hidden unless asked for.
    client.post(
        f"/api/artwork/{fan}/status", json={"actor": "Stephan", "status": "rejected"}, headers=H
    )
    assert {i["title"] for i in client.get("/api/artwork").json()["items"]} == {
        "Fox at dusk",
        "Fox at dawn",
    }
    rejected = client.get("/api/artwork", params={"status": "rejected"}).json()
    assert [i["title"] for i in rejected["items"]] == ["Hero tribute"]


def test_writes_need_the_app_header(client: TestClient, art: dict[str, UUID]) -> None:  # noqa: F811
    r = client.post(
        f"/api/artwork/{art['fox']}/status", json={"actor": "Stephan", "status": "favorite"}
    )
    assert r.status_code == 403
