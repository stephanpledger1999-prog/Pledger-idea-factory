"""Brand Studio (ADR 0037) on a real database: brands by hand without duplicates, identity
sections with versions and locks, brand assets with official versions, artwork in several
brands, creative-memory roles, approvals with locks, the trash, and the guidance text."""

from __future__ import annotations

import base64
import io
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.types.json import Jsonb

from idea_factory.knowledge import brand_studio as bs
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration
ME = {"actor": "Stephan"}


def _png(color: tuple[int, int, int, int], size: tuple[int, int] = (64, 48)) -> dict[str, str]:
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, "PNG")
    return {"filename": "art.png", "data_base64": base64.b64encode(buf.getvalue()).decode()}


def _ok(r: Any) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    return dict(r.json())


def _create(client: TestClient, name: str, **kw: Any) -> dict[str, Any]:  # noqa: F811
    return _ok(client.post("/api/brand-studio", headers=H, json={**ME, "name": name, **kw}))


def test_brand_by_hand_no_duplicates_sections_versions_and_locks(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    b = _create(client, "Shredded Empire", slogan="Built in silence", direction="Marble")
    bid = b["id"]
    assert b["name"] == "Shredded Empire"
    sec = {s["key"]: s for s in b["sections"]}
    assert sec["slogan"]["content"] == {"text": "Built in silence"}
    assert b["workspace_id"]
    # The same name in another spelling is the same brand: reported, not doubled.
    dup = client.post("/api/brand-studio", headers=H, json={**ME, "name": "shredded-EMPIRE"})
    assert dup.status_code == 409
    assert dup.json()["detail"]["existing_brand_id"] == bid
    assert (
        client.get("/api/brand-studio/find", params={"name": "SHREDDED  empire"}).json()["brand_id"]
        == bid
    )
    # Editing the slogan adds a version and changes nothing else.
    story = _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/story",
            headers=H,
            json={**ME, "content": {"text": "Every rep is a chapter."}},
        )
    )
    out = _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/slogan",
            headers=H,
            json={**ME, "content": {"text": "Forged, not given"}},
        )
    )
    sec = {s["key"]: s for s in out["sections"]}
    assert sec["slogan"]["version"] == 2
    assert sec["story"]["content"] == {"text": "Every rep is a chapter."}
    assert sec["story"]["version"] == story["version"] == 1
    # Restore the first slogan; both versions stay.
    out = _ok(
        client.post(
            f"/api/brand-studio/{bid}/sections/slogan/restore", headers=H, json={**ME, "version": 1}
        )
    )
    sec = {s["key"]: s for s in out["sections"]}
    assert sec["slogan"]["content"] == {"text": "Built in silence"}
    assert [v["version"] for v in sec["slogan"]["versions"]] == [2, 1]
    # Renaming through the name section renames the brand.
    _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/name",
            headers=H,
            json={**ME, "content": {"text": "SHREDDED EMPIRE"}},
        )
    )
    assert client.get(f"/api/brand-studio/{bid}").json()["name"] == "SHREDDED EMPIRE"
    # A palette is validated.
    bad = client.put(
        f"/api/brand-studio/{bid}/sections/palette",
        headers=H,
        json={**ME, "content": {"swatches": [{"hex": "gold"}]}},
    )
    assert bad.status_code == 422
    _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/palette",
            headers=H,
            json={
                **ME,
                "content": {
                    "swatches": [{"hex": "#B08D57", "name": "Antique gold", "role": "accents"}]
                },
            },
        )
    )
    # Locked: the AI can't change it, a person still can.
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/sections/slogan/lock", headers=H, json={**ME, "locked": True}
        )
    )
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = conn.execute("SELECT business_id FROM brand WHERE id = %s", (bid,)).fetchone()
        assert biz is not None
        with pytest.raises(bs.LockedError):
            bs.save_section(
                conn, biz[0], UUID(bid), "slogan", {"text": "AI line"}, source="ai", by="factory"
            )
        bs.save_section(
            conn, biz[0], UUID(bid), "story", {"text": "AI story"}, source="ai", by="factory"
        )
    sec = {s["key"]: s for s in client.get(f"/api/brand-studio/{bid}").json()["sections"]}
    assert sec["slogan"]["content"] == {"text": "Built in silence"}
    assert sec["slogan"]["locked"] is True
    assert sec["story"]["content"] == {"text": "AI story"}
    hist = client.get(f"/api/brand-studio/{bid}/history").json()
    assert {"brand.create", "brand.section", "brand.section_lock"} <= {h["action"] for h in hist}


