"""Creative Studio workspace: instructions, model capabilities, palette checks and product
layouts (ADR 0025).

Everything here is deterministic and makes no model call:

- `compile_instruction` turns the Studio's controls (subject, composition, palette,
  typography, texture, format, Keep / Change / Avoid) and the design's references (each with
  a role and a strength) into the one instruction the image model receives. The Studio
  shows it before anything is generated, and the pass stores it exactly as shown.
- `CAPABILITIES` says, per image backend, which controls the backend takes directly (an
  attached image, one call per output), which the factory applies locally after the image
  comes back (exact palette, transparent background), and which can only be written into
  the instruction for the model to follow (most of them, for Codex).
- `palette_check` / `snap_to_palette` measure or force the colours of a version.
- `PRODUCTS` and `render_layout` place a version on a tee back, hat front or tumbler wrap,
  and `equipment_options` matches each product against the person's equipment (planned
  machines included) with every number labelled by its evidence.
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

ROLES = ("composition", "subject", "palette", "typography", "style")
ROLE_USE = {
    "composition": "its composition and layout only (where things sit, their scale and "
    "balance), not its subject, colours or lettering",
    "subject": "its subject only (what is depicted), not its layout, colours or style",
    "palette": "its colour palette only, not its subject or layout",
    "typography": "its lettering style only (letterforms, weight, treatment), not its words",
    "style": "its rendering style only (line, shading, texture, technique), not its subject",
}
ACTIONS = ("generate", "refine", "variation")
ASPECTS = ("keep", "1:1", "4:5", "3:4", "2:3", "16:9")
BACKGROUNDS = ("keep", "transparent", "black", "white")
VARIATION_ANGLES = (
    "a bolder, heavier treatment",
    "a cleaner, more minimal treatment",
    "a rougher, more textured treatment",
    "a different arrangement of the same elements",
)
# Design variants of one master (ADR 0036): the same design in the same visual language,
# changed along one axis. key -> (label, what it changes, what it keeps).
VARIANTS: dict[str, tuple[str, str, str]] = {
    "alt_composition": (
        "Alternate composition",
        "rebuild the layout along a different structure (for example circular emblem with "
        "ring text, crest with a banner, stacked poster, or tall back print with a headline "
        "across the shoulders)",
        "the subject, illustration style, line quality, ink colours, texture and the exact words",
    ),
    "alt_typography": (
        "Alternate typography",
        "only the lettering treatment (for example blackletter instead of stencil, arched "
        "instead of stacked, condensed uppercase instead of serif)",
        "the illustration, the layout, the ink colours and the exact words, spelled the same",
    ),
    "type_heavy": (
        "Typography-led",
        "make the words the hero, set large and bold; the illustration becomes a smaller "
        "supporting emblem, frame or texture inside or behind the lettering",
        "the same words, illustration style, ink colours and texture",
    ),
    "illustration_heavy": (
        "Illustration-led",
        "make the illustration the hero, larger and more detailed; the words become one small "
        "supporting line or ring",
        "the same subject, words, illustration style, ink colours and texture",
    ),
    "distressed": (
        "Distressed",
        "add a worn screen-print surface: cracked ink, missing-ink specks and grain through "
        "the image and the lettering, every word still legible",
        "the design, layout, words and ink colours",
    ),
    "clean": (
        "Clean",
        "remove all distress, grain and worn texture: crisp solid ink edges",
        "the design, layout, words and ink colours",
    ),
}
TEXT_FIELDS = ("subject", "composition", "palette", "typography", "texture")
MAX_TEXT = 600
MAX_RESTYLE = 1200  # a Visual Style Studio treatment (ADR 0034)


def strength_words(strength: int) -> str:
    """How strongly to follow a reference, in words a model follows better than numbers."""
    if strength <= 25:
        return "as a light hint"
    if strength <= 50:
        return "loosely"
    if strength <= 75:
        return "clearly"
    return "closely"


HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_controls(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise the controls a pass stores: trimmed text, known format values, palette
    colours as lowercase hex."""
    out: dict[str, Any] = {}
    for k in (*TEXT_FIELDS, "keep", "change", "avoid"):
        v = str(raw.get(k) or "").strip()
        out[k] = v[:MAX_TEXT]
    hexes = [str(h).strip().lower() for h in raw.get("palette_hex") or []]
    bad = [h for h in hexes if not HEX.match(h)]
    if bad:
        raise ValueError(f"palette colours must be #rrggbb: {', '.join(bad)}")
    out["palette_hex"] = list(dict.fromkeys(hexes))[:8]
    out["enforce_palette"] = bool(raw.get("enforce_palette")) and bool(out["palette_hex"])
    aspect = str(raw.get("aspect") or "keep")
    background = str(raw.get("background") or "keep")
    if aspect not in ASPECTS:
        raise ValueError(f"aspect must be one of {', '.join(ASPECTS)}")
    if background not in BACKGROUNDS:
        raise ValueError(f"background must be one of {', '.join(BACKGROUNDS)}")
    out["aspect"] = aspect
    out["background"] = background
    variant = str(raw.get("variant") or "").strip()
    if variant and variant not in VARIANTS:
        raise ValueError(f"variant must be one of {', '.join(VARIANTS)}")
    if variant:
        out["variant"] = variant
    restyle = str(raw.get("restyle") or "").strip()
    if restyle:
        out["restyle"] = restyle[:MAX_RESTYLE]
        out["restyle_label"] = str(raw.get("restyle_label") or "").strip()[:200]
    return out


