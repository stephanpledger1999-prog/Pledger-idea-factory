"""Artwork DNA (ADR 0035): what makes a finished piece look the way it does, as a
structured, editable and reusable creative profile.

Three kinds of numbers are kept apart and labelled as what they are:

- **Influence distributions** (artistic influences, textures, linework, ...): an art
  critic's estimate of how much each characteristic shapes the look, normalized to 100
  within its category. They are judgements about the image, never measurements of how the
  image model weighted anything inside itself.
- **Intensity scores** (realism, contrast, complexity, ...): 0-100 each, independent of one
  another; they do not add up to anything.
- **Measured properties** (palette shares, luminance contrast, saturation, edge density,
  ink coverage, distinct colours): computed here from the pixels, reproducible.

Every estimate carries a confidence (0-1) and the visible evidence for it. Requested
weights sent to an image model are creative guidance: no provider used here supports
native influence weighting, so a requested 40% is never reported as achieved; the
comparison says which requested traits the new image shows strongly, weakly or not at all.

This module is pure (no database, no model calls): schema, reading model answers,
normalization, editing helpers, blending, comparison, aggregation and the guidance text a
generation run reads.
"""

from __future__ import annotations

import math
import random
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from idea_factory.generation.creative import lenient

DNA_VERSION = "artwork-dna-v1"

# key -> (label, beginner: shown before "All characteristics", what it covers)
DISTRIBUTIONS: dict[str, tuple[str, bool, str]] = {
    "influences": (
        "Artistic influences",
        True,
        "traditions and genres the look draws on (e.g. Japanese manga, dark fantasy)",
    ),
    "illustration": (
        "Illustration styles",
        True,
        "how it is drawn (e.g. ink illustration, flat vector, painterly)",
    ),
    "textures": ("Textures", True, "surface effects (e.g. distressed ink, halftone, grain)"),
    "mediums": (
        "Artistic mediums",
        True,
        "the medium it reads as (e.g. ink, charcoal, screen print, digital paint)",
    ),
    "movements": (
        "Artistic movements",
        False,
        "art-historical movements (e.g. art nouveau, ukiyo-e, expressionism)",
    ),
    "cultures": (
        "Cultural influences",
        False,
        "cultural sources of motifs and form (e.g. Japanese, Norse, streetwear)",
    ),
    "rendering": ("Rendering techniques", False, "e.g. cel shading, engraving, airbrush"),
    "brushwork": ("Brushwork", False, "e.g. dry brush, wet ink, none"),
    "linework": ("Linework", False, "e.g. heavy contour, fine hatching, broken line"),
    "shading": ("Shading techniques", False, "e.g. crosshatching, stippling, flat fills"),
    "palette": (
        "Colour palette",
        False,
        "colour families and roles (e.g. bone white, crimson accent, charcoal)",
    ),
    "lighting": ("Lighting", False, "e.g. rim light, chiaroscuro, flat even light"),
    "composition": ("Composition", False, "e.g. central emblem, diagonal thrust, framed vignette"),
    "perspective": ("Perspective", False, "e.g. low angle, flat frontal, isometric"),
    "typography": ("Typography", False, "e.g. blackletter, condensed sans, hand-lettered"),
    "symbolism": ("Symbolism", False, "symbols and what they stand for"),
    "emotion": ("Emotional tone", False, "e.g. defiant, solemn, menacing"),
    "themes": ("Philosophical themes", False, "e.g. endurance, mortality, discipline"),
    "storytelling": ("Visual storytelling", False, "how a story or moment is suggested"),
    "brand": ("Brand identity traits", False, "what would make it recognisable as a brand look"),
}
INTENSITIES: dict[str, tuple[str, str]] = {
    "realism": ("Realism", "0 = pure graphic abstraction, 100 = photographic"),
    "stylization": ("Stylization", "how far forms are pushed away from reality"),
    "contrast": ("Contrast", "tonal and colour contrast as it reads to the eye"),
    "complexity": ("Visual complexity", "0 = one simple shape, 100 = dense with detail"),
    "detail": ("Detail", "fineness of rendered detail"),
    "texture": ("Texture intensity", "how strongly surface texture shows"),
    "symbolism": ("Symbolism", "how much meaning is carried by symbols"),
    "emotional_intensity": ("Emotional intensity", "how strongly it makes you feel"),
    "storytelling": ("Storytelling", "how much of a story or moment is implied"),
    "typography_emphasis": ("Typography emphasis", "0 = no lettering, 100 = type-led"),
    "color_intensity": ("Colour intensity", "0 = monochrome, 100 = saturated full colour"),
}
MEASURED_LABELS: dict[str, tuple[str, str]] = {
    "luminance_contrast": ("Luminance contrast", "standard deviation of brightness, 0-128"),
    "saturation": ("Mean saturation", "0-100, over visible pixels"),
    "colorfulness": ("Colourfulness", "Hasler-Süsstrunk metric over visible pixels"),
    "edge_density": ("Edge density", "share of pixels on a strong edge, 0-100"),
    "ink_coverage": ("Ink coverage", "share of the canvas that is not background, 0-100"),
    "dark_share": ("Dark share", "share of visible pixels darker than mid-grey, 0-100"),
    "distinct_colours": ("Distinct colours", "colours needed to cover 98% of pixels"),
}

# What "keep" and "change" can name in Generate Using Artwork DNA. Inheritable groups map
# onto profile categories; the change-only aspects are never carried over.
INHERIT_GROUPS: dict[str, tuple[str, list[str], list[str]]] = {
    # key: (label, distribution categories, intensity keys)
    "style": (
        "Artistic style",
        ["influences", "illustration", "movements", "cultures", "rendering"],
        ["realism", "stylization"],
    ),
    "texture": ("Texture", ["textures", "brushwork"], ["texture"]),
    "medium": ("Medium", ["mediums"], []),
    "linework": ("Linework and shading", ["linework", "shading"], ["detail"]),
    "typography": ("Typography style", ["typography"], ["typography_emphasis"]),
    "contrast": ("Contrast", [], ["contrast"]),
    "lighting": ("Lighting", ["lighting"], []),
    "palette": ("Colour palette", ["palette"], ["color_intensity"]),
    "emotion": ("Emotional intensity and tone", ["emotion"], ["emotional_intensity"]),
    "symbolism": ("Symbolism and themes", ["symbolism", "themes"], ["symbolism"]),
    "composition": ("Composition", ["composition", "perspective"], ["complexity"]),
    "story": ("Storytelling", ["storytelling"], ["storytelling"]),
    "brand": ("Brand identity traits", ["brand"], []),
}
CHANGE_ONLY: dict[str, str] = {
    "subject": "Subject",
    "characters": "Characters",
    "slogan": "Written slogan",
}
DEFAULT_KEEP = ["style", "texture", "typography", "contrast", "lighting", "emotion"]
DEFAULT_CHANGE = ["subject", "composition", "characters", "slogan", "palette", "story"]
FIDELITY: dict[str, tuple[str, str]] = {
    "close": (
        "Close stylistic consistency",
        "Stay very close to the kept characteristics: a viewer should see the same "
        "hand and finish. Everything else is new.",
    ),
    "balanced": (
        "Balanced exploration",
        "Keep the dominant characteristics clearly recognisable; interpret the "
        "supporting ones freely.",
    ),
    "experimental": (
        "Experimental reinterpretation",
        "Keep the spirit of the dominant characteristics and reinterpret them "
        "boldly; supporting ones are optional starting points.",
    ),
}
MAX_ITEMS = 6  # per category
CONFIDENCE_WORDS = {"high": 0.85, "medium": 0.6, "moderate": 0.6, "low": 0.35}

