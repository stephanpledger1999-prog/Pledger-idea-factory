"""Transparent ink separations must be embedded as they look, not as their flat colour
channels (found on the factory PC: every white-ink file matched every other at 1.000)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from idea_factory.knowledge.visual_similarity import _flatten


def _white_ink(path: Path, shape: str) -> Path:
    im = Image.new("RGBA", (64, 64), (255, 255, 255, 0))  # all white, design only in alpha
    d = ImageDraw.Draw(im)
    if shape == "circle":
        d.ellipse((8, 8, 56, 56), fill=(255, 255, 255, 255))
    else:
        d.rectangle((0, 40, 64, 64), fill=(255, 255, 255, 255))
    im.save(path)
    return path


def test_flattened_separations_differ_where_their_colour_channels_do_not(tmp_path: Path) -> None:
    a = _white_ink(tmp_path / "a.png", "circle")
    b = _white_ink(tmp_path / "b.png", "bar")
    with Image.open(a) as ia, Image.open(b) as ib:
        assert ia.convert("RGB").tobytes() == ib.convert("RGB").tobytes()  # the old bug
    fa = _flatten(a, tmp_path / "fa.png")
    fb = _flatten(b, tmp_path / "fb.png")
    with Image.open(fa) as ia, Image.open(fb) as ib:
        assert ia.tobytes() != ib.tobytes()
        assert ia.getpixel((0, 0)) == (128, 128, 128)  # background shows as mid-grey
        assert ia.getpixel((32, 32)) == (255, 255, 255)  # the white ink stays white


def test_opaque_images_are_used_as_they_are(tmp_path: Path) -> None:
    p = tmp_path / "opaque.png"
    Image.new("RGB", (8, 8), (10, 20, 30)).save(p)
    assert _flatten(p, tmp_path / "out.png") == p
