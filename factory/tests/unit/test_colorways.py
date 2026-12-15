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
        assert im.getpixel((44, 100)) == (0, 0, 0, 255)  # black ink, actually inked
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
        pad = max(8, 200 // 20)
        # White ink of the outline shows on the black swatch; paper shows the swatch.
        assert im.getpixel((pad + 44, pad + 100)) == (255, 255, 255)
        assert im.getpixel((pad + 5, pad + 5)) == (17, 17, 17)
        right = pad + 200 + pad
        assert im.getpixel((right + 5, pad + 5)) == (245, 245, 245)
        assert im.getpixel((right + 44, pad + 100)) == (255, 255, 255)
    with pytest.raises(ValueError, match="unknown version"):
        make(_linework(tmp_path), "neon", tmp_path / "v")
    assert len(KINDS) == 7  # incl. cutout (full colour, background removed)


def test_topic_score_falls_with_use_and_recovers() -> None:
    fresh = score(4, 0, None)
    used_today = score(4, 1, 0.0)
    used_month_ago = score(4, 1, 30.0)
    assert fresh > used_month_ago > used_today
    assert score(5, 3, 60.0) < score(4, 0, None)


def test_cut_out_white_art_keeps_its_ink(tmp_path: Path) -> None:
    # White linework on a transparent background with black hidden RGB.
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([40, 40, 160, 160], outline=(255, 255, 255, 255), width=8)
    master = tmp_path / "white.png"
    im.save(master)
    out, op = make(master, "one_color_white", tmp_path / "v")
    with Image.open(out) as v:
        assert v.getpixel((44, 100)) == (255, 255, 255, 255)
        assert v.getpixel((100, 100))[3] == 0
    assert "light" in op["ink_from"]


def test_near_solid_ink_is_not_speckled(tmp_path: Path) -> None:
    im = Image.new("RGB", (400, 400), (250, 248, 240))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 380, 120], fill=(12, 12, 12))  # near-black: ~95% ink
    d.rectangle([20, 200, 380, 210], fill=(0, 0, 0))
    master = tmp_path / "solid.png"
    im.save(master)
    out, _ = make(master, "one_color_black", tmp_path / "v")
    with Image.open(out) as v:
        block = [v.getpixel((x, y))[3] for x in range(30, 370) for y in range(30, 110)]
    assert set(block) == {255}  # solid, no specks


def test_temp_outputs_never_collide(tmp_path: Path) -> None:
    master = _linework(tmp_path)
    a, _ = make(master, "duotone", tmp_path / "v", ("#000000", "#ffffff"))
    b, _ = make(master, "duotone", tmp_path / "v", ("#2b2b2b", "#c9a24b"))
    assert a != b


def test_safe_name_stays_in_its_folder() -> None:
    from idea_factory.knowledge.colorways import safe_name

    assert "/" not in safe_name("../../etc/passwd")
    assert ".." not in safe_name("../../etc/passwd")
    assert safe_name("...") == "artwork"


def _dark_master(tmp_path: Path) -> Path:
    """A light figure on a near-black, grainy background with a light mark in one corner
    (as live gym art often has: vignette, grain, lettering near the edge)."""
    im = Image.new("RGB", (300, 300), (14, 14, 14))
    d = ImageDraw.Draw(im)
    for i in range(0, 300, 7):  # grain
        d.point((i, (i * 13) % 300), fill=(40, 40, 40))
    d.rectangle([0, 0, 30, 30], fill=(230, 230, 230))  # a light corner
    d.ellipse([90, 90, 210, 210], fill=(235, 230, 220), outline=(250, 250, 250), width=6)
    d.line([150, 100, 150, 200], fill=(14, 14, 14), width=6)  # dark linework inside
    p = tmp_path / "dark.png"
    im.save(p)
    return p


def test_dark_master_background_is_not_ink(tmp_path: Path) -> None:
    master = _dark_master(tmp_path)
    for kind in ("one_color_white", "dark_tee", "bw"):
        out, _ = make(master, kind, tmp_path / kind)
        with Image.open(out) as v:
            assert v.getpixel((280, 150))[3] == 0, kind  # dark background: no ink
            assert v.getpixel((120, 150))[3] == 255, kind  # the light figure is inked
            opaque = sum(1 for a in v.getchannel("A").get_flattened_data() if a)
        assert opaque / (300 * 300) < 0.35, kind  # not a box


def test_knock_out_removes_a_solid_redraw_background(tmp_path: Path) -> None:
    from idea_factory.knowledge.colorways import knock_out

    im = Image.new("RGB", (200, 200), (0, 0, 0))
    ImageDraw.Draw(im).ellipse([50, 50, 150, 150], fill=(255, 255, 255))
    p = tmp_path / "redraw.png"
    im.save(p)
    out, removal = knock_out(p, tmp_path / "cut")
    with Image.open(out) as v:
        assert v.getpixel((5, 5))[3] == 0
        assert v.getpixel((100, 100)) == (255, 255, 255, 255)
    assert removal["applied"] is True
