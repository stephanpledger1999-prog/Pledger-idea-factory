"""Colorways: versions of one master artwork for different garments and inks (ADR 0019).

Every version is made locally from the untouched master and stored as its own artwork,
a child of the master with relation `colorway`, so it shows in the library, can be rated,
adapted to products and cleared on its own. IP basis and references are inherited; a
version is never more cleared than a fresh artwork (fan art stays exploration only).

Kinds:
- bw: black and white (greyscale with full contrast), background kept
- one_color_black: a single black ink on transparent, for light garments
- one_color_white: a single white ink on transparent, for black and dark garments
- dark_tee: full colour, background removed, near-black linework lifted to white so it
  does not vanish into a black shirt
- inverted: colours inverted
- duotone: two inks (default charcoal and metallic gold, the house palette)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps

from idea_factory.knowledge.adaptation import remove_background

KINDS: dict[str, str] = {
    "bw": "black and white",
    "one_color_black": "one colour, black ink (light garments)",
    "one_color_white": "one colour, white ink (black and dark garments)",
    "dark_tee": "full colour for dark garments (linework lifted to white)",
    "inverted": "inverted colours",
    "duotone": "two inks",
}
DEFAULT_KINDS = ("bw", "one_color_white", "one_color_black", "dark_tee")
DUOTONE = ("#2b2b2b", "#c9a24b")
DARK_LINE = 60  # luminance below this counts as black linework


def _hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _background_luminance(rgba: Image.Image) -> int | None:
    """Luminance of the corners if they agree and are opaque; None for cut-outs."""
    w, h = rgba.size
    lum = rgba.convert("L")
    corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    alphas = [rgba.getpixel(c) for c in corners]
    if any(isinstance(a, tuple) and a[3] < 255 for a in alphas):
        return None
    values = [int(lum.getpixel(c)) for c in corners]  # type: ignore[arg-type]
    return round(sum(values) / 4) if max(values) - min(values) <= 40 else None


def ink_mask(rgba: Image.Image) -> tuple[Image.Image, str]:
    """How much ink each pixel needs (0-255): its contrast with the background.

    On a light background the dark parts are the design; on a dark background the light
    parts are. Cut-outs (already transparent) use their darkness and their own alpha."""
    lum = rgba.convert("L")
    bg = _background_luminance(rgba)
    if bg is None or bg >= 128:
        ink = ImageOps.invert(lum)  # dark = ink
        basis = "dark parts on a light or transparent background"
    else:
        ink = lum  # light = ink
        basis = "light parts on a dark background"
    ink = ImageOps.autocontrast(ink, cutoff=1)
    ink = ink.point(lambda v: 0 if v < 24 else v)  # paper texture is not ink
    return ImageChops.multiply(ink, rgba.getchannel("A")), basis


def make(
    master: Path, kind: str, out_dir: Path, colors: tuple[str, str] = DUOTONE
) -> tuple[Path, dict[str, Any]]:
    if kind not in KINDS:
        raise ValueError(f"unknown version {kind!r}; known: {', '.join(KINDS)}")
    with Image.open(master) as src:
        rgba = src.convert("RGBA")
    alpha = rgba.getchannel("A")
    op: dict[str, Any] = {"op": "colorway", "kind": kind, "label": KINDS[kind]}
    if kind == "bw":
        out = ImageOps.autocontrast(rgba.convert("L"), cutoff=1).convert("RGBA")
        out.putalpha(alpha)
    elif kind in ("one_color_black", "one_color_white"):
        mask, basis = ink_mask(rgba)
        ink = (0, 0, 0, 255) if kind == "one_color_black" else (255, 255, 255, 255)
        out = Image.new("RGBA", rgba.size, ink)
        out.putalpha(mask)
        op |= {"ink_from": basis, "note": "soft edges kept; a screen printer may halftone them"}
    elif kind == "dark_tee":
        cut, removal = remove_background(rgba)
        lum = cut.convert("L")
        dark = lum.point(lambda v: 255 if v < DARK_LINE else 0)
        light = Image.new("RGBA", cut.size, (240, 240, 240, 255))
        out = Image.composite(light, cut, dark)
        out.putalpha(cut.getchannel("A"))
        op |= {"background": removal, "lifted_below_luminance": DARK_LINE}
    elif kind == "inverted":
        out = ImageOps.invert(rgba.convert("RGB")).convert("RGBA")
        out.putalpha(alpha)
    else:  # duotone
        dark_c, light_c = (_hex_rgb(c) for c in colors)
        gray = ImageOps.autocontrast(rgba.convert("L"), cutoff=1)
        out = ImageOps.colorize(gray, black=dark_c, white=light_c).convert("RGBA")
        out.putalpha(alpha)
        op |= {"inks": list(colors)}
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{master.stem[:16]}-{kind}.png"
    out.save(target, "PNG", optimize=True)
    return target, op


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
                  ip_references, product_applications, universe_id, brand_id
           FROM artwork WHERE id = %s""",
        (parent_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no artwork {parent_id}")
    (biz, title, desc, mode, style, subject, mood, ip, refs, apps, universe, brand) = row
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
    )
    return record_artwork(conn, root, stored, art)
