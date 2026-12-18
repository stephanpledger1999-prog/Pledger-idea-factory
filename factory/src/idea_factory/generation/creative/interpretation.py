"""Creative interpretation (ADR 0039): how a concept turns a human experience into an image.

Stephan's review of 2026-12-18: the pipeline now writes stronger subjects (ADR 0038), but
it still interprets ideas too directly. A "marble goddess representing feminine strength"
becomes a muscular woman holding a dumbbell, when the creative version is the empress
gathering her hair before training, her sculpted back towards us and fine golden fractures
running through the marble: the audience recognises the ritual, the physique carries the
fitness connection and the fractures tell her history.

This module holds what every stage shares, and calls no model:

- ten interpretation lenses, fundamentally different ways of visually communicating an
  idea, assigned one per candidate so a batch covers them instead of variations of one;
- the subject study: the decisions about the subject itself (anatomy, gaze, hands,
  posture, drapery, camera, material, what happened just before, what comes next);
- the subtlety rule: the culture is recognised through its rituals, bodies and moments,
  not its equipment;
- two deterministic checks after the critique: surface variants (candidates that differ
  only in accessories, colours or background) and obvious props (the equipment carrying
  the idea);
- the board card: what the person sees for each concept before anything is drawn.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

INTERPRETATION_VERSION = "interpretation-v1"

# key -> (label, how to use it)
LENSES: dict[str, tuple[str, str]] = {
    "human_behavior": (
        "Human behaviour",
        "a real, observed behaviour of the audience (a ritual, a habit, a private moment) "
        "caught so precisely that they recognise themselves",
    ),
    "body_language": (
        "Body language",
        "the meaning lives in posture, gaze, hands and muscular tension; no props needed to "
        "read the feeling",
    ),
    "mythological": (
        "Mythological",
        "a myth, god, hero or monster whose story is this experience; reinterpreted, never "
        "a museum copy",
    ),
    "historical": (
        "Historical",
        "a historical figure, era, custom or artefact that carries the idea (athletes of "
        "antiquity, gladiators, sculptors' studios, war, ritual)",
    ),
    "psychological_symbolism": (
        "Psychological symbolism",
        "the inner state made visible on or around the body: cracks, masks, doubles, "
        "reflections, weight carried, parts missing or remade",
    ),
    "physical_transformation": (
        "Physical transformation",
        "the body or its material changing: stone becoming flesh, flesh becoming stone, "
        "repair, erosion, growth, the old self shed",
    ),
    "environmental_storytelling": (
        "Environmental storytelling",
        "the setting and its traces tell what happened (debris, light, ruins, weather), "
        "framing a subject, never an empty place",
    ),
    "visual_contradiction": (
        "Visual contradiction",
        "two things that should not meet in one image (tenderness and brutality, beauty "
        "and damage, stillness and strain) so the viewer has to resolve it",
    ),
    "metaphorical_storytelling": (
        "Metaphorical storytelling",
        "one image that stands for the whole story by analogy; the metaphor is carried by "
        "a living subject, not by a lone object",
    ),
    "moment_before_after": (
        "The moment before or after",
        "not the event itself but the second before it or the silence after it: the breath "
        "before the lift, the hands after the last set, the morning after heartbreak",
    ),
}
LensName = Literal[
    "", "human_behavior", "body_language", "mythological", "historical",
    "psychological_symbolism", "physical_transformation", "environmental_storytelling",
    "visual_contradiction", "metaphorical_storytelling", "moment_before_after",
]  # fmt: skip
assert set(LensName.__args__) - {""} == set(LENSES)  # type: ignore[attr-defined]  # noqa: S101


def describe(lens: str) -> str:
    label, how = LENSES.get(lens, ("", ""))
    return f"{label}: {how}" if label else ""


def assign_lenses(n: int, offset: int = 0, weights: dict[str, int] | None = None) -> list[str]:
    """One lens per candidate, rotating so a batch of 10 or more covers every lens once.

    `weights` (a brand's or audience's favourite lenses, 1..3) repeats a lens in the
    rotation, so favoured lenses come up more often without crowding the others out."""
    keys = list(LENSES)
    # Every lens once (rotated by `offset`), then the favoured lenses' extra copies, then
    # the whole rotation again: ten or more candidates always cover all ten lenses.
    first = [keys[(offset + i) % len(keys)] for i in range(len(keys))]
    extra: list[str] = []
    for round_ in (2, 3):
        extra += [k for k in first if int((weights or {}).get(k, 1)) >= round_]
    cycle = first + extra
    return [cycle[i % len(cycle)] for i in range(n)]


class SubjectStudy(BaseModel):
    """The decisions about the subject itself. Every field is one short phrase saying what
    was chosen and, where useful, why; "n/a" when it does not apply (a creature has no
    drapery)."""

    model_config = ConfigDict(extra="forbid")

    physique: str = Field(default="", max_length=160)
    gender_expression: str = Field(default="", max_length=160)
    allure: str = Field(default="", max_length=160)
    expression: str = Field(default="", max_length=160)
    gaze: str = Field(default="", max_length=120)
    hands: str = Field(default="", max_length=160)
    posture: str = Field(default="", max_length=160)
    drapery: str = Field(default="", max_length=160)
    camera: str = Field(default="", max_length=120)
    material: str = Field(default="", max_length=160)
    vulnerability: str = Field(default="", max_length=160)
    backstory: str = Field(default="", max_length=200)
    before: str = Field(default="", max_length=160)
    after: str = Field(default="", max_length=160)


SUBJECT_ASPECTS: dict[str, str] = {
    "physique": "anatomy and physique (build, proportion, what training did to this body)",
    "gender_expression": "masculinity and femininity, and how they are expressed",
    "allure": "attractiveness and sensuality, when they serve the piece (tasteful, never explicit)",
    "expression": "facial expression",
    "gaze": "gaze direction (at us, away, down, closed eyes, at something off frame)",
    "hands": "hand placement and what the hands are doing",
    "posture": "posture and muscular tension",
    "drapery": "clothing and drapery",
    "camera": "camera perspective (low, high, behind, close crop, distance)",
    "material": "material and surface texture of the subject",
    "vulnerability": "emotional vulnerability: what the subject lets us see",
    "backstory": "the character's backstory in one line",
    "before": "what happened immediately before this moment",
    "after": "what is about to happen next",
}


def subject_study_text() -> str:
    return (
        "subject_study: explore the subject itself before settling on it, and record each "
        'choice in a few words ("n/a" when it does not apply). Every choice must '
        "contribute to the artwork; a default pose or a neutral expression is a missed "
        "decision:\n" + "\n".join(f"- {k}: {v}" for k, v in SUBJECT_ASPECTS.items())
    )


SUBTLETY = (
    "SUBTLETY AND LITERALNESS. A design can belong to a culture without showing its "
    "equipment. The audience should recognise their world through its rituals, bodies, "
    "moments and emotions. Example: the idea 'a marble goddess representing feminine "
    "strength'. The basic interpretation is a muscular woman holding a dumbbell. The "
    "creative interpretation is a feminine Greek marble empress gathering her hair before "
    "training, her sculpted back turned to us, fine golden fractures running through the "
    "marble: the ritual is recognised, the physique carries the fitness connection and the "
    "fractures suggest her history. Work at that level in every category and brand. Props "
    "may appear as small details or be transformed; they never carry the idea."
)

DISTINCT = (
    "GENUINELY DIFFERENT CONCEPTS. Candidates must differ in the experience they speak "
    "to, the lens, the subject or the moment, and the composition. Changing accessories, "
    "colours, background, lighting or the garment does not make a different concept; such "
    "a variant is discarded."
)


def concept_text(profile_text: str = "") -> str:
    """What every candidate call adds to ADR 0038's development process."""
    parts = [
        "HUMAN EXPERIENCE FIRST. Before any image, choose the real human experience the "
        "concept speaks to (human_experience): a behaviour, motivation, insecurity, desire "
        "or emotion the audience actually lives, in their own terms. Spread the batch: at "
        "most two candidates share an experience.",
        "lens: the interpretation lens named on the concept's line; use it to find the "
        "image, so the batch covers fundamentally different ways of communicating instead "
        "of variations of one picture.",
        SUBTLETY,
        DISTINCT,
        subject_study_text(),
        "For the person choosing between concepts, also write: hidden_meaning (what a "
        "second look reveals), audience_connection (why this audience will feel it is "
        "about them), why_wear (why someone would actually put it on and wear it in "
        "public), typography_suggestion (lettering that would help, with the exact words, "
        "or 'none: the image carries it').",
    ]
    if profile_text:
        parts.insert(0, profile_text)
    return "\n\n".join(parts)


