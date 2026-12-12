"""Saved creative directions (ADR 0031).

A direction is a reusable brief: artwork styles, slogan tone, garments, placement,
references, things to avoid and an equipment preset. `compose` turns a direction plus a
way of starting (an idea, references, "surprise me", or a follow-up action on one result)
into a short summary the person can edit and the generation configuration it stands for.
The summary *is* the run's direction text, so what the person reads is what the model is
told.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

import psycopg

GARMENTS: dict[str, str] = {
    "oversized_tee": "oversized tees",
    "tee": "classic tees",
    "hoodie": "hoodies",
    "crewneck": "crewneck sweatshirts",
    "tank": "tank tops",
    "long_sleeve": "long-sleeve tees",
    "hat": "hats",
}
PLACEMENTS: dict[str, str] = {
    "front_emblem_back_print": "a small front emblem and a bold back print",
    "front_only": "one front print",
    "back_only": "one back print",
    "full_front": "a large full-front graphic",
    "artwork_only": "artwork on its own (no garment yet)",
}
LETTERING: dict[str, str] = {
    "separate": (
        "Words: write one original slogan line for every piece in the tone above, but keep "
        "the picture itself free of lettering (typography_role none); the slogan is set "
        "separately as its own text layer so art and words can change independently."
    ),
    "in_art": "Words: slogan lettering may be drawn into the artwork when it helps.",
    "none": "Words: none. Pure illustration, no slogan.",
}
VARIETY: dict[str, tuple[str, int, int, int]] = {
    # label, creative_freedom, originality, similarity (lower = more different)
    "close": ("Stay close: keep every piece near the brief and the references.", 2, 2, 3),
    "balanced": ("Balanced: clearly different takes, all recognisably this direction.", 3, 3, 2),
    "explore": ("Explore further: push each piece somewhere unexpected.", 5, 5, 1),
}
TAGS: dict[str, tuple[str, str, str]] = {
    # tag -> (label, aspect, verdict)
    "favorite": ("Favorite", "subject", "like"),
    "would_wear": ("Would wear this", "product_suitability", "like"),
    "more_like_this": ("More like this", "style", "like"),
    "too_literal": ("Too literal", "meaning", "dislike"),
    "too_cartoony": ("Too cartoony", "style", "dislike"),
    "too_generic": ("Too generic", "meaning", "dislike"),
    "too_childish": ("Too childish", "style", "dislike"),
    "too_cluttered": ("Too busy", "composition", "dislike"),
    "too_simple": ("Too simple", "composition", "dislike"),
    "too_much_gym": ("Too much gym imagery", "subject", "dislike"),
    "needs_symbolism": ("Needs more symbolism", "meaning", "dislike"),
    "more_mature": ("More mature", "style", "dislike"),
    "more_artistic": ("More artistic", "style", "dislike"),
    "wrong_style": ("Wrong style", "style", "dislike"),
    "weak_slogan": ("Weak slogan", "slogan", "dislike"),
}
ELEMENTS: dict[str, str] = {
    "subject": "the subject or character",
    "style": "the illustration style",
    "composition": "the composition",
    "palette": "the colour palette",
    "slogan": "the slogan",
    "mood": "the mood",
}

Start = Literal[
    "idea", "references", "surprise", "keep_slogan", "collection", "combine", "front_emblem"
]


@dataclass
class Direction:
    id: UUID | None
    name: str
    art_styles: list[str] = field(default_factory=list)
    slogan_tone: str = ""
    garments: list[str] = field(default_factory=list)
    placement: str = "front_emblem_back_print"
    lettering: str = "separate"
    palette: list[str] = field(default_factory=list)
    reference_artwork_ids: list[str] = field(default_factory=list)
    reference_notes: str = ""
    avoid: list[str] = field(default_factory=list)
    avoid_areas: list[str] = field(default_factory=list)
    include_areas: list[str] = field(default_factory=list)
    equipment_preset_id: UUID | None = None
    notes: str = ""
    variety: str = "balanced"
    quantity: int = 4
    # Art direction settings (ADR 0033).
    controls: dict[str, Any] = field(default_factory=dict)
    interpretations: list[str] = field(default_factory=list)
    audience: str = ""
    subject_matter: str = ""
    meaning: str = ""
    avoid_look: list[str] = field(default_factory=list)
    reference_traits: list[dict[str, Any]] = field(default_factory=list)
    reference_guidance: str = ""
    type_layout: str = "above"
    # The Visual Style Studio blend (ADR 0034), with its custom styles' definitions.
    style_blend: dict[str, Any] = field(default_factory=dict)


COLUMNS = (
    "id", "name", "art_styles", "slogan_tone", "garments", "placement", "lettering", "palette",
    "reference_artwork_ids", "reference_notes", "avoid", "avoid_areas", "include_areas",
    "equipment_preset_id", "notes", "variety", "quantity", "controls", "interpretations",
    "audience", "subject_matter", "meaning", "avoid_look", "reference_traits",
    "reference_guidance", "type_layout", "style_blend",
)  # fmt: skip


def load(conn: psycopg.Connection, business: UUID, direction_id: UUID) -> Direction | None:
    row = conn.execute(
        f"SELECT {', '.join(COLUMNS)} FROM creative_direction "  # noqa: S608 - fixed names
        "WHERE id = %s AND business_id = %s",
        (direction_id, business),
    ).fetchone()
    if row is None:
        return None
    d = dict(zip(COLUMNS, row, strict=True))
    d["reference_artwork_ids"] = [str(x) for x in d["reference_artwork_ids"] or []]
    d["reference_traits"] = with_artwork_traits(d["reference_traits"], d["reference_artwork_ids"])
    return Direction(**d)


MAX_REFERENCES = 12  # artwork and uploads together, as the API accepts


def with_artwork_traits(traits: Any, artwork_ids: list[str]) -> list[dict[str, Any]]:
    """The stored reference traits plus an empty one for each artwork reference that has
    none yet. Directions saved before ADR 0033 kept only `reference_artwork_ids`, so their
    references would otherwise show no trait controls and could not be studied."""
    out = [dict(t) for t in traits or [] if isinstance(t, dict) and t.get("id")]
    have = {str(t["id"]) for t in out}
    for a in artwork_ids:
        if len(out) >= MAX_REFERENCES:
            break
        if str(a) not in have:
            out.append({"kind": "artwork", "id": str(a), "aspects": [], "guidance": ""})
            have.add(str(a))
    return out


def output_types(d: Direction) -> list[str]:
    """What a run from this direction makes."""
    if d.placement == "artwork_only" or not d.garments:
        return ["artwork"]
    out = []
    if any(g != "hat" for g in d.garments):
        out.append("apparel")
    if "hat" in d.garments:
        out.append("headwear")
    return out


def _join(xs: list[str]) -> str:
    xs = [x for x in xs if x]
    if len(xs) <= 1:
        return "".join(xs)
    return ", ".join(xs[:-1]) + " and " + xs[-1]


@dataclass
class Brief:
    start: Start = "surprise"
    idea: str = ""
    reference_ids: list[str] = field(default_factory=list)
    reference_titles: list[str] = field(default_factory=list)
    artwork_title: str = ""
    slogan: str = ""
    design_feedback: list[str] = field(default_factory=list)
    combine: list[tuple[str, list[str]]] = field(default_factory=list)  # (title, elements)
    combine_slogans: list[str] = field(default_factory=list)  # per combine pick, in order
    variety: str | None = None
    quantity: int | None = None
    equipment_name: str = ""
    # The six settings chosen for this batch (they start from the direction's).
    controls: dict[str, Any] | None = None
    interpretations: list[str] | None = None
    # The style blend for this batch (None = the direction's own).
    styles: dict[str, Any] | None = None


def reference_text(d: Direction) -> str:
    """What the direction learned from its reference images: the combined guidance, else
    each reference's own (ADR 0033)."""
    text = " ".join(d.reference_guidance.split())
    if not text:
        text = " ".join(
            " ".join(str(t.get("guidance") or "").split())
            for t in d.reference_traits
            if isinstance(t, dict) and t.get("guidance")
        )
    return text[:1500]


