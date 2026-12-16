"""Creative ambition, visual desirability and the low-effort concept guard (ADR 0038).

Stephan's review of 2026-12-15 found the pipeline producing pieces of paper with
checkmarks, compasses pointing north, empty rooms, long shadows, clocks and doors, each
with an elaborate explanation attached. The causes were in the decision-making, not in one
prompt (docs/creative-overhaul-audit.md):

- the default interpretation asked for "one symbol or emblem ... not a scene", and the
  minimalist, atmospheric and psychological methods literally named "a shadow", "one mark"
  and "silence" as the way to carry an idea;
- the art director failed anything that showed the subject directly ("literalness" was a
  fix-first criterion) and gym imagery defaulted to none, so a lone object was the safest
  concept left;
- the concept critic scored the written explanation (core idea, message, originality
  claim), so a clever paragraph about a compass outscored a powerful figure;
- the image critic read the concept's description before looking, had no score and could
  only propose small fixes.

This module holds the parts every stage now shares: the ambition level and its dials, the
principles learned from the designs Stephan actually chose, the visual desirability test,
the deterministic low-effort guard, and the slogan rules. Nothing here calls a model.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Ambition = Literal[
    "minimalist", "commercial", "artistic", "imaginative", "experimental", "statement"
]  # fmt: skip

# key -> (label, what it asks of a concept)
AMBITIONS: dict[str, tuple[str, str]] = {
    "minimalist": (
        "Minimalist",
        "intentional minimalism: one strong mark or silhouette with real craft; a single "
        "object is allowed here when its shape is distinctive and beautifully drawn",
    ),
    "commercial": (
        "Commercial",
        "broad appeal and instant readability; a clear, attractive subject people buy "
        "without needing it explained",
    ),
    "artistic": (
        "Artistic",
        "an illustration with a point of view: a compelling subject, deliberate composition "
        "and visible craft",
    ),
    "imaginative": (
        "Highly imaginative",
        "a world, creature or transformation nobody has seen: surreal, mythic or impossible "
        "imagery rendered convincingly",
    ),
    "experimental": (
        "Experimental",
        "break a convention of apparel graphics on purpose (form, medium, composition), "
        "while still giving the eye something powerful to hold",
    ),
    "statement": (
        "Statement piece",
        "a premium statement graphic: a powerful subject in an emotionally charged moment, "
        "dramatic composition and dense craftsmanship that rewards a long look",
    ),
}

# The eight dials, 1 (low) .. 5 (high). label, low wording, high wording.
DIALS: dict[str, tuple[str, str, str]] = {
    "complexity": (
        "Visual complexity",
        "few elements and clean shapes",
        "layered scene with a foreground, subject and environment",
    ),
    "emotional_depth": (
        "Emotional depth",
        "light and immediate",
        "a precise, heavy human emotion carried by the figure and the moment",
    ),
    "symbolism": (
        "Symbolism",
        "says what it shows",
        "layered symbols and hidden meanings that reward a second look",
    ),
    "realism": ("Realism", "stylised and graphic", "realistic anatomy, materials and light"),
    "darkness": ("Darkness", "bright and hopeful", "dark, grave and unsettling"),
    "drama": (
        "Dramatic intensity",
        "calm and still",
        "maximum drama: strain, motion, hard light, extreme scale",
    ),
    "artistic_detail": (
        "Artistic detail",
        "simple rendering",
        "dense engraving-grade detail and texture where the eye lands",
    ),
    "creative_risk": (
        "Creative risk",
        "safe and proven",
        "a bold, unexpected idea that might divide opinion",
    ),
}
DialName = Literal[
    "complexity", "emotional_depth", "symbolism", "realism", "darkness", "drama",
    "artistic_detail", "creative_risk",
]  # fmt: skip


class Dials(BaseModel):
    """1 (low) .. 5 (high); None = left to the ambition level."""

    model_config = ConfigDict(extra="forbid")

    complexity: int | None = Field(default=None, ge=1, le=5)
    emotional_depth: int | None = Field(default=None, ge=1, le=5)
    symbolism: int | None = Field(default=None, ge=1, le=5)
    realism: int | None = Field(default=None, ge=1, le=5)
    darkness: int | None = Field(default=None, ge=1, le=5)
    drama: int | None = Field(default=None, ge=1, le=5)
    artistic_detail: int | None = Field(default=None, ge=1, le=5)
    creative_risk: int | None = Field(default=None, ge=1, le=5)


# What each ambition level implies for the dials the person left open.
DEFAULT_DIALS: dict[str, dict[str, int]] = {
    "minimalist": {"complexity": 1, "artistic_detail": 2, "symbolism": 3, "drama": 2},
    "commercial": {"complexity": 3, "emotional_depth": 3, "creative_risk": 2},
    "artistic": {"complexity": 3, "emotional_depth": 4, "artistic_detail": 4, "creative_risk": 3},
    "imaginative": {"complexity": 4, "symbolism": 4, "creative_risk": 4, "realism": 3},
    "experimental": {"creative_risk": 5, "symbolism": 4},
    "statement": {
        "complexity": 4,
        "emotional_depth": 5,
        "drama": 4,
        "artistic_detail": 5,
        "realism": 4,
        "creative_risk": 3,
    },
}

# Output types and placements where a small mark is the point: minimalism is allowed and
# a single object is not a low-effort concept there.
MARK_OUTPUTS = frozenset({"logo", "logos", "emblem", "emblems", "icon", "icons", "headwear",
                          "sticker", "stickers", "monogram", "patch", "patches"})  # fmt: skip
MARK_PLACEMENTS = frozenset({"front_emblem", "headwear"})


def default_ambition(output_type: str = "", placement: str = "") -> str:
    """Statement for garment graphics, minimalist for marks, artistic otherwise."""
    if output_type in MARK_OUTPUTS or placement in MARK_PLACEMENTS:
        return "minimalist"
    if placement in ("front_emblem_back_print", "back_only", "full_front", "front_only"):
        return "statement"
    if output_type in ("apparel", "apparel_graphics", "tshirt", "tshirts", "hoodies"):
        return "statement"
    return "artistic"


def effective_dials(ambition: str, dials: Dials | dict[str, Any] | None) -> dict[str, int]:
    """The person's dials over the ambition's defaults."""
    out = dict(DEFAULT_DIALS.get(ambition, {}))
    d = dials.model_dump() if isinstance(dials, Dials) else dict(dials or {})
    for k, v in d.items():
        if k in DIALS and isinstance(v, int) and 1 <= v <= 5:
            out[k] = v
    return out


def _dial_words(key: str, level: int) -> str:
    label, low, high = DIALS[key]
    if level <= 1:
        return f"{label}: very low ({low})"
    if level == 2:
        return f"{label}: low ({low})"
    if level == 3:
        return f"{label}: medium"
    if level == 4:
        return f"{label}: high ({high})"
    return f"{label}: very high ({high})"


def minimal_allowed(ambition: str, output_type: str = "", placement: str = "") -> bool:
    """Whether a single plain object can be the whole concept (an intentional mark)."""
    return ambition == "minimalist" or output_type in MARK_OUTPUTS or placement in MARK_PLACEMENTS


def ambition_text(ambition: str, dials: dict[str, int]) -> str:
    label, how = AMBITIONS.get(ambition, AMBITIONS["artistic"])
    lines = [f"- Creative ambition: {label}: {how}."]
    if dials:
        lines.append("- Dials: " + "; ".join(_dial_words(k, v) for k, v in dials.items()) + ".")
    return "\n".join(lines)


def render_words(ambition: str, dials: dict[str, int]) -> str:
    """A few words for the image model (the render rule has little room)."""
    bits: list[str] = []
    if ambition == "statement":
        bits.append("premium statement illustration, powerful subject, dense craft")
    elif ambition == "imaginative":
        bits.append("imaginative, surreal imagery rendered convincingly")
    elif ambition == "experimental":
        bits.append("experimental, convention-breaking")
    elif ambition == "minimalist":
        bits.append("intentional minimal mark, refined craft")
    if dials.get("drama", 0) >= 4:
        bits.append("dramatic")
    if dials.get("darkness", 0) >= 4:
        bits.append("dark")
    if dials.get("realism", 0) >= 4:
        bits.append("realistic anatomy and materials")
    return ", ".join(bits)


# Principles learned from the designs Stephan chose -----------------------------------------
# From the Shredded Empire references (01 strain, 02/03 Athena breaking the column, 04 the
# exhausted hero among ruins, 05 the rise in chains, 07 the garment) and the art he kept.
# They are reasons, not a look: they apply to any category without forcing statues,
# warriors or Greek ruins into it.
PRINCIPLES: tuple[tuple[str, str], ...] = (
    (
        "A strong living subject",
        "a figure, creature or character carries the piece; objects and places support it",
    ),
    (
        "Emotion in the body",
        "the feeling is in posture, grip, strain, the head thrown back, a hand hanging loose; "
        "not in a caption or an explanation",
    ),
    (
        "A decisive moment",
        "the instant during or just after the struggle (the set ends, the column gives), "
        "never a neutral pose",
    ),
    (
        "Visible struggle",
        "a force the subject pushes against: chains, weight, a collapsing structure, weather",
    ),
    (
        "Material transformation",
        "the subject made of something that carries meaning (cracked marble that still "
        "feels pain): strength and fragility in one image",
    ),
    (
        "Environment that tells the story",
        "ruins, an arch, debris, a horizon: context framing the subject, never the whole idea",
    ),
    (
        "Craftsmanship worth a long look",
        "dense, controlled detail and texture where the eye lands, calm elsewhere",
    ),
    (
        "Restrained palette, one accent",
        "a disciplined palette with one meaningful accent (antique gold) instead of many hues",
    ),
    (
        "Reads on the garment",
        "a clear silhouette that holds at a distance on a dark shirt, with open space around it",
    ),
    (
        "Props stay props, or are transformed",
        "a gym object may appear as a detail inside a larger story (a plate beside a fallen "
        "hero), or be transformed into something charged (a skeletal fist cracking a bar), "
        "never shown plainly as the entire concept",
    ),
    (
        "It speaks for itself",
        "the image works without its title or explanation; the person's own words for a "
        "favourite: 'the image speaks for itself'",
    ),
)


def principles_text() -> str:
    return (
        "What makes the person's chosen designs work (learned from the designs they "
        "selected; apply the reasons to any subject or category, without copying their "
        "statues, warriors or ruins):\n"
        + "\n".join(f"- {name}: {why}." for name, why in PRINCIPLES)
    )


# The visual desirability test ----------------------------------------------------------------
DESIRABILITY: dict[str, str] = {
    "wear": "Would someone actually want to wear it (or hang it)?",
    "scroll_stop": "Would it stop someone scrolling through social media?",
    "wordless": "Is it interesting without reading its explanation?",
    "identity": "Does it have a distinctive visual identity?",
    "linger": "Is there something worth looking at for longer than three seconds?",
    "emotion": "Does the artwork itself communicate emotion?",
    "premium": "Would someone reasonably pay premium apparel prices for it?",
    "imagination": "Does it demonstrate artistic imagination?",
}
DESIRABILITY_MAX = 5 * len(DESIRABILITY)  # each 1..5


class Desirability(BaseModel):
    """Each question answered 1 (no) .. 5 (without doubt)."""

    model_config = ConfigDict(extra="forbid")

    wear: int = Field(ge=1, le=5)
    scroll_stop: int = Field(ge=1, le=5)
    wordless: int = Field(ge=1, le=5)
    identity: int = Field(ge=1, le=5)
    linger: int = Field(ge=1, le=5)
    emotion: int = Field(ge=1, le=5)
    premium: int = Field(ge=1, le=5)
    imagination: int = Field(ge=1, le=5)


def desirability_text() -> str:
    return "Visual desirability test (answer each 1 = no .. 5 = without doubt):\n" + "\n".join(
        f"- {k}: {q}" for k, q in DESIRABILITY.items()
    )


def desirability_score(d: dict[str, Any] | None) -> float | None:
    """0..1 share of the test's maximum, or None when it was not answered."""
    if not isinstance(d, dict):
        return None
    vals: list[float] = []
    for k in DESIRABILITY:
        v = d.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return None
        vals.append(float(v))
    return round((sum(vals) - len(vals)) / (DESIRABILITY_MAX - len(vals)), 3)


