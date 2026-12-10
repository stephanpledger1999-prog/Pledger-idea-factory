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


def test_dark_tee_is_white_ink_plus_accents(tmp_path: Path) -> None:
    out, op = make(_linework(tmp_path), "dark_tee", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((5, 5))[3] == 0  # paper: no ink
        assert im.getpixel((44, 100)) == (255, 255, 255, 255)  # black line -> white ink
        r, g, _b, a = im.getpixel((100, 100))
        assert r > 150 and g < 80 and a == 255  # noqa: PT018 - the red accent stays red
    assert op["edges"] == "dither"


def test_one_colour_edges_are_a_single_ink(tmp_path: Path) -> None:
    im = Image.new("RGB", (200, 200), (250, 248, 240))
    d = ImageDraw.Draw(im)
    d.rectangle([50, 50, 150, 150], fill=(140, 140, 140))  # mid-grey tone
    d.rectangle([10, 170, 190, 185], fill=(0, 0, 0))  # solid black for full contrast
    master = tmp_path / "tone.png"
    im.save(master)
    for edges, allowed in (("dither", {0, 255}), ("threshold", {0, 255})):
        out, _ = make(master, "one_color_white", tmp_path / edges, edges=edges)
        with Image.open(out) as v:
            alphas = set(v.getchannel("A").get_flattened_data())
        assert alphas <= allowed
    out, _ = make(master, "one_color_white", tmp_path / "dots", edges="dither")
    with Image.open(out) as v:
        tone = [v.getpixel((x, y))[3] for x in range(60, 140) for y in range(60, 140)]
    assert 0.1 < sum(1 for t in tone if t) / len(tone) < 0.9  # grey becomes dots, not lost
    with pytest.raises(ValueError, match="unknown edges"):
        make(master, "one_color_white", tmp_path / "x", edges="fuzzy")


def test_bw_duotone_inverted(tmp_path: Path) -> None:
    master = _linework(tmp_path)
    out, op = make(master, "bw", tmp_path / "v")
    with Image.open(out) as im:
        r, g, b, a = im.getpixel((100, 100))
        assert r == g == b
        assert a == 255
        assert im.getpixel((5, 5))[3] == 0  # tee-ready: background removed
    assert op["background"]["applied"] is True
    out, op = make(master, "duotone", tmp_path / "v", ("#2b2b2b", "#c9a24b"))
    with Image.open(out) as im:
        assert im.getpixel((44, 100))[:3] == (0x2B, 0x2B, 0x2B)
        assert im.getpixel((5, 5))[3] == 0
    assert op["inks"] == ["#2b2b2b", "#c9a24b"]
    out, _ = make(master, "inverted", tmp_path / "v")
    with Image.open(out) as im:
        assert im.getpixel((44, 100))[:3] == (255, 255, 255)
        assert im.getpixel((5, 5))[3] == 0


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
