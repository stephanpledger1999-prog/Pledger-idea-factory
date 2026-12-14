"""Brand print layouts (ADR 0037): the art and the brand's original mark as separate layers.

The mark (wordmark or emblem) is never redrawn by a model: its official file is placed as its
own image layer, scaled only. The flattened print file is transparent with no garment or
mockup pixels. Every layout carries checks a person can read: the mark's source hash, that
the mark's pixels in the print file are exactly the scaled original, the print resolution at
common widths, and the sizes of each layer.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

MAX_SIDE = 6000
PRINT_WIDTH_IN = 12.0  # an oversized tee's front print width
MIN_PPI = 150  # below this a print file is flagged (not refused)


@dataclass(frozen=True)
class Placed:
    left: int
    top: int
    width: int  # natural pixel size of the source image
    height: int
    scale: float

    @property
    def shown(self) -> tuple[int, int]:
        return round(self.width * self.scale), round(self.height * self.scale)


def _scaled(im: Image.Image, scale: float) -> Image.Image:
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    return im if (w, h) == im.size else im.resize((w, h), Image.Resampling.LANCZOS)


def front(
    art: Image.Image, mark: Image.Image, *, mark_share: float = 0.9, gap: float = 0.02
) -> tuple[Image.Image, Placed, Placed]:
    """The art on top and the mark centred below it (the first tee's layout)."""
    art, mark = art.convert("RGBA"), mark.convert("RGBA")
    w = min(art.width, MAX_SIDE)
    for _ in range(4):  # shrink until the whole composition fits MAX_SIDE both ways
        a_scale = w / art.width
        a_size = (w, round(art.height * a_scale))
        m_scale = min(1.0, (w * mark_share) / mark.width)  # never enlarge the mark
        m_size = (round(mark.width * m_scale), round(mark.height * m_scale))
        gap_px = round(w * gap)
        h = a_size[1] + gap_px + m_size[1]
        if h <= MAX_SIDE:
            break
        w = max(8, int(w * MAX_SIDE / h))
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    a = Placed(0, 0, art.width, art.height, a_scale)
    m = Placed((w - m_size[0]) // 2, a_size[1] + gap_px, mark.width, mark.height, m_scale)
    canvas.alpha_composite(_scaled(art, a_scale), (a.left, a.top))
    canvas.alpha_composite(_scaled(mark, m_scale), (m.left, m.top))
    return canvas, a, m


def back(mark: Image.Image, *, width: int | None = None) -> tuple[Image.Image, Placed]:
    """The mark alone, small and high on the back: the print file is just the mark."""
    mark = mark.convert("RGBA")
    scale = min(1.0, (width or mark.width) / mark.width, MAX_SIDE / max(mark.size))
    m = Placed(0, 0, mark.width, mark.height, scale)
    canvas = Image.new("RGBA", m.shown, (0, 0, 0, 0))
    canvas.alpha_composite(_scaled(mark, scale), (0, 0))
    return canvas, m


def mark_unchanged(flat: Image.Image, mark: Image.Image, at: Placed) -> dict[str, Any]:
    """Every fully opaque pixel of the scaled mark is exactly the same in the print file."""
    from PIL import ImageChops

    ref = _scaled(mark.convert("RGBA"), at.scale)
    region = flat.crop((at.left, at.top, at.left + ref.width, at.top + ref.height))
    opaque = ref.getchannel("A").point(lambda a: 255 if a == 255 else 0)
    diff = ImageChops.difference(ref, region).convert("RGB")
    bands = diff.split()
    worst = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    alpha_diff = ImageChops.difference(ref.getchannel("A"), region.getchannel("A"))
    worst = ImageChops.lighter(worst, alpha_diff)
    hit = ImageChops.multiply(worst.point(lambda v: 255 if v else 0), opaque)
    changed = sum(hit.histogram()[1:])
    n = sum(opaque.histogram()[255:])
    return {"opaque_pixels": n, "changed_pixels": changed, "unchanged": changed == 0}


def checks(
    flat: Image.Image, mark_path: Path, mark: Image.Image, at: Placed, side: str
) -> dict[str, Any]:
    ppi = flat.width / PRINT_WIDTH_IN
    out = {
        "side": side,
        "mark_source_sha256": hashlib.sha256(mark_path.read_bytes()).hexdigest(),
        "mark_redrawn": False,
        "mark_pixels": mark_unchanged(flat, mark, at),
        "size_px": list(flat.size),
        # Shirt shows through where the print file is clear; an opaque rectangle would print
        # its own background.
        "transparent_share": round(
            flat.getchannel("A").histogram()[0] / (flat.width * flat.height), 3
        ),
        "ppi_at_12in": round(ppi),
        "print_note": (
            f"{round(ppi)} ppi at {PRINT_WIDTH_IN:g} in wide: below {MIN_PPI}, treat it as a "
            "layout proof and upscale or redraw the art for production."
            if ppi < MIN_PPI
            else f"{round(ppi)} ppi at {PRINT_WIDTH_IN:g} in wide."
        ),
        "semi_transparent_share": _semi(flat),
    }
    return out


def _semi(im: Image.Image) -> float:
    """Share of visible pixels that are partly transparent (soft glows print poorly)."""
    hist = im.getchannel("A").histogram()
    visible = sum(hist[1:])
    return round(sum(hist[1:255]) / visible, 3) if visible else 0.0


def fabric_image(
    asset_id: str, artwork_id: str | None, p: Placed, *, name: str, locked: bool, layer_id: str
) -> dict[str, Any]:
    """One Fabric.js image layer as the Studio's layer editor saves it (ADR 0028)."""
    return {
        "type": "Image",
        "version": "7.4.0",
        "originX": "left",
        "originY": "top",
        "left": p.left,
        "top": p.top,
        "width": p.width,
        "height": p.height,
        "scaleX": p.scale,
        "scaleY": p.scale,
        "angle": 0,
        "flipX": False,
        "flipY": False,
        "opacity": 1,
        "visible": True,
        "src": f"asset:{asset_id}",
        "crossOrigin": "anonymous",
        "layerId": layer_id,
        "layerName": name,
        "layerSource": "artwork",
        "layerArt": artwork_id or "",
        "layerLocked": locked,
        "lockRatio": True,
    }