# Quality gate (asked of the concept critic and the image critic) ---------------------------
# Extra questions on top of ADR 0038's desirability test: answered 1..5 like it.
GATE: dict[str, str] = {
    "pose": "Is there an intentional and interesting pose (or gesture, or moment)?",
    "audience": "Does it connect with the intended audience's real experience?",
    "depth": "Does it have emotional depth beyond the surface?",
    "silhouette": "Does it have a memorable silhouette that holds at a distance?",
    "without_slogan": "Would it still be interesting without the slogan?",
    "print": "Is it practical for the selected printing method and garment?",
}


# Checks after the critique (deterministic) ----------------------------------------------------
# Words that change only the surface of a concept: removing them from two subjects that
# then match means the candidates are variants, not different concepts.
SURFACE_WORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "in",
        "on",
        "with",
        "and",
        "or",
        "her",
        "his",
        "their",
        "its",
        "at",
        "by",
        "from",
        "to",
        "into",
        "over",
        "under",
        "red",
        "blue",
        "green",
        "gold",
        "golden",
        "black",
        "white",
        "grey",
        "gray",
        "silver",
        "bronze",
        "crimson",
        "scarlet",
        "dark",
        "light",
        "pale",
        "deep",
        "bright",
        "warm",
        "cold",
        "antique",
        "weathered",
        "washed",
        "glowing",
        "gilded",
        "marble",
        "background",
        "backdrop",
        "sky",
        "sunset",
        "dawn",
        "night",
        "moonlight",
        "smoke",
        "fog",
        "mist",
        "haze",
        "fire",
        "flames",
        "crown",
        "helmet",
        "laurel",
        "wreath",
        "cape",
        "cloak",
        "belt",
        "bracelet",
        "necklace",
        "earring",
        "chain",
        "chains",
        "sword",
        "spear",
        "shield",
        "armour",
        "armor",
        "jewellery",
        "jewelry",
        "ribbon",
        "wraps",
        "strap",
        "straps",
        "tattoo",
        "tattoos",
        "version",
        "variant",
        "alternative",
        "same",
        "another",
        "again",
        "new",
    ]
)
WORD = re.compile(r"[a-z]+")