def art_direction(d: Direction, b: Brief, pair_with: str | None = None) -> Any:
    """The run's structured art direction (ADR 0033): the direction's settings, changed
    by what was chosen for this batch."""
    from idea_factory.generation.creative import art_direction as adm
    from idea_factory.generation.creative import visual_styles as vs

    controls = {**(d.controls or {}), **(b.controls or {})}
    controls = {k: v for k, v in controls.items() if k in adm.ArtControls.model_fields and v}
    placement = "front_emblem" if b.start == "front_emblem" else d.placement
    return adm.ArtDirection.model_validate(
        {
            "controls": controls,
            "interpretations": (
                b.interpretations if b.interpretations is not None else d.interpretations
            ),
            "audience": d.audience,
            "subject": d.subject_matter,
            "meaning": d.meaning,
            "avoid_look": d.avoid_look,
            "reference_guidance": reference_text(d),
            "placement": placement,
            "garments": d.garments,
            "type_layout": d.type_layout,
            "lettering": d.lettering,
            "pair_with": pair_with if b.start == "front_emblem" else None,
            "styles": vs.parse_blend(
                b.styles if b.styles is not None else d.style_blend
            ).model_dump(mode="json"),
        }
    )


def summary(d: Direction, b: Brief) -> str:
    """The short brief shown (and editable) before generating; it is the run's direction."""
    n = b.quantity or d.quantity
    variety = b.variety or d.variety
    lines = [f"Creative direction: {d.name}."]
    # Lines that must survive shortening: what to make, how words are handled, what to avoid.
    keep: set[int] = {0, 1}
    if b.start == "keep_slogan":
        lines.append(
            f'Keep this slogan exactly: "{b.slogan}". Make {n} new artworks for it, each a '
            f"different visual idea (not a redraw of “{b.artwork_title}”)."
        )
    elif b.start == "collection":
        lines.append(
            f"Build a coordinated collection of {n} pieces around “{b.artwork_title}”: shared "
            "style and palette, a different subject or angle in each piece."
        )
    elif b.start == "front_emblem":
        lines.append(
            f"Design {n} small front chest emblems that pair with “{b.artwork_title}” on the "
            "back: take one motif or symbol from it, simplify it, keep its palette and line "
            "quality, readable at 3 to 4 inches, so front and back read as one identity. "
            "Not a shrunken copy of the back piece."
        )
    elif b.start == "combine":
        parts = []
        for i, (t, els) in enumerate(b.combine):
            line = b.combine_slogans[i] if i < len(b.combine_slogans) else ""
            names = [
                f'the slogan "{line}"' if e == "slogan" and line else ELEMENTS.get(e, e)
                for e in els
            ]
            parts.append(f"{_join(names)} of “{t}”")
        lines.append(f"Combine {_join(parts)} into {n} new pieces.")
    else:
        lines.append(
            f"Make {n} clearly different interpretations of the brief: vary the subject, "
            "composition and concept, not just the colours."
        )
    lines.append(VARIETY.get(variety, VARIETY["balanced"])[0])
    if b.start == "idea" and b.idea.strip():
        lines.append(f"Idea: {' '.join(b.idea.split())}")
    elif b.start == "surprise":
        lines.append(
            "No fixed idea: surprise me with directions I have not seen, inside this direction."
        )
    if b.start == "references" and b.reference_titles:
        lines.append(
            f"Use these references for mood and quality, never copied: {_join(b.reference_titles)}."
        )
    garments = [GARMENTS.get(g, g.replace("_", " ")) for g in d.garments]
    if garments and d.placement != "artwork_only":
        lines.append(f"Garments: {_join(garments)}. Layout: {PLACEMENTS[d.placement]}.")
    if d.art_styles:
        lines.append(f"Artwork: {_join(d.art_styles)}.")
    if d.palette:
        lines.append(f"Colours: {_join(d.palette)}.")
    # The look in one line. Audience, subject matter, meaning, looks to avoid and what was
    # learned from references travel to every stage as the run's structured art direction
    # (config art_direction), so they are not repeated in this text.
    keep.add(len(lines))
    lines.append(f"Look: {short_look(art_direction(d, b))}.")
    if (
        d.lettering != "none"
        and d.slogan_tone.strip()
        and b.start not in ("keep_slogan", "front_emblem")
    ):
        lines.append(f"Slogan tone: {d.slogan_tone.strip()}.")
    if b.start == "front_emblem":
        keep.add(len(lines))
        lines.append("Words: none on the emblem (typography_role none); it is a pure mark.")
    elif b.start != "keep_slogan":
        keep.add(len(lines))
        lines.append(LETTERING[d.lettering])
    elif d.lettering == "separate":
        keep.add(len(lines))
        lines.append(
            "Words: the slogan above is set separately as its own text layer. Keep the "
            "picture itself free of lettering (typography_role none)."
        )
    if d.reference_notes.strip():
        lines.append(f"References: {d.reference_notes.strip()}")
    if d.notes.strip():
        lines.append(d.notes.strip())
    if b.design_feedback:
        lines.append(f"Feedback on the source design: {'; '.join(b.design_feedback)}.")
    if d.avoid:
        keep.add(len(lines))
        lines.append(f"Avoid: {_join(d.avoid)}.")
    if b.equipment_name:
        lines.append(f"Equipment: {b.equipment_name}.")
    return _fit(lines, keep, SUMMARY_MAX)