Profile = dict[str, Any]


# --- reading -------------------------------------------------------------------------------


def _clip(s: Any, n: int) -> str:
    return lenient.text(s, n)


def _confidence(v: Any) -> float:
    if isinstance(v, str) and v.strip().lower() in CONFIDENCE_WORDS:
        return CONFIDENCE_WORDS[v.strip().lower()]
    n = lenient.number(v)
    if n is None:
        return 0.5
    if n > 1:
        n = n / 100.0
    return round(min(1.0, max(0.0, n)), 2)


def _share(v: Any) -> float | None:
    written_as_percent = isinstance(v, str) and "%" in v
    n = lenient.number(v)
    if n is None:
        return None
    # Only a value strictly between 0 and 1 is a fraction; 1 means 1 on the 0-100 scale.
    if not written_as_percent and 0.0 < n < 1.0:
        n = n * 100.0
    return max(0.0, min(100.0, n))


def _items(v: Any) -> list[dict[str, Any]]:
    """Distribution items from a list, a {label: share} mapping or a list of strings."""
    if isinstance(v, dict):
        if any(k in v for k in ("items", "values", "breakdown")):
            return _items(lenient.first(v, "items", "values", "breakdown"))
        return [
            {"label": k, "share": s} if not isinstance(s, dict) else {"label": k, **s}
            for k, s in v.items()
        ]
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            if isinstance(x, str):
                out.append({"label": x})
            elif isinstance(x, dict):
                out.append(x)
        return out
    return []


def _label(s: Any) -> str:
    t = _clip(s, 60).strip(" .;:-")
    return t[:1].upper() + t[1:] if t else ""


def read_distribution(v: Any) -> list[dict[str, Any]]:
    """One category's items, cleaned: label, share (normalized to 100), confidence,
    evidence. Unreadable items are dropped; duplicates merged."""
    merged: dict[str, dict[str, Any]] = {}
    for it in _items(v):
        label = _label(lenient.first(it, "label", "name", "influence", "trait", "value"))
        if len(label) < 2:
            continue
        share = _share(lenient.first(it, "share", "percent", "percentage", "weight", "pct"))
        item = {
            "label": label,
            "share": share,
            "confidence": _confidence(lenient.first(it, "confidence", "certainty")),
            "evidence": _clip(lenient.first(it, "evidence", "why", "reason", "seen"), 240),
        }
        key = label.lower()
        if key in merged:
            prev = merged[key]
            prev["share"] = (prev["share"] or 0) + (share or 0)
        else:
            merged[key] = item
    items = list(merged.values())
    if not items:
        return []
    if all(i["share"] is None for i in items):  # a plain list: earlier = stronger
        n = len(items)
        weights = [n - k for k in range(n)]
        for i, w in zip(items, weights, strict=True):
            i["share"] = float(w)
            i["confidence"] = min(i["confidence"], 0.4)
    for i in items:
        if i["share"] is None:
            i["share"] = 0.0
    items.sort(key=lambda i: -i["share"])
    return normalize(items[:MAX_ITEMS])


def read_intensity(v: Any) -> dict[str, Any] | None:
    if isinstance(v, dict):
        value = lenient.number(lenient.first(v, "value", "score", "level", "intensity"))
        conf = _confidence(lenient.first(v, "confidence", "certainty"))
        ev = _clip(lenient.first(v, "evidence", "why", "reason"), 240)
    else:
        value, conf, ev = lenient.number(v), 0.5, ""
    if value is None:
        return None
    if 0 < value < 1:
        value *= 100
    # "7/10" is on a ten-point scale; "5/100" is not.
    if value <= 10 and isinstance(v, dict) and re.search(r"/\s*10(?!\d)", str(v.get("value", ""))):
        value *= 10
    return {"value": round(max(0.0, min(100.0, value))), "confidence": conf, "evidence": ev}


def read_analysis(data: Any) -> Profile | None:
    """A model's DNA answer as a profile, or None when nothing usable came back."""
    if not isinstance(data, dict):
        return None
    dists_in = data.get("distributions") if isinstance(data.get("distributions"), dict) else data
    synonyms = {
        "influences": ("influences", "artistic_influences"),
        "illustration": ("illustration", "illustration_styles", "styles"),
        "textures": ("textures", "texture"),
        "mediums": ("mediums", "medium", "artistic_mediums"),
        "movements": ("movements", "artistic_movements"),
        "cultures": ("cultures", "cultural_influences"),
        "rendering": ("rendering", "rendering_techniques"),
        "brushwork": ("brushwork",),
        "linework": ("linework", "line_work"),
        "shading": ("shading", "shading_techniques"),
        "palette": ("palette", "color_palette", "colour_palette", "colors"),
        "lighting": ("lighting", "lighting_techniques"),
        "composition": ("composition",),
        "perspective": ("perspective",),
        "typography": ("typography",),
        "symbolism": ("symbolism", "symbols"),
        "emotion": ("emotion", "emotional_tone", "mood"),
        "themes": ("themes", "philosophical_themes"),
        "storytelling": ("storytelling", "visual_storytelling"),
        "brand": ("brand", "brand_identity", "brand_identity_traits"),
    }
    dists: dict[str, list[dict[str, Any]]] = {}
    for key, names in synonyms.items():
        raw = lenient.first(dists_in, *names) if isinstance(dists_in, dict) else None
        items = read_distribution(raw)
        if items:
            dists[key] = items
    ints_in = lenient.first(data, "intensities", "scores", "intensity")
    ints: dict[str, dict[str, Any]] = {}
    if isinstance(ints_in, dict):
        for key in INTENSITIES:
            alt = {
                "emotional_intensity": ("emotional_intensity", "emotion"),
                "typography_emphasis": ("typography_emphasis", "typography"),
                "color_intensity": ("color_intensity", "colour_intensity", "color"),
                "texture": ("texture", "texture_intensity"),
                "complexity": ("complexity", "visual_complexity"),
            }.get(key, (key,))
            got = read_intensity(lenient.first(ints_in, *alt))
            if got is not None:
                ints[key] = got
    if len(dists) < 3 and len(ints) < 3:
        return None
    manuf: dict[str, Any] = m0 if isinstance(m0 := data.get("manufacturing"), dict) else {}
    methods = []
    for m in _items(lenient.first(manuf, "methods", "suitability")):
        name = _label(lenient.first(m, "method", "name", "label"))
        verdict = str(lenient.first(m, "verdict", "fit", "rating") or "").lower()
        verdict = (
            "good"
            if verdict in ("good", "great", "excellent", "high", "strong")
            else "poor"
            if verdict in ("poor", "bad", "low", "weak", "unsuitable")
            else "possible"
        )
        if name:
            methods.append(
                {
                    "method": name,
                    "verdict": verdict,
                    "why": _clip(lenient.first(m, "why", "reason", "note"), 200),
                }
            )
    bm: dict[str, Any] = b0 if isinstance(b0 := data.get("brief_match"), dict) else {}
    return {
        "version": DNA_VERSION,
        "summary": _clip(lenient.first(data, "summary", "overview", "description"), 600),
        "distributions": dists,
        "intensities": ints,
        "manufacturing": {
            "methods": methods[:6],
            "notes": _clip(lenient.first(manuf, "notes", "note", "summary"), 300),
        },
        "brief_match": {
            "followed": lenient.strings(bm.get("followed"), items=6, limit=200),
            "deviated": lenient.strings(bm.get("deviated"), items=6, limit=200),
            "unrequested": lenient.strings(
                lenient.first(bm, "unrequested", "added", "extra"), items=6, limit=200
            ),
            "note": _clip(bm.get("note"), 300),
        },
    }


