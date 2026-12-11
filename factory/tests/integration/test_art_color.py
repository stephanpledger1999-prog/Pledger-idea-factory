"""Artwork Color and colorways (ADR 0029): a showcase side's print file must match its
Artwork Color (one ink for Black/White Ink, neutral for Grayscale), the choice is kept per
side and on the adaptation records, product layouts keep theirs, and colorways are saved
and reused."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from idea_factory.knowledge.art_color import check_print
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_showcase import _body
from tests.integration.test_studio import H, _post, studio  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _ink_png(w: int, h: int, rgb: tuple[int, int, int], *, stray: bool = False) -> str:
    """A transparent print file with a soft-edged shape in one colour (plus, when
    `stray`, a red dot that should not be there)."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((w // 4, h // 4, w * 3 // 4, h * 3 // 4), fill=(*rgb, 255))
    d.rectangle((10, 10, 60, 60), fill=(*rgb, 90))  # partial coverage is fine
    if stray:
        d.rectangle((100, 100, 140, 140), fill=(200, 30, 30, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _decode(data: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1])))


def test_check_print_rules() -> None:
    white = _decode(_ink_png(400, 400, (255, 255, 255)))
    black = _decode(_ink_png(400, 400, (0, 0, 0)))
    assert check_print(white, "white_ink") is None
    assert check_print(black, "black_ink") is None
    assert check_print(white, "black_ink")
    assert check_print(_decode(_ink_png(400, 400, (255, 255, 255), stray=True)), "white_ink")
    assert check_print(_decode(_ink_png(400, 400, (128, 128, 128))), "grayscale") is None
    assert check_print(_decode(_ink_png(400, 400, (200, 30, 30))), "grayscale")
    assert check_print(_decode(_ink_png(400, 400, (200, 30, 30))), "original") is None
    assert check_print(white.convert("RGB"), "white_ink")  # needs transparency


def _inked(art: str, front_ink: str, back_ink: str, color: str) -> dict[str, Any]:
    body = _body(art)
    body["color"] = color
    body["front"]["ink"] = front_ink
    body["back"]["ink"] = back_ink
    body["back"]["ink_swap"] = back_ink == "black_ink"
    rgb = {"white_ink": (255, 255, 255), "black_ink": (0, 0, 0), "grayscale": (90, 90, 90)}
    body["front"]["print_png"] = _ink_png(3600, 4200, rgb.get(front_ink, (200, 30, 30)))
    body["back"]["print_png"] = _ink_png(3600, 4800, rgb.get(back_ink, (200, 30, 30)))
    return body


def test_showcase_sides_keep_their_artwork_color(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    art = str(art_id)
    opts = c.get("/api/studio/showcase/options").json()
    assert [k["key"] for k in opts["art_colors"]] == [
        "original",
        "grayscale",
        "black_ink",
        "white_ink",
    ]

    # white ink on the washed black tee, front only; back keeps the original colours
    saved = _post(c, "/api/studio/showcases", _inked(art, "white_ink", "original", "washed_black"))
    assert saved["front"]["ink"] == "white_ink"
    assert saved["back"]["ink"] == "original"
    assert saved["color"] == "washed_black"
    with psycopg.connect(db_url) as conn:
        rows = dict(
            conn.execute(
                "SELECT showcase_side, operations FROM product_adaptation WHERE showcase_id = %s",
                (saved["id"],),
            ).fetchall()
        )
        (path,) = conn.execute(  # type: ignore[misc]
            "SELECT storage_path FROM asset WHERE id = %s", (saved["front_asset_id"],)
        ).fetchone()
    assert rows["front"][0]["art_color"] == "white_ink"
    assert rows["back"][0]["art_color"] == "original"
    assert rows["both"][0]["art_color"] == {"front": "white_ink", "back": "original"}
    with Image.open(root / path) as im:
        assert check_print(im, "white_ink") is None

    # both sides to black ink on the washed gray tee (same showcase)
    body = _inked(art, "black_ink", "black_ink", "gray")
    r = c.put(f"/api/studio/showcases/{saved['id']}", json={"actor": "Stephan", **body}, headers=H)
    assert r.status_code == 200, r.text
    assert (r.json()["front"]["ink"], r.json()["back"]["ink"]) == ("black_ink", "black_ink")
    assert (r.json()["front"]["ink_swap"], r.json()["back"]["ink_swap"]) == (False, True)
    with psycopg.connect(db_url) as conn:
        ops = dict(
            conn.execute(
                "SELECT showcase_side, operations FROM product_adaptation WHERE showcase_id = %s",
                (saved["id"],),
            ).fetchall()
        )
    assert ops["back"][0]["art_color"] == "black_ink (swapped)"
    assert r.json()["color"] == "gray"

    # a print file that does not match its Artwork Color is refused
    bad = _inked(art, "white_ink", "original", "washed_black")
    bad["front"]["print_png"] = _ink_png(3600, 4200, (200, 30, 30))
    r = c.post("/api/studio/showcases", json={"actor": "Stephan", **bad}, headers=H)
    assert r.status_code == 422
    assert "White Ink" in r.text
    r = c.post(
        "/api/studio/showcases",
        json={"actor": "Stephan", **_inked(art, "sepia", "original", "gray")},
        headers=H,
    )
    assert r.status_code == 422


def test_colorways_save_and_replace(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
) -> None:
    c, _root, _record, _started = studio
    assert c.get("/api/studio/colorways").json() == []
    cw = {
        "name": "Night shift",
        "color": "washed_black",
        "print_look": "soft_wash",
        "front_ink": "white_ink",
        "back_ink": "white_ink",
    }
    first = _post(c, "/api/studio/colorways", cw)
    assert first["front_ink"] == "white_ink"
    assert first["back_ink_swap"] is False
    _post(
        c,
        "/api/studio/colorways",
        {**cw, "name": "Ash", "color": "gray", "front_ink": "black_ink", "back_ink": "black_ink"},
    )
    # same name (any case) replaces the settings instead of adding a second one
    again = _post(
        c,
        "/api/studio/colorways",
        {**cw, "name": "night SHIFT", "back_ink": "black_ink", "back_ink_swap": True},
    )
    assert again["id"] == first["id"]
    items = c.get("/api/studio/colorways").json()
    assert sorted(i["name"] for i in items) == ["Ash", "night SHIFT"]
    assert next(i for i in items if i["id"] == first["id"])["back_ink_swap"] is True
    r = c.post(
        "/api/studio/colorways", json={"actor": "Stephan", **cw, "front_ink": "gold"}, headers=H
    )
    assert r.status_code == 422
