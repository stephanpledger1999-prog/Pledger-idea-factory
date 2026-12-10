"""Brand Incubator, universe and creative-mode endpoints, and app jobs, on a real database."""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork, _asset

pytestmark = pytest.mark.integration

CONCEPT = {
    "working_name": "Tidewell",
    "tagline": "Made for the salt",
    "category": "coastal workwear",
    "palette": [{"hex": "#123456", "name": "deep", "role": "primary"}, {"name": "no hex"}],
}


@pytest.fixture
def made(setup_db: UUID, db_url: str) -> dict[str, UUID]:  # noqa: F811 - fixture
    biz = setup_db
    with psycopg.connect(db_url, autocommit=True) as conn:
        ws = conn.execute("SELECT workspace_id FROM business WHERE id = %s", (biz,)).fetchone()
        assert ws is not None
        brand = conn.execute(
            """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
               VALUES (%s, %s, 'Tidewell', 'concept') RETURNING id""",
            (ws[0], biz),
        ).fetchone()
        assert brand is not None
        conn.execute(
            """INSERT INTO brand_concept (brand_id, business_id, version, concept,
                   prompt_version) VALUES (%s, %s, 1, %s, 'v1')""",
            (brand[0], biz, Jsonb(CONCEPT)),
        )
        logo = _artwork(conn, biz, "Tidewell mark", mode="logo")
        conn.execute("UPDATE artwork SET brand_id = %s WHERE id = %s", (brand[0], logo))
        coll = conn.execute(
            """INSERT INTO collection (business_id, brand_id, name, concept, created_by)
               VALUES (%s, %s, 'First Tide', 'opening drop', 't') RETURNING id""",
            (biz, brand[0]),
        ).fetchone()
        assert coll is not None
        conn.execute(
            """INSERT INTO collection_member (collection_id, business_id, artwork_id, position)
               VALUES (%s, %s, %s, 1)""",
            (coll[0], biz, logo),
        )
        uni = conn.execute(
            """INSERT INTO universe (business_id, name, logline, spec, created_by)
               VALUES (%s, 'Hollowtide', 'A drowned city', %s, 't') RETURNING id""",
            (biz, Jsonb({"tone": "wistful"})),
        ).fetchone()
        assert uni is not None
        sheet = _asset(conn, biz, "concept", "sheet-1")
        conn.execute(
            """INSERT INTO character (business_id, universe_id, name, spec, reference_asset_id,
                   created_by) VALUES (%s, %s, 'Mara', %s, %s, 't')""",
            (biz, uni[0], Jsonb({"role": "lamplighter"}), sheet),
        )
        piece = _artwork(conn, biz, "Lamps under water")
        conn.execute("UPDATE artwork SET universe_id = %s WHERE id = %s", (uni[0], piece))
    return {"brand": brand[0], "logo": logo, "universe": uni[0], "sheet": sheet}


def test_brand_list_and_detail(client: TestClient, made: dict[str, UUID]) -> None:  # noqa: F811
    brands = client.get("/api/brands").json()
    assert [b["name"] for b in brands] == ["Tidewell"]
    b = brands[0]
    assert (b["stage"], b["tagline"], b["palette"], b["image_count"]) == (
        "concept",
        "Made for the salt",
        ["#123456"],
        1,
    )
    d = client.get(f"/api/brands/{made['brand']}").json()
    assert d["concept"]["category"] == "coastal workwear"
    assert [i["title"] for i in d["images"]] == ["Tidewell mark"]
    assert d["collections"][0]["artwork_ids"] == [str(made["logo"])]
    assert client.get(f"/api/brands/{uuid4()}").status_code == 404


def test_brand_stage_is_recorded_and_checked(
    client: TestClient,  # noqa: F811
    made: dict[str, UUID],
) -> None:
    url = f"/api/brands/{made['brand']}/stage"
    assert client.post(url, json={"stage": "dormant", "actor": "Stephan"}).status_code == 403
    r = client.post(url, headers=H, json={"stage": "dormant", "actor": "Stephan"})
    assert r.status_code == 200
    assert r.json()["stage"] == "dormant"
    bad = client.post(url, headers=H, json={"stage": "registered", "actor": "Stephan"})
    assert bad.status_code == 422
    log = client.get("/api/logs").json()
    assert any(e["action"] == "brand.stage" for e in log)