# A concept passes the test at this share (0.5 = an average answer of 3 out of 5).
DESIRABILITY_PASS = 0.5


# The low-effort guard ------------------------------------------------------------------------
# Ordinary objects that may support a composition but are not a statement concept on their
# own. Phrases are matched as whole words in the concept's subject.
MUNDANE: dict[str, tuple[str, ...]] = {
    "paper or document": (
        "paper",
        "sheet of paper",
        "document",
        "letter",
        "note",
        "notebook",
        "page",
        "receipt",
        "envelope",
        "ticket",
        "form",
    ),
    "calendar or checklist": (
        "calendar",
        "checklist",
        "check mark",
        "checkmark",
        "tick mark",
        "to-do list",
        "tally",
        "tally marks",
        "day counter",
        "log book",
        "logbook",
        "journal",
    ),
    "compass": ("compass", "needle pointing north", "compass needle"),
    "clock": ("clock", "alarm clock", "stopwatch", "hourglass", "watch", "timer"),
    "empty chair": ("empty chair", "chair", "stool", "bench"),
    "empty room": (
        "empty room",
        "empty gym",
        "empty hallway",
        "empty corridor",
        "room",
        "hallway",
        "corridor",
        "doorway",
        "empty space",
    ),
    "shadow": ("shadow", "long shadow", "silhouette on a wall", "cast shadow"),
    "door or window": ("door", "doors", "window", "gate", "gateway", "threshold", "archway"),
    "arrow": ("arrow", "arrows", "upward arrow", "line graph", "chart"),
    "simple mountain": (
        "mountain",
        "mountain peak",
        "summit",
        "hill",
        "staircase",
        "stairs",
        "steps",
        "ladder",
        "road",
        "path",
    ),
    "quote graphic": ("quote", "motivational quote", "words only", "text only"),
    "generic gym equipment": (
        "dumbbell",
        "dumbbells",
        "barbell",
        "kettlebell",
        "rack",
        "squat rack",
        "weight plate",
        "plate",
        "bench press",
        "chalk",
        "chalk bag",
        "wrist wrap",
        "lifting belt",
        "gym bag",
        "shoe",
        "sneaker",
        "water bottle",
        "towel",
    ),
    "simple light": ("candle", "light bulb", "lamp", "spotlight", "sunrise", "dawn light"),
    "single plain object": (
        "key",
        "lock",
        "rope",
        "chain link",
        "feather",
        "stone",
        "rock",
        "brick",
        "mirror",
        "trophy",
        "medal",
        "crown",
        "flag",
    ),
}
# A living subject or a real transformation lifts an object out of "low effort".
LIVING = (
    "man", "woman", "figure", "person", "body", "hand", "hands", "face", "warrior", "athlete",
    "lifter", "titan", "god", "goddess", "giant", "creature", "beast", "dragon", "wolf",
    "lion", "bull", "horse", "serpent", "snake", "eagle", "raven", "bird", "monster",
    "demon", "angel", "knight", "samurai", "statue", "skeleton", "skull", "character",
    "hero", "heroine", "king", "queen", "child", "mother", "father", "fighter", "boxer",
    "monk", "soldier", "spirit", "ghost", "golem", "colossus", "torso", "arm", "arms",
    "spine", "heart", "eye", "eyes", "mask", "minotaur", "medusa", "atlas", "sisyphus",
    "prometheus", "hercules", "athena", "phoenix", "kraken", "whale", "tiger", "gorilla",
)  # fmt: skip
TRANSFORM = (
    "made of", "formed from", "transformed", "turning into", "becoming", "grows into",
    "growing out of", "erupting", "colossal", "giant", "impossible", "surreal", "melting",
    "shattering", "fused with", "carved into", "bursting", "swallowed", "consumed",
    "devouring", "being", "rising from", "emerging from", "crushing", "torn apart",
)  # fmt: skip


