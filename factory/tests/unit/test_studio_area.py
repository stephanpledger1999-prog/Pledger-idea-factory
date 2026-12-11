"""Edit part of an artwork (ADR 0026): selection, instruction and masked composite."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

from idea_factory.knowledge import studio_area as sa


def _art(tmp: Path, mode: str = "RGB") -> Path:
    im = Image.new(mode, (200, 120), (20, 20, 20) if mode == "RGB" else (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((10, 10, 90, 110), fill=(230, 220, 200, 255))  # the "lifter"
    d.rectangle((110, 40, 190, 80), fill=(200, 30, 30, 255))  # the "lettering"
    p = tmp / f"art-{mode}.png"
    im.save(p)
    return p


def _mask(tmp: Path, box: tuple[int, int, int, int], painted: bool = False) -> Path:
    if painted:
        m = Image.new("RGBA", (200, 120), (0, 0, 0, 0))
        ImageDraw.Draw(m).rectangle(box, fill=(255, 0, 200, 140))
    else:
        m = Image.new("L", (200, 120), 0)
        ImageDraw.Draw(m).rectangle(box, fill=255)
    p = tmp / f"mask-{painted}.png"
    m.save(p)
    return p


def test_mask_must_match_and_select_something(tmp_path: Path) -> None:
    m = sa.load_mask(_mask(tmp_path, (105, 35, 195, 85), painted=True), (200, 120))
    assert 0.1 < sa.check_selection(m) < 0.2
    with pytest.raises(ValueError, match="Select again"):
        sa.load_mask(_mask(tmp_path, (0, 0, 5, 5)), (100, 100))
    with pytest.raises(ValueError, match="select an area"):
        sa.check_selection(Image.new("L", (200, 120), 0))
    with pytest.raises(ValueError, match="Refine"):
        sa.check_selection(Image.new("L", (200, 120), 255))


def test_instruction_names_the_area_and_keeps_the_rest() -> None:
    text = sa.compile_area_instruction(
        "different lettering style", keep="the lifter, bowed barbell and chalk cloud"
    )
    assert "Image 2" in text
    assert "CHANGE in the highlighted area: different lettering style." in text
    assert "KEEP exactly as they are: the lifter, bowed barbell and chalk cloud." in text
    with pytest.raises(ValueError, match="what should change"):
        sa.compile_area_instruction("  ")


def test_composite_changes_only_the_selection(tmp_path: Path) -> None:
    art = _art(tmp_path)
    mask = sa.load_mask(_mask(tmp_path, (105, 35, 195, 85)), (200, 120))
    shown = sa.highlight(art, mask, tmp_path)
    with Image.open(shown) as im:
        assert im.size == (200, 120)
    # The model changes everything and returns a different size.
    gen = Image.new("RGB", (400, 260), (40, 200, 40))
    gp = tmp_path / "gen.png"
    gen.save(gp)
    out, checks = sa.composite(art, gp, mask, tmp_path, knock_out_bg=False)
    assert checks["outside_unchanged"] is True
    assert checks["outside_changed_pixels"] == 0
    assert checks["inside_changed_share"] > 0.9
    assert any(s["op"] == "fit" and "scaled" in s["detail"] for s in checks["local_steps"])
    with Image.open(out) as a, Image.open(art) as b:
        result, orig = a.convert("RGBA"), b.convert("RGBA")
    outside = Image.eval(mask, lambda v: 255 - v)
    diff = ImageChops.difference(result, orig).convert("L")
    assert ImageChops.multiply(diff.point(lambda v: 255 if v else 0), outside).getbbox() is None
    assert result.getpixel((150, 60))[:3] == (40, 200, 40)
    assert result.getpixel((50, 60))[:3] == (230, 220, 200)


def test_transparent_art_keeps_its_transparency(tmp_path: Path) -> None:
    art = _art(tmp_path, "RGBA")
    assert sa.has_transparency(art)
    assert not sa.has_transparency(_art(tmp_path))
    mask = sa.load_mask(_mask(tmp_path, (105, 35, 195, 85)), (200, 120))
    gen = Image.new("RGB", (200, 120), (255, 255, 255))
    ImageDraw.Draw(gen).rectangle((120, 50, 180, 70), fill=(10, 10, 10))
    gp = tmp_path / "gen.png"
    gen.save(gp)
    out, checks = sa.composite(art, gp, mask, tmp_path, knock_out_bg=True)
    assert checks["outside_unchanged"] is True
    with Image.open(out) as im:
        result = im.convert("RGBA")
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((150, 60))[3] == 255


def test_soft_edge_over_transparency_has_no_dark_fringe(tmp_path: Path) -> None:
    art = tmp_path / "clear.png"
    Image.new("RGBA", (200, 120), (0, 0, 0, 0)).save(art)
    mask = sa.load_mask(_mask(tmp_path, (50, 30, 150, 90)), (200, 120))
    gen = tmp_path / "white.png"
    Image.new("RGBA", (200, 120), (255, 255, 255, 255)).save(gen)
    out, checks = sa.composite(art, gen, mask, tmp_path, knock_out_bg=False)
    assert checks["outside_unchanged"] is True
    with Image.open(out) as im:
        result = im.convert("RGBA")
    edge = [result.getpixel((50 + i, 60)) for i in range(4)]
    partial = [p for p in edge if 0 < p[3] < 255]
    assert partial, edge  # the edge is feathered
    assert all(min(p[:3]) >= 250 for p in partial), edge  # white, not grey