def test_universe_list_detail_status(client: TestClient, made: dict[str, UUID]) -> None:  # noqa: F811
    unis = client.get("/api/universes").json()
    assert unis[0]["name"] == "Hollowtide"
    assert (unis[0]["character_count"], unis[0]["artwork_count"]) == (1, 1)
    assert unis[0]["cover_asset_id"] == str(made["sheet"])
    d = client.get(f"/api/universes/{made['universe']}").json()
    assert d["characters"][0]["spec"]["role"] == "lamplighter"
    assert d["artworks"][0]["title"] == "Lamps under water"
    r = client.post(
        f"/api/universes/{made['universe']}/status",
        headers=H,
        json={"status": "developing", "actor": "Stephan"},
    )
    assert r.json()["status"] == "developing"


def test_modes_switch_and_cap(client: TestClient) -> None:  # noqa: F811
    modes = {x["name"]: x for x in client.get("/api/modes").json()}
    assert modes["brand"]["enabled"] is True
    r = client.post(
        "/api/modes/brand", headers=H, json={"enabled": False, "daily_limit": 2, "actor": "Stephan"}
    )
    assert r.status_code == 200, r.text
    after = {x["name"]: x for x in r.json()}
    assert (after["brand"]["enabled"], after["brand"]["daily_limit"]) == (False, 2)
    assert "switched off" in after["brand"]["allowance"]
    r = client.post("/api/modes-preset", headers=H, json={"preset": "art-only", "actor": "Stephan"})
    kinds_on = {x["kind"] for x in r.json() if x["enabled"]}
    assert kinds_on == {"artwork", "adaptation", "universe"}
    assert client.post("/api/modes/nope", headers=H, json={"actor": "Stephan"}).status_code == 404
    # Nothing to change is refused rather than recorded as a change.
    assert client.post("/api/modes/brand", headers=H, json={"actor": "Stephan"}).status_code == 422


def test_adapt_refuses_all_mixed_with_products(client: TestClient) -> None:  # noqa: F811
    r = client.post(
        "/api/jobs",
        headers=H,
        json={"kind": "adapt", "artwork_id": str(uuid4()), "products": ["all", "tee:front"],
              "actor": "Stephan"},
    )  # fmt: skip
    assert r.status_code == 422


def test_jobs_refuse_targets_from_elsewhere(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    r = client.post(
        "/api/jobs", headers=H, json={"kind": "make_art", "mode": "nope", "actor": "Stephan"}
    )
    assert r.status_code == 422
    # A real mode that isn't an artwork mode is refused too.
    r = client.post(
        "/api/jobs", headers=H, json={"kind": "make_art", "mode": "brand", "actor": "Stephan"}
    )
    assert r.status_code == 422
    # Artwork that belongs to another business in the same workspace is not found.
    with psycopg.connect(db_url, autocommit=True) as conn:
        other = conn.execute(
            """INSERT INTO business (workspace_id, name, kind)
               SELECT workspace_id, 'Other venture', 'operating' FROM business WHERE id = %s
               RETURNING id""",
            (setup_db,),
        ).fetchone()
        assert other is not None
        theirs = _artwork(conn, other[0], "theirs")
    r = client.post(
        "/api/jobs",
        headers=H,
        json={"kind": "adapt", "artwork_id": str(theirs), "products": ["all"], "actor": "Stephan"},
    )
    assert r.status_code == 404
    r = client.post(
        "/api/jobs",
        headers=H,
        json={"kind": "edit_asset", "asset_id": str(uuid4()), "instruction": "gold sky",
              "actor": "Stephan"},
    )  # fmt: skip
    assert r.status_code == 404
    r = client.post(
        "/api/jobs",
        headers=H,
        json={"kind": "adapt", "artwork_id": str(uuid4()), "products": ["all"], "actor": "Stephan"},
    )
    assert r.status_code == 404
