"""Artwork-to-product adaptation: production files made from an untouched master (ADR 0018).

Each adaptation is a new file in the asset store, recorded as a `product_adaptation` with
the exact operations applied. The master artwork is only ever read. Production files
(purpose `production`) are what a maker would use; mockups (purpose `mockup`) are pictures
of a product and are made separately by the image backend. The two are never confused.

Print areas below are typical starting values, not supplier specifications: confirm them
against the actual blank, machine or supplier before production (ADR 0012).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

DPI = 300
PAPER_WHITE = 200  # grey levels at or above this are treated as background for engraving


@dataclass(frozen=True)
class ProductSpec:
    kind: str
    placement: str
    width_in: float
    height_in: float
    method: str
    transparent: bool = True
    max_colors: int | None = None  # e.g. embroidery or screen print
    one_color: bool = False  # e.g. laser engraving
    full_bleed: bool = False  # fill the whole area (crop), e.g. a gallery-wrapped canvas


PRODUCTS: dict[str, ProductSpec] = {
    p.kind + ":" + p.placement: p
    for p in [
        ProductSpec("tshirt", "front", 12, 16, "dtf_transfer"),
        ProductSpec("tshirt", "back", 12, 16, "dtf_transfer"),
        ProductSpec("tshirt", "left_chest", 4, 4, "screen_print", max_colors=4),
        ProductSpec("tshirt", "sleeve", 3.5, 3.5, "dtf_transfer"),
        ProductSpec("hoodie", "front", 12, 12, "dtf_transfer"),
        ProductSpec("hoodie", "back", 13, 16, "dtf_transfer"),
        ProductSpec("hat", "front", 4.5, 2.25, "embroidery", max_colors=6),
        ProductSpec("hat", "side", 2, 1.5, "embroidery", max_colors=4),
        ProductSpec("hat", "rear", 3, 1, "embroidery", max_colors=3),
        ProductSpec(
            "tumbler", "full_wrap", 9.25, 8.2, "sublimation", transparent=False, full_bleed=True
        ),
        ProductSpec("canvas", "full", 16, 20, "uv_printing", transparent=False, full_bleed=True),
        ProductSpec(
            "poster", "full", 18, 24, "textile_printing", transparent=False, full_bleed=True
        ),
        ProductSpec(
            "metal_print", "full", 12, 12, "sublimation", transparent=False, full_bleed=True
        ),
        ProductSpec("acrylic_plaque", "full", 8, 10, "uv_printing"),
        ProductSpec("wood_panel", "engraved", 8, 10, "laser_engraving", one_color=True),
        ProductSpec("phone_case", "back", 3, 6, "uv_printing", transparent=False, full_bleed=True),
        ProductSpec("sticker", "die_cut", 3, 3, "vinyl"),
        ProductSpec(
            "all_over_tee", "all_over", 28, 36, "sublimation", transparent=False, full_bleed=True
        ),
    ]
}


def spec(name: str) -> ProductSpec:
    try:
        return PRODUCTS[name]
    except KeyError:
        raise ValueError(f"unknown product {name!r}; known: {', '.join(PRODUCTS)}") from None


def remove_background(im: Image.Image, tolerance: int = 28) -> tuple[Image.Image, dict[str, Any]]:
    """Make the background transparent by flood-filling from the corners.

    Works for artwork on a plain or near-plain background; busy backgrounds are left alone
    (reported, not guessed), because a wrong cut-out is worse than none.
    """
    rgba = im.convert("RGBA")
    w, h = rgba.size
    corners = [
        rgba.getpixel((0, 0)),
        rgba.getpixel((w - 1, 0)),
        rgba.getpixel((0, h - 1)),
        rgba.getpixel((w - 1, h - 1)),
    ]
    ref = corners[0]
    if not isinstance(ref, tuple):
        return rgba, {"op": "remove_background", "applied": False, "reason": "unknown mode"}
    if any(isinstance(c, tuple) and c[3] < 255 for c in corners):
        # Already cut out: its hidden RGB says nothing about the subject, so keep the alpha.
        return rgba, {
            "op": "remove_background",
            "applied": False,
            "reason": "background already transparent; kept as is",
        }
    spread = max(
        max(abs(int(c[i]) - int(ref[i])) for i in range(3))  # type: ignore[index]
        for c in corners
    )
    if spread > tolerance:
        return rgba, {
            "op": "remove_background",
            "applied": False,
            "reason": "background is not plain; left as is",
        }
    # Work on a separate mask so no colour in the artwork can be mistaken for a marker:
    # 255 where a pixel is within tolerance of the background colour, else 0.
    diff = ImageChops.difference(rgba.convert("RGB"), Image.new("RGB", (w, h), ref[:3]))
    r, g, b = diff.split()
    near = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
        lambda v: 255 if v <= tolerance else 0
    )
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if near.getpixel(xy) == 255:
            ImageDraw.floodfill(near, xy, 128, thresh=0)  # only background touching an edge
    background = near.point(lambda v: 255 if v == 128 else 0)
    cleared = background.histogram()[255]
    # Keep the artwork's own alpha (soft edges, glows); clear only background pixels.
    alpha = ImageChops.subtract(rgba.getchannel("A"), background)
    rgba.putalpha(alpha)
    return rgba, {
        "op": "remove_background",
        "applied": True,
        "share_cleared": round(cleared / (w * h), 3),
        "note": "light areas of the art that touch the background and match its colour are "
        "cleared too; compare with the master, or use --keep-background",
    }


def fit(
    im: Image.Image, width_px: int, height_px: int, transparent: bool
) -> tuple[Image.Image, dict[str, Any]]:
    """Scale to fit inside the print area, centred; never stretch."""
    src_w, src_h = im.size
    scale = min(width_px / src_w, height_px / src_h)
    new = (max(1, round(src_w * scale)), max(1, round(src_h * scale)))
    resized = im.resize(new, Image.Resampling.LANCZOS)
    mode = "RGBA" if transparent else "RGB"
    canvas = Image.new(
        mode, (width_px, height_px), (0, 0, 0, 0) if transparent else (255, 255, 255)
    )
    canvas.paste(
        resized,
        ((width_px - new[0]) // 2, (height_px - new[1]) // 2),
        # On a transparent canvas copy the pixels as they are: using the image as its own mask
        # would multiply alpha in again and darken soft edges. On an opaque canvas the mask
        # composites the image over white.
        resized if resized.mode == "RGBA" and not transparent else None,
    )
    return canvas, {
        "op": "fit",
        "scale": round(scale, 3),
        "print_px": [width_px, height_px],
        "effective_dpi": round(DPI / scale, 1) if scale > 1 else DPI,
        "upscaled": scale > 1,
        "note": "resampled with Lanczos, not AI-upscaled" if scale > 1 else "downscaled",
    }


def _hex(c: Any) -> str:
    r, g, b = c[:3]
    return f"#{r:02x}{g:02x}{b:02x}"


def _over_white(im: Image.Image) -> Image.Image:
    """Flatten onto white: transparent areas print as white, not as their hidden RGB."""
    if im.mode != "RGBA":
        return im.convert("RGB")
    base = Image.new("RGBA", im.size, (255, 255, 255, 255))
    return Image.alpha_composite(base, im).convert("RGB")


def fill(im: Image.Image, width_px: int, height_px: int) -> tuple[Image.Image, dict[str, Any]]:
    """Cover the whole print area: scale until both sides fit, then crop the centre.
    For full-bleed products, where white bars would be printed."""
    src_w, src_h = im.size
    scale = max(width_px / src_w, height_px / src_h)
    new = (max(width_px, round(src_w * scale)), max(height_px, round(src_h * scale)))
    resized = _over_white(im).resize(new, Image.Resampling.LANCZOS)
    left, top = (new[0] - width_px) // 2, (new[1] - height_px) // 2
    cropped = resized.crop((left, top, left + width_px, top + height_px))
    kept = (width_px * height_px) / (new[0] * new[1])
    return cropped, {
        "op": "fill_crop",
        "scale": round(scale, 3),
        "print_px": [width_px, height_px],
        "share_of_artwork_kept": round(kept, 3),
        "effective_dpi": round(DPI / scale, 1) if scale > 1 else DPI,
        "upscaled": scale > 1,
        "note": "centre crop to fill the area; check nothing important is cut",
    }


def reduce_colors(im: Image.Image, n: int) -> tuple[Image.Image, dict[str, Any]]:
    """Limit the visible artwork to n colours (thread or screen colours).

    The palette and separations come from opaque pixels only, so hidden colours of
    transparent pixels (old background, padding) never take a slot. Smoothing is a mode
    filter over palette indices, which can only choose colours already in the palette, so
    nothing hidden can bleed into the subject."""
    rgb = im.convert("RGB")
    alpha = (
        im.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
        if im.mode == "RGBA"
        else Image.new("L", im.size, 255)
    )
    pixels = list(rgb.get_flattened_data())
    mask = list(alpha.get_flattened_data())
    opaque = [px for px, a in zip(pixels, mask, strict=True) if a]
    if not opaque:
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
        return out, {"op": "reduce_colors", "colors": n, "separations": [], "note": "empty"}
    sample = Image.new("RGB", (len(opaque), 1))
    sample.putdata(opaque)  # type: ignore[arg-type]
    quant = sample.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    raw: list[int] = list(quant.getpalette() or [])
    used_idx = sorted({cast(int, i) for _, i in (quant.getcolors(n * 4) or [])})
    colors: list[tuple[int, int, int]] = [
        (raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]) for i in used_idx
    ] or [(0, 0, 0)]
    k = len(colors)
    # Palette of exactly the chosen colours; unused slots repeat the first, so mapping
    # never picks a padding entry.
    flat = [v for c in colors + [colors[0]] * (256 - k) for v in c]
    palette = Image.new("P", (1, 1))
    palette.putpalette(flat)
    index = rgb.quantize(palette=palette, dither=Image.Dither.NONE)
    idx = Image.frombytes("L", im.size, index.tobytes())  # palette indices as grey levels
    counts = Counter(i for i, a in zip(idx.tobytes(), alpha.tobytes(), strict=True) if a)
    dominant = counts.most_common(1)[0][0]
    filled = Image.composite(idx, Image.new("L", im.size, dominant), alpha)
    smooth = filled.filter(ImageFilter.ModeFilter(5))
    lut = Image.new("P", im.size)
    lut.putpalette(flat)
    lut.frombytes(smooth.tobytes())
    out = lut.convert("RGBA")
    out.putalpha(alpha)
    used = sorted(
        {
            colors[i] if i < k else colors[0]
            for i, a in zip(smooth.tobytes(), alpha.tobytes(), strict=True)
            if a
        }
    )
    return out, {
        "op": "reduce_colors",
        "colors": n,
        "separations": [_hex(c) for c in used],
    }


def to_engraving(im: Image.Image) -> tuple[Image.Image, dict[str, Any]]:
    gray = ImageOps.autocontrast(im.convert("L"))
    # Paper texture and near-white backgrounds become pure white first, so the laser does
    # not burn speckle across the whole panel.
    gray = gray.point(lambda v: 255 if v >= PAPER_WHITE else v)
    bw = gray.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    return bw.convert("L"), {
        "op": "engraving_dither",
        "method": "Floyd-Steinberg 1-bit",
        "paper_white_from": PAPER_WHITE,
        "note": "black = burn; check against the material before use",
    }


LOW_DPI = 150  # below this at print size, edges and fine lines visibly soften
TOO_LOW_DPI = 100

# What a raster file from `adapt` is NOT, per method. Never claim a machine-ready file.
_NOT_MADE = {
    "embroidery": "Embroidery needs a stitch file (for example DST or PES) made in digitizing "
    "software and a test sew-out; this PNG is only the design reference.",
    "vinyl": "Vinyl cutting needs a vector cut path; none is made here.",
    "screen_print": "Screen printing needs one separation (film) per colour; the colours are "
    "reduced here but no separations or films are made.",
    "laser_engraving": "Raster engraving image only: no vector paths, and power, speed and "
    "focus still need a test on the actual material.",
}
_REFERENCE_ONLY = {"embroidery", "vinyl"}


def readiness(p: ProductSpec, ops: list[dict[str, Any]]) -> dict[str, Any]:
    """An honest, rule-based verdict on a generated file (ADR 0012: nothing is
    manufacturing-verified until a person checks it on the machine).

    level: `reference_only` (the method needs a different kind of file),
    `needs_checks` (usable after the listed problems are looked at) or
    `print_candidate` (passed these automatic checks; still unverified on a machine)."""
    reasons: list[str] = []
    level = "print_candidate"
    if p.method in _NOT_MADE:
        reasons.append(_NOT_MADE[p.method])
        level = "reference_only" if p.method in _REFERENCE_ONLY else "needs_checks"
    for op in ops:
        dpi = op.get("effective_dpi")
        if dpi is not None and dpi < LOW_DPI:
            reasons.append(
                f"Effective resolution {dpi} dpi at {p.width_in} x {p.height_in} in: the master "
                "was enlarged (resampled, not redrawn)"
                + ("; too low for a clean print" if dpi < TOO_LOW_DPI else "")
                + "."
            )
            if level == "print_candidate":
                level = "needs_checks"
        if op.get("op") == "remove_background" and op.get("applied"):
            reasons.append("Background removed automatically; check the edges and inner gaps.")
            if level == "print_candidate":
                level = "needs_checks"
        kept = op.get("share_of_artwork_kept")
        if kept is not None and kept < 0.9:
            reasons.append(
                f"Cropped to fill the area: {round((1 - kept) * 100)}% of the art is cut."
            )
            if level == "print_candidate":
                level = "needs_checks"
    reasons.append("Not verified on a machine or material.")
    return {"op": "readiness", "level": level, "reasons": reasons}


def adapt(
    master: Path, product: str, out_dir: Path, *, keep_background: bool = False
) -> tuple[Path, list[dict[str, Any]]]:
    """Make a production file for `product` from `master`. Returns the file and operations."""
    p = spec(product)
    ops: list[dict[str, Any]] = []
    with Image.open(master) as src:
        im: Image.Image = src.convert("RGBA")
    if p.transparent and not p.one_color and not keep_background:
        im, op = remove_background(im)
        ops.append(op)
    elif p.transparent and keep_background:
        ops.append({"op": "remove_background", "applied": False, "reason": "kept on request"})
    w_px, h_px = round(p.width_in * DPI), round(p.height_in * DPI)
    if p.full_bleed:
        im, op = fill(im, w_px, h_px)
        ops.append(op)
    elif p.one_color:
        # fit() composites RGBA over white on an opaque canvas, so transparent pixels can
        # never turn into burn areas whatever their hidden RGB values are.
        im, op = fit(im, w_px, h_px, transparent=False)
        ops.append(op)
        im, op = to_engraving(im)
        ops.append(op)
    else:
        im, op = fit(im, w_px, h_px, transparent=p.transparent)
        ops.append(op)
        if p.max_colors:  # after resizing, so resampling cannot add in-between colors
            im, op = reduce_colors(im, p.max_colors)
            ops.append(op)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{master.stem[:16]}-{p.kind}-{p.placement}.png"
    im.save(target, "PNG", dpi=(DPI, DPI), optimize=True)
    ops.append(
        {
            "op": "export",
            "format": "PNG",
            "dpi": DPI,
            "inches": [p.width_in, p.height_in],
            "method": p.method,
        }
    )
    ops.append(readiness(p, ops))
    return target, ops
