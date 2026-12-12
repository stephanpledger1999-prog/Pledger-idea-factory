"""Text-first creative development: concepts, critique, selection, art direction (ADR 0030).

1. Concepts: the reasoning model writes several concepts, each with an assigned creative
   strategy and niche angle, and a fingerprint (subject, concept, composition, typography,
   slogan structure, palette, character, style, commercial concept).
2. Alternatives (deep exploration only): radically different takes on the strongest ones.
3. Critique: an independent call scores every concept against a rubric and flags clichés
   and near-repeats. It never sees which concept the generator liked best.
4. Selection (local, deterministic): quality first, then diversity against the batch and
   the recent library, level by level (collection pieces may share style on purpose).
5. Art direction: the selected concepts become detailed briefs with an output-specific
   template; the render instruction ends with fixed rules (lettering, background).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import strategies as cs
from idea_factory.generation.creative.templates import Template

CONCEPT_VERSION = "concepts-v1"
CRITIQUE_VERSION = "critique-v1"
DIRECTION_VERSION = "direction-v1"
# Pipeline v2 (ADR 0032): concepts built on the creative study and the knowledge base,
# a critique panel of specialist lenses, art direction that states a purpose for every
# decision.
CONCEPT_VERSION_V2 = "concepts-v2"
CRITIQUE_VERSION_V2 = "critique-panel-v1"
DIRECTION_VERSION_V2 = "direction-v2"
# Art direction settings (ADR 0033): interpretation methods, the art director's review
# before anything is drawn, and a rewrite of concepts that fail it.
CONCEPT_VERSION_V3 = "concepts-v3"
DIRECTION_VERSION_V3 = "direction-v3"
# After the first real batch (run 976abecc): motifs spread across a batch, and a revise
# verdict rewrites the concept with the art director's concerns too.
CONCEPT_VERSION_V4 = "concepts-v4"
REVISION_VERSION = "concept-revision-v2"
REVISION_WORKFLOW = "creative_revision"
LENSES = (
    "creative_director", "graphic_designer", "illustrator", "typographer",
    "color_specialist", "cultural_researcher", "art_historian", "visual_storyteller",
    "experimental_artist", "production_designer",
)  # fmt: skip
LENS_FOCUS = {
    "creative_director": "is the idea worth making, does it answer the brief and the "
    "person's real intent",
    "graphic_designer": "hierarchy, composition, legibility at the product's size",
    "illustrator": "can it be drawn convincingly, is the image striking, what medium",
    "typographer": "only with words: the line's rhythm, voice and how lettering will carry it",
    "color_specialist": "whether the palette serves the emotion and the product",
    "cultural_researcher": "does it ring true to the audience's culture, insider accuracy, "
    "respect, nothing that community would find fake",
    "art_historian": "is it derivative of a known work or a movement cliche, what tradition "
    "it can learn from instead",
    "visual_storyteller": "is there a moment, a tension or a joke the viewer completes",
    "experimental_artist": "what braver version exists, which rule could be broken on purpose",
    "production_designer": "will it survive the intended process (inks, engraving, "
    "embroidery, print size)",
}

LEVELS = (
    "subject", "concept", "composition", "typography", "slogan_structure", "palette",
    "character", "style", "commercial_concept",
)  # fmt: skip
# Levels a coordinated collection is allowed to share on purpose.
COLLECTION_SHARED = frozenset({"style", "palette", "typography"})

CONCEPT_SYSTEM = (
    "You are the creative director of an independent design studio. You develop original "
    "concepts the way a professional studio does: a real idea first, then the image. You "
    "know the culture of every niche you work in. You never copy protected designs, never "
    "claim rights you do not have, and you say honestly when a concept draws on an existing "
    "work. Reply with JSON that matches the provided schema and nothing else."
)
CRITIC_SYSTEM = (
    "You are a demanding, fair creative critic at a design studio. You judge concepts "
    "before anything is drawn. You are allergic to clichés, generic AI imagery and "
    "repetition. You score honestly; most concepts are not 9s. Reply with JSON that matches "
    "the provided schema and nothing else."
)
DIRECTOR_SYSTEM = (
    "You are a senior art director writing production-ready briefs for an image model. "
    "You keep the concept's idea intact and make every visual decision explicit. You never "
    "claim rights you do not have. Reply with JSON that matches the provided schema and "
    "nothing else."
)


class Fingerprint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(max_length=80)
    concept: str = Field(max_length=120)
    composition: str = Field(max_length=80)
    typography: str = Field(max_length=80)
    slogan_structure: str = Field(max_length=60)
    palette: str = Field(max_length=80)
    character: str = Field(max_length=80)
    style: str = Field(max_length=80)
    commercial_concept: str = Field(max_length=100)


class Slogan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=80)
    structure: str = Field(max_length=60)  # wordplay, insider phrase, statement, question...
    why: str = Field(default="", max_length=200)


class IpRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work: str = Field(min_length=1, max_length=120)
    owner: str = Field(min_length=1, max_length=120)
    elements: str = Field(min_length=1, max_length=200)


class RuleBreak(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=2, max_length=61)
    why: str = Field(min_length=10, max_length=240)


class Concept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int = Field(ge=0, le=99)
    title: str = Field(min_length=3, max_length=100)
    strategy: str = Field(min_length=2, max_length=60)
    angle: str = Field(default="", max_length=160)
    core_idea: str = Field(min_length=20, max_length=500)
    message: str = Field(min_length=3, max_length=240)
    audience: str = Field(min_length=3, max_length=200)
    emotional_objective: str = Field(min_length=3, max_length=160)
    visual_idea: str = Field(min_length=20, max_length=700)
    symbols: list[str] = Field(default_factory=list, max_length=5)
    slogan: Slogan | None = None
    typography_role: Literal["none", "integrated", "headline", "primary"]
    style_direction: str = Field(min_length=3, max_length=200)
    medium: str = Field(min_length=3, max_length=120)
    palette_direction: str = Field(min_length=3, max_length=160)
    applications: list[str] = Field(min_length=1, max_length=6)
    originality: str = Field(min_length=10, max_length=300)
    ip_basis: Literal["original", "fan_art", "public_domain", "reference_inspired"]
    ip_references: list[IpRef] = Field(default_factory=list, max_length=5)
    fingerprint: Fingerprint
    # Pipeline v2: the study direction it develops, the knowledge it builds on, and any
    # principle it breaks on purpose.
    direction: str = Field(default="", max_length=80)
    influences: list[str] = Field(default_factory=list, max_length=5)
    rule_breaks: list[RuleBreak] = Field(default_factory=list, max_length=2)
    # Art direction settings (ADR 0033): how the idea is interpreted, and how the piece
    # connects to its audience and slogan without illustrating them literally.
    interpretation: Literal[
        "", "literal", "symbolic", "metaphorical", "psychological", "mythological",
        "abstract", "narrative", "atmospheric", "minimalist",
    ] = ""  # fmt: skip
    bridge: str = Field(default="", max_length=300)


class ProposedStrategy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{2,40}$")
    label: str = Field(min_length=3, max_length=80)
    method: str = Field(min_length=20, max_length=400)


class ConceptBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    niche_map: list[str] = Field(default_factory=list, max_length=24)
    concepts: list[Concept] = Field(min_length=1, max_length=30)
    proposed_strategies: list[ProposedStrategy] = Field(default_factory=list, max_length=2)


class Scores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    originality: int = Field(ge=1, le=10)
    emotional_impact: int = Field(ge=1, le=10)
    message_clarity: int = Field(ge=1, le=10)
    visual_potential: int = Field(ge=1, le=10)
    commercial_appeal: int = Field(ge=1, le=10)
    brief_fit: int = Field(ge=1, le=10)
    slogan_quality: int = Field(ge=0, le=10)  # 0 when the concept has no words
    cliche_risk: int = Field(ge=1, le=10)  # higher is worse


class Lens(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal[
        "creative_director", "graphic_designer", "illustrator", "typographer",
        "color_specialist", "cultural_researcher", "art_historian", "visual_storyteller",
        "experimental_artist", "production_designer",
    ]  # fmt: skip
    note: str = Field(min_length=5, max_length=240)


class Check(BaseModel):
    """One criterion of the art director's review before anything is drawn (ADR 0033)."""

    model_config = ConfigDict(extra="forbid")

    criterion: Literal[
        "originality", "storytelling", "literalness", "cartoon_traits", "maturity",
        "streetwear_credibility", "composition", "typography_fit", "preference_fit",
        "production", "style_fit",
    ]  # fmt: skip
    verdict: Literal["pass", "concern", "fail"]
    note: str = Field(default="", max_length=240)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int = Field(ge=0, le=99)
    scores: Scores
    verdict: Literal["develop", "revise", "drop"]
    generic_flags: list[str] = Field(default_factory=list, max_length=5)
    similar_to: list[str] = Field(default_factory=list, max_length=5)
    strengths: str = Field(default="", max_length=300)
    weaknesses: str = Field(default="", max_length=300)
    improvement: str = Field(default="", max_length=400)
    lenses: list[Lens] = Field(default_factory=list, max_length=6)
    checks: list[Check] = Field(default_factory=list, max_length=11)