def test_incubator_brand_opens_with_its_concept_and_artwork(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        ws = conn.execute("SELECT workspace_id FROM business WHERE id = %s", (setup_db,)).fetchone()
        assert ws is not None
        row = conn.execute(
            """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
               VALUES (%s, %s, 'SHREDDED EMPIRE', 'concept') RETURNING id""",
            (ws[0], setup_db),
        ).fetchone()
        assert row is not None
        bid = row[0]
        conn.execute(
            """INSERT INTO brand_concept (brand_id, business_id, version, concept, prompt_version)
               VALUES (%s, %s, 1, %s, 'x')""",
            (
                bid,
                setup_db,
                Jsonb(
                    {
                        "tagline": "Pain made marble",
                        "philosophy": "Train for why",
                        "palette": [{"hex": "#111111", "name": "Washed black", "role": "garment"}],
                        "future_collections": ["Heartbreak", "Discipline"],
                    }
                ),
            ),
        )
        art = _artwork(conn, setup_db, "Fallen titan")
        conn.execute("UPDATE artwork SET brand_id = %s WHERE id = %s", (bid, art))
    w = _ok(client.get(f"/api/brand-studio/{bid}"))
    sec = {s["key"]: s for s in w["sections"]}
    assert sec["slogan"]["content"] == {"text": "Pain made marble"}
    assert sec["future"]["content"] == {"items": ["Heartbreak", "Discipline"]}
    assert sec["slogan"]["versions"][0]["source"] == "imported"
    assert [m["artwork_id"] for m in w["members"]] == [str(art)]
    # Opening again imports nothing twice.
    again = _ok(client.get(f"/api/brand-studio/{bid}"))
    assert len({s["key"]: s for s in again["sections"]}["slogan"]["versions"]) == 1
    assert len(again["members"]) == 1
    # The duplicate check sees it.
    assert (
        client.post(
            "/api/brand-studio", headers=H, json={**ME, "name": "Shredded Empire"}
        ).status_code
        == 409
    )


def test_assets_versions_official_never_overwritten_by_ai(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    bid = _create(client, "Marble House")["id"]
    out = _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={
                **ME,
                "role": "primary_logo",
                "name": "Main logo",
                "file": _png((200, 160, 80, 255)),
                "preserve": "the lettering exactly",
            },
        )
    )
    aid = out["asset_id"]
    a = next(x for x in out["assets"] if x["id"] == aid)
    assert a["official_version"] == 1
    assert a["official"]["artwork_id"]
    original_art = a["official"]["artwork_id"]
    # The uploaded logo is an artwork in the library, shown under Logos & Assets rather than
    # mixed into the brand's artwork.
    w = client.get(f"/api/brand-studio/{bid}").json()
    assert original_art not in [m["artwork_id"] for m in w["members"]]
    assert client.get(f"/api/artwork/{original_art}").status_code == 200
    # Replace: a new version, not official until chosen; the original stays.
    out = _ok(
        client.post(
            f"/api/brand-studio/assets/{aid}/versions",
            headers=H,
            json={**ME, "file": _png((10, 10, 10, 255)), "note": "darker"},
        )
    )
    a = next(x for x in out["assets"] if x["id"] == aid)
    assert a["official_version"] == 1
    assert [v["version"] for v in a["versions"]] == [2, 1]
    # A generated version never becomes official by itself, and a locked asset takes none.
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = conn.execute("SELECT business_id FROM brand WHERE id = %s", (bid,)).fetchone()
        assert biz is not None
        v = bs.add_asset_version(
            conn, biz[0], UUID(aid), by="factory", source="generated", artwork_id=UUID(original_art)
        )
        assert v == 3
    _ok(
        client.post(
            "/api/approvals",
            headers=H,
            json={
                **ME,
                "kind": "brand_asset",
                "ids": [aid],
                "status": "official",
                "locked": True,
                "brand_id": bid,
            },
        )
    )
    with psycopg.connect(db_url, autocommit=True) as conn, pytest.raises(bs.LockedError):
        bs.add_asset_version(
            conn, biz[0], UUID(aid), by="factory", source="generated", artwork_id=UUID(original_art)
        )
    a = next(x for x in client.get(f"/api/brand-studio/{bid}").json()["assets"] if x["id"] == aid)
    assert a["official_version"] == 1
    assert a["locked"]
    assert a["status"] == "official"
    # A person designates version 2 official, then restores version 1.
    _ok(
        client.post(
            f"/api/brand-studio/assets/{aid}/official", headers=H, json={**ME, "version": 2}
        )
    )
    out = _ok(
        client.post(
            f"/api/brand-studio/assets/{aid}/official", headers=H, json={**ME, "version": 1}
        )
    )
    assert next(x for x in out["assets"] if x["id"] == aid)["official_version"] == 1
    # Palette data asset, then trash and restore the logo.
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={**ME, "role": "palette", "data": {"swatches": [{"hex": "#b08d57"}]}},
        )
    )
    t = _ok(client.post(f"/api/brand-studio/assets/{aid}/trash", headers=H, json=ME))
    assert aid not in [x["id"] for x in client.get(f"/api/brand-studio/{bid}").json()["assets"]]
    _ok(client.post(f"/api/trash/{t['trash_id']}/restore", headers=H, json=ME))
    assert aid in [x["id"] for x in client.get(f"/api/brand-studio/{bid}").json()["assets"]]
    hist = client.get(f"/api/approvals/brand_asset/{aid}").json()
    assert hist["current"] == {"status": "official", "locked": True}