def _core(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if len(w) > 2 and w not in SURFACE_WORDS}


def _shape(c: dict[str, Any]) -> set[str]:
    fp = c.get("fingerprint") or {}
    study = c.get("subject_study") or {}
    return _core(
        " ".join(
            str(x or "")
            for x in (
                c.get("hero_subject") or fp.get("subject"),
                fp.get("composition"),
                study.get("posture"),
                study.get("camera"),
            )
        )
    )


def surface_variants(concepts: list[dict[str, Any]], threshold: float = 0.7) -> dict[int, int]:
    """{ref: ref of the earlier candidate it only restyles}. Two candidates are variants
    when, after accessories, colours and backgrounds are removed, their subject,
    composition, posture and camera share `threshold` of their words and they use the same
    lens (or no lens)."""
    out: dict[int, int] = {}
    seen: list[tuple[int, set[str], str]] = []
    for c in concepts:
        shape = _shape(c)
        lens = str(c.get("lens") or "")
        for ref, other, other_lens in seen:
            if not shape or not other or (lens and other_lens and lens != other_lens):
                continue
            overlap = len(shape & other) / max(1, min(len(shape), len(other)))
            if overlap >= threshold:
                out[int(c["ref"])] = ref
                break
        else:
            seen.append((int(c["ref"]), shape, lens))
    return out


