"""Save Artwork DNA as a reusable artistic style (ADR 0035).

A saved style is one row of the Visual Style Studio's style_preset table (migration 0028),
with origin 'dna'. Its blend picks are the DNA's strongest style, medium, texture and colour
traits, each matched to a style in the library by name; a trait with no match becomes a
custom style (visual_style, source 'dna') so every pick has a key. Typography, colour,
emotion and the other categories go into the preset's guidelines, the intensities into its
intensities, and the full DNA profile stays linked (style_preset.dna_profile_id).
"""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

import psycopg

from idea_factory.generation.creative import dna
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import style_library as sl

# DNA category -> library category, and how much a trait there counts towards a pick.
PICK_CATEGORIES: dict[str, tuple[str, float]] = {
    "influences": ("style", 1.0),
    "illustration": ("style", 0.9),
    "movements": ("style", 0.6),
    "cultures": ("style", 0.5),
    "rendering": ("medium", 0.7),
    "mediums": ("medium", 0.9),
    "linework": ("medium", 0.6),
    "shading": ("medium", 0.6),
    "brushwork": ("medium", 0.5),
    "textures": ("texture", 0.9),
    "palette": ("color", 0.5),
}
MAX_PICKS = 10


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).strip()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:56] or "dna_style"


def match(label: str, lib: dict[str, vs.Style]) -> str | None:
    """The library key for a DNA trait: exact name or key first, then a name contained in
    the label ("Japanese manga" -> manga) or the label in a name, longest name winning."""
    n = _norm(label)
    slug = _slug(label)
    for s in lib.values():
        if _norm(s.name) == n or s.key == slug:
            return s.key
    best: tuple[int, str] | None = None
    for s in lib.values():
        sn = _norm(s.name)
        if len(sn) < 4:
            continue
        hit = re.search(rf"\b{re.escape(sn)}\b", n) or re.search(rf"\b{re.escape(n)}\b", sn)
        if hit and (best is None or len(sn) > best[0]):
            best = (len(sn), s.key)
    return best[1] if best else None


def blend_from(
    conn: psycopg.Connection, business: UUID, profile: dict[str, Any], by: str
) -> tuple[vs.StyleBlend, list[str]]:
    """The style blend for a DNA profile, and the keys of custom styles it created."""
    p = dna.clean_profile(profile)
    lib = sl.load_library(conn, business)
    scored: list[tuple[float, str, str, str, bool]] = []  # score, label, cat, evidence, locked
    for cat, (_, weight) in PICK_CATEGORIES.items():
        for i in p["distributions"].get(cat, []):
            if i["share"] >= 10:
                scored.append((i["share"] * weight, i["label"], cat, i.get("evidence", ""),
                               bool(i.get("locked"))))  # fmt: skip
    scored.sort(key=lambda t: -t[0])
    # The strongest trait of each library category goes first, so a blend's textures (or
    # palette) are not crowded out by many strong style traits; the rest follow by score.
    firsts: dict[str, tuple[float, str, str, str, bool]] = {}
    for t in scored:
        firsts.setdefault(PICK_CATEGORIES[t[2]][0], t)
    scored = list(firsts.values()) + [t for t in scored if t not in firsts.values()]
    picks: dict[str, vs.StylePick] = {}
    created: list[str] = []
    for score, label, cat, evidence, locked in scored:
        if len(picks) >= MAX_PICKS:
            break
        key = match(label, lib)
        if key is None:
            key = sl.add_custom(
                conn, business,
                {
                    "key": _slug(label), "category": PICK_CATEGORIES[cat][0], "name": label[:60],
                    "description": (evidence or f"{label}, as seen in analysed artwork")[:400],
                    "look": f"{label}. {evidence}"[:400],
                    "aspects": {"mood": label[:200]}, "tags": ["dna", cat],
                },
                by, source="dna",
            )  # fmt: skip
            created.append(key)
            lib = sl.load_library(conn, business)
        if key not in picks:
            picks[key] = vs.StylePick(key=key, influence=max(5, min(100, round(score))),
                                      locked=locked)  # fmt: skip
    for labels in (p.get("excluded") or {}).values():
        for label in labels:
            key = match(label, lib)
            if key and key not in picks and len(picks) < 12:
                picks[key] = vs.StylePick(key=key, influence=0, excluded=True)
    ordered = list(picks.values())
    primary = next((x.key for x in ordered if not x.excluded), "")
    blend = vs.StyleBlend(picks=ordered, primary=primary, note=dna_note(p))
    return sl.with_custom(blend, lib), created


