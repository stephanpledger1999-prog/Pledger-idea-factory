"""Edit part of an artwork (ADR 0026).

A person paints or lassoes an area; the selection is a mask the size of the artwork
(white = change, black = keep). The image model gets the artwork and a copy with the
selected area highlighted, and an instruction to change only that area. What it returns
is never used as is: it is fitted to the artwork's size and composited onto the original
through the mask, so every pixel outside the selection is the original pixel. That is
checked after compositing and recorded on the version.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageFilter, ImageOps

MIN_SHARE = 0.0005  # at least 0.05% of the image selected
MAX_SHARE = 0.95  # leave something to keep; a whole-image change is a refine pass
MAX_TEXT = 600
HIGHLIGHT = (255, 0, 200)
FEATHER_PX = 2  # soften the inside edge of the selection only


def load_mask(path: Path, size: tuple[int, int]) -> Image.Image:
    """The selection as a binary L image the artwork's size (255 = change)."""
    with Image.open(path) as im:
        im.load()
        if im.size != size:
            raise ValueError(
                f"the selection is {im.size[0]}x{im.size[1]}; the artwork is "
                f"{size[0]}x{size[1]}. Select again on this version."
            )
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            # A painted overlay: whatever has paint (alpha) is selected.
            m = im.convert("RGBA").getchannel("A")
        else:
            m = im.convert("L")
    return m.point(lambda v: 255 if v >= 128 else 0)


def selection_share(mask: Image.Image) -> float:
    hist = mask.histogram()
    return hist[255] / max(1, mask.size[0] * mask.size[1])


def check_selection(mask: Image.Image) -> float:
    share = selection_share(mask)
    if share < MIN_SHARE:
        raise ValueError("select an area first: paint over or lasso the part to change")
    if share > MAX_SHARE:
        raise ValueError(
            "almost the whole image is selected; use Refine this version to change all of it"
        )
    return share


def bbox(mask: Image.Image) -> tuple[int, int, int, int] | None:
    return mask.getbbox()