# --- prompt --------------------------------------------------------------------------------


def schema_hint() -> str:
    cats = "; ".join(f"{k} ({v[2]})" for k, v in DISTRIBUTIONS.items())
    ints = "; ".join(f"{k} ({v[1]})" for k, v in INTENSITIES.items())
    return (
        "Return JSON only, in this shape:\n"
        '{"summary": "2-3 sentences on what makes this image visually distinctive",\n'
        ' "distributions": {"<category>": [{"label": "...", "share": 40, "confidence": 0.8, '
        '"evidence": "what in the image shows it"}]},\n'
        ' "intensities": {"<key>": {"value": 0-100, "confidence": 0-1, "evidence": "..."}},\n'
        ' "manufacturing": {"methods": [{"method": "screen print", "verdict": '
        '"good|possible|poor", "why": "..."}], "notes": "..."},\n'
        ' "brief_match": {"followed": ["..."], "deviated": ["..."], "unrequested": ["..."], '
        '"note": "..."}}\n'
        f"Distribution categories: {cats}.\n"
        f"Intensity keys: {ints}."
    )


def analysis_prompt(
    *, title: str, brief_text: str, measured: dict[str, Any], requested: str = ""
) -> str:
    """The instruction for the image-reading call. The brief comes after the looking rules
    so the answer describes the pixels, then compares them with what was asked."""
    lines = [
        "ARTWORK DNA ANALYSIS. One image is attached. Look at the actual pixels and break "
        "down what makes this artwork visually distinctive, as a structured creative "
        "profile a designer could reuse for entirely new artwork.",
        "Rules:",
        "- Describe what you SEE. Do not trust the title or the brief below; they are only "
        "for the comparison at the end.",
        "- For each distribution category give 1-5 characteristics with an estimated share "
        "(they will be normalized to 100 within the category), a confidence 0-1 and the "
        "visible evidence (where in the image, what mark-making, which colours). Leave out "
        "a category that does not apply (e.g. typography when there is no lettering).",
        "- Shares are your estimate of how much each characteristic shapes the look. They "
        "are NOT a measurement of how the image model was prompted or weighted.",
        "- Name traditions, genres, movements and techniques, never a living artist, a "
        "studio or a brand, and never a copyrighted character as an influence.",
        "- Intensities are independent 0-100 scores; they do not add up.",
        "- Manufacturing: how well this would reproduce by screen print, DTG, embroidery, "
        "laser engraving and vinyl cut, from the image (fine detail, gradients, colour "
        "count).",
        "Measured from the pixels (already reliable, do not contradict them): "
        + measured_text(measured),
        f"Title (not evidence): {title[:120]}",
    ]
    if brief_text:
        lines.append(
            "Original creative brief (for brief_match only: what it followed, where it "
            f"deviated, what it added that was not asked for): {brief_text[:1500]}"
        )
    if requested:
        lines.append(
            "This image was generated from a requested style DNA (creative guidance, not "
            f"exact weights). Requested: {requested[:1500]}"
        )
    lines.append(schema_hint())
    return "\n".join(lines)


# --- measurement ---------------------------------------------------------------------------


def measure(path: Path) -> dict[str, Any]:
    """Objective properties computed from the pixels (no model)."""
    from typing import cast

    from PIL import Image, ImageFilter

    from idea_factory.knowledge import technical
    from idea_factory.knowledge.artwork import measure_palette

    with Image.open(path) as im:
        rgba = im.convert("RGBA")
    small = rgba.copy()
    small.thumbnail((256, 256))
    px = cast(Any, small.get_flattened_data())
    visible = [p for p in px if p[3] >= 128]
    total = len(px) or 1
    bg = technical._background(small)
    out: dict[str, Any] = {"palette": measure_palette(path)}
    out["luminance_contrast"] = technical._contrast(small)
    out["distinct_colours"] = technical._significant_colours(small)
    if not visible:
        return out
    sats, darks, rg, yb = [], 0, [], []
    for r, g, b, _a in visible:
        mx, mn = max(r, g, b), min(r, g, b)
        sats.append(0.0 if mx == 0 else (mx - mn) / mx)
        if 0.299 * r + 0.587 * g + 0.114 * b < 128:
            darks += 1
        rg.append(r - g)
        yb.append(0.5 * (r + g) - b)
    n = len(visible)

    def _sd(xs: list[float]) -> float:
        m = sum(xs) / len(xs)
        return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))

    out["saturation"] = round(100 * sum(sats) / n, 1)
    out["dark_share"] = round(100 * darks / n, 1)
    out["colorfulness"] = round(
        math.sqrt(_sd(rg) ** 2 + _sd(yb) ** 2)
        + 0.3 * math.sqrt((sum(rg) / n) ** 2 + (sum(yb) / n) ** 2),
        1,
    )
    flat = Image.new("RGBA", small.size, (255, 255, 255, 255))
    flat.alpha_composite(small)
    edges = flat.convert("L").filter(ImageFilter.FIND_EDGES)
    ev = cast(Any, edges.get_flattened_data())
    out["edge_density"] = round(100 * sum(1 for v in ev if v > 48) / max(1, len(ev)), 1)
    w, h = small.size
    border = [
        px[y * w + x] for y in range(h) for x in range(w) if x in (0, w - 1) or y in (0, h - 1)
    ]
    transparent_canvas = sum(1 for p in border if p[3] < 128) * 2 > len(border)
    if transparent_canvas:
        # The hidden colour of transparent pixels means nothing: coverage is what shows.
        out["ink_coverage"] = round(100 * n / total, 1)
    elif bg["plain"]:
        c = bg["color"]
        not_bg = sum(
            1
            for r, g, b, a in px
            if a >= 128 and max(abs(r - c[0]), abs(g - c[1]), abs(b - c[2])) > 24
        )
        out["ink_coverage"] = round(100 * not_bg / total, 1)
    else:
        out["ink_coverage"] = round(100 * n / total, 1)
    return out


def measured_text(m: dict[str, Any]) -> str:
    parts = []
    for k, (label, _) in MEASURED_LABELS.items():
        if k in m:
            parts.append(f"{label.lower()} {m[k]}")
    pal = ", ".join(f"{p['hex']} {round(100 * p['share'])}%" for p in (m.get("palette") or [])[:6])
    if pal:
        parts.append(f"palette {pal}")
    return "; ".join(parts) or "nothing measured"


# --- editing -------------------------------------------------------------------------------


