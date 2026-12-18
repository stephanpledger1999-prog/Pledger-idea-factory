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

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import interpretation as ip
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
# The creative overhaul (ADR 0038): emotion first, a compelling subject, 8-12 competing
# candidates per piece, the visual desirability test, the low-effort guard, and a critique
# that judges only what would be seen (never the explanation).
CONCEPT_VERSION_V5 = "concepts-v5"
CRITIQUE_VERSION_V3 = "critique-panel-v2"
REVISION_VERSION_V3 = "concept-revision-v3"
REDEVELOP_VERSION = "concept-redevelop-v1"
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
    # The creative overhaul (ADR 0038): the emotion behind the theme, what the eye lands
    # on, what stops the scroll, and what a stranger gets from the image alone.
    emotional_core: str = Field(default="", max_length=240)
    hero_subject: str = Field(default="", max_length=120)
    visual_hook: str = Field(default="", max_length=240)
    wordless_read: str = Field(default="", max_length=240)
    # Creative interpretation (ADR 0039): the human experience it speaks to, the lens that
    # found the image, the decisions about the subject itself, and what the person sees
    # when choosing between concepts before anything is drawn.
    lens: ip.LensName = ""
    human_experience: str = Field(default="", max_length=240)
    subject_study: ip.SubjectStudy | None = None
    hidden_meaning: str = Field(default="", max_length=300)
    audience_connection: str = Field(default="", max_length=300)
    why_wear: str = Field(default="", max_length=300)
    typography_suggestion: str = Field(default="", max_length=200)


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
        "production", "style_fit", "subject_strength", "desirability",
    ]  # fmt: skip
    verdict: Literal["pass", "concern", "fail"]
    note: str = Field(default="", max_length=240)


class Gate(BaseModel):
    """The quality gate's extra questions (ADR 0039), 1 (no) .. 5 (without doubt)."""

    model_config = ConfigDict(extra="forbid")

    pose: int | None = Field(default=None, ge=1, le=5)
    audience: int | None = Field(default=None, ge=1, le=5)
    depth: int | None = Field(default=None, ge=1, le=5)
    silhouette: int | None = Field(default=None, ge=1, le=5)
    without_slogan: int | None = Field(default=None, ge=1, le=5)
    print: int | None = Field(default=None, ge=1, le=5)


def gate_share(gate: dict[str, Any] | None) -> float | None:
    """0..1 over the gate questions answered; None when fewer than four were."""
    if not isinstance(gate, dict):
        return None
    vals = [
        float(v)
        for k, v in gate.items()
        if k in ip.GATE and isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    if len(vals) < 4:
        return None
    return round((sum(vals) - len(vals)) / (4 * len(vals)), 3)


GATE_PASS = 0.4  # an average answer of about 2.6 of 5


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int = Field(ge=0, le=99)
    scores: Scores
    # replace_subject (ADR 0038): keep the emotion, find a stronger subject; drop = abandon.
    verdict: Literal["develop", "revise", "replace_subject", "drop"]
    generic_flags: list[str] = Field(default_factory=list, max_length=5)
    similar_to: list[str] = Field(default_factory=list, max_length=5)
    strengths: str = Field(default="", max_length=300)
    weaknesses: str = Field(default="", max_length=300)
    improvement: str = Field(default="", max_length=400)
    lenses: list[Lens] = Field(default_factory=list, max_length=6)
    checks: list[Check] = Field(default_factory=list, max_length=13)
    desirability: amb.Desirability | None = None
    gate: Gate | None = None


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
    development: str = "",
    written: list[str] | None = None,
) -> str:
    """`development` is the overhaul's process and standards (ambition.concept_rules);
    `written` lists concepts already written for this batch by an earlier call, when the
    candidates are written in several calls."""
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
        lens = f" Lens: {ip.describe(a['lens'])}." if a.get("lens") else ""
        lines.append(f"ref {i}: strategy {a['strategy']} — {how}{angle}{interp}{lens}{lead}")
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
    if development:
        parts.append(development)
        parts.append(
            "- Fill emotional_core, hero_subject, visual_hook and wordless_read for every "
            "concept. These are competing candidates: make each a genuinely different "
            "subject, composition and storytelling approach, so the strongest can win."
        )
    if written:
        parts.append(
            "Already written for this request by another call (do not repeat or lightly "
            "vary these; find different subjects and approaches):\n- " + "\n- ".join(written[:40])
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
    visible_only: bool = False,
    minimal_ok: bool = False,
) -> str:
    """`visible_only` (ADR 0038): the critic sees only what the image would show (hero
    subject, visual idea, hook, what a stranger reads from it, the words) and never the
    concept's explanation (idea, message, originality claim, bridge), and answers the
    visual desirability test; explanations cannot raise a score."""
    if visible_only:
        return _visible_critique_prompt(
            concepts, brief, library_summary, collection, study=study, panel=panel,
            art_direction=art_direction, minimal_ok=minimal_ok,
        )  # fmt: skip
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