class Critique(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviews: list[Review] = Field(min_length=1, max_length=40)


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    s = model.model_json_schema()
    return s


def concept_schema() -> dict[str, Any]:
    return _schema(ConceptBatch)


def critique_schema() -> dict[str, Any]:
    return _schema(Critique)


# Prompts ---------------------------------------------------------------------------------


def concept_prompt(
    *,
    output_label: str,
    mode_direction: str,
    direction: str,
    count: int,
    assignments: list[dict[str, str]],
    niche_labels: list[str],
    write_niche_map: bool,
    library_summary: list[str],
    taste: str = "",
    brand_locked: bool = False,
    original_only: bool = False,
    fan_art: bool = False,
    study: str = "",
    study_directions: list[str] | None = None,
    knowledge: str = "",
    art_direction: str = "",
) -> str:
    parts = [
        "CREATIVE CONCEPTS. Develop concepts before anything is drawn.",
        f"Output: {output_label}. {mode_direction}".strip(),
    ]
    if direction.strip():
        parts.append("Direction for this work:\n" + direction.strip())
    if study:
        parts.append("The creative study of this request:\n" + study)
    if art_direction:
        parts.append(art_direction)
    if niche_labels:
        parts.append("Niche: " + "; ".join(niche_labels) + ".")
    if write_niche_map:
        parts.append(
            "First write niche_map: 10 to 18 distinct angles this niche can be explored from "
            "(its culture, rituals, slang and humour, history, stories, identities, emotions, "
            "subgroups, premium and minimal expressions). Then spread the concepts across "
            "different angles."
        )
    parts.append(
        f"Write exactly {count} concepts (ref 0..{count - 1}). Each one uses the creative "
        "strategy and angle assigned below. A strategy changes how the idea is formed, not "
        "just its style: follow its method and answer its questions."
    )
    lines = []
    dirs = study_directions or []
    for i, a in enumerate(assignments):
        s = cs.get(a["strategy"])
        how = cs.describe(s) if s else a.get("method", a["strategy"])
        angle = f" Angle: {a['angle']}." if a.get("angle") else ""
        interp = (
            f" Interpretation: {adm.describe(a['interpretation'])}."
            if a.get("interpretation")
            else ""
        )
        lead = f" Develop study direction: {dirs[i % len(dirs)]}" if dirs else ""
        lines.append(f"ref {i}: strategy {a['strategy']} — {how}{angle}{interp}{lead}")
    parts.append("\n".join(lines))
    if dirs:
        parts.append(
            "Each concept develops the study direction named on its line through its "
            "strategy (set direction to that direction's name), so the batch covers "
            "different directions instead of variations of one."
        )
    parts.append(
        "Rules for every concept:\n"
        "- A real idea with a point of view: what it says, to whom, and why they care.\n"
        "- Not the first image anyone would think of. Avoid generic AI imagery: no default "
        "epic hero poses, glowing auras, random lightning, stock motivational lines.\n"
        "- Concepts must differ in idea, composition and structure, not only in subject, "
        "wording or colour.\n"
        "- Spread the motifs: no more than two concepts may share a central motif or "
        "object (for example several empty suits of armour, or several spines), and no "
        "two may share a crop or viewpoint.\n"
        "- Words: typography_role says whether lettering is part of the piece. Illustration "
        "and lettering may work together. When there are words, write the exact line in "
        "slogan.text (original, under 8 words, no famous slogans or lyrics) and name its "
        "structure (wordplay, insider phrase, statement, question, command, number, joke).\n"
        "- applications: where it would be sold or used (for example tee front, back print, "
        "cap front, poster, tumbler wrap, engraved panel, sticker).\n"
        "- fingerprint: short neutral labels (2 to 6 words each) for subject, concept, "
        "composition, typography ('none' if no text), slogan_structure ('none'), palette, "
        "character ('none'), style and commercial_concept. Use plain words so concepts can "
        "be compared."
    )
    if any(a.get("interpretation") for a in assignments):
        parts.append(
            "- interpretation: the method named on the concept's line; really use it (a "
            "symbolic concept is a symbol, not a scene with a symbol in it). bridge: one "
            "sentence on how the piece connects to its audience and its slogan without "
            "illustrating either literally."
        )
    if knowledge:
        parts.append(
            "Knowledge to build on (principles with their reasons; reason with them, do not "
            "paste their names into the image):\n" + knowledge
        )
        parts.append(
            "- influences: the keys of the entries above (or from the study) that the concept "
            "actually builds on, 1 to 4. A concept that deliberately breaks one of them for a "
            "reason lists it in rule_breaks with why breaking it serves the idea."
        )
    if fan_art:
        parts.append(
            "These are fan-art concepts: ip_basis fan_art, and name every franchise and its "
            "owner in ip_references. They stay in creative exploration."
        )
    elif original_only:
        parts.append("Every concept must be original: no existing characters, logos or IP.")
    else:
        parts.append(
            "Prefer original, commercially usable concepts. If a concept draws on any "
            "existing work, set ip_basis honestly and list it in ip_references."
        )
    if brand_locked:
        parts.append(
            "Stay inside the identity described in the direction: these pieces belong to one "
            "brand or project and may share style, palette and type on purpose, but each needs "
            "its own idea."
        )
    if taste:
        parts.append(taste)
    if library_summary:
        parts.append(
            "Already in the library (do not repeat these ideas, compositions or slogan "
            "shapes):\n- " + "\n- ".join(library_summary[:25])
        )
    parts.append(
        "If you used a way of thinking that is not in the strategy list and is genuinely "
        "useful, describe it in proposed_strategies (optional).\n"
        'Return {"niche_map": [...], "concepts": [...], "proposed_strategies": [...]}.'
    )
    return "\n\n".join(parts)


def alternatives_prompt(
    concepts: list[dict[str, Any]],
    count: int,
    start_ref: int,
    strategy_names: list[str],
    brief: str = "",
) -> str:
    """`brief` repeats the original request (output, direction, rights rules), so the
    alternatives answer the same brief and not just the concept list."""
    listed = "\n".join(f"- {c['title']} ({c['strategy']}): {c['core_idea']}" for c in concepts[:8])
    return (
        "CREATIVE CONCEPTS (ALTERNATIVES).\n"
        + (f"The brief:\n{brief}\n\n" if brief else "")
        + "These concepts exist:\n"
        + listed
        + f"\n\nWrite {count} radically different alternatives (refs {start_ref}.."
        f"{start_ref + count - 1}): same brief, but a different idea, structure and "
        "composition each, using these strategies in order: "
        + ", ".join(strategy_names)
        + ". Do not restyle the existing ones. Same rules and fields as before: exact "
        "slogan text when there are words, fingerprint labels, honest ip_basis.\n"
        'Return {"niche_map": [], "concepts": [...], "proposed_strategies": []}.'
    )


def critique_prompt(
    concepts: list[dict[str, Any]],
    brief: str,
    library_summary: list[str],
    collection: bool,
    *,
    study: str = "",
    panel: bool = False,
    art_direction: str = "",
) -> str:
    items = []
    for c in concepts:
        slogan = c.get("slogan") or {}
        items.append(
            json.dumps(
                {
                    "ref": c["ref"],
                    "title": c["title"],
                    "strategy": c["strategy"],
                    "idea": c["core_idea"],
                    "message": c["message"],
                    "audience": c["audience"],
                    "visual": c["visual_idea"],
                    "words": slogan.get("text", ""),
                    "applications": c["applications"],
                    **({"builds_on": c["influences"]} if c.get("influences") else {}),
                    **(
                        {"breaks": [r["key"] for r in c["rule_breaks"]]}
                        if c.get("rule_breaks")
                        else {}
                    ),
                    **(
                        {"interpretation": c["interpretation"], "bridge": c.get("bridge", "")}
                        if c.get("interpretation")
                        else {}
                    ),
                },
                ensure_ascii=False,
            )
        )
    parts = [
        "CONCEPT CRITIQUE. Review every concept below against the brief.",
        "Brief:\n" + brief.strip()[:2500],
        "Concepts:\n" + "\n".join(items),
        "Score each 1-10: originality, emotional_impact, message_clarity, visual_potential "
        "(will it make a striking image), commercial_appeal (would its audience buy it on a "
        "product), brief_fit; slogan_quality 1-10 when it has words, 0 when it has none; "
        "cliche_risk 1-10 (10 = a cliché anyone would make). Flag generic elements in "
        "generic_flags. In similar_to name concepts in this list (by ref) or library pieces "
        "(by title) it repeats in idea or composition. verdict: develop, revise or drop. "
        "improvement: one concrete change that would make it stronger.",
    ]
    if study:
        parts.insert(2, "What the person wants (from the study):\n" + study)
    if art_direction:
        parts.append(art_direction)
        parts.append(adm.review_text())
    if panel:
        parts.append(
            "Review as a panel of specialists, each with their own expertise. In lenses, "
            "give a one-line note from each role that has something specific to say about "
            "this concept (at most 5 roles per concept; skip roles with nothing to add):\n"
            + "\n".join(f"- {k}: {v}" for k, v in LENS_FOCUS.items())
            + "\nThe scores and verdict are the panel's combined judgement. A deliberate "
            "rule break that serves the idea is a strength, not a fault."
        )
    if collection:
        parts.append(
            "These belong to one collection: shared style and palette are intended; judge "
            "whether each piece still has its own idea and role."
        )
    if library_summary:
        parts.append("Library pieces:\n- " + "\n- ".join(library_summary[:25]))
    parts.append('Return {"reviews": [...]}, one review per concept.')
    return "\n\n".join(parts)


def direction_prompt(
    selected: list[dict[str, Any]],
    reviews: dict[int, dict[str, Any]],
    templates: dict[int, Template],
    *,
    mode_label: str,
    brief: str,
    aspect: str,
    knowledge: dict[int, str] | None = None,
    decisions: bool = False,
    art_direction: str = "",
) -> str:
    blocks = []
    for n, c in enumerate(selected):
        t = templates[c["ref"]]
        r = reviews.get(c["ref"], {})
        blocks.append(
            f"Concept {n} (concept_ref {c['ref']}, template {t.key}: {t.label}):\n"
            + json.dumps({k: v for k, v in c.items() if k != "fingerprint"}, ensure_ascii=False)
            + f"\nTemplate requirements: {t.direction}"
            + (
                f"\nCritic's improvement to apply: {r['improvement']}"
                if r.get("improvement")
                else ""
            )
            + (
                "\nPanel notes: " + "; ".join(f"{x['role']}: {x['note']}" for x in r["lenses"])
                if r.get("lenses")
                else ""
            )
            + (
                f"\nKnowledge this concept builds on:\n{knowledge[c['ref']]}"
                if knowledge and knowledge.get(c["ref"])
                else ""
            )
        )
    parts = [
        "ART DIRECTION. Turn each concept into a detailed artwork brief for an image model. "
        "Keep the concept's idea, message and words; apply the critic's improvement.",
        f"Mode: {mode_label}.",
        "Brief:\n" + brief.strip()[:2000],
        "\n\n".join(blocks),
        "For each concept write one brief (same order) with: title, description (what the "
        "piece is and why it works), style, subject, mood, palette (2-6 colours), "
        "composition (layout, focal point, scale, negative space), visual_hierarchy (what "
        "the eye sees first, second, third), medium (how it looks made), background, "
        "categories (1-4 short names), techniques, audience, message, emotional_objective, "
        "typography (text exactly as in the concept or empty; lettering style; placement; "
        "how it integrates with the image), product_applications, ip_basis, ip_references, "
        "concept_ref, strategy, aspect, and render_prompt.",
        "render_prompt is the complete instruction for the image model: subject, scene, "
        "composition and viewpoint, light, palette, medium and finish, and, when there are "
        "words, the exact text in quotes with its lettering and placement. No signature or "
        "watermark. Never describe a product mockup unless the template asks for one.",
    ]
    if decisions:
        parts.append(
            "decisions: 4 to 8 key art-direction decisions for each brief (composition, "
            "hierarchy, typography, color, illustration, symbolism, light, texture, space, "
            "production). Each states the choice, its purpose (what it does for the idea, "
            "the emotion or the viewer; not a restatement of the choice), and the knowledge "
            "keys it applies (from the concept's list, or empty). Every decision must have a "
            "reason; drop decoration that has none. The render_prompt must carry out these "
            "decisions in concrete visual terms."
        )
    if art_direction:
        parts.append(art_direction)
        parts.append(
            "The render_prompt must carry out these settings in concrete visual terms: the "
            "concept's interpretation method, the maturity, intensity and level of detail, "
            "how much gym imagery and anime influence, the garment layout and the use of "
            "the garment colour; and it must not describe any of the looks to avoid. Keep "
            "the audience out of the picture unless the concept puts them there."
            + (" Include one decision on the interpretation." if decisions else "")
        )
    if aspect in ("square", "portrait", "landscape"):
        parts.append(f"Every brief uses aspect {aspect}.")
    parts.append('Return {"briefs": [...]}.')
    return "\n\n".join(parts)


# What a revision sees of a concept: its own fields, not the pipeline's bookkeeping (ids,
# selection, template), which the strict Concept model would reject if echoed back.
_REVISABLE = frozenset(Concept.model_fields) - {"fingerprint"}


def revision_prompt(
    concepts: list[tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]]],
    *,
    brief: str,
    art_direction: str,
    taste: str = "",
) -> str:
    """CONCEPT REVISION: the concepts the art director failed, each with what failed, to
    be rewritten before any image is made. Same refs; the idea may change, the brief and
    the settings may not. The person's taste applies as it did when the concepts were
    written: not to exploration concepts, which were written free of it."""
    blocks = []
    for c, review, fails in concepts:
        why = "; ".join(
            f"{f['criterion']} ({f.get('verdict', 'fail')}): {f.get('note', '')}".strip()
            for f in fails
        )
        exploring = bool((c.get("selection") or {}).get("exploration"))
        blocks.append(
            json.dumps({k: v for k, v in c.items() if k in _REVISABLE}, ensure_ascii=False)
            + f"\nWhat to fix: {why}"
            + (f"\nThe critic's improvement: {review['improvement']}"
               if review and review.get("improvement") else "")
            + ("\nAn exploration concept: keep it free of the person's taste below."
               if exploring and taste else "")
        )  # fmt: skip
    parts = [
        "CONCEPT REVISION. The art director sent these concepts back before any image "
        "was made. Rewrite each one so it passes: keep what works, fix exactly what it "
        "flagged (fails and concerns), and keep its ref, strategy and interpretation "
        "method.",
        "The brief:\n" + brief.strip()[:2500],
        art_direction,
        taste,
        "Concepts to revise:\n" + "\n\n".join(blocks),
        "Return every concept complete with the same fields as before (and the same "
        "ref), including a fresh fingerprint. Do not illustrate the slogan or the "
        "audience literally; do not use any of the looks to avoid.\n"
        'Return {"niche_map": [], "concepts": [...], "proposed_strategies": []}.',
    ]
    return "\n\n".join(p for p in parts if p)