def _words(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9\- ]+", " ", text.lower()).split()) + " "


def _has(text: str, phrase: str) -> bool:
    return f" {phrase} " in text or f" {phrase}s " in text


def mundane_objects(text: str) -> list[str]:
    """The kinds of ordinary object named in `text` (a subject line)."""
    t = _words(text)
    return [kind for kind, terms in MUNDANE.items() if any(_has(t, p) for p in terms)]


def has_living_subject(text: str) -> bool:
    t = _words(text)
    return any(_has(t, w) for w in LIVING)


def has_transformation(text: str) -> bool:
    t = _words(text)
    return any(f" {p} " in t for p in TRANSFORM)


def subject_line(concept: dict[str, Any]) -> str:
    """What the image would actually show, in the concept's own words: its hero subject,
    else its fingerprint subject; the visual idea's first sentence as context."""
    fp = concept.get("fingerprint") or {}
    hero = str(concept.get("hero_subject") or "").strip()
    return hero or str(fp.get("subject") or "").strip()


def low_effort(
    concept: dict[str, Any],
    *,
    ambition: str,
    output_type: str = "",
    placement: str = "",
) -> dict[str, Any]:
    """Whether an ordinary object is the entire concept: {flag, objects, penalty, why}.

    A concept is low effort when its subject names one of the ordinary objects and neither
    the subject nor the visual idea gives it a living subject or a real transformation.
    Intentional minimalism (the Minimalist ambition, logos, emblems, headwear) is exempt."""
    subject = subject_line(concept)
    visual = str(concept.get("visual_idea") or "")
    objects = mundane_objects(subject)
    if not objects or minimal_allowed(ambition, output_type, placement):
        return {"flag": False, "objects": objects, "penalty": 0.0, "why": ""}
    lifted = (
        has_living_subject(subject)
        or has_transformation(subject)
        or (has_living_subject(visual) and has_transformation(visual))
    )
    if lifted:
        return {"flag": False, "objects": objects, "penalty": 0.0, "why": ""}
    return {
        "flag": True,
        "objects": objects,
        # On the 0..10 concept quality scale: enough to rank it below any concept with a
        # real subject of similar scores.
        "penalty": 3.0,
        "why": f"an ordinary object ({', '.join(objects)}) is the whole concept, with no "
        "living subject or artistic transformation",
    }