def _visible(c: dict[str, Any]) -> dict[str, Any]:
    """What a concept would put in front of a viewer, without its explanation."""
    slogan = c.get("slogan") or {}
    out: dict[str, Any] = {
        "ref": c["ref"],
        "hero_subject": c.get("hero_subject") or (c.get("fingerprint") or {}).get("subject", ""),
        "visual": c["visual_idea"],
        "hook": c.get("visual_hook", ""),
        "a_stranger_sees": c.get("wordless_read", ""),
        "words": slogan.get("text", ""),
        "style": c.get("style_direction", ""),
        "palette": c.get("palette_direction", ""),
        "applications": c["applications"],
    }
    if c.get("interpretation"):
        out["interpretation"] = c["interpretation"]
    if c.get("lens"):
        out["lens"] = c["lens"]
    if c.get("human_experience"):
        # The experience is what the audience lives, not an explanation of the image: the
        # critic needs it to judge whether the picture reaches them (ADR 0039).
        out["for_people_who_know"] = c["human_experience"]
    study = c.get("subject_study") or {}
    seen = {k: study[k] for k in VISIBLE_STUDY if study.get(k) and study[k] != "n/a"}
    if seen:
        out["subject"] = seen
    return out


# The subject-study choices a viewer can see (the backstory and the moments around the
# scene are explanation, so the critic does not get them).
VISIBLE_STUDY = (
    "physique", "gender_expression", "allure", "expression", "gaze", "hands", "posture",
    "drapery", "camera", "material",
)  # fmt: skip


def gate_text() -> str:
    return (
        "Quality gate (answer each 1 = no .. 5 = without doubt; fill gate for every "
        "candidate):\n"
        + "\n".join(f"- {k}: {q}" for k, q in ip.GATE.items())
        + "\nReject generic candidates that rely on a motivational quote, an obvious prop "
        "(gym equipment carrying the idea), decorative filler or a written explanation to "
        "be interesting: verdict drop or replace_subject."
    )


def _visible_critique_prompt(
    concepts: list[dict[str, Any]],
    brief: str,
    library_summary: list[str],
    collection: bool,
    *,
    study: str,
    panel: bool,
    art_direction: str,
    minimal_ok: bool,
) -> str:
    items = [json.dumps(_visible(c), ensure_ascii=False) for c in concepts]
    parts = [
        "CONCEPT CRITIQUE. You are the art director deciding which candidates deserve to "
        "be drawn. You see only what each image would show: its hero subject, the visual, "
        "its hook, what a stranger would take from it and its words. Judge the visual "
        "experience; there are no explanations here on purpose, and a concept that only "
        "works once it is explained is weak.",
        "Brief:\n" + brief.strip()[:2500],
        "Candidates:\n" + "\n".join(items),
        "Score each 1-10: originality, emotional_impact (felt from the image), "
        "message_clarity (can the feeling be read without words), visual_potential (will "
        "it make a striking image), commercial_appeal (would its audience buy it at "
        "premium prices), brief_fit; slogan_quality 1-10 when it has words (does the line "
        "add another dimension instead of captioning the image), 0 when it has none; "
        "cliche_risk 1-10 (10 = a cliché anyone would make). Flag generic elements in "
        "generic_flags. In similar_to name candidates in this list (by ref) or library "
        "pieces (by title) it repeats in subject or composition.",
        amb.desirability_text()
        + "\nFill desirability with those eight answers for every candidate.",
        gate_text(),
        "verdict: develop (worth drawing as it is), revise (good subject, fixable "
        "problems), replace_subject (the emotion is worth keeping but the subject "
        "carrying it is weak: an ordinary object, an empty place, a predictable image), "
        "drop (abandon: the idea is weak; do not polish it). Most candidates in a batch of "
        "this size should not be developed; be decisive. improvement: one concrete change "
        "that would make it stronger (for replace_subject: the stronger subject).",
    ]
    if not minimal_ok:
        parts.append(amb.low_effort_text())
    if study:
        parts.insert(2, "What the person wants (from the study):\n" + study)
    if art_direction:
        parts.append(art_direction)
        parts.append(adm.review_text())
    if panel:
        parts.append(
            "Review as a panel of specialists, each with their own expertise. In lenses, "
            "give a one-line note from each role that has something specific to say about "
            "this candidate (at most 5 roles; skip roles with nothing to add):\n"
            + "\n".join(f"- {k}: {v}" for k, v in LENS_FOCUS.items())
            + "\nThe scores and verdict are the panel's combined judgement. A deliberate "
            "rule break that serves the image is a strength, not a fault."
        )
    if collection:
        parts.append(
            "These belong to one collection: shared style and palette are intended; judge "
            "whether each piece still has its own subject and role."
        )
    if library_summary:
        parts.append("Library pieces:\n- " + "\n- ".join(library_summary[:25]))
    parts.append('Return {"reviews": [...]}, one review per candidate.')
    return "\n\n".join(parts)