def parse_revisions(data: Any, refs: set[int]) -> dict[int, dict[str, Any]]:
    """Revised concepts by their original ref; anything invalid or unknown is dropped (the
    original then stays)."""
    out: dict[int, dict[str, Any]] = {}
    items = data.get("concepts") if isinstance(data, dict) else None
    for raw in items or []:
        if isinstance(raw, dict):
            raw = {k: v for k, v in raw.items() if k in Concept.model_fields}
        try:
            c = Concept.model_validate(raw)
        except ValidationError:
            continue
        if c.ref not in refs or c.ref in out:
            continue
        if c.ip_basis in ("fan_art", "reference_inspired") and not c.ip_references:
            continue
        if c.ip_basis == "original" and c.ip_references:
            c.ip_basis = "reference_inspired"
        if c.typography_role != "none" and not (c.slogan and c.slogan.text.strip()):
            c.typography_role = "none"
        out[c.ref] = c.model_dump()
    return out


# Parsing and selection -------------------------------------------------------------------


def parse_concepts(data: Any, *, start_ref: int = 0) -> tuple[ConceptBatch | None, list[str]]:
    """Validate a concept batch; drop invalid concepts individually, renumber refs."""
    if not isinstance(data, dict) or not isinstance(data.get("concepts"), list):
        return None, ["no concepts array"]
    errors: list[str] = []
    good: list[Concept] = []
    for i, raw in enumerate(data["concepts"]):
        try:
            c = Concept.model_validate(raw)
        except ValidationError as exc:
            errors.append(f"concept {i}: {str(exc.errors(include_url=False))[:300]}")
            continue
        if c.ip_basis in ("fan_art", "reference_inspired") and not c.ip_references:
            errors.append(f"concept {i}: names no source for {c.ip_basis}")
            continue
        if c.ip_basis == "original" and c.ip_references:
            c.ip_basis = "reference_inspired"
        if c.typography_role != "none" and not (c.slogan and c.slogan.text.strip()):
            c.typography_role = "none"
        good.append(c.model_copy(update={"ref": start_ref + len(good)}))
    if not good:
        return None, errors or ["no valid concepts"]
    proposed = []
    for p in data.get("proposed_strategies") or []:
        try:
            proposed.append(ProposedStrategy.model_validate(p))
        except ValidationError:
            continue
    niche = [str(a)[:160] for a in (data.get("niche_map") or []) if str(a).strip()][:24]
    return ConceptBatch(niche_map=niche, concepts=good, proposed_strategies=proposed), errors