SUMMARY_MAX = 1500


def short_look(ad: Any, *, styles: bool = False) -> str:
    """The look in one line. The summary leaves the style blend out (it travels to every
    stage as the run's art direction and would crowd the brief); views show it."""
    from idea_factory.generation.creative import art_direction as adm

    return adm.short(ad, styles=styles) or "Symbolic"


def _fit(lines: list[str], keep: set[int], limit: int) -> str:
    """Shorten optional lines, last first, so the required ones always fit."""
    out = list(lines)
    for i in reversed(range(len(out))):
        over = len("\n".join(x for x in out if x)) - limit
        if over <= 0:
            break
        if i in keep:
            continue
        cut = len(out[i]) - over - 1
        out[i] = out[i][:cut].rstrip() + "…" if cut > 40 else ""
    return "\n".join(x for x in out if x)[:limit]


def config(
    d: Direction,
    b: Brief,
    text: str,
    *,
    project_id: UUID | None,
    equipment: dict[str, Any] | None,
    source_id: str | None = None,
) -> dict[str, Any]:
    """The generation configuration a direction and a way of starting stand for."""
    variety = b.variety or d.variety
    _, freedom, originality, similarity = VARIETY.get(variety, VARIETY["balanced"])
    outputs = ["collections"] if b.start == "collection" else output_types(d)
    cfg: dict[str, Any] = {
        "output_types": outputs,
        "quantity": b.quantity or d.quantity,
        "direction": text[:1500],
        "creative_freedom": freedom,
        "originality": originality,
        "similarity": similarity,
        "styles": d.art_styles[:8],
        "palette": d.palette[:8],
        "areas": [
            *({"area": a, "state": "include", "strength": "soft"} for a in d.include_areas),
            *({"area": a, "state": "exclude", "strength": "strict"} for a in d.avoid_areas),
        ],
        "keywords": [
            {"keyword": w[:80], "state": "exclude", "strength": "soft"}
            for w in d.avoid
            if len(w.strip()) >= 2
        ][:40],
        "exploration": "hybrid" if d.include_areas else "unrestricted",
        "direction_id": str(d.id) if d.id else None,
    }
    if project_id is not None:
        cfg["project_id"] = str(project_id)
        cfg["exploration"] = "project"
    if equipment:
        cfg["equipment"] = equipment
    refs = b.reference_ids if b.start != "surprise" or b.reference_ids else []
    if refs:
        cfg["similar_to"] = [{"kind": "artwork", "id": r} for r in refs[:12]]
        # Follow-ups keep the references they started from; the result they start from
        # is their source, and the exploration stays as it was.
        if b.start in ("references", "combine"):
            cfg["exploration"] = "similarity"
        if b.start == "combine":
            cfg["novelty"] = "combination"
    if source_id and b.start in ("keep_slogan", "collection", "front_emblem"):
        cfg["source"] = {"kind": "artwork", "id": source_id}
    if b.start == "front_emblem" and source_id:
        # The back piece is the emblem's reference: its motif and palette, never a copy.
        cfg["similar_to"] = [{"kind": "artwork", "id": source_id}]
        cfg["exploration"] = "similarity"
        cfg["similarity"] = 3
        cfg["aspect"] = "square"
        cfg["output_types"] = ["apparel"] if output_types(d) != ["artwork"] else ["artwork"]
    if b.start == "collection":
        cfg["collection_name"] = f"{b.artwork_title[:60]} collection" if b.artwork_title else ""
    cfg["art_direction"] = art_direction(
        d, b, pair_with=source_id if b.start == "front_emblem" else None
    ).model_dump(mode="json")
    return cfg


