"""Colour versions on the artwork detail, and the art topic library, against a real database."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration


def _version(conn: psycopg.Connection, biz: UUID, parent: UUID, kind: str, provider: str) -> UUID:
    child = _artwork(conn, biz, f"Fox ({kind})")
    conn.execute(
        """UPDATE artwork SET parent_artwork_id = %s, relation_to_parent = 'colorway',
               brief = %s, provider = %s WHERE id = %s""",
        (
            parent,
            Jsonb({"colorway": {"op": "colorway", "kind": kind, "label": kind.replace("_", " "),
                                "edges": "dither"}}),
            provider,
            child,
        ),
    )  # fmt: skip
    return child


def test_versions_show_on_their_master_not_in_the_library(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        fox = _artwork(conn, setup_db, "Fox")
        bw = _version(conn, setup_db, fox, "bw", "local")
        _version(conn, setup_db, fox, "redraw_dark_tee", "codex_cli")
    titles = {i["title"] for i in client.get("/api/artwork").json()["items"]}
    assert titles == {"Fox"}
    every = client.get("/api/artwork", params={"versions": "true"}).json()
    assert every["total"] == 3
    d = client.get(f"/api/artwork/{fox}").json()
    assert [(v["kind"], v["provider"]) for v in d["versions"]] == [
        ("bw", "local"),
        ("redraw_dark_tee", "codex_cli"),
    ]
    assert d["versions"][0]["edges"] == "dither"
    assert d["related"] == []  # versions are listed once, under versions
    child = client.get(f"/api/artwork/{bw}").json()
    assert child["related"] == [{"id": str(fox), "title": "Fox", "relation": "colorway of"}]


def _topic(conn: psycopg.Connection, biz: UUID, name: str, **kw: object) -> UUID:
    spec = {
        "why_it_resonates": "Lifters love the grind of it.",
        "visual_motifs": ["chains", "sunrise"],
        "original_phrases": ["One more rep"],
        "original_route": "An original lone wolf climbing a stair of plates.",
        "franchise": kw.get("franchise", ""),
        "owner": kw.get("owner", ""),
    }
    row = conn.execute(
        """INSERT INTO art_topic (business_id, niche, name, category, spec, ip_basis,
               resonance, used_count) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            biz,
            kw.get("niche", "gym_apparel"),
            name,
            kw.get("category", "beast_animal"),
            Jsonb(spec),
            kw.get("ip_basis", "original"),
            kw.get("resonance", 4),
            kw.get("used", 0),
        ),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def test_topics_listed_in_pick_order_and_retired(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        _topic(conn, setup_db, "Lone wolf", resonance=5)
        used = _topic(conn, setup_db, "Iron temple", category="iron_sport_culture", used=3)
        _topic(
            conn,
            setup_db,
            "Training arc",
            category="anime_manga",
            ip_basis="fan_art",
            franchise="Some Series",
            owner="Some Studio",
        )
        _topic(conn, setup_db, "Dojo", niche="anime_streetwear")
        other = conn.execute(
            """INSERT INTO business (workspace_id, name, kind)
               SELECT workspace_id, 'Other venture', 'operating' FROM business WHERE id = %s
               RETURNING id""",
            (setup_db,),
        ).fetchone()
        assert other is not None
        theirs = _topic(conn, other[0], "Their topic")

    listing = client.get("/api/topics").json()
    assert listing["niche"] == "gym_apparel"
    assert {n["value"]: n["count"] for n in listing["niches"]} == {
        "gym_apparel": 3,
        "anime_streetwear": 1,
    }
    names = [t["name"] for t in listing["topics"]]
    assert names[0] == "Lone wolf"  # best score first
    assert "Their topic" not in names
    by_name = {t["name"]: t for t in listing["topics"]}
    assert by_name["Iron temple"]["score"] < by_name["Lone wolf"]["score"]
    assert by_name["Training arc"]["franchise"] == "Some Series"
    assert by_name["Lone wolf"]["visual_motifs"] == ["chains", "sunrise"]
    assert [t["next_rank"] for t in listing["topics"]] == [1, 2, 3]
    fan_only = client.get("/api/topics", params={"route": "fan_art"}).json()["topics"]
    assert [(t["name"], t["next_rank"]) for t in fan_only if t["next_rank"]] == [
        ("Training arc", 1)
    ]

    r = client.post(
        f"/api/topics/{used}/status",
        headers=H,
        json={"actor": "Stephan", "status": "retired", "reason": "overdone"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "retired"
    active = [t["name"] for t in client.get("/api/topics").json()["topics"]]
    assert "Iron temple" not in active
    retired = client.get("/api/topics", params={"status": "retired"}).json()["topics"]
    assert [(t["name"], t["next_rank"]) for t in retired] == [("Iron temple", None)]
    with psycopg.connect(db_url, autocommit=True) as conn:
        audit = conn.execute(
            "SELECT actor, details FROM audit_log WHERE action = 'art_topic.status'"
        ).fetchall()
    assert audit == [("Stephan", {"from": "active", "to": "retired", "reason": "overdone"})]

    for bad in (theirs, UUID(int=0)):
        r = client.post(
            f"/api/topics/{bad}/status", headers=H, json={"actor": "Stephan", "status": "retired"}
        )
        assert r.status_code == 404
    assert client.get("/api/topics", params={"niche": "Gym Apparel"}).status_code == 422


def test_jobs_refuse_other_business_artwork_and_mismatched_routes(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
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
        json={
            "actor": "Stephan",
            "kind": "versions",
            "artwork_id": str(theirs),
            "version_kinds": ["bw"],
        },
    )
    assert r.status_code == 404, r.text
    for mode, route in (("fan_art", "original"), ("original_anime", "fan_art"), ("fan_art", "any")):
        r = client.post(
            "/api/jobs",
            headers=H,
            json={
                "actor": "Stephan",
                "kind": "make_art",
                "mode": mode,
                "niche": "gym_apparel",
                "route": route,
            },
        )
        assert r.status_code == 422, (mode, route, r.text)
        assert "only makes" in r.json()["detail"]


def test_a_niche_with_only_retired_topics_stays_listed(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        _topic(conn, setup_db, "Dojo", niche="anime_streetwear")
        conn.execute("UPDATE art_topic SET status = 'retired'")
    niches = client.get("/api/topics", params={"status": "retired"}).json()["niches"]
    assert niches == [{"value": "anime_streetwear", "count": 0}]