# ---- what each image backend takes directly -----------------------------------------------

DIRECT, LOCAL, PROMPT, UNSUPPORTED = "direct", "local", "prompt", "unsupported"

CONTROL_LABELS = {
    "starting_version": "Starting version",
    "references": "Reference images",
    "reference_roles": "Reference roles and strengths",
    "subject": "Subject",
    "composition": "Composition",
    "palette": "Palette (described)",
    "palette_exact": "Palette (exact colours)",
    "typography": "Typography",
    "texture": "Texture",
    "aspect": "Format: aspect ratio",
    "background": "Format: transparent background",
    "keep_change_avoid": "Keep / Change / Avoid",
    "count": "Number of outputs",
    "seed": "Seed (repeatable result)",
    "selection": "Selected area (mask)",
    "outside_selection": "Pixels outside the selection",
    "lettering": "New lettering inside the area",
}

# How an area edit is carried out on each backend (ADR 0026).
AREA_CONTROLS: dict[str, dict[str, tuple[str, str]]] = {
    "codex_cli": {
        "starting_version": (DIRECT, "attached as image 1"),
        "selection": (
            LOCAL,
            "Codex takes no mask: it sees the area highlighted in image 2, and its result "
            "is composited through your mask here",
        ),
        "outside_selection": (
            LOCAL,
            "copied from the original after the edit, so they cannot change; checked "
            "pixel for pixel",
        ),
        "keep_change_avoid": (PROMPT, "written into the instruction as rules"),
        "lettering": (PROMPT, "asked for; spelling and font are not guaranteed"),
        "seed": (UNSUPPORTED, "Codex has no seed; two runs never match exactly"),
    },
}


@dataclass(frozen=True)
class Backend:
    key: str
    label: str
    model: str
    controls: dict[str, tuple[str, str]] = field(default_factory=dict)