def low_effort_text() -> str:
    kinds = "; ".join(MUNDANE)
    return (
        "Low-effort concepts (rejected for statement artwork and apparel graphics): an "
        f"ordinary object presented as the entire concept ({kinds}) with an explanation "
        "attached. Such objects may support a larger composition with a living subject, "
        "or be transformed into something extraordinary (a colossal clock face cracking "
        "under a titan's grip is a concept; a clock is not). Intentional minimalism stays "
        "available for logos, small emblems and when the person asks for it."
    )


# Slogans ---------------------------------------------------------------------------------
GENERIC_SLOGANS = (
    "no pain no gain", "beast mode", "never give up", "stay hungry", "rise and grind",
    "earn it", "built not born", "train insane", "go hard", "no excuses", "just do it",
    "pain is weakness", "push your limits", "one more rep", "grind", "hustle", "trust the "
    "process", "stronger every day", "work hard", "dream big", "stay strong", "keep going",
    "no days off", "do it for you", "unstoppable", "limitless", "be the best", "never quit",
    "rise up", "level up", "embrace the grind", "sweat", "beast",
)  # fmt: skip

SLOGAN_RULES = (
    "Slogans: avoid generic motivational phrases. Write a line that adds another "
    'dimension to the artwork instead of captioning it: a narrative fragment ("He was not '
    'always a man of war."), a philosophical statement, an emotional observation, a line '
    "from inside the story, or culturally precise language the audience recognises. It may "
    "contradict or deepen the image. Under 9 words, original, no famous quotes or lyrics."
)