def test_artwork_in_several_brands_memory_roles_trash_and_guidance(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a = _create(client, "Brand A")
    b = _create(client, "Brand B")
    with psycopg.connect(db_url, autocommit=True) as conn:
        arts = [_artwork(conn, setup_db, t) for t in ("Titan", "Arch", "Chains")]
    for br in (a, b):
        _ok(
            client.post(
                f"/api/brand-studio/{br['id']}/artwork",
                headers=H,
                json={**ME, "artwork_ids": [str(x) for x in arts]},
            )
        )
    up = _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/artwork/upload",
            headers=H,
            json={
                **ME,
                "files": [_png((1, 2, 3, 255)), _png((4, 5, 6, 255))],
                "titles": ["One", "Two"],
            },
        )
    )
    assert len(up["artwork_ids"]) == 2
    w = client.get(f"/api/brand-studio/{a['id']}").json()
    mem = {m["title"]: m for m in w["members"]}
    assert set(mem) == {"Titan", "Arch", "Chains", "One", "Two"}
    # Creative memory roles.
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [mem["Titan"]["member_id"]],
                "action": "role",
                "role": "primary",
            },
        )
    )
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [mem["Arch"]["member_id"]],
                "action": "role",
                "role": "typography",
            },
        )
    )
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [mem["Chains"]["member_id"]],
                "action": "role",
                "role": "excluded",
            },
        )
    )
    g = client.get(f"/api/brand-studio/{a['id']}/guidance").json()
    assert "“Titan” for the brand's overall look" in g["text"]
    assert "“Arch” for its lettering and typography only" in g["text"]
    assert "Chains" not in g["text"]
    assert str(arts[2]) not in [r["artwork_id"] for r in g["references"]]
    # Feature, then remove Titan from brand A: brand B and the library keep it.
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [mem["Titan"]["member_id"]],
                "action": "feature",
            },
        )
    )
    rm = _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [mem["Titan"]["member_id"]],
                "action": "remove",
            },
        )
    )
    w = client.get(f"/api/brand-studio/{a['id']}").json()
    assert "Titan" not in [m["title"] for m in w["members"]]
    assert "Titan" in [
        m["title"] for m in client.get(f"/api/brand-studio/{b['id']}").json()["members"]
    ]
    assert client.get(f"/api/artwork/{arts[0]}").status_code == 200
    g = client.get(f"/api/brand-studio/{a['id']}/guidance").json()
    assert "Titan" not in g["text"]  # removing it updates future guidance
    # Restore puts it back with its role and featured flag.
    _ok(client.post(f"/api/trash/{rm['trash_ids'][0]}/restore", headers=H, json=ME))
    w = client.get(f"/api/brand-studio/{a['id']}").json()
    titan = next(m for m in w["members"] if m["title"] == "Titan")
    assert titan["role"] == "primary"
    assert titan["featured"]
    # Collections: make one from a selection, nest a folder, move between them.
    c1 = _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/collections",
            headers=H,
            json={**ME, "name": "Chapter I", "artwork_ids": [str(arts[0]), str(arts[1])]},
        )
    )["collection_id"]
    c2 = _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/collections",
            headers=H,
            json={**ME, "name": "Drafts", "parent_id": c1},
        )
    )["collection_id"]
    cols = {c["name"]: c for c in client.get(f"/api/brand-studio/{a['id']}").json()["collections"]}
    assert cols["Drafts"]["parent_id"] == c1
    loop = client.put(f"/api/collections/{c1}", headers=H, json={**ME, "parent_id": c2})
    assert loop.status_code == 422
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": c1,
                "member_ids": [cols["Chapter I"]["member_ids"][1]],
                "action": "move",
                "target_id": c2,
            },
        )
    )
    cols = {c["name"]: c for c in client.get(f"/api/brand-studio/{a['id']}").json()["collections"]}
    assert len(cols["Chapter I"]["artwork_ids"]) == 1
    assert len(cols["Drafts"]["artwork_ids"]) == 1
    _ok(
        client.put(
            f"/api/collections/{c1}",
            headers=H,
            json={**ME, "name": "Chapter I: Heartbreak", "description": "first"},
        )
    )
    # Approval with lock on artwork, in bulk.
    _ok(
        client.post(
            "/api/approvals",
            headers=H,
            json={
                **ME,
                "kind": "artwork",
                "ids": [str(arts[0]), str(arts[1])],
                "status": "approved",
                "locked": True,
            },
        )
    )
    with psycopg.connect(db_url, autocommit=True) as conn:
        with pytest.raises(bs.LockedError):
            bs.ensure_ai_may_change(conn, "artwork", arts[0])
        bs.ensure_ai_may_change(conn, "artwork", arts[2])


