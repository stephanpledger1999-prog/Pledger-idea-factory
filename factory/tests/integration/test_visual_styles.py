"""Visual Style Studio end to end (ADR 0034): the library and its preview, presets with
revisions, favourites, custom styles, remembered blends that reach a batch through compose,
a direction's own styles, restyling a Studio version or only a selected area (originals
kept), and reading the styles of an uploaded image and making sample images against a
simulated Codex."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_directions import _project, _save
from tests.integration.test_studio import _post, studio  # noqa: F401 - fixture

pytestmark = pytest.mark.integration

SEINEN = {
    "picks": [
        {"key": "seinen", "influence": 80},
        {"key": "engraving", "influence": 50},
        {"key": "pure_bw", "influence": 70},
    ],
    "primary": "seinen",
}


def _ok(r: Any) -> Any:
    assert r.status_code == 200, r.text
    return r.json()


def test_library_preview_presets_favorites_custom(client: TestClient) -> None:  # noqa: F811
    client.headers.update(H)
    lib = _ok(client.get("/api/visual-styles", params={"person": "Stephan"}))
    keys = {s["key"] for s in lib["styles"]}
    assert {"seinen", "engraving", "blackwork", "distressed", "pure_bw"} <= keys
    assert len(lib["styles"]) >= 100
    assert {c["key"] for c in lib["categories"]} >= {
        "style",
        "medium",
        "tattoo",
        "texture",
        "color",
    }
    assert {q["key"] for q in lib["quick_transforms"]} == {
        "pencil_sketch",
        "tattoo",
        "realistic",
        "engraved",
        "black_white",
        "distressed",
    }
    assert lib["thumbnails_made"] == 0
    assert all(s["thumbnail"] is None for s in lib["styles"])

    p = _ok(client.post("/api/visual-styles/preview", json={"blend": SEINEN}))
    assert p["primary"] == "seinen"
    assert "One coherent style" in p["render"]
    assert {a["aspect"] for a in p["plan"]} >= {"form", "color"}
    assert next(a for a in p["plan"] if a["aspect"] == "color")["owner"] == "pure_bw"
    clash = _ok(
        client.post(
            "/api/visual-styles/preview",
            json={
                "blend": {
                    "picks": [
                        {"key": "pure_bw", "influence": 70},
                        {"key": "full_color", "influence": 60},
                    ]
                }
            },
        )
    )
    assert clash["conflicts"][0]["severity"] == "clash"
    assert any(s["kind"] == "swap" for s in clash["suggestions"])
    bad = client.post("/api/visual-styles/preview", json={"blend": {"picks": [{"key": "nope_x"}]}})
    assert bad.status_code in (404, 422)

    s = _ok(
        client.post(
            "/api/visual-styles/surprise",
            json={
                "blend": {"picks": [{"key": "gothic", "influence": 70, "locked": True}]},
                "seed": 4,
            },
        )
    )
    assert "gothic" in [x["key"] for x in s["blend"]["picks"]]
    rec = _ok(
        client.post(
            "/api/visual-styles/recommend", json={"text": "dark manga lifter in a gothic cathedral"}
        )
    )
    assert rec["reasons"]
    assert "rule" in rec["method"].lower()

    # Favourites are per person.
    _ok(
        client.put(
            "/api/visual-styles/engraving/favorite", json={"favorite": True, "actor": "Stephan"}
        )
    )
    mine = _ok(client.get("/api/visual-styles", params={"person": "Stephan"}))["styles"]
    theirs = _ok(client.get("/api/visual-styles", params={"person": "Dani"}))["styles"]
    assert next(x for x in mine if x["key"] == "engraving")["favorite"] is True
    assert next(x for x in theirs if x["key"] == "engraving")["favorite"] is False

    # A custom style from plain words joins the library and can be blended and retired.
    cust = _ok(
        client.post(
            "/api/visual-styles/custom",
            json={
                "actor": "Stephan",
                "name": "Gas station signage",
                "description": "faded 90s gas station signage, chunky outlines, sun-bleached reds",
            },
        )
    )
    assert cust["custom"] is True
    assert cust["source"] == "person"
    again = _ok(
        client.post(
            "/api/visual-styles/custom",
            json={
                "actor": "Stephan",
                "name": "Gas station signage",
                "description": "another take on it",
            },
        )
    )
    assert again["key"] != cust["key"]
    mix = {"picks": [{"key": cust["key"], "influence": 70}, {"key": "halftone", "influence": 40}]}
    assert (
        "Gas station"
        in _ok(client.post("/api/visual-styles/preview", json={"blend": mix}))["short"]
    )

    # Presets keep every revision; names are unique among active presets.
    pre = _ok(
        client.post(
            "/api/style-presets", json={"actor": "Stephan", "name": "Dark ink", "blend": SEINEN}
        )
    )
    assert pre["revision"] == 1
    assert "Seinen" in pre["short"]
    dup = client.post(
        "/api/style-presets", json={"actor": "Dani", "name": "dark ink", "blend": SEINEN}
    )
    assert dup.status_code == 409
    upd = _ok(
        client.put(
            f"/api/style-presets/{pre['id']}",
            json={"actor": "Dani", "name": "Dark ink", "blend": mix},
        )
    )
    assert upd["revision"] == 2
    revs = _ok(client.get(f"/api/style-presets/{pre['id']}/revisions"))
    assert [r["revision"] for r in revs] == [2, 1] or [r["revision"] for r in revs] == [1, 2]
    # The preset carries its custom style's definition, so it survives retiring the style.
    _ok(client.post(f"/api/visual-styles/custom/{cust['key']}/retire", json={"actor": "Stephan"}))
    assert cust["key"] not in {x["key"] for x in _ok(client.get("/api/visual-styles"))["styles"]}
    kept = next(x for x in _ok(client.get("/api/style-presets")) if x["id"] == pre["id"])
    assert any(c.get("key") == cust["key"] for c in kept["blend"]["custom"])
    # A saved blend that uses the retired style still previews and composes.
    assert _ok(client.post("/api/visual-styles/preview", json={"blend": kept["blend"]}))["short"]
    d = _save(client)
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d["id"], "start": "surprise", "styles": kept["blend"]},
    )
    assert c.status_code == 200, c.text
    assert c.json()["config"]["art_direction"]["styles"]["picks"][0]["key"] == cust["key"]
    empty = client.post(
        "/api/style-presets", json={"actor": "Stephan", "name": "Empty", "blend": {}}
    )
    assert empty.status_code == 422
    _ok(client.post(f"/api/style-presets/{pre['id']}/archive", json={"actor": "Stephan"}))
    assert pre["id"] not in [x["id"] for x in _ok(client.get("/api/style-presets"))]


def test_styles_reach_a_batch_through_direction_project_and_memory(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    d = _save(client)
    # The starter direction carries the mature ink blend.
    assert d["style_blend"]["primary"] == "seinen"
    assert "styles:" in d["look"]
    c = _ok(
        client.post(
            "/api/creative-directions/compose",
            json={"direction_id": d["id"], "start": "surprise", "actor": "Stephan"},
        )
    )
    assert c["styles_source"] == "direction"
    assert c["config"]["art_direction"]["styles"]["primary"] == "seinen"
    # A batch can use other styles without changing the direction.
    c2 = _ok(
        client.post(
            "/api/creative-directions/compose",
            json={
                "direction_id": d["id"],
                "start": "surprise",
                "actor": "Stephan",
                "styles": SEINEN
                | {"picks": [{"key": "woodcut", "influence": 80}], "primary": "woodcut"},
            },
        )
    )
    assert c2["styles_source"] == "request"
    assert c2["config"]["art_direction"]["styles"]["primary"] == "woodcut"
    look = c2["config"]["art_direction"]
    assert look["styles"]["picks"][0]["key"] == "woodcut"
    bad = client.post(
        "/api/creative-directions/compose",
        json={
            "direction_id": d["id"],
            "start": "surprise",
            "styles": {"picks": [{"key": "zz_none"}]},
        },
    )
    assert bad.status_code == 422

    # Editing a direction keeps or changes its styles.
    body = {
        k: v
        for k, v in d.items()
        if k
        not in (
            "id",
            "look",
            "created_by",
            "created_at",
            "updated_at",
            "updated_by",
            "status",
            "starter",
            "used",
        )
    }
    r = client.put(
        f"/api/creative-directions/{d['id']}", json={**body, "actor": "Stephan", "style_blend": {}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["style_blend"].get("picks", []) == []

    # Without direction styles, the project's remembered blend applies, then the person's.
    with psycopg.connect(db_url, autocommit=True) as conn:
        proj = _project(conn, setup_db)
    _ok(
        client.put(
            "/api/visual-styles/remembered",
            json={
                "actor": "Stephan",
                "scope": "person",
                "blend": {"picks": [{"key": "vintage", "influence": 70}]},
            },
        )
    )
    c3 = _ok(
        client.post(
            "/api/creative-directions/compose",
            json={"direction_id": d["id"], "start": "surprise", "actor": "Stephan"},
        )
    )
    assert c3["styles_source"] == "person"
    _ok(
        client.put(
            "/api/visual-styles/remembered",
            json={
                "actor": "Stephan",
                "scope": "project",
                "scope_id": str(proj),
                "blend": {"picks": [{"key": "irezumi", "influence": 70}]},
            },
        )
    )
    c4 = _ok(
        client.post(
            "/api/creative-directions/compose",
            json={
                "direction_id": d["id"],
                "start": "surprise",
                "actor": "Stephan",
                "project_id": str(proj),
            },
        )
    )
    assert c4["styles_source"] == "project"
    assert c4["config"]["art_direction"]["styles"]["picks"][0]["key"] == "irezumi"
    # Styles kept for the project as a collection apply too.
    _ok(
        client.put(
            "/api/visual-styles/remembered",
            json={"actor": "Stephan", "scope": "project", "scope_id": str(proj), "blend": {}},
        )
    )
    _ok(
        client.put(
            "/api/visual-styles/remembered",
            json={
                "actor": "Stephan",
                "scope": "collection",
                "scope_id": str(proj),
                "blend": {"picks": [{"key": "woodcut", "influence": 70}]},
            },
        )
    )
    c5 = _ok(
        client.post(
            "/api/creative-directions/compose",
            json={
                "direction_id": d["id"],
                "start": "surprise",
                "actor": "Stephan",
                "project_id": str(proj),
            },
        )
    )
    assert c5["styles_source"] == "collection"
    _ok(
        client.put(
            "/api/visual-styles/remembered",
            json={
                "actor": "Stephan",
                "scope": "project",
                "scope_id": str(proj),
                "blend": {"picks": [{"key": "irezumi", "influence": 70}]},
            },
        )
    )
    got = _ok(client.get("/api/visual-styles/remembered", params={"project_id": str(proj)}))
    assert got["source"] == "project"
    missing = client.put(
        "/api/visual-styles/remembered",
        json={"actor": "Stephan", "scope": "brand", "scope_id": str(proj), "blend": SEINEN},
    )
    assert missing.status_code == 404

    # Starting a run remembers its styles for the person.
    cfg = c2["config"]
    run = client.post(
        "/api/generation/runs",
        json={"actor": "Dani", "config": cfg, "preset_id": None, "action": None},
    )
    assert run.status_code == 200, run.text
    dani = _ok(client.get("/api/visual-styles/remembered", params={"person": "Dani"}))
    assert dani["source"] == "person"
    assert dani["blend"]["picks"][0]["key"] == "woodcut"


def _b64(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_restyle_extract_and_sample_images(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    c, root, record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]
    engraved = c.get("/api/visual-styles").json()["quick_transforms"]
    blend = next(q for q in engraved if q["key"] == "engraved")["blend"]

    # Whole version: a refine that redraws in the new styles and keeps the composition.
    pre = _post(
        c,
        f"/api/studio/designs/{design}/preview",
        {"action": "refine", "base_version_id": v1["id"], "controls": {"restyle": blend}},
    )
    prompt = pre["prompts"][0]
    assert "Redraw it in a new artistic treatment." in prompt
    assert "Preserve the subject, composition, proportions" in prompt
    assert "ngrav" in prompt
    var = _post(
        c,
        f"/api/studio/designs/{design}/preview",
        {
            "action": "variation",
            "base_version_id": v1["id"],
            "count": 2,
            "controls": {"restyle": blend, "change": "darker sky"},
        },
    )
    assert all("artistic treatment" in p for p in var["prompts"])
    gen = c.post(
        f"/api/studio/designs/{design}/preview",
        json={"actor": "Stephan", "action": "generate", "controls": {"restyle": blend}},
        headers=H,
    )
    assert gen.status_code == 422

    # Only a selected area, with no other words needed.
    with Image.open(_master(root, db_url, art_id)) as im:
        size = im.size
    mask = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(mask).rectangle((0, size[1] // 2, size[0], size[1]), fill=(255, 0, 200, 255))
    area = _post(
        c,
        f"/api/studio/designs/{design}/area-edit/preview",
        {"version_id": v1["id"], "mask_png": _b64(mask), "styles": blend},
    )
    assert "RESTYLE the highlighted area" in area["prompts"][0]
    none = c.post(
        f"/api/studio/designs/{design}/area-edit/preview",
        json={"actor": "Stephan", "version_id": v1["id"], "mask_png": _b64(mask)},
        headers=H,
    )
    assert none.status_code == 422
    run = _post(
        c,
        f"/api/studio/designs/{design}/area-edit",
        {"version_id": v1["id"], "mask_png": _b64(mask), "styles": blend},
    )
    out = _cli(db_url, fake_cli, "studio-pass", f"--pass={run['pass_id']}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    d = c.get(f"/api/studio/designs/{design}").json()
    v2 = next(v for v in d["versions"] if v["number"] == 2)
    assert v2["state"] == "proposed"
    assert v2["action"] == "area_edit"
    assert next(v for v in d["versions"] if v["number"] == 1)["artwork_id"] == str(art_id)

    # Styles of an uploaded image: one image-reading call; unknown keys dropped, one colour
    # treatment kept, a new look added to the library.
    up = c.post(
        "/api/creative-directions/reference-uploads",
        json={
            "actor": "Stephan",
            "filename": "ref.png",
            "data_base64": _b64(Image.new("RGB", (40, 40), "white")).split(",", 1)[1],
        },
        headers=H,
    )
    assert up.status_code == 200, up.text
    asset = up.json()["image"]
    bad = c.post("/api/jobs", json={"actor": "Stephan", "kind": "extract_styles"}, headers=H)
    assert bad.status_code == 422
    out = _cli(db_url, fake_cli, "extract-styles", f"--asset={asset}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    assert calls[-1]["stdin"].startswith("STYLE EXTRACTION.")
    ex = c.get("/api/visual-styles/extractions", params={"asset_id": asset}).json()
    assert len(ex) == 1
    keys = [p["key"] for p in ex[0]["blend"]["picks"]]
    assert keys[0] == "engraving"
    assert "gothic" in keys
    assert "not_a_style" not in keys
    assert sum(1 for k in keys if k in ("pure_bw", "full_color")) == 1
    assert ex[0]["new_styles"]
    lib = c.get("/api/visual-styles").json()["styles"]
    assert any(s["source"] == "extracted" and "guilloche" in s["name"].lower() for s in lib)

    # Sample images for the library, one image call each, on the image subscription.
    out = _cli(db_url, fake_cli, "style-thumbnails", "--limit=2", "--style=seinen", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    lib = c.get("/api/visual-styles").json()
    seinen = next(s for s in lib["styles"] if s["key"] == "seinen")
    assert seinen["thumbnail"] is not None
    assert lib["thumbnails_made"] >= 1
    assert c.get(f"/api/assets/{seinen['thumbnail']}/file").status_code == 200


def _master(root: Path, db_url: str, artwork_id: Any) -> Path:
    with psycopg.connect(db_url) as conn:
        row = conn.execute(
            """SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE w.id = %s""",
            (artwork_id,),
        ).fetchone()
    assert row is not None
    return root / row[0]