CAPABILITIES: dict[str, Backend] = {
    "codex_cli": Backend(
        "codex_cli",
        "Codex CLI on your ChatGPT plan",
        "gpt-image (Codex built-in)",
        {
            "starting_version": (DIRECT, "attached to the call as the first input image"),
            "references": (DIRECT, "attached to the call as further input images"),
            "reference_roles": (PROMPT, "the model is told what to take from each image"),
            "subject": (PROMPT, "written into the instruction"),
            "composition": (PROMPT, "written into the instruction"),
            "palette": (PROMPT, "written into the instruction; the result is measured"),
            "palette_exact": (
                LOCAL,
                "with 'Enforce exactly', every pixel is snapped to your colours after the "
                "image comes back; otherwise only measured",
            ),
            "typography": (PROMPT, "written into the instruction; lettering is not guaranteed"),
            "texture": (PROMPT, "written into the instruction"),
            "aspect": (PROMPT, "Codex exposes no size setting; asked for in the instruction"),
            "background": (
                LOCAL,
                "asked for in the instruction, then the background is removed locally",
            ),
            "keep_change_avoid": (PROMPT, "written into the instruction as rules"),
            "count": (DIRECT, "one image call per output"),
            "seed": (UNSUPPORTED, "Codex has no seed; two runs never match exactly"),
        },
    ),
}


def capabilities(backend: str, *, area: bool = False) -> dict[str, dict[str, str]]:
    b = CAPABILITIES.get(backend)
    if b is None:
        raise ValueError(f"no capability profile for backend {backend!r}")
    controls = AREA_CONTROLS[backend] if area else b.controls
    return {k: {"label": CONTROL_LABELS[k], "how": v[0], "note": v[1]} for k, v in controls.items()}


# ---- the instruction ---------------------------------------------------------------------


@dataclass(frozen=True)
class RefInput:
    role: str
    strength: int
    label: str = ""
    note: str = ""


def _hexes(colors: list[str]) -> str:
    return ", ".join(colors)