def test_brand_duplicate_archive_trash_restore_purge(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a = _create(client, "Origin Brand", slogan="One")
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Hero")
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/artwork",
            headers=H,
            json={**ME, "artwork_ids": [str(art)], "role": "primary"},
        )
    )
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/assets",
            headers=H,
            json={**ME, "role": "wordmark", "artwork_id": str(art)},
        )
    )
    d = _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/duplicate",
            headers=H,
            json={**ME, "name": "Origin Brand II"},
        )
    )
    dw = client.get(f"/api/brand-studio/{d['brand_id']}").json()
    assert {s["key"]: s for s in dw["sections"]}["slogan"]["content"] == {"text": "One"}
    assert [m["role"] for m in dw["members"] if m["artwork_id"] == str(art)] == ["primary"]
    assert [x["role"] for x in dw["assets"]] == ["wordmark"]
    # Archive and back.
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/status", headers=H, json={**ME, "status": "archived"}
        )
    )
    assert client.get(f"/api/brand-studio/{a['id']}").json()["status"] == "archived"
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/status", headers=H, json={**ME, "status": "active"}
        )
    )
    # Trash: hidden from lists and the incubator, restorable.
    t = _ok(client.post(f"/api/brand-studio/{d['brand_id']}/trash", headers=H, json=ME))
    assert d["brand_id"] not in [x["id"] for x in client.get("/api/brand-studio").json()]
    assert d["brand_id"] not in [x["id"] for x in client.get("/api/brands").json()]
    assert (
        client.put(
            f"/api/brand-studio/{d['brand_id']}/sections/slogan",
            headers=H,
            json={**ME, "content": {"text": "x"}},
        ).status_code
        == 409
    )
    _ok(client.post(f"/api/trash/{t['trash_id']}/restore", headers=H, json=ME))
    assert d["brand_id"] in [x["id"] for x in client.get("/api/brand-studio").json()]
    # Permanent delete needs the confirmation word and never deletes the artwork.
    t = _ok(client.post(f"/api/brand-studio/{d['brand_id']}/trash", headers=H, json=ME))
    assert (
        client.post(
            f"/api/trash/{t['trash_id']}/purge", headers=H, json={**ME, "confirm": "yes"}
        ).status_code
        == 422
    )
    _ok(
        client.post(
            f"/api/trash/{t['trash_id']}/purge", headers=H, json={**ME, "confirm": "DELETE"}
        )
    )
    assert client.get(f"/api/brand-studio/{d['brand_id']}").status_code == 404
    assert client.get(f"/api/artwork/{art}").status_code == 200
    # The name is free again once the brand is gone for good.
    _create(client, "Origin Brand II")