# Slogans ---------------------------------------------------------------------------------


def concept_slogan(conn: psycopg.Connection, artwork_id: UUID) -> str:
    """The slogan the concept that made this artwork wrote (also when it was kept out of the
    picture), or the lettering in its brief."""
    row = conn.execute(
        """SELECT c.concept->'slogan'->>'text', w.brief->'typography'->>'text'
           FROM artwork w
           LEFT JOIN creative_concept c
             ON c.artwork_id = w.id OR c.id::text = w.brief->>'concept_id'
           WHERE w.id = %s LIMIT 1""",
        (artwork_id,),
    ).fetchone()
    if row is None:
        return ""
    return str(row[0] or row[1] or "").strip()[:80]


def ensure_concept_slogan(
    conn: psycopg.Connection, business: UUID, artwork_id: UUID, by: str
) -> None:
    """Record the concept's own slogan as the first option, once."""
    text = concept_slogan(conn, artwork_id)
    if not text:
        return
    conn.execute(
        """INSERT INTO design_slogan (business_id, artwork_id, text, source, created_by)
           VALUES (%s, %s, %s, 'concept', %s) ON CONFLICT DO NOTHING""",
        (business, artwork_id, text, by),
    )


def slogans(
    conn: psycopg.Connection, artwork_id: UUID, project_id: UUID | None
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT s.id, s.text, s.why, s.source, c.id IS NOT NULL, s.created_by, s.created_at
           FROM design_slogan s
           LEFT JOIN design_slogan_choice c ON c.slogan_id = s.id
                AND c.project_id IS NOT DISTINCT FROM %s
           WHERE s.artwork_id = %s
           ORDER BY s.created_at, (s.source <> 'concept'), s.text""",
        (project_id, artwork_id),
    ).fetchall()
    return [
        {"id": r[0], "text": r[1], "why": r[2], "source": r[3], "chosen": bool(r[4]),
         "created_by": r[5], "created_at": r[6]}
        for r in rows
    ]  # fmt: skip


def choose_slogan(
    conn: psycopg.Connection, artwork_id: UUID, slogan_id: UUID, project_id: UUID | None, by: str
) -> None:
    """One chosen slogan per artwork and project (or per artwork without a project). Each
    project keeps its own choice."""
    found = conn.execute(
        "SELECT business_id FROM design_slogan WHERE id = %s AND artwork_id = %s",
        (slogan_id, artwork_id),
    ).fetchone()
    if found is None:
        raise LookupError("no such slogan for this artwork")
    conn.execute(
        """INSERT INTO design_slogan_choice (business_id, artwork_id, slogan_id, project_id,
                                             chosen_by)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (artwork_id,
                        coalesce(project_id, '00000000-0000-0000-0000-000000000000'::uuid))
           DO UPDATE SET slogan_id = EXCLUDED.slogan_id, chosen_by = EXCLUDED.chosen_by,
                         chosen_at = now()""",
        (found[0], artwork_id, slogan_id, project_id, by),
    )


def chosen_slogan(conn: psycopg.Connection, artwork_id: UUID, project_id: UUID | None) -> str:
    """The slogan chosen for this project; without one, the most recent choice elsewhere."""
    row = conn.execute(
        """SELECT s.text FROM design_slogan_choice c JOIN design_slogan s ON s.id = c.slogan_id
           WHERE c.artwork_id = %s
           ORDER BY (c.project_id IS NOT DISTINCT FROM %s) DESC, c.chosen_at DESC LIMIT 1""",
        (artwork_id, project_id),
    ).fetchone()
    return str(row[0]) if row else ""


def design_feedback(
    conn: psycopg.Connection,
    artwork_id: UUID,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
) -> list[str]:
    """Quick feedback on one design, in plain words, for refining it. Feedback kept for one
    project or one creative direction only counts when refining in that project or
    direction."""
    rows = conn.execute(
        """SELECT DISTINCT tag FROM creative_feedback
           WHERE artwork_id = %s AND tag IS NOT NULL
             AND (scope <> 'project' OR project_id IS NOT DISTINCT FROM %s)
             AND (scope <> 'direction' OR direction_id IS NOT DISTINCT FROM %s)
           ORDER BY tag""",
        (artwork_id, project_id, direction_id),
    ).fetchall()
    return [TAGS[r[0]][0].lower() for r in rows if r[0] in TAGS]