def redevelop_prompt(
    rejected: list[tuple[dict[str, Any], dict[str, Any] | None]],
    *,
    count: int,
    start_ref: int,
    brief: str,
    art_direction: str,
    development: str,
    assignments: list[dict[str, str]],
    taste: str = "",
) -> str:
    """CONCEPT REDEVELOPMENT (ADR 0038): too few candidates passed the art director, so
    fresh ones are written from scratch with what made the rejected ones weak."""
    why = []
    for c, r in rejected[:16]:
        reason = (r or {}).get("weaknesses") or (r or {}).get("improvement") or ""
        why.append(
            f"- {c.get('hero_subject') or c['fingerprint'].get('subject', '')}: "
            f"{(r or {}).get('verdict', 'weak')}. {reason}".strip()
        )
    lines = []
    for i, a in enumerate(assignments[:count]):
        s = cs.get(a["strategy"])
        how = cs.describe(s) if s else a.get("method", a["strategy"])
        interp = (
            f" Interpretation: {adm.describe(a['interpretation'])}."
            if a.get("interpretation")
            else ""
        )
        lines.append(f"ref {i}: strategy {a['strategy']} — {how}{interp}")
    parts = [
        "CONCEPT REDEVELOPMENT. The art director rejected these candidates because the "
        "subjects were too weak, predictable or ordinary:\n" + "\n".join(why),
        "The brief:\n" + brief.strip()[:2500],
        art_direction,
        development,
        taste,
        f"Write {count} new concepts from scratch (refs 0..{count - 1}), each built around "
        "a compelling subject in a charged moment. Do not rework the rejected ones. Same "
        "fields as before, including a fingerprint.\n" + "\n".join(lines),
        'Return {"niche_map": [], "concepts": [...], "proposed_strategies": []}.',
    ]
    _ = start_ref
    return "\n\n".join(p for p in parts if p)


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
    if any(c.get("subject_study") for c in selected):
        parts.append(
            "Each concept carries a subject_study (physique, expression, gaze, hands, "
            "posture, drapery, camera, material...). Those choices are the concept: carry "
            "every visible one into the render_prompt precisely, and keep the concept's "
            "lens and subtlety (do not add equipment or props it did not ask for)."
        )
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
    development: str = "",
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
        development,
        "Concepts to revise:\n" + "\n\n".join(blocks),
        (
            "Where subject_strength or desirability failed, or the art director asked to "
            "replace the subject: do not polish the old subject. Keep the emotional core "
            "and find a new, compelling hero_subject (a figure, creature, character or "
            "transformed thing in a charged moment); an ordinary object may stay only as "
            "a supporting detail."
            if development
            else ""
        ),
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
            raw = _soften({k: v for k, v in raw.items() if k in Concept.model_fields})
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
_SOFT_TEXT = {
    "human_experience": 240, "hidden_meaning": 300, "audience_connection": 300,
    "why_wear": 300, "typography_suggestion": 200,
}  # fmt: skip


def _soften(raw: Any) -> Any:
    """The interpretation fields (ADR 0039) never cost a concept its place: an unknown
    lens is cleared, over-long text is cut, unknown subject-study keys are dropped."""
    if not isinstance(raw, dict):
        return raw
    raw = dict(raw)
    if raw.get("lens") not in ip.LENSES:
        raw["lens"] = ""
    for k, n in _SOFT_TEXT.items():
        if k in raw:
            raw[k] = str(raw[k] or "")[:n]
    study = raw.get("subject_study")
    if isinstance(study, dict):
        fields = ip.SubjectStudy.model_fields
        raw["subject_study"] = {
            k: str(v or "")[: next((m.max_length for m in fields[k].metadata
                                    if hasattr(m, "max_length")), 160)]
            for k, v in study.items()
            if k in fields
        }  # fmt: skip
    elif study is not None:
        raw["subject_study"] = None
    return raw


def parse_concepts(data: Any, *, start_ref: int = 0) -> tuple[ConceptBatch | None, list[str]]:
    """Validate a concept batch; drop invalid concepts individually, renumber refs."""
    if not isinstance(data, dict) or not isinstance(data.get("concepts"), list):
        return None, ["no concepts array"]
    errors: list[str] = []
    good: list[Concept] = []
    for i, raw in enumerate(data["concepts"]):
        try:
            c = Concept.model_validate(_soften(raw))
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
        if isinstance(raw, dict) and not isinstance(raw.get("gate"), (dict, type(None))):
            raw = {**raw, "gate": None}
        elif isinstance(raw, dict) and isinstance(raw.get("gate"), dict):
            raw = {**raw, "gate": {
                k: max(1, min(5, int(v))) for k, v in raw["gate"].items()
                if k in ip.GATE and isinstance(v, (int, float)) and not isinstance(v, bool)
            }}  # fmt: skip
        try:
            r = Review.model_validate(raw)
        except ValidationError:
            continue
        if r.ref in refs and r.ref not in out:
            out[r.ref] = r.model_dump()
    return out


