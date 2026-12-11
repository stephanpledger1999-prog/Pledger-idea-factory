"""Artwork Color (ADR 0029): Original, Grayscale, Black Ink or White Ink.

The browser recolours the art (interface/src/lib/artColor.ts) and renders the print file
and the preview from the same pixels. The server checks that a print file it is asked to
keep really is what its Artwork Color says: one ink colour for Black/White Ink (only the
coverage varies, the background stays transparent) and neutral grays for Grayscale.
"""

from __future__ import annotations

from typing import Literal

from PIL import Image, ImageChops

ArtColor = Literal["original", "grayscale", "black_ink", "white_ink"]
ART_COLORS: dict[str, str] = {
    "original": "Original",
    "grayscale": "Grayscale",
    "black_ink": "Black Ink",
    "white_ink": "White Ink",
}
# Pixels at least this opaque are checked; fainter edge pixels can carry rounding noise
# from the browser's premultiplied canvas.
_SOLID = 32
_TOL = 6


def _peak(band: Image.Image) -> int:
    hi = band.getextrema()[1]
    return int(hi if isinstance(hi, (int, float)) else hi[1])


def check_print(im: Image.Image, mode: str) -> str | None:
    """None when the print file matches its Artwork Color, else what is wrong."""
    if mode == "original":
        return None
    if im.mode != "RGBA":
        return f"a {ART_COLORS[mode]} print file needs a transparent background"
    r, g, b, a = im.split()
    solid = a.point(lambda v: 255 if v >= _SOLID else 0)
    if solid.getbbox() is None:
        return None
    if mode == "grayscale":
        for x, y in ((r, g), (g, b)):
            diff = Image.composite(ImageChops.difference(x, y), Image.new("L", im.size, 0), solid)
            if _peak(diff) > _TOL:
                return "the Grayscale print file still has colour in it"
        return None
    ink = 0 if mode == "black_ink" else 255
    for ch in (r, g, b):
        diff = ImageChops.difference(ch, Image.new("L", im.size, ink))
        inside = Image.composite(diff, Image.new("L", im.size, 0), solid)
        if _peak(inside) > _TOL:
            return f"the {ART_COLORS[mode]} print file has colours other than the ink"
    return None
