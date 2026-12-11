"""Front + Back product showcase (ADR 0027): choose art for each side, save both print
files and the combined picture, reopen, change, and check the rules (print sizes, held
or undecided art, adaptation records)."""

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
from PIL import Image

from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_studio import H, _post, _sha, studio  # noqa: F401 - fixture
from tests.integration.test_studio_edit import _file

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[3]


def _png(w: int, h: int, mode: str = "RGBA") -> str:
    im = Image.new(mode, (w, h), (0, 0, 0, 0) if mode == "RGBA" else (0, 0, 0))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _art(art: str, x: float, y: float, w: float) -> dict[str, Any]:
    return {"id": f"a{x}", "kind": "art", "artwork_id": art, "x": x, "y": y, "w": w, "h": w}


def _body(art: str, *, front: bool = True, back: bool = True) -> dict[str, Any]:
    return {
        "name": "Iron Will tee",
        "color": "washed_black",
        "print_look": "soft_wash",
        "front": {
            "placement": "center_chest",
            "layers": [_art(art, 6, 2.6, 3.5)] if front else [],
            "print_png": _png(3600, 4200) if front else None,
        },
        "back": {
            "placement": "full_back",
            "layers": [
                _art(art, 6, 8, 11),
                {
                    "id": "t1",
                    "kind": "text",
                    "x": 6,
                    "y": 1,
                    "w": 8,
                    "h": 1.2,
                    "text": "IRON WILL",
                    "font": "Impact",
                    "color": "#e8dcbe",
                },
            ]
            if back
            else [],
            "print_png": _png(3600, 4800) if back else None,
        },
        "showcase_png": _png(2400, 2400, "RGB"),
    }


def test_garment_maps_match_the_print_areas() -> None:
    from idea_factory.api.showcase import AREAS

    meta = json.loads((REPO / "interface/public/garments/garments.json").read_text())
    for side in ("front", "back"):
        assert meta[side]["print_area"]["width_in"] == AREAS[side]["width_in"]
        assert meta[side]["print_area"]["height_in"] == AREAS[side]["height_in"]


def test_showcase_save_reopen_change(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    art = str(art_id)
    source_sha = _sha(_file(root, db_url, art_id))

    opts = c.get("/api/studio/showcase/options").json()
    assert [k["key"] for k in opts["colors"]] == ["washed_black", "charcoal", "gray"]
    assert opts["areas"]["back"] == {"width_in": 12.0, "height_in": 16.0}
    picks = c.get("/api/studio/showcase/artworks").json()
    assert art in [p["artwork_id"] for p in picks]

    saved = _post(c, "/api/studio/showcases", _body(art))
    sid = saved["id"]
    assert saved["front_asset_id"]
    assert saved["back_asset_id"]
    assert saved["showcase_asset_id"]
    assert saved["back"]["layers"][1]["text"] == "IRON WILL"
    assert saved["artworks"][art]["title"]
    # the print files are stored at 300 dpi, transparent, at the print area's size
    with psycopg.connect(db_url) as conn:
        rows = conn.execute(
            """SELECT p.showcase_side, p.purpose, a.storage_path, a.kind
               FROM product_adaptation p JOIN asset a ON a.id = p.asset_id
               WHERE p.showcase_id = %s ORDER BY p.showcase_side""",
            (sid,),
        ).fetchall()
    assert [(r[0], r[1]) for r in rows] == [
        ("back", "production"),
        ("both", "mockup"),
        ("front", "production"),
    ]
    with Image.open(root / rows[0][2]) as im:
        assert im.size == (3600, 4800)
        assert im.mode == "RGBA"
        assert round(im.info["dpi"][0]) == 300

    reopened = c.get(f"/api/studio/showcases/{sid}").json()
    assert reopened["front"]["layers"] == saved["front"]["layers"]
    assert reopened["front"]["placement"] == "center_chest"
    assert [s["id"] for s in c.get("/api/studio/showcases").json()] == [sid]

    # change: gray shirt, back only -> the front's production record is turned down
    body = _body(art, front=False)
    body["color"] = "gray"
    r = c.put(f"/api/studio/showcases/{sid}", json={"actor": "Stephan", **body}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["color"] == "gray"
    assert r.json()["front_asset_id"] is None
    with psycopg.connect(db_url) as conn:
        st = dict(
            conn.execute(
                "SELECT showcase_side, status FROM product_adaptation WHERE showcase_id = %s",
                (sid,),
            ).fetchall()
        )
    assert st == {"front": "rejected", "back": "draft", "both": "draft"}

    # the source artwork is never changed
    assert _sha(_file(root, db_url, art_id)) == source_sha


def test_showcase_rules(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, *_ = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    art = str(art_id)

    def post(body: dict[str, Any]) -> Any:
        return c.post("/api/studio/showcases", json={"actor": "Stephan", **body}, headers=H)

    wrong = _body(art)
    wrong["back"]["print_png"] = _png(3600, 3600)
    r = post(wrong)
    assert r.status_code == 422
    assert "3600x4800" in r.text

    missing = _body(art)
    missing["front"]["print_png"] = None
    assert post(missing).status_code == 422

    empty = _body(art, front=False, back=False)
    assert post(empty).status_code == 422

    bad_font = _body(art)
    bad_font["back"]["layers"][1]["font"] = "Comic Sans"
    assert post(bad_font).status_code == 422

    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (art_id,))
    r = post(_body(art))
    assert r.status_code == 409
    assert "held" in r.text
    assert art not in [p["artwork_id"] for p in c.get("/api/studio/showcase/artworks").json()]


def test_undecided_area_edit_is_not_offered(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, *_ = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE studio_version SET state = 'proposed' WHERE design_id = %s", (design,))
    assert str(art_id) not in [
        p["artwork_id"] for p in c.get("/api/studio/showcase/artworks").json()
    ]
    r = c.post("/api/studio/showcases", json={"actor": "Stephan", **_body(str(art_id))}, headers=H)
    assert r.status_code == 409
    assert "accept the edit" in r.text


def test_lettering_only_side_is_recorded(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, *_ = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id, master) = conn.execute("SELECT id, master_asset_id FROM artwork").fetchone()  # type: ignore[misc]
    body = _body(str(art_id))
    body["back"]["layers"] = body["back"]["layers"][1:]  # lettering only
    saved = _post(c, "/api/studio/showcases", body)
    with psycopg.connect(db_url) as conn:
        rows = {
            r[0]: (r[1], r[2], r[3])
            for r in conn.execute(
                """SELECT p.showcase_side, p.status, p.operations, a.parent_id
                   FROM product_adaptation p JOIN asset a ON a.id = p.asset_id
                   WHERE p.showcase_id = %s""",
                (saved["id"],),
            ).fetchall()
        }
    assert set(rows) == {"front", "back", "both"}
    assert rows["back"][0] == "draft"
    assert rows["back"][1][0]["lettering_only"] is True
    # each file descends from the art on it; the lettering-only back has no source image
    assert rows["front"][2] == master
    assert rows["back"][2] is None
    assert rows["both"][2] == master