# Reviews without the desirability test (older prompts, or a reviewer that skipped it).
FALLBACK_BONUS = {"develop": 0.3, "revise": 0.0, "replace_subject": -1.2, "drop": -2.0}


def quality(review: dict[str, Any] | None, has_words: bool, method: str = "") -> float:
    """One 0-10 number from a review: craft and appeal up, cliché down, verdict counts.

    A review with the visual desirability test (ADR 0038) is weighed on what would be
    seen: half the number is the test, the rest leans on visual potential and emotional
    impact, and message clarity (how well the explanation reads) barely counts."""
    if not review:
        return 5.0
    if review.get("desirability"):
        return _visual_quality(review, has_words, method)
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
    base += FALLBACK_BONUS.get(review["verdict"], 0.0)
    base -= adm.check_penalty(review, method)
    return round(max(0.0, min(10.0, base)), 3)


VERDICT_BONUS = {"develop": 0.4, "revise": 0.0, "replace_subject": -1.5, "drop": -2.5}


def _visual_quality(review: dict[str, Any], has_words: bool, method: str) -> float:
    s = review["scores"]
    keys = [
        "visual_potential", "emotional_impact", "originality", "commercial_appeal",
        "brief_fit", "message_clarity",
    ]  # fmt: skip
    weights = [1.6, 1.4, 1.1, 0.8, 0.8, 0.3]
    vals = [float(s[k]) for k in keys]
    if has_words and s.get("slogan_quality", 0) > 0:
        vals.append(float(s["slogan_quality"]))
        weights.append(0.6)
    base = sum(v * w for v, w in zip(vals, weights, strict=True)) / sum(weights)
    des = amb.desirability_score(review.get("desirability"))
    if des is not None:
        base = 0.5 * base + 0.5 * (1 + 9 * des)
    gs = gate_share(review.get("gate"))
    if gs is not None:
        # The quality gate (ADR 0039): pose, audience, depth, silhouette, works without
        # the slogan, printable. Up to a point either way around the middle.
        base += (gs - 0.5) * 2.0
    base -= max(0.0, float(s["cliche_risk"]) - 5) * 0.35
    base += VERDICT_BONUS.get(review["verdict"], 0.0)
    base -= adm.check_penalty(review, method)
    return round(max(0.0, min(10.0, base)), 3)


def passes(review: dict[str, Any] | None, low_effort: bool = False) -> bool:
    """Whether a candidate may be drawn as it stands (ADR 0038): not dropped or sent for a
    new subject, the desirability test passed, and no ordinary object as its whole idea."""
    if low_effort:
        return False
    if not review:
        return True
    if review.get("verdict") in ("drop", "replace_subject"):
        return False
    des = amb.desirability_score(review.get("desirability"))
    if des is not None and des < amb.DESIRABILITY_PASS:
        return False
    gs = gate_share(review.get("gate"))
    return gs is None or gs >= GATE_PASS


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
    penalties: dict[int, float] | None = None,
    failing: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Greedy quality + diversity selection (maximal marginal relevance).

    `similarity(a, b)` compares two fingerprints and returns {level: 0..1}. A candidate is
    penalised for every level it repeats against the pieces already chosen and against
    the recent library; a collection may share style, palette and typography.

    With `explore_from` (Creative DNA in use) concepts from that ref on were written free
    of taste, and about one pick in three is reserved for them so taste cannot narrow
    everything. `reserve_within` is how many picks are actually rendered (the rest are
    spares): the reserved exploration picks fall inside that many.

    `penalties` (ref -> points) come from outside the critique (the low-effort guard);
    `failing` refs failed the art director's gate and are treated like dropped ones: they
    are drawn only when nothing better is left (and are then rewritten first)."""
    pen = penalties or {}
    fail = failing or set()
    scored = [
        (
            c,
            round(
                quality(
                    reviews.get(c["ref"]),
                    bool((c.get("slogan") or {}).get("text")),
                    str(c.get("interpretation") or ""),
                )
                - pen.get(c["ref"], 0.0),
                3,
            ),
        )
        for c in concepts
    ]
    keep = [
        x
        for x in scored
        if (reviews.get(x[0]["ref"]) or {}).get("verdict") != "drop" and x[0]["ref"] not in fail
    ]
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