def highlight(art: Path, mask: Image.Image, out_dir: Path) -> Path:
    """The artwork with the selected area tinted and outlined, for the model to see."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(art) as im:
        base = im.convert("RGBA")
    flat = Image.new("RGBA", base.size, (128, 128, 128, 255))
    flat.alpha_composite(base)
    tint = Image.new("RGBA", base.size, (*HIGHLIGHT, 0))
    tint.putalpha(mask.point(lambda v: 110 if v else 0))
    flat.alpha_composite(tint)
    edge = mask.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(5))
    line = Image.new("RGBA", base.size, (*HIGHLIGHT, 255))
    flat.paste(line, (0, 0), edge)
    path = out_dir / f"selection-{uuid.uuid4().hex}.png"
    flat.convert("RGB").save(path)
    return path


def compile_area_instruction(
    change: str, keep: str = "", avoid: str = "", exclusions: str = "", restyle: str = ""
) -> str:
    """Image 1 is the artwork, image 2 the same artwork with the selection highlighted.
    `restyle` (Visual Style Studio, ADR 0034) re-renders the selected element in a new
    artistic treatment."""
    change = change.strip()
    restyle = restyle.strip()
    if not change and not restyle:
        raise ValueError("say what should change in the selected area")
    lines = [
        "Image 1 is an artwork. Image 2 is the same artwork with one area highlighted in "
        "magenta with a magenta outline. Edit image 1 inside that area only.",
    ]
    if restyle:
        lines.append(f"RESTYLE the highlighted area: {restyle}")
    if change:
        lines.append(f"CHANGE in the highlighted area: {change}.")
    lines += [
        "Everything outside the highlighted area must stay exactly as it is in image 1: "
        "same drawing, same position, same size, same colours. Do not move, redraw, crop "
        "or reframe anything.",
    ]
    if keep.strip():
        lines.append(f"KEEP exactly as they are: {keep.strip()}.")
    avoid_parts = [x.strip() for x in (avoid, exclusions) if x and x.strip()]
    if avoid_parts:
        lines.append("AVOID: " + "; ".join(avoid_parts) + ".")
    lines.append(
        "Return the whole artwork at the same framing as image 1, with no magenta highlight "
        "or outline anywhere, and nothing else in the image."
    )
    return "\n".join(lines)


def _fit(gen: Image.Image, size: tuple[int, int]) -> tuple[Image.Image, str]:
    """Scale the model's image to the artwork's size (cover, then centre crop)."""
    if gen.size == size:
        return gen, "same size"
    w, h = size
    scale = max(w / gen.size[0], h / gen.size[1])
    nw, nh = max(w, round(gen.size[0] * scale)), max(h, round(gen.size[1] * scale))
    big = gen.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - w) // 2, (nh - h) // 2
    note = f"model returned {gen.size[0]}x{gen.size[1]}; scaled to {w}x{h}"
    if (nw, nh) != (w, h):
        note += " and centre-cropped"
    return big.crop((left, top, left + w, top + h)), note


def composite(
    original: Path, generated: Path, mask: Image.Image, out_dir: Path, *, knock_out_bg: bool
) -> tuple[Path, dict[str, Any]]:
    """Put the model's pixels inside the selection onto the original; keep the rest.

    The alpha used is the selection softened only inward, so pixels outside it are taken
    from the original unchanged. Returns the file and checks, including a pixel-for-pixel
    comparison of everything outside the selection."""
    from idea_factory.knowledge.colorways import knock_out

    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(original) as im:
        orig = im.convert("RGBA")
    steps: list[dict[str, Any]] = []
    gen_path = generated
    if knock_out_bg:
        gen_path, removal = knock_out(generated, out_dir)
        steps.append({"op": "remove_background", **removal})
    with Image.open(gen_path) as im:
        gen = im.convert("RGBA")
    if gen_path != generated:
        gen_path.unlink(missing_ok=True)
    gen, fit_note = _fit(gen, orig.size)
    steps.append({"op": "fit", "detail": fit_note})
    soft = mask.filter(ImageFilter.GaussianBlur(FEATHER_PX)) if FEATHER_PX else mask
    alpha = ImageChops.multiply(soft, mask)  # never above zero outside the selection
    # Blend in premultiplied alpha so a soft edge over transparent pixels does not pick up
    # their hidden colour (no dark fringes), then take every pixel outside the selection
    # straight from the original (the premultiplied round trip is not exact).
    blended = Image.composite(gen.convert("RGBa"), orig.convert("RGBa"), alpha).convert("RGBA")
    out = Image.composite(blended, orig, mask)
    steps.append({"op": "composite", "feather_px": FEATHER_PX})
    outside = ImageOps.invert(mask)
    diff = ImageChops.difference(out, orig)
    changed_outside = 0
    for band in diff.split():
        hit = ImageChops.multiply(band.point(lambda v: 255 if v else 0), outside)
        changed_outside = max(changed_outside, hit.histogram()[255])
    inside = ImageChops.multiply(
        ImageChops.difference(out, orig).convert("L").point(lambda v: 255 if v > 8 else 0), mask
    )
    changed_inside = inside.histogram()[255] / max(1, mask.histogram()[255])
    path = out_dir / f"area-edit-{uuid.uuid4().hex}.png"
    out.save(path)
    checks = {
        "local_steps": steps,
        "selection_share": round(selection_share(mask), 4),
        "outside_unchanged": changed_outside == 0,
        "outside_changed_pixels": changed_outside,
        "inside_changed_share": round(changed_inside, 3),
    }
    return path, checks


def has_transparency(path: Path) -> bool:
    with Image.open(path) as im:
        if im.mode not in ("RGBA", "LA", "P"):
            return False
        a = im.convert("RGBA").getchannel("A")
    low = a.getextrema()[0]
    return isinstance(low, (int, float)) and low < 250