def compile_instruction(
    action: str,
    controls: dict[str, Any],
    refs: list[RefInput],
    *,
    brief: str = "",
    has_start: bool,
    variation: int | None = None,
    of: int = 1,
    exclusions: str = "",
) -> str:
    """The instruction for one image call. Image 1 is the starting version when there is
    one; references follow in order. Deterministic: the same inputs give the same text."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    c = controls
    lines: list[str] = []
    n = 1
    if has_start:
        if action == "refine" and c.get("restyle"):
            lines.append(
                "Image 1 is the current version of this artwork. Redraw it in a new artistic "
                "treatment. " + str(c["restyle"])
            )
        elif action == "refine":
            lines.append(
                "Image 1 is the current version of this artwork. Redraw it as a refined "
                "version: apply the changes below and keep everything else as it is."
            )
        elif action == "variation":
            lines.append(
                "Image 1 is the current version of this artwork. Make a variation of it: "
                "the same artwork, explored in a different direction within the rules below."
            )
            if c.get("restyle"):
                lines.append("Use this artistic treatment: " + str(c["restyle"]))
        else:
            lines.append("Image 1 is the source artwork this design starts from.")
        n = 2
    else:
        lines.append("Create a new original artwork from this brief.")
    if brief.strip():
        lines.append(f"Brief: {brief.strip()}")
    variant = VARIANTS.get(str(c.get("variant") or ""))
    if variant is not None and has_start:
        lines.append(
            f"Design variant ({variant[0]}): change {variant[1]}. Keep {variant[2]}, so it "
            "stays in the same visual language as image 1."
        )
    if variation is not None and variant is not None and has_start:
        # The variant says what changes and what stays; a generic angle would contradict it.
        lines.append(
            f"This is variation {variation} of {of}: a different take on the same variant, "
            "within what it keeps."
        )
    elif variation is not None:
        angle = VARIATION_ANGLES[(variation - 1) % len(VARIATION_ANGLES)]
        lines.append(f"This is variation {variation} of {of}: try {angle}.")

    if c.get("keep"):
        lines.append(f"KEEP exactly as they are: {c['keep']}.")
    if c.get("change"):
        lines.append(f"CHANGE: {c['change']}.")
    avoid = [x for x in (c.get("avoid"), exclusions.strip()) if x]
    if avoid:
        lines.append("AVOID: " + "; ".join(avoid) + ".")

    spec: list[str] = []
    for key, label in (
        ("subject", "Subject"),
        ("composition", "Composition"),
        ("typography", "Typography"),
        ("texture", "Texture"),
    ):
        if c.get(key):
            spec.append(f"{label}: {c[key]}.")
    palette = c.get("palette") or ""
    hexes = c.get("palette_hex") or []
    if hexes:
        only = f"Use only these colours: {_hexes(hexes)}"
        palette = f"{palette}. {only}" if palette else only
        palette += ", with no other colours, gradients or tints."
    if palette:
        spec.append(f"Palette: {palette.rstrip('.')}.")
    if c.get("aspect") and c["aspect"] != "keep":
        spec.append(f"Format: {c['aspect']} aspect ratio.")
    elif has_start:
        spec.append("Format: same aspect ratio as image 1.")
    bg = c.get("background", "keep")
    if bg == "transparent":
        spec.append(
            "Background: one flat plain colour that contrasts with the art, so it can be "
            "removed cleanly; no scenery, shadows or texture behind the design."
        )
    elif bg in ("black", "white"):
        spec.append(f"Background: solid {bg}.")
    lines += spec

    for i, r in enumerate(refs):
        what = ROLE_USE[r.role]
        extra = f" ({r.note})" if r.note else ""
        lines.append(
            f"Image {n + i} is a reference{extra}: follow it {strength_words(r.strength)} "
            f"({r.strength}%) for {what}. Do not copy anything else from it."
        )
    lines.append(
        "Make one finished image. Print-ready artwork, not a mockup: no product, garment, "
        "frame or scene around it."
    )
    return "\n".join(lines)


# ---- palette -------------------------------------------------------------------------------


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _nearest(px: tuple[int, int, int], pal: list[tuple[int, int, int]]) -> tuple[int, float]:
    best, dist = 0, float("inf")
    for i, p in enumerate(pal):
        d = math.dist(px, p)
        if d < dist:
            best, dist = i, d
    return best, dist


def palette_check(path: Path, colors: list[str], tolerance: float = 48.0) -> dict[str, Any]:
    """How much of the visible art is within `tolerance` (RGB distance) of the palette."""
    pal = [_rgb(h) for h in colors]
    with Image.open(path) as im:
        # Nearest-neighbour sampling: no blended colours that the image doesn't contain.
        small = im.convert("RGBA").resize((128, 128), Image.Resampling.NEAREST)
    visible: list[tuple[int, int, int]] = [
        (px[0], px[1], px[2])
        for px in small.get_flattened_data()
        if isinstance(px, tuple) and px[3] >= 128
    ]
    if not visible or not pal:
        return {"palette": colors, "share_in_palette": None, "off_palette": []}
    inside = 0
    off: dict[str, int] = {}
    for px in visible:
        _, d = _nearest(px, pal)
        if d <= tolerance:
            inside += 1
        else:
            key = "#{:02x}{:02x}{:02x}".format(*(v // 32 * 32 for v in px))
            off[key] = off.get(key, 0) + 1
    worst = sorted(off.items(), key=lambda kv: -kv[1])[:5]
    share = round(inside / len(visible), 3)
    return {
        "palette": colors,
        "share_in_palette": share,
        "passes": share >= 0.97,
        "off_palette": [{"hex": h, "share": round(n / len(visible), 3)} for h, n in worst],
    }


def snap_to_palette(path: Path, colors: list[str], out_dir: Path) -> Path:
    """Every visible pixel becomes its nearest palette colour; transparency is kept."""
    pal = [_rgb(h) for h in colors]
    with Image.open(path) as src:
        rgba = src.convert("RGBA")
    cache: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    data = []
    for px in rgba.get_flattened_data():
        assert isinstance(px, tuple)  # noqa: S101
        r, g, b, a = px[:4]
        key = (r, g, b)
        if key not in cache:
            cache[key] = pal[_nearest(key, pal)[0]]
        data.append((*cache[key], 255 if a >= 128 else 0))
    rgba.putdata(data)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{path.stem[:16]}-palette-{uuid.uuid4().hex[:12]}.png"
    rgba.save(target, "PNG", optimize=True)
    return target


# ---- products and layouts -----------------------------------------------------------------

DPI = 300


@dataclass(frozen=True)
class ProcessStep:
    does: str
    types: tuple[str, ...]
    # The step is the process itself (the print), so a machine of the right type must also
    # list this process; support steps (pressing, curing) go by type.
    specific: bool = False


@dataclass(frozen=True)
class ProcessInfo:
    key: str
    name: str
    steps: tuple[ProcessStep, ...]
    notes: tuple[str, ...] = ()


PROCESSES: dict[str, ProcessInfo] = {
    "dtf_transfer": ProcessInfo(
        "dtf_transfer",
        "DTF transfer",
        (
            ProcessStep(
                "Print mirrored on DTF film with a white underbase",
                ("flatbed_uv_printer", "dtf_printer"),
                specific=True,
            ),
            ProcessStep("Powder and cure the film", ("dtf_curing_oven",)),
            ProcessStep(
                "Press onto the item",
                ("auto_heat_press", "clamshell_heat_press", "swing_away_heat_press", "hat_press"),
            ),
        ),
        ("Temperatures, times and pressure come from the film and ink maker; test first.",),
    ),
    "dtg_printing": ProcessInfo(
        "dtg_printing",
        "Direct to garment",
        (
            ProcessStep(
                "Pretreat, then print on the garment tray",
                ("flatbed_uv_printer", "dtg_printer"),
                specific=True,
            ),
            ProcessStep(
                "Heat-cure the print",
                ("auto_heat_press", "clamshell_heat_press", "swing_away_heat_press"),
            ),
        ),
        ("Black garments need pretreatment and a white underbase.",),
    ),
    "uv_dtf_transfer": ProcessInfo(
        "uv_dtf_transfer",
        "UV DTF decal",
        (
            ProcessStep(
                "Print the decal on UV DTF A film",
                ("flatbed_uv_printer", "uv_dtf_printer"),
                specific=True,
            ),
            ProcessStep("Laminate with B film", ("uv_dtf_laminator",)),
        ),
        ("UV DTF decals are for hard surfaces; wash durability on fabric is not established.",),
    ),
    "uv_printing": ProcessInfo(
        "uv_printing",
        "UV printing (rotary)",
        (
            ProcessStep("Print around the item on the rotary", ("rotary_uv_printer",)),
            ProcessStep(
                "The rotary runs on the UV printer", ("flatbed_uv_printer",), specific=True
            ),
        ),
        ("UV ink is not for food-contact surfaces: keep the print away from the lip.",),
    ),
    "embroidery": ProcessInfo(
        "embroidery",
        "Embroidery",
        (
            ProcessStep("Digitize the design into stitches", ("embroidery_digitizing_software",)),
            ProcessStep(
                "Embroider on a cap frame",
                (
                    "multi_needle_embroidery",
                    "single_needle_embroidery",
                    "cap_embroidery_attachment",
                ),
            ),
        ),
        ("Embroidery needs a stitch file; the layout here is only the artwork placement.",),
    ),
    "sublimation": ProcessInfo(
        "sublimation",
        "Sublimation",
        (
            ProcessStep(
                "Print mirrored on sublimation paper", ("sublimation_printer",), specific=True
            ),
            ProcessStep("Wrap and press or bake the blank", ("tumbler_press", "mug_press")),
        ),
        ("Needs a sublimation-coated blank; colours shift until profiled.",),
    ),
}


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    placement: str
    width_in: float
    height_in: float
    area_evidence: str
    area_note: str
    processes: tuple[str, ...]
    transparent: bool = True
    wrap: bool = False  # tumbler: width follows the diameter


PRODUCTS: dict[str, Product] = {
    "tee_back": Product(
        "tee_back",
        "T-shirt",
        "back print",
        12.0,
        16.0,
        "estimate",
        "Common maximum back print for adult tees; check the actual blank and size range.",
        ("dtf_transfer", "dtg_printing"),
    ),
    "hat_front": Product(
        "hat_front",
        "Hat",
        "front panel",
        4.5,
        2.25,
        "estimate",
        "Typical structured-cap front; low-profile and trucker caps differ.",
        ("dtf_transfer", "uv_dtf_transfer", "embroidery"),
    ),
    "tumbler_wrap": Product(
        "tumbler_wrap",
        "Tumbler",
        "full wrap",
        9.25,
        8.2,
        "estimate",
        "20 oz straight tumbler (about 2.95 in across): width is the circumference less a "
        "small seam gap; set the real diameter and wall height of your blank.",
        ("uv_printing", "sublimation"),
        transparent=True,
        wrap=True,
    ),
}


def wrap_width(diameter_in: float, seam_gap_in: float = 0.0) -> float:
    return round(math.pi * diameter_in - seam_gap_in, 2)


_DIM = re.compile(
    r"(\d+(?:\.\d+)?)\s*[x\u00d7]\s*(\d+(?:\.\d+)?)(?:\s*[x\u00d7]\s*(\d+(?:\.\d+)?))?\s*(mm|in)"
)
_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*mm")


def parse_area(text: Any) -> tuple[float, float] | None:
    """'330 x 420 mm' -> (12.99, 16.54) inches. None when no size is written."""
    if not isinstance(text, str):
        return None
    m = _DIM.search(text)
    if not m:
        return None
    a, b = float(m.group(1)), float(m.group(2))
    if m.group(4) == "mm":
        a, b = a / 25.4, b / 25.4
    return round(a, 2), round(b, 2)


def _fits(area: tuple[float, float], w: float, h: float) -> bool:
    x, y = area
    return (w <= x and h <= y) or (w <= y and h <= x)


def _spec(m: Any, key: str) -> dict[str, Any] | None:
    s = (m.specs or {}).get(key)
    return s if isinstance(s, dict) else None


def equipment_checks(
    product: Product,
    width_in: float,
    height_in: float,
    diameter_in: float | None,
    machines: list[Any],
) -> list[dict[str, Any]]:
    """Size checks of a print area against the chosen machines' published numbers.
    level: ok, problem or unknown; each check names the spec and its evidence."""
    out: list[dict[str, Any]] = []
    for m in machines:
        for key in ("working_area", "max_object_dimensions"):
            s = _spec(m, key)
            if s is None:
                continue
            value = s.get("value")
            area = parse_area(value) or parse_area(s.get("note"))
            if product.wrap and m.type_slug == "rotary_uv_printer":
                rng = _RANGE.search(str(value or ""))
                if rng and diameter_in:
                    lo, hi = float(rng.group(1)) / 25.4, float(rng.group(2)) / 25.4
                    ok = lo <= diameter_in <= hi
                    out.append(
                        {
                            "machine": m.name,
                            "spec": key,
                            "evidence": s.get("evidence"),
                            "level": "ok" if ok else "problem",
                            "detail": f"tumbler {diameter_in:.2f} in across; the rotary takes "
                            f"{lo:.2f}-{hi:.2f} in ({value})",
                        }
                    )
                continue
            if area is None or product.wrap:
                continue
            ok = _fits(area, width_in, height_in)
            out.append(
                {
                    "machine": m.name,
                    "spec": key,
                    "evidence": s.get("evidence"),
                    "level": "ok" if ok else "problem",
                    "detail": f"print area {width_in:g} x {height_in:g} in; "
                    f"{key.replace('_', ' ')} {area[0]:g} x {area[1]:g} in ({value})"
                    + ("" if ok else ": does not fit in one pass"),
                }
            )
    if not out:
        out.append(
            {
                "machine": "",
                "spec": "",
                "evidence": "unknown",
                "level": "unknown",
                "detail": "No published size on the chosen machines to check this layout against.",
            }
        )
    return out


def process_chain(process: str, machines: list[Any], holdings: list[Any]) -> list[dict[str, Any]]:
    """Each step of a process with the held machines that can do it (planned included)."""
    info = PROCESSES[process]
    held = {h.model_id: h for h in holdings if h.model_id}
    steps = []
    for st in info.steps:
        found = []
        for m in machines:
            if m.id not in held or m.type_slug not in st.types or m.status == "retired":
                continue
            known = list(getattr(m, "processes", None) or [])
            if st.specific and known and process not in known:
                continue  # the right kind of machine, but its maker lists other processes
            found.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "capability_class": held[m.id].capability_class,
                    "process_unconfirmed": st.specific and not known,
                }
            )
        steps.append({"does": st.does, "types": list(st.types), "machines": found})
    return steps


def missing_of(o: dict[str, Any]) -> list[str]:
    return list(o["missing"])


def equipment_options(
    product: Product, models: dict[str, Any], holdings: list[Any]
) -> list[dict[str, Any]]:
    """For each process the product can use: the steps and the machines in My Equipment
    (owned, planned, future or outsourced) that cover them. Nothing is assumed owned."""
    held_models = [models[h.model_id] for h in holdings if h.model_id in models]
    out = []
    for p in product.processes:
        chain = process_chain(p, held_models, holdings)
        missing = [s["does"] for s in chain if not s["machines"]]
        classes = sorted({m["capability_class"] for s in chain for m in s["machines"]})
        out.append(
            {
                "process": p,
                "name": PROCESSES[p].name,
                "steps": chain,
                "missing": missing,
                "covered": not missing,
                "capability_classes": classes,
                "notes": list(PROCESSES[p].notes),
            }
        )
    out.sort(key=lambda o: (not o["covered"], len(missing_of(o))))
    return out


def render_layout(
    art: Path,
    out_dir: Path,
    *,
    width_in: float,
    height_in: float,
    scale: float,
    offset_x_in: float,
    offset_y_in: float,
    repeat: int = 1,
    knock_out_bg: bool = True,
) -> tuple[Path, list[dict[str, Any]]]:
    """Place the art on a transparent print area at 300 dpi.

    `scale` is the art's width as a share of the print area width (0.1-1.0); the art keeps
    its proportions and is shrunk further if it would be taller than the area. Offsets move
    it from the top centre. `repeat` places 2 or 3 copies evenly around a wrap. Returns the
    file and the operations, including the effective dpi of the art."""
    from idea_factory.knowledge.colorways import knock_out

    W, H = round(width_in * DPI), round(height_in * DPI)
    src_path = art
    ops: list[dict[str, Any]] = []
    if knock_out_bg:
        src_path, removal = knock_out(art, out_dir)
        ops.append({"op": "remove_background", **removal})
    with Image.open(src_path) as src:
        im = src.convert("RGBA")
    if src_path != art:
        src_path.unlink(missing_ok=True)
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    repeat = max(1, min(3, repeat))
    slot_w = W / repeat
    target_w = max(1, round(slot_w * max(0.1, min(1.0, scale))))
    target_h = round(im.height * target_w / im.width)
    if target_h > H:
        target_h = H
        target_w = round(im.width * H / im.height)
    resized = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dx, dy = round(offset_x_in * DPI), round(offset_y_in * DPI)
    for k in range(repeat):
        cx = round(slot_w * k + slot_w / 2)
        canvas.alpha_composite(
            resized,
            (max(0, min(W - target_w, cx - target_w // 2 + dx)), max(0, min(H - target_h, dy))),
        )
    effective_dpi = round(im.width / (target_w / DPI))
    ops.append(
        {
            "op": "place",
            "print_area_in": [width_in, height_in],
            "art_in": [round(target_w / DPI, 2), round(target_h / DPI, 2)],
            "offset_in": [offset_x_in, offset_y_in],
            "repeat": repeat,
            "effective_dpi": effective_dpi,
            "upscaled": effective_dpi < DPI,
        }
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"layout-{art.stem[:12]}-{W}x{H}-{uuid.uuid4().hex[:12]}.png"
    canvas.save(target, "PNG", dpi=(DPI, DPI), optimize=True)
    ops.append({"op": "export", "format": "PNG", "dpi": DPI, "inches": [width_in, height_in]})
    return target, ops