def test_project_merge_convert_and_member_trash(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        arts = [_artwork(conn, setup_db, t) for t in ("P1", "P2", "P3")]

    def proj(name: str, items: list[UUID]) -> dict[str, Any]:
        return _ok(
            client.post(
                "/api/projects",
                headers=H,
                json={
                    **ME,
                    "name": name,
                    "items": [{"kind": "artwork", "id": str(x)} for x in items],
                },
            )
        )

    p1 = proj("Gym chapter", arts[:2])
    p2 = proj("Loose ideas", arts[1:])
    _ok(
        client.post(
            f"/api/collections/{p1['id']}/merge", headers=H, json={**ME, "source_ids": [p2["id"]]}
        )
    )
    got = client.get(f"/api/projects/{p1['id']}").json()
    assert sorted(m["title"] for m in got["members"] if m["kind"] == "artwork") == [
        "P1",
        "P2",
        "P3",
    ]
    assert p2["id"] not in [
        p["id"] for p in client.get("/api/projects", params={"status": "all"}).json()
    ]
    # Removing through the existing project endpoint goes to the trash too.
    m = next(x for x in got["members"] if x["title"] == "P3")
    _ok(client.post(f"/api/projects/{p1['id']}/members/{m['id']}/remove", headers=H, json=ME))
    trash = client.get("/api/trash").json()
    item = next(t for t in trash if t["kind"] == "member" and t["label"] == "P3")
    _ok(client.post(f"/api/trash/{item['id']}/restore", headers=H, json=ME))
    got = client.get(f"/api/projects/{p1['id']}").json()
    assert "P3" in [x["title"] for x in got["members"]]
    # Convert the project into a brand.
    b = _ok(
        client.post(
            f"/api/collections/{p1['id']}/to-brand",
            headers=H,
            json={**ME, "name": "Gym Chapter Co"},
        )
    )
    w = client.get(f"/api/brand-studio/{b['brand_id']}").json()
    assert sorted(x["title"] for x in w["members"]) == ["P1", "P2", "P3"]
    assert (
        client.post(
            f"/api/collections/{p1['id']}/to-brand", headers=H, json={**ME, "name": "Again"}
        ).status_code
        == 409
    )
