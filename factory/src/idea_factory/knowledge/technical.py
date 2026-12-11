"""Measured technical checks of an artwork file (ADR 0030).

Deterministic and local: pixel size, effective print resolution at the sizes its intended
products need, transparency, colour count, background plainness and tonal contrast. These
say whether a file is *ready* for a process; they never say whether it is good art (that
is the visual quality review), and a high artistic score never implies readiness.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, cast

from PIL import Image

# Print size (inches, width x height) a product application needs.
PRINT_SIZES: dict[str, tuple[float, float]] = {
    "back": (12.0, 16.0),
    "full front": (12.0, 14.0),
    "front": (12.0, 14.0),
    "tee": (12.0, 14.0),
    "shirt": (12.0, 14.0),
    "hoodie": (12.0, 14.0),
    "chest": (4.0, 4.0),
    "sleeve": (3.5, 12.0),
    "cap": (4.0, 2.25),
    "hat": (4.0, 2.25),
    "beanie": (4.0, 2.25),
    "patch": (3.0, 3.0),
    "tumbler": (9.25, 8.0),
    "mug": (8.5, 3.5),
    "sticker": (3.0, 3.0),
    "poster": (18.0, 24.0),
    "canvas": (16.0, 20.0),
    "engrav": (8.0, 10.0),
    "panel": (8.0, 10.0),
    "sign": (12.0, 18.0),
}
# Applications printed as a whole picture, background included.
FULL_SCENE = {"poster", "canvas", "sign"}
# Applications made full bleed in production (knowledge/adaptation.py ProductSpec).
FULL_BLEED = {"poster", "canvas", "tumbler"}
# Process -> (max practical colours or None, needs high tonal contrast)
PROCESSES: dict[str, tuple[int | None, bool]] = {
    "dtf": (None, False),
    "uv print": (None, False),
    "screen print": (6, False),
    "embroidery": (8, False),
    "laser engraving": (2, True),
}


# Small products first: "cap front" is a cap, not a tee front; "shirt left chest" is a
# chest print. Larger garment placements come last.
_MATCH_ORDER = (
    "cap", "hat", "beanie", "patch", "sticker", "mug", "tumbler", "chest", "sleeve",
    "engrav", "panel", "sign", "poster", "canvas",
    "back", "full front", "front", "tee", "shirt", "hoodie",
)  # fmt: skip


def _size_for(app: str) -> tuple[str, tuple[float, float]] | None:
    low = app.lower()
    for key in _MATCH_ORDER:
        # Whole words ("sign" never matches "design"); "engrav" is a stem on purpose.
        pattern = rf"\b{re.escape(key)}" + ("" if key == "engrav" else r"(?:s|es)?\b")
        if re.search(pattern, low):
            return key, PRINT_SIZES[key]
    return None


def _significant_colours(img: Image.Image, coverage: float = 0.98) -> int:
    """How many quantised colours cover `coverage` of the opaque pixels."""
    rgba = img.convert("RGBA")
    rgba.thumbnail((256, 256))
    px = [p for p in cast(Any, rgba.get_flattened_data()) if p[3] >= 128]
    if not px:
        return 0
    counts: dict[tuple[int, int, int], int] = {}
    for r, g, b, _a in px:
        k = (r >> 5, g >> 5, b >> 5)
        counts[k] = counts.get(k, 0) + 1
    total, run, n = len(px), 0, 0
    for c in sorted(counts.values(), reverse=True):
        run += c
        n += 1
        if run / total >= coverage:
            break
    return n


def _background(img: Image.Image) -> dict[str, Any]:
    """Whether the border is one plain colour (easy to knock out for printing)."""
    rgb = img.convert("RGB")
    rgb.thumbnail((256, 256))
    w, h = rgb.size
    px = cast(Any, rgb.getpixel)
    border: list[tuple[int, int, int]] = (
        [px((x, 0)) for x in range(w)]
        + [px((x, h - 1)) for x in range(w)]
        + [px((0, y)) for y in range(h)]
        + [px((w - 1, y)) for y in range(h)]
    )
    avg = [sum(p[i] for p in border) / len(border) for i in range(3)]
    near = sum(1 for p in border if max(abs(p[i] - avg[i]) for i in range(3)) <= 24)
    share = near / len(border)
    return {"plain": share >= 0.9, "plain_share": round(share, 3), "color": [round(v) for v in avg]}


def _contrast(img: Image.Image) -> float:
    # Over white, as the engraving production file is made: hidden RGB under transparent
    # pixels must not count.
    rgba = img.convert("RGBA")
    flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    flat.alpha_composite(rgba)
    g = flat.convert("L")
    g.thumbnail((256, 256))
    vals = [float(v) for v in cast(Any, g.get_flattened_data())]
    mean = sum(vals) / len(vals)
    return float(round((sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5, 1))


def check(
    path: Path, applications: list[str], processes: list[str] | None = None
) -> dict[str, Any]:
    with Image.open(path) as im:
        im.load()
        w, h = im.size
        has_alpha = im.mode in ("RGBA", "LA") or "transparency" in im.info
        transparent = 0.0
        if has_alpha:
            a = im.convert("RGBA").getchannel("A")
            a.thumbnail((256, 256))
            vals = [int(v) for v in cast(Any, a.get_flattened_data())]
            transparent = sum(1 for v in vals if v < 16) / len(vals)
        colours = _significant_colours(im)
        bg = _background(im)
        contrast = _contrast(im)
    sizes: list[dict[str, Any]] = []
    for app in applications or []:
        hit = _size_for(app)
        if hit is None:
            continue
        _key, (iw, ih) = hit
        # Full-bleed products are filled and cropped in production (adaptation.fill), so
        # the art is enlarged to cover the area; others fit inside it.
        fill = _key in FULL_BLEED
        scale = max(iw / w, ih / h) if fill else min(iw / w, ih / h)
        dpi = round(1 / scale) if scale > 0 else 0
        printed = (iw, ih) if fill else (round(w * scale, 2), round(h * scale, 2))
        status = "good" if dpi >= 300 else "usable" if dpi >= 150 else "too_low"
        sizes.append(
            {"application": app, "area_in": [iw, ih], "printed_in": list(printed), "dpi": dpi,
             "status": status}
        )  # fmt: skip
    proc: list[dict[str, Any]] = []
    for p in processes or []:
        limits = PROCESSES.get(p.lower())
        if limits is None:
            continue
        max_c, needs_contrast = limits
        notes: list[str] = []
        if max_c is not None and colours > max_c:
            notes.append(f"{colours} significant colours; {p} works best with {max_c} or fewer")
        if needs_contrast and contrast < 55:
            notes.append("low tonal contrast; engraving will look flat")
        proc.append({"process": p, "ok": not notes, "notes": notes})
    issues: list[str] = [
        f"{s['application']}: {s['dpi']} dpi at {s['printed_in'][0]}x{s['printed_in'][1]} in"
        for s in sizes
        if s["status"] == "too_low"
    ]
    issues += [n for p in proc for n in p["notes"]]
    # Measured, not declared: an RGBA file with every pixel opaque has no transparency.
    # Only cut-out uses (garment prints, caps, stickers, engraving...) need an isolated
    # graphic; a full-scene poster or canvas keeps its background.
    cutout = any(
        (hit := _size_for(a)) is not None and hit[0] not in FULL_SCENE for a in applications or []
    )
    if cutout and transparent < 0.01 and not bg["plain"]:
        issues.append("no transparency and a busy background: needs background removal by hand")
    return {
        "width": w,
        "height": h,
        "has_alpha": has_alpha,
        "transparent_share": round(transparent, 3),
        "significant_colors": colours,
        "background": bg,
        "tonal_contrast": contrast,
        "print_sizes": sizes,
        "processes": proc,
        "issues": issues,
        "ready": not issues,
    }


def processes_for(applications: list[str], method_hint: str = "") -> list[str]:
    """The likely decoration process for each application (one per application)."""
    out: list[str] = []
    if "screen" in method_hint.lower():
        out.append("screen print")

    def has(low: str, *words: str) -> bool:
        # Whole words; "embroider" and "engrav" are stems on purpose ("landscape" is no cap).
        return any(
            re.search(rf"\b{w}" + ("" if w in ("embroider", "engrav") else r"(?:s|es)?\b"), low)
            for w in words
        )

    for app in applications:
        low = app.lower()
        if has(low, "cap", "hat", "beanie", "patch", "embroider"):
            out.append("embroidery")
        elif has(low, "engrav", "panel"):
            out.append("laser engraving")
        elif has(low, "tumbler", "mug", "sticker", "sign"):
            out.append("uv print")
        elif has(low, "tee", "shirt", "hoodie", "back", "front", "sleeve"):
            out.append("dtf")
    return list(dict.fromkeys(out))
