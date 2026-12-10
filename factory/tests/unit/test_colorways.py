"""Colorways made locally from a master (ADR 0019)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from idea_factory.generation.topics import score
from idea_factory.knowledge.colorways import KINDS, make, preview


def _linework(tmp_path: Path) -> Path:
    im = Image.new("RGB", (200, 200), (250, 248, 240))  # paper white
    d = ImageDraw.Draw(im)
    d.ellipse([40, 40, 160, 160], fill=(200, 30, 30), outline=(0, 0, 0), width=8)
    p = tmp_path / "wolf.png"
    im.save(p)
    return p


def test_one_color_white_inks_the_lines_and_drops_the_paper(tmp_path: Path) -> None:
    out, op = make(_linework(tmp_path), "one_color_white", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((5, 5))[3] == 0  # paper: no ink
        line = im.getpixel((44, 100))
        assert line[:3] == (255, 255, 255)
        assert line[3] > 200  # black line becomes solid white ink
    assert "light" in op["ink_from"]


def test_one_color_black_is_black_ink(tmp_path: Path) -> None:
    out, _ = make(_linework(tmp_path), "one_color_black", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((44, 100))[:3] == (0, 0, 0)
        assert im.getpixel((5, 5))[3] == 0


def test_dark_tee_lifts_black_lines_and_keeps_colour(tmp_path: Path) -> None:
    out, op = make(_linework(tmp_path), "dark_tee", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((5, 5))[3] == 0  # background removed
        assert im.getpixel((44, 100))[:3] == (240, 240, 240)  # line lifted to white
        r, g, _b, a = im.getpixel((100, 100))
        assert r > 150 and g < 80 and a == 255  # noqa: PT018 - the red fill stays red
    assert op["background"]["applied"] is True


def test_bw_duotone_inverted(tmp_path: Path) -> None:
    master = _linework(tmp_path)
    out, _ = make(master, "bw", tmp_path / "v")
    with Image.open(out) as im:
        r, g, b, _a = im.getpixel((100, 100))
        assert r == g == b
    out, op = make(master, "duotone", tmp_path / "v", ("#2b2b2b", "#c9a24b"))
    with Image.open(out) as im:
        assert im.getpixel((44, 100))[:3] == (0x2B, 0x2B, 0x2B)
    assert op["inks"] == ["#2b2b2b", "#c9a24b"]
    out, _ = make(master, "inverted", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((44, 100))[:3] == (255, 255, 255)


def test_preview_and_unknown(tmp_path: Path) -> None:
    out, _ = make(_linework(tmp_path), "one_color_white", tmp_path / "v")
    sheet = preview(out, tmp_path / "p" / "sheet.png")
    with Image.open(sheet) as im:
        assert im.width > 2 * 200
    with pytest.raises(ValueError, match="unknown version"):
        make(_linework(tmp_path), "neon", tmp_path / "v")
    assert len(KINDS) == 6


def test_topic_score_falls_with_use_and_recovers() -> None:
    fresh = score(4, 0, None)
    used_today = score(4, 1, 0.0)
    used_month_ago = score(4, 1, 30.0)
    assert fresh > used_month_ago > used_today
    assert score(5, 3, 60.0) < score(4, 0, None)