def normalize(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Shares to 100 within a category. Locked items keep their share; the others are
    scaled to fill what is left (all locked, or the locked over 100, scales everything)."""
    out = [dict(i) for i in items if str(i.get("label") or "").strip()]
    if not out:
        return []
    for i in out:
        i["share"] = max(0.0, float(i.get("share") or 0))
    locked = [i for i in out if i.get("locked")]
    free = [i for i in out if not i.get("locked")]
    locked_sum = sum(i["share"] for i in locked)
    if not free or locked_sum > 100:
        total = sum(i["share"] for i in out) or 1
        for i in out:
            i["share"] = 100 * i["share"] / total if total else 100 / len(out)
    else:
        room = 100 - locked_sum
        free_sum = sum(i["share"] for i in free)
        for i in free:
            i["share"] = room * (i["share"] / free_sum) if free_sum else room / len(free)
    # Whole numbers that still add up to 100 (largest remainder).
    floors = [math.floor(i["share"]) for i in out]
    rest = 100 - sum(floors)
    order = sorted(range(len(out)), key=lambda k: -(out[k]["share"] - floors[k]))
    for k in order[: max(0, rest)]:
        floors[k] += 1
    for i, f in zip(out, floors, strict=True):
        i["share"] = f
    return out


def clean_profile(p: Any) -> Profile:
    """A profile from the app or a store: known categories only, distributions
    normalized, intensities clamped, locks and exclusions kept."""
    p = p if isinstance(p, dict) else {}

    def _dict(key: str) -> dict[str, Any]:
        v = p.get(key)
        return v if isinstance(v, dict) else {}

    dists: dict[str, list[dict[str, Any]]] = {}
    for key, items in _dict("distributions").items():
        if key not in DISTRIBUTIONS or not isinstance(items, list):
            continue
        clean = []
        seen: set[str] = set()
        for i in items[:12]:
            if not isinstance(i, dict):
                continue
            label = _label(i.get("label"))
            if len(label) < 2 or label.lower() in seen:
                continue
            seen.add(label.lower())
            c: dict[str, Any] = {
                "label": label,
                "share": max(0.0, min(100.0, float(lenient.number(i.get("share")) or 0))),
                "confidence": _confidence(i.get("confidence")) if "confidence" in i else None,
                "evidence": _clip(i.get("evidence"), 240),
            }
            if i.get("locked"):
                c["locked"] = True
            if i.get("style_id"):
                c["style_id"] = str(i["style_id"])[:64]
            clean.append(c)
        if clean:
            dists[key] = normalize(clean)
    ints: dict[str, dict[str, Any]] = {}
    for key, v in _dict("intensities").items():
        if key not in INTENSITIES or not isinstance(v, dict):
            continue
        val = lenient.number(v.get("value"))
        if val is None:
            continue
        c = {
            "value": round(max(0.0, min(100.0, val))),
            "confidence": _confidence(v.get("confidence")) if "confidence" in v else None,
            "evidence": _clip(v.get("evidence"), 240),
        }
        if v.get("locked"):
            c["locked"] = True
        ints[key] = c
    excluded = {
        k: lenient.strings(v, items=12, limit=60)
        for k, v in _dict("excluded").items()
        if k in DISTRIBUTIONS
    }
    guidelines = {
        k: _clip(_dict("guidelines").get(k), 500)
        for k in ("typography", "color", "emotion", "notes")
        if _dict("guidelines").get(k)
    }
    out: Profile = {
        "version": DNA_VERSION,
        "summary": _clip(p.get("summary"), 600),
        "distributions": dists,
        "intensities": ints,
    }
    if any(excluded.values()):
        out["excluded"] = {k: v for k, v in excluded.items() if v}
    if guidelines:
        out["guidelines"] = guidelines
    locked_cats = [
        c
        for c in lenient.strings(p.get("locked_categories"), items=40, limit=40)
        if c in DISTRIBUTIONS or c in INTENSITIES
    ]
    if locked_cats:
        out["locked_categories"] = locked_cats
    return out


def randomize(p: Profile, category: str, *, seed: int | None = None) -> Profile:
    """New shares for one category's unlocked items (locked items and locked categories
    stay); an intensity key gets a new value."""
    rng = random.Random(seed)  # noqa: S311 (creative variety, not security)
    q = clean_profile(p)
    if category in q.get("locked_categories", []):
        return q
    if category in q["distributions"]:
        items = q["distributions"][category]
        for i in items:
            if not i.get("locked"):
                i["share"] = rng.uniform(5, 60)
        q["distributions"][category] = normalize(items)
    elif category in q["intensities"] and not q["intensities"][category].get("locked"):
        q["intensities"][category]["value"] = rng.randint(10, 95)
    return q


def copy_category(target: Profile, source: Profile, category: str) -> Profile:
    q = clean_profile(target)
    s = clean_profile(source)
    if category in s["distributions"]:
        q["distributions"][category] = [
            {**i, "locked": False} for i in s["distributions"][category]
        ]
        q["distributions"][category] = normalize(q["distributions"][category])
    elif category in s["intensities"]:
        q["intensities"][category] = dict(s["intensities"][category])
    return q


# --- blending ------------------------------------------------------------------------------


def blend(sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine several profiles. Each source: {"profile", "weight" (0-100), "only":
    [categories] (empty = every category), "name"}. A category picked from one source
    only ("textures from A") comes from that source alone. Returns {"profile",
    "conflicts", "provenance"}."""
    srcs = [s for s in sources if isinstance(s.get("profile"), dict) and (s.get("weight") or 0) > 0]
    if not srcs:
        return {"profile": clean_profile({}), "conflicts": [], "provenance": {}}
    profiles = [clean_profile(s["profile"]) for s in srcs]
    weights = [float(s["weight"]) for s in srcs]
    picks = [set(s.get("only") or []) for s in srcs]
    owners: dict[str, list[int]] = defaultdict(list)
    for k, pk in enumerate(picks):
        for c in pk:
            owners[c].append(k)

    def contributors(cat: str) -> list[int]:
        if owners.get(cat):
            return owners[cat]
        return [k for k in range(len(srcs)) if not picks[k]]

    dists: dict[str, list[dict[str, Any]]] = {}
    provenance: dict[str, list[str]] = {}
    for cat in DISTRIBUTIONS:
        ks = [k for k in contributors(cat) if cat in profiles[k]["distributions"]]
        if not ks:
            continue
        wsum = sum(weights[k] for k in ks)
        acc: dict[str, dict[str, Any]] = {}
        for k in ks:
            for i in profiles[k]["distributions"][cat]:
                key = i["label"].lower()
                share = i["share"] * weights[k] / wsum
                if key in acc:
                    acc[key]["share"] += share
                else:
                    acc[key] = {
                        "label": i["label"],
                        "share": share,
                        "evidence": i.get("evidence", ""),
                        "confidence": i.get("confidence"),
                    }
        items = sorted(acc.values(), key=lambda i: -i["share"])[:MAX_ITEMS]
        dists[cat] = normalize(items)
        provenance[cat] = [str(srcs[k].get("name") or f"source {k + 1}") for k in ks]
    ints: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for key in INTENSITIES:
        # An intensity picked by name from a source wins over the category it travels with.
        # "i:<key>" names the intensity; a bare key works when no category shares its name.
        named_by = owners.get(f"i:{key}", []) or (
            owners.get(key, []) if key not in DISTRIBUTIONS else []
        )
        named = [k for k in named_by if key in profiles[k]["intensities"]]
        ks = named or [k for k in contributors(key_group(key)) if key in profiles[k]["intensities"]]
        if not ks:
            ks = [k for k in range(len(srcs)) if not picks[k] and key in profiles[k]["intensities"]]
        if not ks:
            continue
        vals = [(profiles[k]["intensities"][key]["value"], weights[k]) for k in ks]
        wsum = sum(w for _, w in vals)
        ints[key] = {
            "value": round(sum(v * w for v, w in vals) / wsum),
            "confidence": None,
            "evidence": "",
        }
        spread = max(v for v, _ in vals) - min(v for v, _ in vals)
        if len(vals) > 1 and spread >= 50:
            conflicts.append(
                {
                    "kind": "intensity",
                    "key": key,
                    "label": INTENSITIES[key][0],
                    "detail": f"sources disagree by {spread} points "
                    f"({', '.join(str(v) for v, _ in vals)}); the blend averages to "
                    f"{ints[key]['value']}, which may read as neither",
                    "options": [
                        "average",
                        *[str(srcs[k].get("name") or f"source {k + 1}") for k in ks],
                    ],
                    "values": [
                        {
                            "name": str(srcs[k].get("name") or f"source {k + 1}"),
                            "value": profiles[k]["intensities"][key]["value"],
                        }
                        for k in ks
                    ],
                }
            )
        provenance[key] = [str(srcs[k].get("name") or f"source {k + 1}") for k in ks]
    conflicts += style_conflicts(dists, ints)
    # "Never use" travels with the sources that supply a category; a kept trait that one
    # source excludes is a conflict for the person to settle (the exclusion wins until then).
    excluded: dict[str, list[str]] = {}
    for cat in DISTRIBUTIONS:
        seen: dict[str, str] = {}
        for k in contributors(cat):
            for x in (profiles[k].get("excluded") or {}).get(cat, []):
                seen.setdefault(x.lower(), x)
        if seen:
            excluded[cat] = list(seen.values())[:12]
    for cat, words in excluded.items():
        for i in dists.get(cat, []):
            lab = i["label"].lower()
            hit = next((w for w in words if w.lower() in lab or lab in w.lower()), None)
            if hit:
                conflicts.append(
                    {
                        "kind": "exclusion",
                        "key": f"exclusion:{cat}:{i['label'].lower()}",
                        "category": cat,
                        "trait": i["label"],
                        "excluded": hit,
                        "label": f"{i['label']} vs never use {hit}",
                        "detail": f"one source uses “{i['label']}” and another never uses "
                        f"“{hit}”; the exclusion wins unless you choose otherwise",
                        "options": ["keep the exclusion", f"use {i['label']}"],
                    }
                )
    # Written guidelines travel with the category they describe; differing ones from
    # several sources are a conflict (both are kept, side by side, until one is chosen).
    guidelines: dict[str, str] = {}
    for g_key, cat in (("typography", "typography"), ("color", "palette"),
                       ("emotion", "emotion"), ("notes", "")):  # fmt: skip
        ks = contributors(cat) if cat else list(range(len(srcs)))
        texts: list[tuple[str, str]] = []
        for k in ks:
            t = (profiles[k].get("guidelines") or {}).get(g_key)
            if t and all(t.lower() != x.lower() for _, x in texts):
                texts.append((str(srcs[k].get("name") or f"source {k + 1}"), t))
        if not texts:
            continue
        if len(texts) == 1:
            guidelines[g_key] = texts[0][1]
            continue
        guidelines[g_key] = " / ".join(f"{n}: {t}" for n, t in texts)[:500]
        if g_key != "notes":
            conflicts.append(
                {
                    "kind": "guideline",
                    "key": f"guideline:{g_key}",
                    "guideline": g_key,
                    "label": f"{g_key.capitalize()} guidelines differ",
                    "detail": " / ".join(f"{n}: “{t[:80]}”" for n, t in texts),
                    "options": ["keep both", *[n for n, _ in texts]],
                    "values": [{"name": n, "text": t} for n, t in texts],
                }
            )
    profile: Profile = {
        "version": DNA_VERSION,
        "summary": "",
        "distributions": dists,
        "intensities": ints,
    }
    if excluded:
        profile["excluded"] = excluded
    if guidelines:
        profile["guidelines"] = guidelines
    return {"profile": profile, "conflicts": conflicts, "provenance": provenance}


