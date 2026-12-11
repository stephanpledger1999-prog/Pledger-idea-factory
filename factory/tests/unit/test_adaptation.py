"""Artwork-to-product adaptation: the master is never changed (ADR 0018)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from idea_factory.knowledge.adaptation import DPI, PRODUCTS, adapt, fit, remove_background


def _master(tmp_path: Path, busy: bool = False) -> Path:
    im = Image.new("RGB", (600, 800), (255, 255, 255))
    d = ImageDraw.Draw(im)
    if busy:
        for x in range(0, 600, 7):
            d.line([(x, 0), (599 - x, 799)], fill=(x % 255, 40, 200 - x % 200), width=3)
    d.ellipse([150, 200, 450, 600], fill=(200, 30, 30))
    d.rectangle([250, 300, 350, 500], fill=(20, 20, 120))
    path = tmp_path / "master.png"
    im.save(path)
    return path


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_master_untouched_and_print_size_exact(tmp_path: Path) -> None:
    master = _master(tmp_path)
    before = _sha(master)
    out, ops = adapt(master, "tshirt:front", tmp_path / "out")
    assert _sha(master) == before
    with Image.open(out) as im:
        assert im.size == (12 * DPI, 16 * DPI)
        assert im.mode == "RGBA"
        assert im.getpixel((0, 0))[3] == 0  # background removed
        assert im.getpixel((im.width // 2, im.height // 2))[3] == 255
    fit = next(o for o in ops if o["op"] == "fit")
    assert fit["upscaled"]
    assert "not AI-upscaled" in fit["note"]
    assert fit["effective_dpi"] < DPI


def test_embroidery_limits_colors(tmp_path: Path) -> None:
    out, ops = adapt(_master(tmp_path), "hat:front", tmp_path / "out")
    reduce = next(o for o in ops if o["op"] == "reduce_colors")
    assert reduce["colors"] == 6
    with Image.open(out) as im:
        opaque = {c for c in im.get_flattened_data() if c[3] == 255}
        assert len({c[:3] for c in opaque}) <= 6


def test_engraving_is_one_color(tmp_path: Path) -> None:
    out, ops = adapt(_master(tmp_path), "wood_panel:engraved", tmp_path / "out")
    assert [o["op"] for o in ops] == ["fit", "engraving_dither", "export", "readiness"]
    with Image.open(out) as im:
        assert set(im.get_flattened_data()) <= {0, 255}


def test_busy_background_is_left_alone(tmp_path: Path) -> None:
    with Image.open(_master(tmp_path, busy=True)) as im:
        _, op = remove_background(im.convert("RGBA"))
    assert op["applied"] is False


def test_unknown_product_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown product"):
        adapt(_master(tmp_path), "spaceship:hull", tmp_path / "out")


def test_every_product_has_a_method_and_size() -> None:
    assert len(PRODUCTS) >= 15
    assert all(p.width_in > 0 and p.height_in > 0 and p.method for p in PRODUCTS.values())


def test_transparent_fit_keeps_soft_edge_colors() -> None:
    im = Image.new("RGBA", (10, 10), (255, 0, 0, 128))
    out, _ = fit(im, 10, 10, transparent=True)
    assert out.getpixel((5, 5)) == (255, 0, 0, 128)  # not darkened by a second alpha pass


def test_background_removal_keeps_magenta_and_soft_alpha() -> None:
    im = Image.new("RGBA", (40, 40), (255, 255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, 29, 29], fill=(255, 0, 255, 255))  # real magenta in the art
    d.rectangle([14, 14, 25, 25], fill=(0, 0, 255, 100))  # partly transparent paint
    out, op = remove_background(im)
    assert op["applied"]
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((12, 12)) == (255, 0, 255, 255)
    assert out.getpixel((20, 20))[3] == 100


def test_full_bleed_canvas_is_cropped_not_letterboxed(tmp_path: Path) -> None:
    out, ops = adapt(_master(tmp_path), "canvas:full", tmp_path / "out")  # 3:4 into 4:5
    crop = next(o for o in ops if o["op"] == "fill_crop")
    assert crop["share_of_artwork_kept"] < 1
    with Image.open(out) as im:
        assert im.size == (16 * DPI, 20 * DPI)
        # The master's white edges are still white, but no added bar: the ellipse reaches
        # further toward the sides than it would in a letterboxed fit.
        row = [im.getpixel((x, im.height // 2)) for x in range(im.width)]
        assert sum(1 for p in row if p != (255, 255, 255)) > 0.45 * im.width


def test_engraving_paper_texture_becomes_white(tmp_path: Path) -> None:
    im = Image.new("RGB", (300, 400), (232, 226, 214))  # cream paper
    ImageDraw.Draw(im).ellipse([100, 150, 200, 250], fill=(30, 30, 30))
    path = tmp_path / "paper.png"
    im.save(path)
    out, _ = adapt(path, "wood_panel:engraved", tmp_path / "out")
    with Image.open(out) as e:
        corner = e.crop((0, 0, 200, 200))
        assert set(corner.get_flattened_data()) == {255}  # no speckle burned into paper


def test_keep_background_on_request(tmp_path: Path) -> None:
    _, ops = adapt(_master(tmp_path), "tshirt:front", tmp_path / "out", keep_background=True)
    assert ops[0] == {"op": "remove_background", "applied": False, "reason": "kept on request"}


def test_engraving_treats_transparent_black_as_white(tmp_path: Path) -> None:
    im = Image.new("RGBA", (300, 400), (0, 0, 0, 0))  # transparent, hidden RGB is black
    ImageDraw.Draw(im).ellipse([100, 150, 200, 250], fill=(30, 30, 30, 255))
    path = tmp_path / "cutout.png"
    im.save(path)
    out, _ = adapt(path, "wood_panel:engraved", tmp_path / "out")
    with Image.open(out) as e:
        assert set(e.crop((0, 0, 200, 200)).get_flattened_data()) == {255}
    out, _ = adapt(path, "canvas:full", tmp_path / "out")
    with Image.open(out) as c:
        assert c.getpixel((5, 5)) == (255, 255, 255)


def test_transparent_master_is_not_cut_out_again() -> None:
    im = Image.new("RGBA", (40, 40), (0, 0, 0, 0))  # transparent black background
    ImageDraw.Draw(im).rectangle([10, 10, 29, 29], fill=(0, 0, 0, 255))  # black logo
    out, op = remove_background(im)
    assert op["applied"] is False
    assert out.getpixel((20, 20)) == (0, 0, 0, 255)


def test_separations_ignore_hidden_colours(tmp_path: Path) -> None:
    im = Image.new("RGBA", (200, 200), (0, 255, 0, 0))  # hidden bright green
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 159, 159], fill=(200, 30, 30, 255))
    d.rectangle([80, 80, 119, 119], fill=(20, 20, 120, 255))
    path = tmp_path / "logo.png"
    im.save(path)
    out, ops = adapt(path, "hat:front", tmp_path / "out")
    seps = next(o for o in ops if o["op"] == "reduce_colors")["separations"]
    assert "#00ff00" not in seps
    assert "#000000" not in seps  # fit() padding is transparent black
    with Image.open(out) as h:
        visible = {c[:3] for c in h.get_flattened_data() if c[3] == 255}
    assert all(abs(c[1] - 255) > 100 for c in visible)  # no green bled into the subject


def test_thumbnail_and_palette_keep_transparency(tmp_path: Path) -> None:
    from idea_factory.knowledge.artwork import derive_thumbnail, measure_palette

    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))  # transparent black
    ImageDraw.Draw(im).rectangle([100, 100, 299, 299], fill=(0, 0, 0, 255))  # black logo
    path = tmp_path / "logo.png"
    im.save(path)
    with Image.open(derive_thumbnail(path, tmp_path / "t")) as t:
        assert t.mode == "RGBA"
        assert t.getpixel((2, 2))[3] == 0
    assert [p["hex"] for p in measure_palette(path)] == ["#000000"]
    assert measure_palette(path)[0]["share"] == 1.0


def test_readiness_never_claims_machine_ready(tmp_path: Path) -> None:
    """A resized PNG is never called machine-ready: embroidery and vinyl are reference
    files only, an enlarged master is flagged with its effective resolution, and every
    verdict says it was not verified on a machine."""
    master = _master(tmp_path)  # 600 x 800 px, enlarged for most print sizes
    verdicts = {}
    for product in ("hat:front", "sticker:die_cut", "tshirt:front", "wood_panel:engraved"):
        _, ops = adapt(master, product, tmp_path / "out")
        v = next(o for o in ops if o["op"] == "readiness")
        assert v["reasons"][-1] == "Not verified on a machine or material."
        verdicts[product] = v
    assert verdicts["hat:front"]["level"] == "reference_only"
    assert "stitch file" in verdicts["hat:front"]["reasons"][0]
    assert verdicts["sticker:die_cut"]["level"] == "reference_only"
    tee = verdicts["tshirt:front"]
    assert tee["level"] == "needs_checks"
    assert any("Effective resolution" in r and "too low" in r for r in tee["reasons"])
    assert verdicts["wood_panel:engraved"]["level"] == "needs_checks"


def test_readiness_print_candidate_when_checks_pass(tmp_path: Path) -> None:
    big = Image.new("RGB", (3600, 4800), (20, 20, 120))  # 12 x 16 in at 300 dpi, no background
    path = tmp_path / "big.png"
    big.save(path)
    _, ops = adapt(path, "tshirt:front", tmp_path / "out", keep_background=True)
    v = next(o for o in ops if o["op"] == "readiness")
    assert v["level"] == "print_candidate"