# Equipment that, as the hero, makes a concept literal (gym culture shown by its kit).
PROPS = (
    "dumbbell", "dumbbells", "barbell", "barbells", "kettlebell", "kettlebells",
    "weight plate", "weight plates", "plates", "squat rack", "bench press", "treadmill",
    "gym machine", "cable machine", "protein shaker", "shaker bottle", "lifting belt",
)  # fmt: skip


def _has(text: str, phrase: str) -> bool:
    return re.search(rf"\b{re.escape(phrase)}\b", text.lower()) is not None


def obvious_prop(concept: dict[str, Any], *, props_wanted: bool = False) -> str | None:
    """The piece of equipment carrying the idea, when the subject is defined by holding,
    lifting or standing beside it: None when the person asked for prominent gym imagery,
    when the prop is transformed, or when it is not in the subject."""
    if props_wanted:
        return None
    subject = str(concept.get("hero_subject") or (concept.get("fingerprint") or {}).get("subject"))
    for p in PROPS:
        if _has(subject, p):
            transformed = any(
                _has(subject, w)
                for w in ("made of", "carved", "cracking", "shattering", "melting", "fused")
            )
            return None if transformed else p
    return None


SURFACE_PENALTY = 2.0  # on the 0..10 concept scale: a restyle never outranks its original
PROP_PENALTY = 1.0


def checks(
    concepts: list[dict[str, Any]], *, props_wanted: bool = False
) -> dict[int, dict[str, Any]]:
    """{ref: {"penalty", "surface_of", "prop"}} for candidates the checks mark down; the
    concept dicts gain `surface_variant_of` / `obvious_prop` for the board and the record."""
    out: dict[int, dict[str, Any]] = {}
    variants = surface_variants(concepts)
    for c in concepts:
        ref = int(c["ref"])
        found: dict[str, Any] = {"penalty": 0.0}
        if ref in variants:
            found["surface_of"] = variants[ref]
            found["penalty"] += SURFACE_PENALTY
            c["surface_variant_of"] = variants[ref]
        prop = obvious_prop(c, props_wanted=props_wanted)
        if prop:
            found["prop"] = prop
            found["penalty"] += PROP_PENALTY
            c["obvious_prop"] = prop
        if found["penalty"]:
            out[ref] = found
    return out


# The board card ---------------------------------------------------------------------------
def card(c: dict[str, Any]) -> dict[str, Any]:
    """What the person sees for one concept before anything is drawn (Stephan's list)."""
    slogan = (c.get("slogan") or {}).get("text") or ""
    typo = str(c.get("typography_suggestion") or "").strip()
    if not typo:
        typo = f"“{slogan}”" if slogan else "none: the image carries it"
    art = "; ".join(
        x for x in (c.get("style_direction"), c.get("medium"), c.get("palette_direction")) if x
    )
    return {
        "name": c.get("title", ""),
        "visual": c.get("visual_idea", ""),
        "human_experience": c.get("human_experience") or c.get("emotional_core") or "",
        "artistic_direction": art,
        "audience_connection": c.get("audience_connection") or c.get("bridge") or "",
        "hidden_meaning": c.get("hidden_meaning") or "",
        "typography": typo,
        "why_wear": c.get("why_wear") or "",
        "lens": c.get("lens") or "",
        "lens_label": LENSES.get(str(c.get("lens") or ""), ("", ""))[0],
        "hero_subject": c.get("hero_subject") or "",
        "subject_study": c.get("subject_study") or {},
    }