def dna_note(profile: dict[str, Any], max_len: int = 300) -> str:
    """What a style library pick cannot hold, in the blend's note so every stage that
    reads the style reads it too: notable intensities, then typography and emotion."""
    p = dna.clean_profile(profile)
    levels = [
        f"{dna._level(v['value'])} {dna.INTENSITIES[k][0].lower()}"
        for k, v in p["intensities"].items()
        if v["value"] >= 70 or v["value"] <= 25
    ]
    g = guidelines_from(p)
    # "Never use" first: an exclusion the style library has no entry for lives only here.
    never = [x for v in (p.get("excluded") or {}).values() for x in v]
    parts = [
        "never use " + ", ".join(never[:8]) if never else "",
        ", ".join(levels[:6]),
        g.get("typography", ""),
        g.get("emotion", ""),
    ]
    text = "From Artwork DNA: " + "; ".join(x for x in parts if x)
    if not any(parts):
        text = str(p.get("summary") or "")
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def guidelines_from(profile: dict[str, Any]) -> dict[str, str]:
    p = dna.clean_profile(profile)
    g = dict(p.get("guidelines") or {})

    def words(cat: str, n: int = 3) -> str:
        items = p["distributions"].get(cat, [])[:n]
        return ", ".join(f"{i['label'].lower()} (~{i['share']}%)" for i in items)

    if not g.get("typography") and words("typography"):
        g["typography"] = "Typography: " + words("typography")
    if not g.get("color") and words("palette"):
        g["color"] = "Colour: " + words("palette")
    if not g.get("emotion") and words("emotion"):
        g["emotion"] = "Emotional direction: " + words("emotion")
    extra = [
        f"{dna.DISTRIBUTIONS[c][0]}: {words(c, 2)}"
        for c in ("lighting", "composition", "symbolism", "themes")
        if words(c, 2)
    ]
    if extra:
        g["notes"] = ((g.get("notes", "") + " ").strip() + " " + "; ".join(extra)).strip()
    return {k: v[:500] for k, v in g.items() if v}


def save_as_style(
    conn: psycopg.Connection,
    business: UUID,
    *,
    profile: dict[str, Any],
    name: str,
    by: str,
    description: str = "",
    dna_profile_id: UUID | None = None,
    cover_artwork_id: UUID | None = None,
    reference_asset_ids: list[UUID] | None = None,
    scope: str = "person",
    scope_id: str = "",
    preset_id: UUID | None = None,
) -> dict[str, Any]:
    blend, created = blend_from(conn, business, profile, by)
    if not blend.picks:
        raise ValueError("this DNA has no style, medium or texture traits strong enough to save")
    p = dna.clean_profile(profile)
    pid = sl.save_preset(
        conn, business,
        {
            "name": name, "description": description or p.get("summary", "")[:600],
            "blend": blend.model_dump(mode="json"),
            "intensities": {k: v["value"] for k, v in p["intensities"].items()},
            "guidelines": guidelines_from(p),
            "cover_artwork_id": cover_artwork_id,
            "reference_asset_ids": reference_asset_ids or [],
            "scope": scope, "scope_id": scope_id or (by if scope == "person" else ""),
            "origin": "dna",
        },
        by, preset_id=preset_id,
    )  # fmt: skip
    if dna_profile_id is not None:
        conn.execute(
            "UPDATE style_preset SET dna_profile_id = %s WHERE id = %s AND business_id = %s",
            (dna_profile_id, pid, business),
        )
    return {"preset_id": str(pid), "picks": len(blend.picks), "created_styles": created}
