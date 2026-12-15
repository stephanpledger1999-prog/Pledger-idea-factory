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
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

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
    top = _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/collections",
            headers=H,
            json={**ME, "name": "Drop I", "artwork_ids": [str(art)]},
        )
    )
    top_id = top["collection_id"]
    _ok(
        client.post(
            f"/api/projects/{top_id}/notes",
            headers=H,
            json={**ME, "text": "every piece is a chapter", "role": "style"},
        )
    )
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/collections",
            headers=H,
            json={**ME, "name": "Drop I sketches", "parent_id": top_id, "artwork_ids": [str(art)]},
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
    # The collection tree comes along, children under their copied parent, with members.
    cols = {c["name"]: c for c in dw["collections"]}
    assert cols["Drop I sketches"]["parent_id"] == cols["Drop I"]["id"]
    assert cols["Drop I sketches"]["artwork_ids"] == [str(art)]
    # Written creative directions come along with their role.
    with psycopg.connect(db_url, autocommit=True) as conn:
        notes = conn.execute(
            "SELECT note, reference_role FROM collection_member WHERE collection_id = %s "
            "AND note IS NOT NULL",
            (cols["Drop I"]["id"],),
        ).fetchall()
    assert notes == [("every piece is a chapter", "style")]
    # A product made only from the brand's logo shows under the brand's products.
    with psycopg.connect(db_url, autocommit=True) as conn:
        logo = _artwork(conn, setup_db, "Logo only")
    _ok(
        client.post(
            f"/api/brand-studio/{a['id']}/assets",
            headers=H,
            json={**ME, "role": "emblem", "artwork_id": str(logo)},
        )
    )
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO studio_showcase (business_id, name, garment, color, front, back,
                   created_by, updated_by)
               VALUES (%s, 'Logo tee', 'oversized_drop_shoulder_tee', 'washed_black', %s,
                       '{}', 'Stephan', 'Stephan')""",
            (setup_db, Jsonb({"layers": [{"artwork_id": str(logo)}]})),
        )
    prods = client.get(f"/api/brand-studio/{a['id']}").json()["products"]
    assert [p["name"] for p in prods if p["kind"] == "showcase"] == ["Logo tee"]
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
            f"/api/projects/{p2['id']}/notes",
            headers=H,
            json={**ME, "text": "Cold marble, warm gold", "role": "style"},
        )
    )
    # P3 is excluded in the source project: it stays excluded after the merge.
    p2_members = client.get(f"/api/projects/{p2['id']}").json()["members"]
    p3_member = next(x for x in p2_members if x["title"] == "P3")
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE collection_member SET reference_role = 'excluded' WHERE id = %s",
            (p3_member["id"],),
        )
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
    with psycopg.connect(db_url, autocommit=True) as conn:
        note = conn.execute(
            "SELECT reference_role FROM collection_member WHERE collection_id = %s "
            "AND note = 'Cold marble, warm gold'",
            (p1["id"],),
        ).fetchone()
        role = conn.execute(
            "SELECT reference_role FROM collection_member WHERE collection_id = %s "
            "AND artwork_id = %s",
            (p1["id"], arts[2]),
        ).fetchone()
    assert role is not None
    assert role[0] == "excluded"
    assert note is not None
    assert note[0] == "style"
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
    # The project lives on as a collection inside the new workspace, not a second workspace.
    again = client.get(f"/api/brand-studio/{b['brand_id']}").json()
    assert again["workspace_id"] == w["workspace_id"] != p1["id"]
    assert [c["parent_id"] for c in again["collections"] if c["id"] == p1["id"]] == [
        w["workspace_id"]
    ]
    assert (
        client.post(
            f"/api/collections/{p1['id']}/to-brand", headers=H, json={**ME, "name": "Again"}
        ).status_code
        == 409
    )


def _folder(tmp: Any, files: dict[str, tuple[int, int, int, int]], **roles: str) -> Any:
    import hashlib
    import json

    root = tmp / "Brand-Folder"
    (root / "references").mkdir(parents=True)
    entries = []
    for name, color in files.items():
        p = root / "references" / f"{name}.png"
        Image.new("RGBA", (96, 96), color).save(p, "PNG")
        entries.append(
            {
                "path": f"references/{name}.png",
                "original": f"{name.title()} original.png",
                "role": roles.get(name, name.split("-", 1)[1]),
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
        )
    (root / "references.json").write_text(json.dumps(entries))
    return root


def test_folder_import_checked_repeatable_isolated(
    client: TestClient,  # noqa: F811
    db_url: str,
    setup_db: UUID,  # noqa: F811
    tmp_path: Any,
) -> None:
    import json

    from idea_factory.knowledge import brand_import as bi

    se = _create(client, "Shredded Empire")["id"]
    other = _create(client, "OVERLEVEL")["id"]
    other_before = client.get(f"/api/brand-studio/{other}").json()
    folder = _folder(
        tmp_path,
        {
            "06-wordmark": (200, 160, 60, 255),
            "04-hero-art": (120, 120, 120, 255),
            "01-strain": (90, 80, 70, 255),
            "09-hero-crown": (10, 10, 10, 255),
        },
    )
    entries = json.loads((folder / "references.json").read_text())
    for e in entries:
        if e["role"] == "strain":
            e["note"] = "use the cracks, not the colour"
    (folder / "references.json").write_text(json.dumps(entries))
    explicit = bi.parse_map(["hero-crown=skip", "hero-art=memory:primary"])
    root = tmp_path / "assets"
    with psycopg.connect(db_url, autocommit=True) as conn:
        rep = bi.import_folder(
            conn, setup_db, root, UUID(se), folder, by="Stephan", owned=True, explicit=explicit
        )
        assert rep.new_artworks == 3
        by_role = {f["role"]: f for f in rep.files}
        assert by_role["hero-crown"]["skipped"] is True
        assert by_role["wordmark"]["asset"]["role"] == "primary_logo"
        assert by_role["hero-art"]["memory_role"] == "primary"
        assert by_role["strain"]["memory_role"] == "style"  # keyword: texture
        # The manifest's note is kept with the reference (it reaches Studio with it).
        got_note = conn.execute(
            "SELECT member_note FROM collection_member WHERE artwork_id = %s AND state = 'member'",
            (by_role["strain"]["artwork_id"],),
        ).fetchone()
        assert got_note == ("use the cracks, not the colour",)
        # The stored master keeps the original bytes (same SHA-256 as the manifest).
        logo_art = by_role["wordmark"]["artwork_id"]
        sha = conn.execute(
            "SELECT a.sha256 FROM artwork w JOIN asset a ON a.id = w.master_asset_id "
            "WHERE w.id = %s",
            (logo_art,),
        ).fetchone()
        assert sha is not None
        assert sha[0] == by_role["wordmark"]["sha256"]

        # Repeat: nothing new, and a person's edit is kept.
        w = client.get(f"/api/brand-studio/{se}").json()
        strain = next(m for m in w["members"] if m["artwork_id"] == by_role["strain"]["artwork_id"])
        _ok(
            client.post(
                "/api/members/bulk",
                headers=H,
                json={
                    **ME,
                    "project_id": w["workspace_id"],
                    "member_ids": [strain["member_id"]],
                    "action": "role",
                    "role": "color",
                },
            )
        )
        again = bi.import_folder(
            conn, setup_db, root, UUID(se), folder, by="Stephan", owned=True, explicit=explicit
        )
        assert again.new_artworks == 0
        assert {f["asset"]["new"] for f in again.files if f.get("asset")} == {False}
        n_assets = conn.execute(
            "SELECT count(*) FROM brand_asset_version v "
            "JOIN brand_asset a ON a.id = v.brand_asset_id WHERE a.brand_id = %s",
            (se,),
        ).fetchone()
        assert n_assets is not None
        assert n_assets[0] == 1

        # A changed file (hash mismatch) or a path outside the folder stops the whole import.
        entries = json.loads((folder / "references.json").read_text())
        entries[0]["sha256"] = "0" * 64
        (folder / "references.json").write_text(json.dumps(entries))
        with pytest.raises(bi.ImportError_, match="SHA-256"):
            bi.check_folder(folder)
        entries[0]["path"] = "../outside.png"
        (tmp_path / "outside.png").write_bytes(b"x")
        (folder / "references.json").write_text(json.dumps(entries))
        with pytest.raises(bi.ImportError_, match="inside the folder"):
            bi.check_folder(folder)

    w = client.get(f"/api/brand-studio/{se}").json()
    roles = {m["artwork_id"]: m["role"] for m in w["members"]}
    assert roles[by_role["strain"]["artwork_id"]] == "color"  # the edit survived
    assert logo_art not in roles  # the logo is a brand asset, not brand artwork
    assert by_role["hero-art"]["artwork_id"] in roles
    official = next(a for a in w["assets"] if a["role"] == "primary_logo")
    assert official["official"]["artwork_id"] == logo_art
    # OVERLEVEL is untouched.
    after = client.get(f"/api/brand-studio/{other}").json()
    assert after["members"] == other_before["members"]
    assert after["assets"] == other_before["assets"]


def test_develop_prepares_a_brand_pass_with_locks_and_memory(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    b = _create(client, "Marble Oath")
    bid = b["id"]
    up = _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload",
            headers=H,
            json={**ME, "files": [_png((90, 80, 70, 255)), _png((20, 20, 20, 255))]},
        )
    )
    piece, texture = up["artwork_ids"]
    w = client.get(f"/api/brand-studio/{bid}").json()
    tex = next(m for m in w["members"] if m["artwork_id"] == texture)
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [tex["member_id"]],
                "action": "role",
                "role": "style",
            },
        )
    )
    _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/palette",
            headers=H,
            json={**ME, "content": {"swatches": [{"hex": "#B08D57", "name": "Gold", "role": ""}]}},
        )
    )
    ask = {**ME, "artwork_id": piece, "kind": "next_scene", "explore": "the grip comes back"}
    # No official logo yet: stop, unless the person unlocks it.
    r = client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask)
    assert r.status_code == 409
    assert "logo" in r.json()["detail"]
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={**ME, "role": "primary_logo", "file": _png((200, 160, 60, 255))},
        )
    )
    out = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert out["design_created"] is True
    prompt = out["preview"]["prompts"][0]
    assert "BRAND RULES" in prompt
    assert "draw no words, letters, logo" in prompt
    assert "the grip comes back" in prompt
    assert "#B08D57" in prompt.upper()
    assert out["logo"]["version"] == 1
    assert {k["key"] for k in out["keep"] if k["locked"]} == {
        "name",
        "logo",
        "palette",
        "garment",
        "placement",
    }
    # The brand's style memory is attached as a reference; the piece itself is not.
    assert [(r["role"], r["strength"]) for r in out["references_used"]] == [("style", 60)]
    # Again: the same design is reused; unlocking the palette drops it from Keep.
    again = _ok(
        client.post(
            f"/api/brand-studio/{bid}/develop",
            headers=H,
            json={**ask, "kind": "try_finish", "explore": "graphite", "unlock": ["palette"]},
        )
    )
    assert again["design_id"] == out["design_id"]
    assert again["design_created"] is False
    assert "#B08D57" not in again["preview"]["prompts"][0].upper().split("CHANGE")[0]
    assert again["pass"]["action"] == "refine"
    assert "graphite" in again["preview"]["prompts"][0]
    # The unlocked palette is also gone from the mandatory brand rules.
    assert "Palette:" not in again["preview"]["prompts"][0]
    assert "#B08D57" not in again["preview"]["prompts"][0].upper()
    # Excluding the style piece takes it out of the reused design's references.
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [tex["member_id"]],
                "action": "role",
                "role": "excluded",
            },
        )
    )
    third = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert third["design_id"] == out["design_id"]
    # Editing an area opens the same brand design (the result stays in the brand).
    d = _ok(
        client.post(f"/api/brand-studio/{bid}/design", headers=H, json={**ME, "artwork_id": piece})
    )
    assert d == {"design_id": out["design_id"], "design_created": False}
    assert third["references_used"] == []
    # A general reference is still sent, gently, as a style reference.
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [tex["member_id"]],
                "action": "role",
                "role": "supporting",
            },
        )
    )
    fourth = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert [(r["role"], r["strength"]) for r in fourth["references_used"]] == [("style", 42)]
    # An image added under References reaches the model too, as a gentle style reference.
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={**ME, "role": "reference", "file": _png((60, 60, 60, 255))},
        )
    )
    fifth = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert sorted((r["role"], r["strength"]) for r in fifth["references_used"]) == [
        ("style", 42),
        ("style", 45),
    ]
    # The person's own note about a reference reaches the instruction with it.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE collection_member SET member_note = %s WHERE id = %s",
            ("use the cracked stone, not the background", tex["member_id"]),
        )
    sixth = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert "use the cracked stone, not the background" in sixth["preview"]["prompts"][0]
    # A brand held in Quarantine is not developed further.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE brand SET lifecycle_stage = 'quarantined' WHERE id = %s", (bid,))
    r = client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask)
    assert r.status_code in (409, 422), r.text
    assert "Quarantine" in r.text
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE brand SET lifecycle_stage = 'concept' WHERE id = %s", (bid,))
    # A person locks the piece against AI changes: develop stops.
    _ok(
        client.post(
            "/api/approvals",
            headers=H,
            json={**ME, "kind": "artwork", "ids": [piece], "locked": True},
        )
    )
    r = client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask)
    assert r.status_code in (409, 422), r.text
    assert "locked" in r.text


def test_upload_role_same_target_move_and_rename_collision(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    other = _create(client, "Iron Vow")
    b = _create(client, "Stone Psalm")
    bid = b["id"]
    up = _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload",
            headers=H,
            json={**ME, "files": [_png((1, 2, 3, 255))], "role": "excluded"},
        )
    )
    w = client.get(f"/api/brand-studio/{bid}").json()
    m = next(x for x in w["members"] if x["artwork_id"] == up["artwork_ids"][0])
    assert m["role"] == "excluded"
    # Moving into a collection keeps the piece's role.
    col = _ok(
        client.post(
            f"/api/brand-studio/{bid}/collections", headers=H, json={**ME, "name": "Chapter"}
        )
    )["collection_id"]
    _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": w["workspace_id"],
                "member_ids": [m["member_id"]],
                "action": "copy",
                "target_id": col,
            },
        )
    )
    got = client.get(f"/api/brand-studio/{bid}").json()
    chapter = next(c for c in got["collections"] if c["id"] == col)
    assert chapter["member_roles"] == ["excluded"]
    assert chapter["member_titles"]
    assert chapter["member_images"][0]
    # Uploading straight into a collection keeps the chosen role there too.
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload",
            headers=H,
            json={
                **ME,
                "files": [_png((9, 8, 7, 255))],
                "role": "style",
                "collection_id": col,
            },
        )
    )
    chapter = next(
        c for c in client.get(f"/api/brand-studio/{bid}").json()["collections"] if c["id"] == col
    )
    assert sorted(chapter["member_roles"]) == ["excluded", "style"]
    # Quarantined artwork leaves the collection view as it leaves the Artwork tab.
    with psycopg.connect(db_url, autocommit=True) as conn:
        was = conn.execute(
            "SELECT status FROM artwork WHERE id = %s", (up["artwork_ids"][0],)
        ).fetchone()[0]
        conn.execute(
            "UPDATE artwork SET status = 'quarantined' WHERE id = %s", (up["artwork_ids"][0],)
        )
    held = next(
        c for c in client.get(f"/api/brand-studio/{bid}").json()["collections"] if c["id"] == col
    )
    assert held["member_roles"] == ["style"]
    assert len(held["member_titles"]) == len(held["member_images"]) == 1
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE artwork SET status = %s WHERE id = %s", (was, up["artwork_ids"][0]))
    # A written direction moves too (it is added to the target before leaving the source).
    _ok(
        client.post(
            f"/api/projects/{col}/notes",
            headers=H,
            json={**ME, "text": "carry the weight", "role": "style"},
        )
    )
    with psycopg.connect(db_url, autocommit=True) as conn:
        note_id = conn.execute(
            "SELECT id FROM collection_member WHERE collection_id = %s AND note IS NOT NULL",
            (col,),
        ).fetchone()[0]
    moved = _ok(
        client.post(
            "/api/members/bulk",
            headers=H,
            json={
                **ME,
                "project_id": col,
                "member_ids": [str(note_id)],
                "action": "move",
                "target_id": w["workspace_id"],
            },
        )
    )
    assert moved["done"] == 1
    with psycopg.connect(db_url, autocommit=True) as conn:
        got_notes = conn.execute(
            "SELECT note, reference_role FROM collection_member WHERE collection_id = %s "
            "AND note IS NOT NULL AND state = 'member'",
            (w["workspace_id"],),
        ).fetchall()
    assert got_notes == [("carry the weight", "style")]
    # Moving onto the same collection is refused, nothing is removed.
    r = client.post(
        "/api/members/bulk",
        headers=H,
        json={
            **ME,
            "project_id": w["workspace_id"],
            "member_ids": [m["member_id"]],
            "action": "move",
            "target_id": w["workspace_id"],
        },
    )
    assert r.status_code == 422
    assert len(client.get(f"/api/brand-studio/{bid}").json()["members"]) == 2
    # Renaming to another brand's name is refused; its own name in new case is fine.
    r = client.put(
        f"/api/brand-studio/{bid}/sections/name",
        headers=H,
        json={**ME, "content": {"text": "iron  VOW"}},
    )
    assert r.status_code in (409, 422), r.text
    assert client.get(f"/api/brand-studio/{other['id']}").json()["name"] == "Iron Vow"
    _ok(
        client.put(
            f"/api/brand-studio/{bid}/sections/name",
            headers=H,
            json={**ME, "content": {"text": "STONE PSALM"}},
        )
    )


def test_build_from_my_designs_reuses_the_brand_and_dedupes(
    client: TestClient,  # noqa: F811
) -> None:
    logo, hero, tex = _png((200, 160, 60, 255)), _png((90, 90, 90, 255)), _png((60, 50, 40, 255))
    ask = {
        **ME,
        "name": "Shredded Empire",
        "purpose": "Marble statues for the reasons people train",
        "items": [
            {"file": logo, "roles": ["logo"]},
            {"file": hero, "roles": ["hero", "pose"], "note": "the reclining figure"},
            {"file": tex, "roles": ["texture"]},
        ],
    }
    out = _ok(client.post("/api/brand-studio/build-from-designs", headers=H, json=ask))
    assert out["reused_existing"] is False
    bid = out["brand_id"]
    w = client.get(f"/api/brand-studio/{bid}").json()
    roles = {m["artwork_id"]: m["role"] for m in w["members"]}
    logo_art, hero_art, tex_art = (i["artwork_id"] for i in out["items"])
    assert logo_art not in roles
    assert roles[hero_art] == "primary"
    assert roles[tex_art] == "style"
    assert {a["role"] for a in w["assets"]} == {"primary_logo", "hero_artwork"}
    assert {s["key"]: s for s in w["sections"]}["direction"]["content"]["text"].startswith("Marble")
    # Again with the same name and files: the same brand, nothing doubled.
    again = _ok(client.post("/api/brand-studio/build-from-designs", headers=H, json=ask))
    assert again["reused_existing"] is True
    assert again["brand_id"] == bid
    assert [i["artwork_id"] for i in again["items"]] == [logo_art, hero_art, tex_art]
    w2 = client.get(f"/api/brand-studio/{bid}").json()
    assert len(w2["assets"]) == 2
    assert len(w2["members"]) == len(w["members"])
    two_logos = {
        **ask,
        "items": [{"file": logo, "roles": ["logo"]}, {"file": hero, "roles": ["logo"]}],
    }
    assert (
        client.post("/api/brand-studio/build-from-designs", headers=H, json=two_logos).status_code
        == 422
    )
    # Avoid wins over Logo: the image is excluded and never becomes a brand asset.
    avoid = {**ask, "items": [{"file": _png((5, 5, 5, 255)), "roles": ["logo", "avoid"]}]}
    got = _ok(client.post("/api/brand-studio/build-from-designs", headers=H, json=avoid))
    w3 = client.get(f"/api/brand-studio/{bid}").json()
    assert len(w3["assets"]) == 2
    avoided = got["items"][0]["artwork_id"]
    assert {m["artwork_id"]: m["role"] for m in w3["members"]}[avoided] == "excluded"


def test_section_rewrite_is_a_draft_and_respects_locks(db_url: str, fake_cli: Any) -> None:  # noqa: F811
    """One text call writes an AI draft of one section; it is not made current, nothing
    else changes, and a locked section is refused before any call."""
    from tests.integration.test_cli_images import _cli

    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = UUID(conn.execute(
            "SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()[0])  # type: ignore[index]  # fmt: skip
        brand = bs.create_brand(conn, biz, name="Marble Oath", by="Stephan", slogan="Carry it")
        bs.save_section(
            conn, biz, brand, "philosophy", {"text": "Train anyway."}, source="person", by="S"
        )
        before = bs.current_sections(conn, brand)
    out = _cli(db_url, fake_cli, "brand-section", "--brand-id", str(brand), "--section",
               "philosophy", "--instruction", "shorter", "--by", "Stephan")  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "AI draft of philosophy: version 2" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert bs.current_sections(conn, brand) == before  # a draft, not current
        v = conn.execute(
            "SELECT source, content->>'text' FROM brand_section_version "
            "WHERE brand_id = %s AND section = 'philosophy' AND version = 2",
            (brand,),
        ).fetchone()
        assert v is not None
        assert v[0] == "ai"
        assert v[1].startswith("Every crack")
        bs.lock_section(conn, biz, brand, "philosophy", True, "Stephan")
        calls = conn.execute(
            "SELECT count(*) FROM external_operation WHERE workflow = 'brand_writing'"
        ).fetchone()
    out = _cli(db_url, fake_cli, "brand-section", "--brand-id", str(brand), "--section",
               "philosophy", "--by", "Stephan")  # fmt: skip
    assert out.returncode != 0
    assert "locked" in out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM external_operation WHERE workflow = 'brand_writing'"
            ).fetchone()
            == calls
        )


def test_print_layout_keeps_the_original_mark_as_its_own_layer(
    client: TestClient,  # noqa: F811
    tmp_path: Any,
) -> None:
    import hashlib

    b = _create(client, "Marble Oath")
    bid = b["id"]
    up = _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload",
            headers=H,
            json={**ME, "files": [_png((90, 80, 70, 255), (300, 400))]},
        )
    )
    art = up["artwork_ids"][0]
    # No logo yet: stop before composing anything.
    r = client.post(f"/api/brand-studio/{bid}/layout", headers=H, json={**ME, "artwork_id": art})
    assert r.status_code == 409
    # A logo with transparent margins and a soft edge.
    logo = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    for x in range(20, 380):
        for y in range(20, 100):
            logo.putpixel((x, y), (200, 160, 60, 255 if 30 < y < 90 else 128))
    buf = io.BytesIO()
    logo.save(buf, "PNG")
    raw = buf.getvalue()
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={
                **ME,
                "role": "primary_logo",
                "name": "Wordmark",
                "file": {"filename": "w.png", "data_base64": base64.b64encode(raw).decode()},
            },
        )
    )
    out = _ok(
        client.post(f"/api/brand-studio/{bid}/layout", headers=H, json={**ME, "artwork_id": art})
    )
    ch = out["checks"]
    assert ch["mark_source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert ch["mark_redrawn"] is False
    assert ch["mark_pixels"]["unchanged"] is True
    assert ch["mark_pixels"]["opaque_pixels"] > 0
    assert 0 < ch["transparent_share"] < 0.5  # the gap and the logo's margins are clear
    assert ch["ppi_at_12in"] == 25
    assert "layout proof" in ch["print_note"]
    assert out["layers"] == ["Artwork", "Wordmark (original, never redrawn)"]
    # The saved layered document reopens with two separate image layers.
    doc = client.get(f"/api/studio/layered/{out['layered_doc_id']}").json()
    objs = doc["document"]["objects"]
    assert len(objs) == 2
    assert objs[1]["layerLocked"] is True
    assert objs[1]["src"].startswith("asset:")
    # The print file is a new artwork in the brand; the original art is unchanged.
    w = client.get(f"/api/brand-studio/{bid}").json()
    assert out["print_artwork_id"] in [m["artwork_id"] for m in w["members"]]
    assert art in [m["artwork_id"] for m in w["members"]]
    # Back: the mark alone, small.
    back = _ok(
        client.post(
            f"/api/brand-studio/{bid}/layout",
            headers=H,
            json={**ME, "artwork_id": art, "side": "back", "back_width": 200},
        )
    )
    assert back["checks"]["size_px"] == [200, 60]
    assert back["checks"]["mark_pixels"]["unchanged"] is True
    assert back["layers"] == ["Wordmark (original, never redrawn)"]


def test_stored_jpeg_and_webp_keep_their_size(tmp_path: Any) -> None:
    from idea_factory.knowledge.assets import store_file

    for fmt, suffix in (("JPEG", ".jpg"), ("WEBP", ".webp")):
        src = tmp_path / f"wide{suffix}"
        Image.new("RGB", (300, 120), (10, 20, 30)).save(src, fmt)
        got = store_file(tmp_path / "store", src)
        assert (got.width, got.height) == (300, 120)
        assert (tmp_path / "store" / got.relpath).read_bytes() == src.read_bytes()


def test_import_exclusion_words_win() -> None:
    from idea_factory.knowledge import brand_import as bi

    for role in ("avoid texture", "avoid pose", "exclude logo"):
        assert bi.target_for(role, {}).memory_role == "excluded"
        assert bi.target_for(role, {}).asset_role is None
    assert bi.target_for("wordmark", {}).asset_role == "primary_logo"


def test_brand_names_compare_across_scripts() -> None:
    assert bs._norm("Shredded Empire") == bs._norm("shredded-EMPIRE")
    assert bs._norm("東京") != bs._norm("大阪")
    assert bs._norm("東京") == bs._norm(" 東京 ")


def test_develop_balances_memory_and_uses_chosen_references(
    client: TestClient,  # noqa: F811
    db_url: str,
) -> None:
    b = _create(client, "Stone Chapter")
    bid = b["id"]
    colors = [(10 * i, 40, 60, 255) for i in range(1, 7)]
    up = _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload",
            headers=H,
            json={**ME, "files": [_png(c) for c in colors]},
        )
    )
    piece, hero_a, hero_b, stone, pose, extra = up["artwork_ids"]
    w = client.get(f"/api/brand-studio/{bid}").json()
    member = {m["artwork_id"]: m["member_id"] for m in w["members"]}

    def role(ids: list[str], r: str) -> None:
        _ok(
            client.post(
                "/api/members/bulk",
                headers=H,
                json={
                    **ME,
                    "project_id": w["workspace_id"],
                    "member_ids": [member[i] for i in ids],
                    "action": "role",
                    "role": r,
                },
            )
        )

    role([hero_a, hero_b], "primary")
    role([stone], "style")
    role([pose], "composition")
    role([extra], "supporting")
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={**ME, "role": "primary_logo", "file": _png((200, 160, 60, 255))},
        )
    )
    ask = {**ME, "artwork_id": piece, "kind": "next_scene", "explore": "brace the column"}
    out = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    used = out["references_used"]
    # One seat per named purpose before a second primary; the general piece waits.
    assert len(used) == 3
    assert sorted(u["why"].split(";")[0] for u in used) == sorted(
        [
            "brand memory: " + bs.MEMORY_ROLES["primary"],
            "brand memory: " + bs.MEMORY_ROLES["style"],
            "brand memory: " + bs.MEMORY_ROLES["composition"],
        ]
    )
    # A brief naming its sources: those pieces come first, brand memory fills the rest,
    # and nothing is sent twice.
    chosen = _ok(
        client.post(
            f"/api/brand-studio/{bid}/develop",
            headers=H,
            json={**ask, "references": [pose, stone]},
        )
    )
    whys = [u["why"] for u in chosen["references_used"]]
    # The Studio sends at most four: the chosen pieces first, memory fills the rest.
    assert [x.startswith("chosen for this piece") for x in whys] == [True, True, False, False]
    assert all(x.startswith("brand memory: " + bs.MEMORY_ROLES["primary"]) for x in whys[2:])
    sent = [r["artwork_id"] for r in chosen["preview"]["refs"]]
    assert len(sent) == len(set(sent)) == 4
    assert set(sent[:2]) == {pose, stone}
    assert chosen["chosen"] == [pose, stone]
    saved = client.get(f"/api/brand-studio/{bid}/picks", params={"artwork_id": piece}).json()
    assert saved["chosen"] == [pose, stone]
    # Excluding a chosen piece later stops it reaching the model on the next pass.
    role([stone], "excluded")
    again = _ok(client.post(f"/api/brand-studio/{bid}/develop", headers=H, json=ask))
    assert again["chosen"] == [pose]
    assert stone not in [r["artwork_id"] for r in again["preview"]["refs"]]
    role([stone], "style")
    # A piece that is not the brand's is refused; [] clears the picks.
    r = client.post(
        f"/api/brand-studio/{bid}/develop",
        headers=H,
        json={**ask, "references": ["00000000-0000-0000-0000-000000000001"]},
    )
    assert r.status_code == 422
    cleared = _ok(
        client.post(f"/api/brand-studio/{bid}/develop", headers=H, json={**ask, "references": []})
    )
    assert not any(u["why"].startswith("chosen") for u in cleared["references_used"])


def test_layout_cuts_out_a_solid_background_and_develop_keeps_cutouts(
    client: TestClient,  # noqa: F811
) -> None:
    b = _create(client, "Black Ground")
    bid = b["id"]
    # Art painted on solid black: a light figure in the middle.
    painted = Image.new("RGBA", (300, 400), (12, 12, 12, 255))
    for x in range(100, 200):
        for y in range(120, 300):
            painted.putpixel((x, y), (220, 200, 160, 255))
    buf = io.BytesIO()
    painted.save(buf, "PNG")
    cut = Image.new("RGBA", (300, 400), (0, 0, 0, 0))
    cut.paste(painted.crop((100, 120, 200, 300)), (100, 120))
    buf2 = io.BytesIO()
    cut.save(buf2, "PNG")
    files = [
        {"filename": "painted.png", "data_base64": base64.b64encode(buf.getvalue()).decode()},
        {"filename": "cut.png", "data_base64": base64.b64encode(buf2.getvalue()).decode()},
    ]
    up = _ok(
        client.post(
            f"/api/brand-studio/{bid}/artwork/upload", headers=H, json={**ME, "files": files}
        )
    )
    painted_id, cut_id = up["artwork_ids"]
    _ok(
        client.post(
            f"/api/brand-studio/{bid}/assets",
            headers=H,
            json={**ME, "role": "primary_logo", "file": _png((200, 160, 60, 255))},
        )
    )
    out = _ok(
        client.post(
            f"/api/brand-studio/{bid}/layout", headers=H, json={**ME, "artwork_id": painted_id}
        )
    )
    bg = out["checks"]["background"]
    assert bg["applied"] is True
    assert out["checks"]["transparent_share"] > 0.5  # the black is gone
    doc = client.get(f"/api/studio/layered/{out['layered_doc_id']}").json()
    art_layer = doc["document"]["objects"][0]
    # The person can keep the background.
    kept = _ok(
        client.post(
            f"/api/brand-studio/{bid}/layout",
            headers=H,
            json={**ME, "artwork_id": painted_id, "remove_background": False},
        )
    )
    assert "background" not in kept["checks"]
    kept_doc = client.get(f"/api/studio/layered/{kept['layered_doc_id']}").json()
    assert kept_doc["document"]["objects"][0]["src"] != art_layer["src"]  # a cut-out copy
    # Developing a cut-out asks for a transparent result; opaque art keeps its background.
    ask = {**ME, "kind": "next_scene", "explore": "the next moment"}
    dev_cut = _ok(
        client.post(
            f"/api/brand-studio/{bid}/develop", headers=H, json={**ask, "artwork_id": cut_id}
        )
    )
    assert dev_cut["pass"]["controls"]["background"] == "transparent"
    dev_painted = _ok(
        client.post(
            f"/api/brand-studio/{bid}/develop", headers=H, json={**ask, "artwork_id": painted_id}
        )
    )
    assert dev_painted["pass"]["controls"]["background"] == "keep"


def test_cutout_version_keeps_colour_and_clears_the_background(tmp_path: Any) -> None:
    from idea_factory.knowledge.colorways import make

    painted = Image.new("RGBA", (120, 160), (10, 10, 10, 255))
    for x in range(40, 80):
        for y in range(40, 120):
            painted.putpixel((x, y), (210, 170, 70, 255))
    src = tmp_path / "p.png"
    painted.save(src)
    out, op = make(src, "cutout", tmp_path)
    with Image.open(out) as im:
        rgba = im.convert("RGBA")
    assert rgba.getpixel((5, 5))[3] == 0
    assert rgba.getpixel((60, 80)) == (210, 170, 70, 255)
    assert op["background"]["applied"] is True


def test_cutout_never_guesses_a_busy_background(tmp_path: Any) -> None:
    from idea_factory.knowledge.colorways import make

    busy = Image.new("RGBA", (120, 160), (10, 10, 10, 255))
    busy.putpixel((119, 159), (240, 240, 240, 255))  # corners differ: not a plain background
    for x in range(40, 80):
        for y in range(40, 120):
            busy.putpixel((x, y), (250, 250, 250, 255))  # light detail inside the art
    src = tmp_path / "b.png"
    busy.save(src)
    out, op = make(src, "cutout", tmp_path)
    with Image.open(out) as im:
        rgba = im.convert("RGBA")
    assert op["background"]["applied"] is False
    assert rgba.getchannel("A").getextrema() == (255, 255)  # nothing removed
