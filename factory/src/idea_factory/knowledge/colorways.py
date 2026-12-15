"""Colorways: versions of one master artwork for different garments and inks (ADR 0019).

Every version is made locally from the untouched master and stored as its own artwork,
a child of the master with relation `colorway`, so it shows in the library, can be rated,
adapted to products and cleared on its own. IP basis and references are inherited; a
version is never more cleared than a fresh artwork (fan art stays exploration only).

Kinds (every one is tee-ready: transparent outside the art):
- bw: black and white (greyscale with full contrast), background removed
- one_color_black: a single black ink, for light garments
- one_color_white: a single white ink, for black and dark garments
- dark_tee: white ink for the linework and tone (as one_color_white) plus the master's
  saturated accent colours kept as they are, for black and dark garments
- inverted: colours inverted, background removed
- duotone: two inks (default charcoal and metallic gold, the house palette), background
  removed
- cutout: the artwork in full colour, unchanged, with only the background removed (for art
  that came back on a solid background but has to print on a garment)

Ink edges for the one-colour and dark-tee versions: `dither` (default) turns partial ink
into a fine dot pattern so the film is a true single ink and tones survive; `threshold`
snaps to solid or nothing; `soft` keeps the partial alpha for on-screen use.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps, ImageStat

from idea_factory.knowledge.adaptation import remove_background

KINDS: dict[str, str] = {
    "bw": "black and white",
    "one_color_black": "one colour, black ink (light garments)",
    "one_color_white": "one colour, white ink (black and dark garments)",
    "dark_tee": "white ink plus accent colours, for black and dark garments",
    "inverted": "inverted colours",
    "duotone": "two inks",
    "cutout": "full colour, background removed",
}
DEFAULT_KINDS = ("bw", "one_color_white", "one_color_black", "dark_tee")
DUOTONE = ("#2b2b2b", "#c9a24b")
EDGES = ("dither", "threshold", "soft")
ACCENT_SATURATION = 100  # HSV saturation from which a colour counts as an accent
ACCENT_VALUE = 60  # and bright enough to read on a dark shirt


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _border(im: Image.Image) -> Image.Image:
    """The image's outer frame (about 2% of the size), as one strip."""
    w, h = im.size
    t = max(1, min(w, h) // 50)
    strips = [
        im.crop((0, 0, w, t)),
        im.crop((0, h - t, w, h)),
        im.crop((0, 0, t, h)).rotate(90, expand=True),
        im.crop((w - t, 0, w, h)).rotate(90, expand=True),
    ]
    out = Image.new(im.mode, (sum(s.width for s in strips), t))
    x = 0
    for s in strips:
        out.paste(s, (x, 0))
        x += s.width
    return out


def _background_luminance(rgba: Image.Image) -> int | None:
    """Median luminance of the outer frame; None for cut-outs (a transparent frame).

    The median of the whole frame, not four corner pixels: dark masters often have a
    vignette, grain or lettering near a corner, and a wrong light/dark call turns the
    background into ink."""
    frame = _border(rgba)
    if frame.getchannel("A").getextrema()[0] < 255:  # type: ignore[operator]
        return None
    hist = frame.convert("L").histogram()
    half, seen = sum(hist) / 2, 0
    for value, count in enumerate(hist):
        seen += count
        if seen >= half:
            return value
    return 255


def ink_mask(rgba: Image.Image) -> tuple[Image.Image, str]:
    """How much ink each pixel needs (0-255): its contrast with the background.

    On a light background the dark parts are the design; on a dark background the light
    parts are. Cut-outs (already transparent) use their darkness and their own alpha."""
    alpha = rgba.getchannel("A")
    bg = _background_luminance(rgba)
    if bg is None:
        # Cut-out: hidden RGB under transparent pixels means nothing. Judge the art by its
        # visible pixels: mostly light art (for example white linework) inks its light
        # parts, mostly dark art its dark parts.
        seen = alpha.point(lambda a: 255 if a >= 128 else 0)
        light_art = seen.getbbox() is not None and (
            ImageStat.Stat(rgba.convert("L"), mask=seen).mean[0] >= 128
        )
    else:
        light_art = bg < 128
    if light_art:
        # Transparent pixels composite to black: no ink there.
        flat = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        flat.alpha_composite(rgba)
        ink = flat.convert("L")  # light = ink
        basis = "light parts on a dark or transparent background"
    else:
        flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        flat.alpha_composite(rgba)
        ink = ImageOps.invert(flat.convert("L"))  # dark = ink
        basis = "dark parts on a light or transparent background"
    ink = ImageOps.autocontrast(ink, cutoff=1)
    ink = ink.point(lambda v: 0 if v < 24 else v)  # paper texture is not ink
    return ImageChops.multiply(ink, alpha), basis


SOLID_INK = 217  # ink at or above ~85% prints solid (paper tone is not shading)
NO_INK = 26  # ink at or below ~10% prints nothing
DOTS_PER_WIDTH = 400  # dot cell: about 3 px on a 1254 px master, which a screen can hold


def _edges(mask: Image.Image, edges: str) -> Image.Image:
    if edges == "soft":
        return mask
    if edges == "threshold":
        return mask.point(lambda v: 255 if v >= 128 else 0)
    # Dither only real mid-tones, and in cells big enough to print: near-solid ink snaps
    # to solid, near-empty to nothing, the rest becomes dots of `cell` pixels.
    snapped = mask.point(lambda v: 255 if v >= SOLID_INK else (0 if v <= NO_INK else v))
    cell = max(1, round(mask.width / DOTS_PER_WIDTH))
    small = snapped.resize(
        (max(1, mask.width // cell), max(1, mask.height // cell)), Image.Resampling.BOX
    )
    dots = small.convert("1").convert("L").resize(mask.size, Image.Resampling.NEAREST)
    solid = snapped.point(lambda v: 255 if v == 255 else 0)
    keep = snapped.point(lambda v: 0 if v in (0, 255) else 255)
    return ImageChops.lighter(solid, ImageChops.multiply(dots, keep))


def knock_out(path: Path, out_dir: Path) -> tuple[Path, dict[str, Any]]:
    """A copy of `path` with its background made transparent (for redraws, which come
    back on a solid background)."""
    with Image.open(path) as src:
        rgba = src.convert("RGBA")
    alpha, removal = _art_alpha(rgba)
    rgba.putalpha(ImageChops.multiply(alpha, rgba.getchannel("A")))
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{path.stem[:16]}-cut-{uuid.uuid4().hex[:12]}.png"
    rgba.save(target, "PNG", optimize=True)
    return target, removal


def _art_alpha(rgba: Image.Image) -> tuple[Image.Image, dict[str, Any]]:
    """Alpha that is opaque on the art and transparent on the background."""
    cut, removal = remove_background(rgba)
    lowest_alpha = rgba.getchannel("A").getextrema()[0]
    if removal.get("applied") or (isinstance(lowest_alpha, int) and lowest_alpha < 255):
        return cut.getchannel("A"), removal
    # Busy or textured background: fall back to where there is ink at all.
    mask, _ = ink_mask(rgba)
    return mask.point(lambda v: 255 if v >= 48 else 0), removal | {
        "fallback": "alpha from ink contrast; light areas inside the art may drop out"
    }


def _accents(rgba: Image.Image) -> Image.Image:
    """255 where the master has a saturated, reasonably bright colour."""
    _h, sat, val = rgba.convert("RGB").convert("HSV").split()
    s_ok = sat.point(lambda v: 255 if v >= ACCENT_SATURATION else 0)
    v_ok = val.point(lambda v: 255 if v >= ACCENT_VALUE else 0)
    return ImageChops.multiply(s_ok, v_ok)


def make(
    master: Path,
    kind: str,
    out_dir: Path,
    colors: tuple[str, str] = DUOTONE,
    edges: str = "dither",
) -> tuple[Path, dict[str, Any]]:
    if kind not in KINDS:
        raise ValueError(f"unknown version {kind!r}; known: {', '.join(KINDS)}")
    if edges not in EDGES:
        raise ValueError(f"unknown edges {edges!r}; known: {', '.join(EDGES)}")
    with Image.open(master) as src:
        rgba = src.convert("RGBA")
    op: dict[str, Any] = {"op": "colorway", "kind": kind, "label": KINDS[kind]}
    if kind in ("one_color_black", "one_color_white", "dark_tee"):
        mask, basis = ink_mask(rgba)
        white = kind != "one_color_black"
        ink = (255, 255, 255, 255) if white else (0, 0, 0, 255)
        out = Image.new("RGBA", rgba.size, ink)
        alpha = _edges(mask, edges)
        op |= {"ink_from": basis, "edges": edges}
        if kind == "dark_tee":
            accent = ImageChops.multiply(_accents(rgba), rgba.getchannel("A"))
            out = Image.composite(rgba, out, accent)
            alpha = ImageChops.lighter(alpha, accent)
            op |= {"accents": f"saturation >= {ACCENT_SATURATION}, value >= {ACCENT_VALUE}"}
        out.putalpha(alpha)
    elif kind == "cutout":
        # Full colour: only a plain, edge-connected background is removed, never pixels
        # guessed from ink contrast (that would eat light or dark details inside the art).
        out, removal = remove_background(rgba)
        op |= {"background": removal}
    else:
        alpha, removal = _art_alpha(rgba)
        op |= {"background": removal}
        if kind == "bw":
            out = ImageOps.autocontrast(rgba.convert("L"), cutoff=1).convert("RGBA")
        elif kind == "inverted":
            out = ImageOps.invert(rgba.convert("RGB")).convert("RGBA")
        else:  # duotone
            dark_c, light_c = (_hex_rgb(c) for c in colors)
            gray = ImageOps.autocontrast(rgba.convert("L"), cutoff=1)
            out = ImageOps.colorize(gray, black=dark_c, white=light_c).convert("RGBA")
            op |= {"inks": list(colors)}
        out.putalpha(alpha)
    out_dir.mkdir(parents=True, exist_ok=True)
    # A unique name: two runs with different inks must never share a temporary file.
    target = out_dir / f"{master.stem[:16]}-{kind}-{uuid.uuid4().hex[:12]}.png"
    out.save(target, "PNG", optimize=True)
    return target, op


def safe_name(title: str, limit: int = 40) -> str:
    """A file name part from a title: no separators, no '..', nothing outside a folder."""
    cleaned = re.sub(r"[^A-Za-z0-9 _-]+", "_", title).strip(" ._")[:limit]
    return cleaned or "artwork"


def preview(version: Path, out: Path) -> Path:
    """The version on a black and on a white garment swatch, side by side (for review)."""
    with Image.open(version) as v:
        art = v.convert("RGBA")
    w, h = art.size
    pad = max(8, w // 20)
    sheet = Image.new("RGB", (2 * w + 3 * pad, h + 2 * pad), (128, 128, 128))
    for n, colour in enumerate(((17, 17, 17), (245, 245, 245))):
        swatch = Image.new("RGBA", (w, h), (*colour, 255))
        swatch.alpha_composite(art)
        sheet.paste(swatch.convert("RGB"), (pad + n * (w + pad), pad))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG", optimize=True)
    return out


def record_version(
    conn: Any,
    root: Path,
    parent_id: Any,
    file: Path,
    op: dict[str, Any],
    *,
    created_by: str,
    provider: str = "local",
    prompt: str | None = None,
    operation_id: Any = None,
    model: str | None = None,
) -> Any:
    """Store a version as a child artwork of `parent_id`, inheriting its IP and context."""
    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
    from idea_factory.knowledge.assets import store_file

    row = conn.execute(
        """SELECT business_id, title, description, mode, style, subject, mood, ip_basis,
                  ip_references, product_applications, universe_id, brand_id,
                  commercial_status
           FROM artwork WHERE id = %s""",
        (parent_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no artwork {parent_id}")
    (biz, title, desc, mode, style, subject, mood, ip, refs, apps, universe, brand, status) = row
    label = op.get("label") or op.get("kind", "version")
    stored = store_file(root, file)
    art = ArtworkInput(
        business_id=biz,
        title=f"{title} ({label})",
        description=f"{label} version of {title}. {desc}",
        mode=mode,
        style=style,
        subject=subject,
        mood=mood,
        prompt=prompt or f"derived locally from the master: {op.get('kind')}",
        brief={"colorway": op, "prompt_version": "colorway-v1"},
        provider=provider,
        model=model,
        ip_basis=ip,
        ip_references=refs or [],
        product_applications=apps or [],
        tags={"category": [f"colorway: {op.get('kind')}"]},
        parent_artwork_id=parent_id,
        relation_to_parent="colorway",
        universe_id=universe,
        brand_id=brand,
        created_by=created_by,
        operation_id=operation_id,
        license_terms="Derived from the parent artwork; the parent's terms apply.",
        # The parent's status carries over (a blocked master gives blocked versions); a
        # clearance never does: a version of cleared art starts back at review.
        commercial_status=None if status == "cleared" else status,
    )
    return record_artwork(conn, root, stored, art)