def key_group(intensity_key: str) -> str:
    """The distribution category an intensity travels with when picking per source."""
    for _, (_, cats, keys) in INHERIT_GROUPS.items():
        if intensity_key in keys and cats:
            return cats[0]
    return intensity_key


# Pairs of characteristics that pull against each other when both are strong.
_OPPOSED = [
    (
        ("realism", "photoreal", "photographic", "hyperreal"),
        ("flat vector", "chibi", "cartoon", "minimal", "geometric abstraction"),
    ),
    (("minimal", "minimalist", "negative space"), ("maximal", "dense", "ornate", "baroque")),
    (
        ("neon", "full colour", "full color", "saturated"),
        ("monochrome", "black and white", "grayscale", "single ink"),
    ),
    (
        ("cute", "kawaii", "chibi", "playful"),
        ("menacing", "gothic", "horror", "grim", "dark fantasy"),
    ),
    (("clean", "crisp"), ("distressed", "grunge", "weathered", "cracked")),
]


def style_conflicts(
    dists: dict[str, list[dict[str, Any]]], ints: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Characteristics in one profile that pull against each other (both present with at
    least 15% in their categories)."""
    strong = [(cat, i["label"]) for cat, items in dists.items() for i in items if i["share"] >= 15]
    out = []
    for left, right in _OPPOSED:
        a = [x for x in strong if any(w in x[1].lower() for w in left)]
        b = [x for x in strong if any(w in x[1].lower() for w in right)]
        if a and b:
            out.append(
                {
                    "kind": "style",
                    "key": f"{a[0][0]}:{b[0][0]}:{a[0][1].lower()}|{b[0][1].lower()}",
                    "label": f"{a[0][1]} vs {b[0][1]}",
                    "detail": f"“{a[0][1]}” and “{b[0][1]}” pull in opposite directions",
                    "options": [
                        "coherent interpretation",
                        f"favour {a[0][1]}",
                        f"favour {b[0][1]}",
                    ],
                }
            )
    r = ints.get("realism", {}).get("value")
    s = ints.get("stylization", {}).get("value")
    if r is not None and s is not None and r >= 75 and s >= 75:
        out.append(
            {
                "kind": "intensity",
                "key": "realism:stylization",
                "label": "Realism vs stylization",
                "detail": "both very high: decide which leads (e.g. realistic anatomy, "
                "stylized rendering)",
                "options": ["coherent interpretation", "favour realism", "favour stylization"],
            }
        )
    return out


def resolve(
    profile: Profile, conflicts: list[dict[str, Any]], choices: dict[str, str]
) -> tuple[Profile, list[str]]:
    """Apply the person's choice per conflict. 'favour X' drops the opposing item's share
    to a hint; 'coherent interpretation' keeps both and adds a guideline asking for one
    look that reconciles them. Returns the profile and the guideline lines added."""
    q = clean_profile(profile)
    notes: list[str] = []
    for c in conflicts:
        choice = choices.get(c["key"])
        if c["kind"] == "exclusion":
            cat = c["category"]
            if choice and choice.startswith("use "):
                ex = q.get("excluded") or {}
                left = [x for x in ex.get(cat, []) if x.lower() != c["excluded"].lower()]
                if left:
                    ex[cat] = left
                else:
                    ex.pop(cat, None)
                if not ex:
                    q.pop("excluded", None)
                notes.append(f"Use {c['trait']} despite an earlier “never use”.")
                continue
            items = q["distributions"].get(cat) or []
            kept_items = [i for i in items if i["label"].lower() != c["trait"].lower()]
            if kept_items:
                q["distributions"][cat] = normalize(kept_items)
            else:
                q["distributions"].pop(cat, None)
            continue
        if c["kind"] == "guideline":
            pick = next((v for v in c.get("values", []) if v.get("name") == choice), None)
            if pick:
                g = dict(q.get("guidelines") or {})
                g[c["guideline"]] = _clip(pick["text"], 500)
                q["guidelines"] = g
            continue
        if not choice or choice == "average":
            continue
        if choice == "coherent interpretation":
            notes.append(
                f"Reconcile {c['label']} into one coherent look rather than "
                "alternating between them."
            )
            continue
        if choice.startswith("favour "):
            keep = choice.removeprefix("favour ").lower()
            if c["kind"] == "intensity" and c["key"] == "realism:stylization":
                loser = "stylization" if keep == "realism" else "realism"
                q["intensities"][loser]["value"] = min(q["intensities"][loser]["value"], 45)
                continue
            # The losing trait is dropped (a 5% hint would be scaled back up when it is
            # alone in its category), and noted so later stages leave it out.
            for cat in list(q["distributions"]):
                items = q["distributions"][cat]
                kept_items = [
                    i
                    for i in items
                    if i.get("locked")
                    or not (i["label"].lower() in c["label"].lower() and i["label"].lower() != keep)
                ]
                if len(kept_items) == len(items):
                    continue
                if kept_items:
                    q["distributions"][cat] = normalize(kept_items)
                else:
                    del q["distributions"][cat]
            notes.append(f"Favour {keep} over the other side of {c['label']}.")
        elif c["kind"] == "intensity":
            # A source's own value for that intensity was picked.
            for v in c.get("values", []):
                if v.get("name") == choice:
                    q["intensities"][c["key"]]["value"] = v["value"]
    if notes:
        g = dict(q.get("guidelines") or {})
        g["notes"] = (" ".join([g.get("notes", ""), *notes])).strip()[:500]
        q["guidelines"] = g
    return q, notes


# --- comparing and searching ---------------------------------------------------------------


def _vector(p: Profile, cats: list[str] | None = None) -> dict[str, float]:
    v: dict[str, float] = {}
    for cat, items in (p.get("distributions") or {}).items():
        if cats and cat not in cats:
            continue
        for i in items:
            v[f"{cat}:{i['label'].lower()}"] = float(i["share"]) / 100.0
    for key, iv in (p.get("intensities") or {}).items():
        if cats and key not in cats:
            continue
        v[f"int:{key}"] = float(iv["value"]) / 100.0
    return v


def similarity(a: Profile, b: Profile, cats: list[str] | None = None) -> float | None:
    """Cosine similarity of two profiles (0-1) over the shared vocabulary of labels and
    intensities. Labels are matched by name, so two words for one thing count as different:
    an approximate stylistic similarity, not a perceptual measurement."""
    va, vb = _vector(a, cats), _vector(b, cats)
    if not va or not vb:
        return None
    keys = set(va) | set(vb)
    dot = sum(va.get(k, 0) * vb.get(k, 0) for k in keys)
    na = math.sqrt(sum(x * x for x in va.values()))
    nb = math.sqrt(sum(x * x for x in vb.values()))
    if not na or not nb:
        return None
    return round(dot / (na * nb), 3)


def compare(profiles: list[tuple[str, Profile]]) -> dict[str, Any]:
    """Side by side: per category the labels with each profile's share; per intensity
    each value and the spread; pairwise overall similarity."""
    cats: dict[str, dict[str, list[float | None]]] = {}
    for cat in DISTRIBUTIONS:
        labels: dict[str, list[float | None]] = {}
        for n, (_, p) in enumerate(profiles):
            for i in (p.get("distributions") or {}).get(cat, []):
                row = labels.setdefault(i["label"], [None] * len(profiles))
                row[n] = i["share"]
        if labels:
            cats[cat] = dict(sorted(labels.items(), key=lambda kv: -max(x or 0 for x in kv[1])))
    ints: dict[str, list[Any]] = {}
    for key in INTENSITIES:
        row = [((p.get("intensities") or {}).get(key) or {}).get("value") for _, p in profiles]
        if any(x is not None for x in row):
            ints[key] = row
    pairs = []
    for x in range(len(profiles)):
        for y in range(x + 1, len(profiles)):
            pairs.append(
                {
                    "a": profiles[x][0],
                    "b": profiles[y][0],
                    "overall": similarity(profiles[x][1], profiles[y][1]),
                    "by_group": {
                        g: similarity(profiles[x][1], profiles[y][1], [*c, *k])
                        for g, (_, c, k) in INHERIT_GROUPS.items()
                    },
                }
            )
    return {
        "ids": [n for n, _ in profiles],
        "distributions": cats,
        "intensities": ints,
        "similarity": pairs,
    }


def matches(p: Profile, query: list[dict[str, Any]]) -> tuple[bool, float]:
    """Whether a profile meets every search term, and a ranking score. A term is
    {"category", "label" (substring), "min_share"} or {"intensity", "min", "max"} or
    {"text"} (any label or evidence)."""
    score = 0.0
    for t in query:
        if t.get("intensity"):
            v = ((p.get("intensities") or {}).get(t["intensity"]) or {}).get("value")
            lo = 0 if t.get("min") is None else t["min"]
            hi = 100 if t.get("max") is None else t["max"]
            if v is None or v < lo or v > hi:
                return False, 0.0
            score += v / 100
        elif t.get("label") or t.get("text"):
            word = str(t.get("label") or t.get("text")).lower().strip()
            best = 0.0
            for cat, items in (p.get("distributions") or {}).items():
                if t.get("category") and cat != t["category"]:
                    continue
                for i in items:
                    hay = i["label"].lower() + (
                        " " + i.get("evidence", "").lower() if t.get("text") else ""
                    )
                    if re.search(r"\b" + re.escape(word), hay):
                        best = max(best, float(i["share"]))
            if best < (t.get("min_share") or 1):
                return False, 0.0
            score += best / 100
    return True, round(score, 3)


# --- requested vs observed -----------------------------------------------------------------


def requested_vs_observed(requested: Profile, observed: Profile, keep: list[str]) -> dict[str, Any]:
    """For each kept characteristic: was it seen in the new image, and how strongly
    compared with what was asked. Words, not 'achieved 40%': requested weights were
    guidance to a model without native weighting."""
    rows = []
    # Locked characteristics were sent as "keep" too, so they are checked as well.
    cats, keys = effective_keep(requested, keep)
    obs_d = observed.get("distributions") or {}
    for cat in cats:
        for i in (requested.get("distributions") or {}).get(cat, []):
            seen = next((o for o in obs_d.get(cat, []) if _same(o["label"], i["label"])), None)
            if seen is None:
                # The same trait may be filed under a neighbouring category.
                seen = next(
                    (
                        o
                        for c2, items in obs_d.items()
                        for o in items
                        if _same(o["label"], i["label"])
                    ),
                    None,
                )
            got = float(seen["share"]) if seen else 0.0
            want = float(i["share"])
            rows.append(
                {
                    "category": cat,
                    "label": i["label"],
                    "requested": want,
                    "observed": got if seen else None,
                    "verdict": _verdict(want, got, seen is not None),
                    "evidence": (seen or {}).get("evidence", ""),
                }
            )
    for key in keys:
        r = ((requested.get("intensities") or {}).get(key) or {}).get("value")
        o = ((observed.get("intensities") or {}).get(key) or {}).get("value")
        if r is None:
            continue
        diff = None if o is None else o - r
        verdict = (
            "not assessed"
            if o is None
            else "close"
            if abs(diff or 0) <= 15
            else "higher than asked"
            if (diff or 0) > 0
            else "lower than asked"
        )
        rows.append(
            {
                "intensity": key,
                "label": INTENSITIES[key][0],
                "requested": r,
                "observed": o,
                "verdict": verdict,
            }
        )
    followed = [r for r in rows if r["verdict"] in ("strong", "close", "present")]
    deviated = [r for r in rows if r["verdict"] not in ("strong", "close", "present")]
    return {
        "rows": rows,
        "followed": len(followed),
        "deviated": len(deviated),
        "similarity": similarity(requested, observed, [*cats, *keys]),
        "note": "Requested shares were creative guidance; the image provider has no native "
        "influence weighting, so observed shares are a critic's estimate of the new "
        "image, not proof that a requested percentage was achieved.",
    }


def _same(a: str, b: str) -> bool:
    x, y = a.lower(), b.lower()
    if x == y or x in y or y in x:
        return True
    # Every defining word of one label must appear in the other ("black and white" is not
    # "black and red"); a shared word alone is not enough.
    stop = {"and", "the", "with", "of", "style", "like"}
    wa = {w for w in re.findall(r"[a-z]{3,}", x.replace("colour", "color")) if w not in stop}
    wb = {w for w in re.findall(r"[a-z]{3,}", y.replace("colour", "color")) if w not in stop}
    return bool(wa) and bool(wb) and (wa <= wb or wb <= wa)


def _verdict(want: float, got: float, seen: bool) -> str:
    if not seen:
        return "missing" if want >= 15 else "absent (was minor)"
    if got >= want * 0.6:
        return "strong" if want >= 20 else "present"
    return "weaker than asked"


def groups_to_keys(groups: list[str]) -> tuple[list[str], list[str]]:
    cats: list[str] = []
    keys: list[str] = []
    for g in groups:
        if g in INHERIT_GROUPS:
            cats += INHERIT_GROUPS[g][1]
            keys += INHERIT_GROUPS[g][2]
    return list(dict.fromkeys(cats)), list(dict.fromkeys(keys))


def effective_keep(q: Profile, keep: list[str]) -> tuple[list[str], list[str]]:
    """Categories and intensities kept: the chosen groups plus anything locked."""
    cats, keys = groups_to_keys(keep)
    locked = set(q.get("locked_categories") or [])
    for cat, items in (q.get("distributions") or {}).items():
        if (cat in locked or any(i.get("locked") for i in items)) and cat not in cats:
            cats.append(cat)
    for key, iv in (q.get("intensities") or {}).items():
        if (key in locked or iv.get("locked")) and key not in keys:
            keys.append(key)
    return cats, keys


# --- guidance for a generation run ---------------------------------------------------------


def _strength(share: float) -> str:
    if share >= 40:
        return "dominant"
    if share >= 25:
        return "strong"
    if share >= 12:
        return "supporting"
    return "a hint of"


def _level(v: int) -> str:
    return (
        "very low"
        if v < 20
        else "low"
        if v < 40
        else "medium"
        if v < 60
        else "high"
        if v < 80
        else "very high"
    )


def guidance(
    p: Profile,
    *,
    keep: list[str],
    change: list[str],
    fidelity: str = "balanced",
    name: str = "",
    subject: str = "",
    max_len: int = 1500,
) -> str:
    """The style DNA block every reasoning stage reads (and the critic compares with)."""
    q = clean_profile(p)
    # A locked category or characteristic is always kept.
    cats, keys = effective_keep(q, keep)
    head = (
        f"STYLE DNA{f' from “{name[:60]}”' if name else ''} (creative guidance, not exact weights):"
    )
    first = [head, f"- {FIDELITY.get(fidelity, FIDELITY['balanced'])[1]}"]
    if subject.strip():
        # The person's subject is not open to reinterpretation: the DNA changes how it looks,
        # never what it shows, and the source's usual framing is not a reason to drop it.
        first.append(
            f"- Subject (chosen by the person, fixed): show {_clip(subject.strip(), 200)} "
            "clearly and recognisably as the main subject; do not swap it for a symbol, a "
            "fragment or the source artwork's usual motif."
        )

    def keep_line(per_cat: int) -> str:
        kept: list[str] = []
        for cat in cats:
            items = sorted(
                (i for i in (q["distributions"].get(cat) or []) if i["share"] >= 5),
                key=lambda i: -i["share"],
            )
            if not items:
                continue
            kept.append(
                f"{DISTRIBUTIONS[cat][0]}: "
                + ", ".join(
                    f"{_strength(i['share'])} {i['label'].lower()} (~{round(i['share'])}%)"
                    for i in items[:per_cat]
                )
            )
        for key in keys:
            iv = q["intensities"].get(key)
            if iv:
                kept.append(f"{INTENSITIES[key][0]}: {_level(iv['value'])} ({iv['value']}/100)")
        return "- Keep: " + "; ".join(kept) + "." if kept else ""

    excluded = [f"{x}" for v in (q.get("excluded") or {}).values() for x in v]
    never = "- Never use: " + ", ".join(excluded) + "." if excluded else ""

    def kept_by_lock(group: str) -> bool:
        """The group is kept: chosen to keep, or holding a locked characteristic."""
        if group not in INHERIT_GROUPS:
            return False
        _, g_cats, g_keys = INHERIT_GROUPS[group]
        return any(x in cats for x in g_cats) or any(x in keys for x in g_keys)

    def guideline_lines(limit: int) -> list[str]:
        out = []
        for k, label, group in (
            ("typography", "Typography", "typography"),
            ("color", "Colour", "palette"),
            ("emotion", "Emotion", "emotion"),
            ("notes", "Notes", ""),
        ):
            # A guideline for a group being changed would contradict the change line.
            if group and not kept_by_lock(group):
                continue
            g = (q.get("guidelines") or {}).get(k)
            if g:
                out.append(f"- {label} guideline: {_clip(g, limit)}")
        return out

    # A group holding a locked characteristic is kept (see above), so it is not also
    # sent as "change completely".
    ch = [
        INHERIT_GROUPS[c][0] if c in INHERIT_GROUPS else CHANGE_ONLY.get(c, c)
        for c in change
        if c not in keep and not kept_by_lock(c)
    ]
    change_line = (
        "- Change completely (invent new, do not carry over): "
        + ", ".join(x.lower() for x in ch)
        + "."
        if ch
        else ""
    )
    original = (
        "- Make a new, original piece: never reproduce the source artwork's "
        "composition, characters, logos or lettering; superficial variations of it "
        "are a failure."
    )

    def assemble(per_cat: int, g_limit: int) -> str:
        parts = [*first, keep_line(per_cat), never, *guideline_lines(g_limit), change_line]
        return "\n".join(x for x in [*parts, original] if x)

    # The constraints (never use, change, originality) always survive; the kept
    # characteristics and guidelines shrink to fit.
    for per_cat, g_limit in ((MAX_ITEMS, 500), (3, 500), (3, 200), (2, 160), (1, 120), (1, 60)):
        text = assemble(per_cat, g_limit)
        if len(text) <= max_len:
            return text
    fixed = "\n".join(x for x in [*first, never[:300], change_line, original] if x)
    room = max_len - len(fixed) - 1
    kl = keep_line(1)
    if room > 20:
        kl = kl if len(kl) <= room else kl[: room - 1] + "…"
        return "\n".join(x for x in [*first, kl, never[:300], change_line, original] if x)
    return fixed[:max_len]


def render_hint(p: Profile, keep: list[str], max_len: int = 220) -> str:
    """A short line for the image model: the strongest kept traits."""
    q = clean_profile(p)
    cats, keys = groups_to_keys(keep)
    top: list[tuple[float, str]] = []
    for cat in cats:
        strongest = sorted(q["distributions"].get(cat) or [], key=lambda i: -i["share"])
        for i in strongest[:2]:
            if i["share"] >= 20:
                top.append((i["share"], i["label"].lower()))
    top.sort(key=lambda t: -t[0])
    words = [t[1] for t in top[:6]]
    for key in keys:
        iv = q["intensities"].get(key)
        if iv and (iv["value"] >= 70 or iv["value"] <= 25):
            words.append(f"{_level(iv['value'])} {INTENSITIES[key][0].lower()}")
    if not words:
        return ""
    out = "Style DNA: " + ", ".join(dict.fromkeys(words)) + "."
    return out[:max_len]


# --- aggregate (project, brand, preference) ------------------------------------------------


def aggregate(profiles: list[tuple[str, Profile]], *, min_share: float = 10) -> dict[str, Any]:
    """Shared DNA of a body of work: per category, how many pieces show each trait and its
    mean share where present; recurring traits (in at least half the pieces) make the
    signature, traits in one piece only are differences; intensity means and spread.
    Unexplored: categories most pieces leave empty."""
    n = len(profiles)
    if n == 0:
        return {"pieces": 0}
    shared: dict[str, list[dict[str, Any]]] = {}
    differences: list[dict[str, Any]] = []
    for cat in DISTRIBUTIONS:
        seen: dict[str, list[tuple[str, float]]] = defaultdict(list)
        display: dict[str, str] = {}
        for pid, p in profiles:
            for i in (p.get("distributions") or {}).get(cat, []):
                if i["share"] >= min_share:
                    key = i["label"].lower()
                    seen[key].append((pid, float(i["share"])))
                    display.setdefault(key, i["label"])
        rows: list[dict[str, Any]] = []
        for key, hits in seen.items():
            row: dict[str, Any] = {
                "label": display[key],
                "pieces": len(hits),
                "mean_share": round(sum(s for _, s in hits) / len(hits)),
                "artwork_ids": [h[0] for h in hits],
            }
            rows.append(row)
            if len(hits) == 1 and n >= 3:
                differences.append({"category": cat, **row})
        rows.sort(key=lambda r: (-r["pieces"], -r["mean_share"]))
        if rows:
            shared[cat] = rows[:8]
    intensities: dict[str, dict[str, Any]] = {}
    for key in INTENSITIES:
        vals = [
            p["intensities"][key]["value"]
            for _, p in profiles
            if key in (p.get("intensities") or {})
        ]
        if vals:
            m = sum(vals) / len(vals)
            intensities[key] = {
                "mean": round(m),
                "min": min(vals),
                "max": max(vals),
                "consistent": max(vals) - min(vals) <= 25,
            }
    signature = [
        {"category": cat, "label": r["label"], "pieces": r["pieces"], "mean_share": r["mean_share"]}
        for cat, rows in shared.items()
        for r in rows
        if r["pieces"] * 2 >= n and n >= 2
    ]
    signature.sort(key=lambda r: (-r["pieces"], -r["mean_share"]))
    unexplored = [
        {"category": cat, "label": DISTRIBUTIONS[cat][0], "hint": DISTRIBUTIONS[cat][2]}
        for cat in DISTRIBUTIONS
        if sum(1 for _, p in profiles if (p.get("distributions") or {}).get(cat)) * 3 < n
    ]
    # A profile that would steer new work towards the shared look.
    profile: Profile = {
        "version": DNA_VERSION,
        "summary": "",
        "distributions": {},
        "intensities": {},
    }
    for cat, rows in shared.items():
        items = [
            {"label": r["label"], "share": r["mean_share"] * r["pieces"] / n}
            for r in rows
            if r["pieces"] * 2 >= n or n == 1
        ][:MAX_ITEMS]
        if items:
            profile["distributions"][cat] = normalize(items)
    for key, s in intensities.items():
        profile["intensities"][key] = {"value": s["mean"], "confidence": None, "evidence": ""}
    return {
        "pieces": n,
        "signature": signature[:16],
        "shared": shared,
        "intensities": intensities,
        "differences": sorted(differences, key=lambda d: -d["mean_share"])[:12],
        "unexplored": unexplored,
        "profile": profile,
    }


def preferences(liked: list[Profile], everything: list[Profile]) -> list[dict[str, Any]]:
    """Characteristics that show up more in liked work than in work overall (lift), with
    how many liked pieces show them. Few liked pieces = little evidence; the caller says
    so."""

    def freq(ps: list[Profile]) -> dict[tuple[str, str], int]:
        c: dict[tuple[str, str], int] = defaultdict(int)
        for p in ps:
            for cat, items in (p.get("distributions") or {}).items():
                for i in items:
                    if i["share"] >= 15:
                        c[(cat, i["label"].lower())] += 1
        return c

    if not liked:
        return []
    fl, fa = freq(liked), freq(everything)
    nl, na = len(liked), max(1, len(everything))
    out: list[dict[str, Any]] = []
    for (cat, label), k in fl.items():
        if k < 2:
            continue
        base = fa.get((cat, label), k) / na
        lift = (k / nl) / base if base else 0
        if lift >= 1.2:
            out.append(
                {
                    "category": cat,
                    "label": label.capitalize(),
                    "liked_pieces": k,
                    "share_of_liked": round(100 * k / nl),
                    "lift": round(lift, 2),
                }
            )
    out.sort(key=lambda r: (-r["lift"], -r["liked_pieces"]))
    return out[:20]