def generic_slogan(text: str) -> str | None:
    """The generic motivational phrase a line leans on, if any."""
    t = _words(text)
    for g in GENERIC_SLOGANS:
        if f" {g} " in t:
            return g
    return None


def concept_rules(ambition: str, output_type: str = "", placement: str = "") -> str:
    """The development process every concept prompt now carries."""
    minimal = minimal_allowed(ambition, output_type, placement)
    parts = [
        "HOW TO DEVELOP EACH CONCEPT (in this order):\n"
        "1. emotional_core: the underlying emotion and motivation behind the theme (what "
        "the person wearing it has lived through and why it matters), before any image.\n"
        "2. Search widely for its visual form: human psychology, character, myth, history, "
        "philosophy, symbolism, surrealism, culture, dramatic anatomy, environmental "
        "storytelling, visual contradiction, hidden meaning.\n"
        "3. hero_subject: what the eye lands on: a compelling subject (a figure, creature, "
        "character or transformed thing), in a few plain words.\n"
        "4. visual_hook: what makes someone stop scrolling, seen without any explanation.\n"
        "5. wordless_read: what a stranger understands and feels from the image alone.\n"
        "The image has to be compelling before its explanation is read: the visual "
        "experience comes first, the idea lives inside it.",
        principles_text(),
    ]
    if not minimal:
        parts.append(low_effort_text())
    parts.append(SLOGAN_RULES)
    return "\n\n".join(parts)