def parse_critique(data: Any, refs: set[int]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    items = data.get("reviews") if isinstance(data, dict) else None
    for raw in items or []:
        try:
            r = Review.model_validate(raw)
        except ValidationError:
            continue
        if r.ref in refs and r.ref not in out:
            out[r.ref] = r.model_dump()
    return out


def quality(review: dict[str, Any] | None, has_words: bool, method: str = "") -> float:
    """One 0-10 number from a review: craft and appeal up, cliché down, verdict counts."""
    if not review:
        return 5.0
    s = review["scores"]
    keys = [
        "originality", "emotional_impact", "message_clarity", "visual_potential",
        "commercial_appeal", "brief_fit",
    ]  # fmt: skip
    vals = [float(s[k]) for k in keys]
    weights = [1.4, 1.1, 0.9, 1.2, 1.0, 1.2]
    if has_words and s.get("slogan_quality", 0) > 0:
        vals.append(float(s["slogan_quality"]))
        weights.append(1.0)
    base = sum(v * w for v, w in zip(vals, weights, strict=True)) / sum(weights)
    base -= max(0.0, float(s["cliche_risk"]) - 5) * 0.35
    base += {"develop": 0.3, "revise": 0.0, "drop": -2.0}[review["verdict"]]
    base -= adm.check_penalty(review, method)
    return round(max(0.0, min(10.0, base)), 3)


def select(
    concepts: list[dict[str, Any]],
    reviews: dict[int, dict[str, Any]],
    count: int,
    *,
    similarity: Any,
    library: list[dict[str, str]],
    collection: bool = False,
    diversity_weight: float = 1.0,
    explore_from: int | None = None,
    reserve_within: int | None = None,
) -> list[dict[str, Any]]:
    """Greedy quality + diversity selection (maximal marginal relevance).

    `similarity(a, b)` compares two fingerprints and returns {level: 0..1}. A candidate is
    penalised for every level it repeats against the pieces already chosen and against
    the recent library; a collection may share style, palette and typography.

    With `explore_from` (Creative DNA in use) concepts from that ref on were written free
    of taste, and about one pick in three is reserved for them so taste cannot narrow
    everything. `reserve_within` is how many picks are actually rendered (the rest are
    spares): the reserved exploration picks fall inside that many."""
    scored = [
        (
            c,
            quality(
                reviews.get(c["ref"]),
                bool((c.get("slogan") or {}).get("text")),
                str(c.get("interpretation") or ""),
            ),
        )
        for c in concepts
    ]
    keep = [x for x in scored if (reviews.get(x[0]["ref"]) or {}).get("verdict") != "drop"]
    limit = min(count, reserve_within or count)
    # Dropped concepts come back only if the kept ones cannot fill the rendered picks;
    # otherwise they can at most be spares, after every kept concept.
    pool = keep if len(keep) >= limit else scored
    spares = [x for x in scored if x not in keep] if pool is keep else []
    chosen: list[dict[str, Any]] = []
    explore_min = 0 if explore_from is None or limit < 2 else max(1, round(limit / 3))

    def exploring(c: dict[str, Any]) -> bool:
        return explore_from is not None and c["ref"] >= explore_from

    while pool and len(chosen) < count:
        best, best_val, best_info = None, -1e9, {}
        need = explore_min - sum(1 for c in chosen if exploring(c))
        candidates = pool
        if need > 0 and len(chosen) < limit and need >= limit - len(chosen):
            candidates = [x for x in pool if exploring(x[0])] or pool
        for c, q in candidates:
            rep_batch = _repeats(
                c["fingerprint"], [x["fingerprint"] for x in chosen], similarity, collection
            )
            rep_lib = _repeats(c["fingerprint"], library, similarity, False)
            penalty = diversity_weight * (0.9 * len(rep_batch) + 0.6 * len(rep_lib))
            val = q - penalty
            if val > best_val:
                best, best_val = c, val
                best_info = {"quality": q, "repeats_batch": rep_batch, "repeats_library": rep_lib}
        assert best is not None  # noqa: S101
        info = {**best_info, "value": round(best_val, 3), "exploration": exploring(best)}
        chosen.append({**best, "selection": info})
        pool = [x for x in pool if x[0]["ref"] != best["ref"]]
        if not pool and spares and len(chosen) < count:
            pool, spares = spares, []
    return chosen


def _repeats(
    fp: dict[str, str], others: list[dict[str, str]], similarity: Any, collection: bool
) -> list[str]:
    hit: set[str] = set()
    for o in others:
        for level, v in similarity(fp, o).items():
            if collection and level in COLLECTION_SHARED:
                continue
            if v >= 1.0:
                hit.add(level)
    return sorted(hit)
