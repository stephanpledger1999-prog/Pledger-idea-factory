"""Art direction settings that steer every stage of pipeline v2 (ADR 0033).

The person's creative choices, kept as structured settings so every stage reads the same
thing (the creative study, the concepts, the art director's review before anything is
drawn, the art direction, the render instruction and the critique of the finished image):

- Interpretation: how directly the art shows the idea. Nine interpretation methods
  (literal, symbolic, metaphorical, psychological, mythological, abstract, narrative,
  atmospheric, minimalist); a batch rotates through the methods the Interpretation
  setting allows, so one batch never collapses onto the obvious reading. The default
  leans symbolic and conceptual: literal only when the person asks for it.
- Five more simple settings: art maturity, visual intensity, detail, gym imagery and
  anime influence (the last two only when they apply).
- Independent inputs: who it is for (the audience), what it shows (subject matter) and
  what it means, kept apart, so the audience never decides what is drawn.
- Looks to avoid (art direction, not content exclusions), guidance learned from the
  person's reference images, and the garment it is designed for.

Nothing here calls a model; it turns settings into prompt text and plans.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import visual_styles as vs

Interpretation = Literal[
    "literal", "symbolic", "metaphorical", "psychological", "mythological", "abstract",
    "narrative", "atmospheric", "minimalist",
]  # fmt: skip

# key -> (label, the method in plain words)
INTERPRETATIONS: dict[str, tuple[str, str]] = {
    "literal": (
        "Literal",
        "show what the words or theme name, directly, but with a real idea behind it",
    ),
    "symbolic": (
        "Symbolic",
        "a compelling subject (a figure, creature or transformed thing) charged with "
        "symbols that carry the meaning (a titan wearing a cracked crown he refuses to "
        "take off), never a lone everyday object with an explanation",
    ),
    "metaphorical": (
        "Metaphorical",
        "show the idea as something else that shares its essence (a knight carrying a "
        "boulder up an endless stair for the grind)",
    ),
    "psychological": (
        "Psychological",
        "show the inner state (focus, doubt, obsession, calm) through a figure's face, "
        "body and gesture, or a distortion of the figure itself, rather than the activity",
    ),
    "mythological": (
        "Mythological",
        "retell the idea through myth, legend or archetype (Sisyphus, a fallen knight "
        "rising, a dragon guarding what it earned)",
    ),
    "abstract": (
        "Abstract",
        "express the idea through form, rhythm, texture, weight and tension; abstraction "
        "must still be visually arresting, never an empty or plain arrangement",
    ),
    "narrative": (
        "Narrative",
        "freeze one moment of a story the viewer completes: just before, during or just "
        "after a decisive event",
    ),
    "atmospheric": (
        "Atmospheric",
        "let mood carry it: light, weather and scale around a subject that holds the eye "
        "(a lone giant kneeling in fog over a ruined arena at dawn), never an empty place",
    ),
    "minimalist": (
        "Minimalist",
        "reduce it to one distinctive, beautifully drawn mark or silhouette with strong "
        "negative space (for logos, emblems or when minimalism is asked for)",
    ),
}

# Which methods a batch rotates through, per Interpretation setting (most fitting first).
METHODS_FOR: dict[str, tuple[str, ...]] = {
    "literal": ("literal", "narrative", "literal", "symbolic"),
    "symbolic": (
        "symbolic", "metaphorical", "mythological", "psychological", "narrative",
        "atmospheric",
    ),
    "abstract": ("abstract", "minimalist", "atmospheric", "psychological", "symbolic"),
}  # fmt: skip

Aspect = Literal[
    "illustration_style", "composition", "typography", "palette", "character_design",
    "texture", "mood", "placement", "detail_level",
]  # fmt: skip
ASPECTS: dict[str, str] = {
    "illustration_style": "Illustration style",
    "composition": "Composition",
    "typography": "Typography",
    "palette": "Color palette",
    "character_design": "Character design",
    "texture": "Texture",
    "mood": "Mood",
    "placement": "Artwork placement",
    "detail_level": "Level of detail",
}

# setting -> (label, {level: (label, prompt wording)})
CONTROLS: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {
    "interpretation": (
        "Interpretation",
        {
            "literal": (
                "Literal",
                "the subject may be shown directly, but with a real idea, never a clip-art "
                "illustration of the words",
            ),
            "symbolic": (
                "Symbolic",
                "show the idea through a compelling subject charged with symbols, metaphor, "
                "myth or inner states; never illustrate the slogan's words literally and "
                "never reduce it to an everyday object",
            ),
            "abstract": (
                "Abstract",
                "express the idea through form, texture, rhythm and space; a recognisable "
                "subject is optional",
            ),
        },
    ),
    "maturity": (
        "Art maturity",
        {
            "playful": ("Playful", "friendly and humorous; cartoon energy is welcome"),
            "balanced": (
                "Balanced",
                "grown-up but approachable; no chibi or childish proportions",
            ),
            "mature": (
                "Mature",
                "adult, serious and gallery-grade: realistic adult proportions, gravity and "
                "restraint; nothing cute, childish, mascot-like or sticker-like",
            ),
        },
    ),
    "intensity": (
        "Visual intensity",
        {
            "subtle": ("Subtle", "quiet and understated, low contrast; it rewards a closer look"),
            "bold": ("Bold", "strong contrast and a clear silhouette that reads across a room"),
            "extreme": (
                "Extreme",
                "maximum drama: hard light, violent contrast, aggressive scale and motion",
            ),
        },
    ),
    "detail": (
        "Detail",
        {
            "minimal": ("Minimal", "few elements, clean shapes, lots of empty space"),
            "detailed": ("Detailed", "rich rendering where it matters, calm areas elsewhere"),
            "intricate": (
                "Intricate",
                "dense engraved-style linework, hatching and ornament, controlled so the "
                "silhouette still reads at a distance",
            ),
        },
    ),
    "gym_imagery": (
        "Gym imagery",
        {
            "none": (
                "None",
                "no gym equipment, gyms or exercise scenes; the link to training comes only "
                "from symbolism and the slogan",
            ),
            "subtle": (
                "Subtle",
                "at most one small, specific insider detail (chalk, a worn plate, a wrist "
                "wrap), never the main subject",
            ),
            "prominent": (
                "Prominent",
                "training can be the subject, drawn with insider accuracy; no cartoon equipment",
            ),
        },
    ),
    "anime_influence": (
        "Anime influence",
        {
            "subtle": (
                "Subtle",
                "a hint of manga linework or framing; otherwise its own illustration style",
            ),
            "recognizable": (
                "Recognizable",
                "clearly manga-informed ink, framing and figure drawing (spotted solid "
                "blacks, brush-weight line variation, manga panel framing), not Western "
                "engraving alone; original and mature",
            ),
            "full_manga": (
                "Full manga",
                "unmistakably manga: screentone, speed lines, panel framing and manga figure "
                "conventions, with original characters only",
            ),
        },
    ),
}

# Looks a mature setting keeps out unless the person asks for them.
MATURE_AVOID = (
    "chibi characters", "cute mascots", "oversized expressive eyes", "childish proportions",
    "sticker-style artwork",
)  # fmt: skip

# Garment layouts (the saved direction's placement), for every stage that composes.
GARMENT_LAYOUT: dict[str, str] = {
    "front_emblem_back_print": (
        "Designed for an oversized streetwear tee: the piece is a large statement back "
        "graphic composed for a tall 12 x 16 inch print area, the art extending naturally "
        "across it (breaking or fading into the shirt rather than sitting in a box), and it "
        "must also give a small coordinated front emblem: one motif from it, simplified, "
        "readable at 3 to 4 inches, so front and back read as one identity."
    ),
    "back_only": (
        "Designed as a large statement back graphic for a tall 12 x 16 inch print area; "
        "the art extends naturally across the area rather than sitting in a box."
    ),
    "front_only": (
        "Designed as a front print (up to 12 x 14 inches) that reads at conversation distance."
    ),
    "full_front": (
        "Designed as a large full-front graphic (12 x 14 inches) that commands the chest "
        "and reads across a room."
    ),
    "front_emblem": (
        "A small front chest emblem for an oversized tee (3 to 4.5 inches wide) that pairs "
        "with a large back graphic: one strong shape, few lines, readable small, the same "
        "palette and line quality as the back piece."
    ),
    "headwear": (
        "Designed for the front of a cap or hat: one compact mark about 2 to 2.5 inches "
        "wide that can be embroidered or printed small: few shapes, bold simple lines, no "
        "fine hatching or tiny lettering, readable from across a room, in the same visual "
        "identity as the rest of the line."
    ),
    "artwork_only": "",
}
# What the critic of a finished back piece reads instead of the layout above: the image is
# the back print only, and the front emblem is made from it afterwards (Make emblem), so
# a missing emblem is not off direction (run 976abecc flagged all four pieces for it).
BACK_PRINT_CRITIQUE = (
    "This image is the large back print of a front emblem + back print tee, composed for a "
    "tall 12 x 16 inch area; the art should extend naturally across it rather than sit in "
    "a box. The small front emblem is made separately from this piece afterwards, so its "
    "absence here is not a garment problem: judge only whether one motif could be "
    "simplified into an emblem that reads at 3 to 4 inches."
)
DARK_GARMENT = (
    "Use the garment colour on purpose: on washed black or charcoal the shirt is the "
    "darkest value and the shadows, so print in light inks (bone, gold, muted colour) and "
    "let the fabric show through; no solid background box."
)
TYPE_BEHIND = (
    "The slogan is set separately and placed behind the artwork: leave the upper part of "
    "the composition open enough that large lettering can sit behind the figure and still "
    "read where the art overlaps it."
)
INDEPENDENT = (
    "Audience, product, slogan, style, subject and meaning are separate choices. The "
    "audience is who wears it, not what is drawn: a design for lifters can show a fallen "
    "knight, a dragon, a mythical creature or an abstract form of perseverance, and the "
    "link to lifting can come through symbolism and the slogan alone. Gym apparel does not "
    "need barbells, dumbbells or exercise scenes; anime-inspired work does not need cartoon "
    "characters. Never illustrate the slogan's words literally. Avoiding the obvious does "
    "not mean avoiding a subject: the piece still needs a compelling subject (a figure, "
    "creature, character or transformed thing) in a charged moment, not an empty room, a "
    "shadow or one everyday object."
)


class ArtControls(BaseModel):
    """The six simple settings. Gym imagery and anime influence are None when they do not
    apply; maturity, intensity and detail are None when the person left them open."""

    model_config = ConfigDict(extra="forbid")

    interpretation: Literal["literal", "symbolic", "abstract"] = "symbolic"
    maturity: Literal["playful", "balanced", "mature"] | None = None
    intensity: Literal["subtle", "bold", "extreme"] | None = None
    detail: Literal["minimal", "detailed", "intricate"] | None = None
    gym_imagery: Literal["none", "subtle", "prominent"] | None = None
    anime_influence: Literal["subtle", "recognizable", "full_manga"] | None = None
    # Creative ambition and its eight dials (ADR 0038). None = from the output (statement
    # for garment graphics, minimalist for marks, artistic otherwise).
    ambition: amb.Ambition | None = None
    dials: amb.Dials = Field(default_factory=amb.Dials)


class ArtDirection(BaseModel):
    """A run's art direction (GenerationConfig.art_direction), composed from a saved
    creative direction and the settings chosen for the batch."""

    model_config = ConfigDict(extra="forbid")

    controls: ArtControls = Field(default_factory=ArtControls)
    # Advanced: the interpretation methods to rotate through (empty = from the setting).
    interpretations: list[Interpretation] = Field(default_factory=list, max_length=9)
    audience: str = Field(default="", max_length=300)
    subject: str = Field(default="", max_length=300)
    meaning: str = Field(default="", max_length=300)
    avoid_look: list[str] = Field(default_factory=list, max_length=20)
    reference_guidance: str = Field(default="", max_length=1500)
    placement: str = Field(default="", max_length=40)
    garments: list[str] = Field(default_factory=list, max_length=8)
    type_layout: Literal["above", "behind"] = "above"
    lettering: str = Field(default="", max_length=20)
    # A front emblem made to pair with this back piece.
    pair_with: UUID | None = None
    # The Visual Style Studio blend (ADR 0034): several styles with influences and a primary.
    styles: vs.StyleBlend = Field(default_factory=vs.StyleBlend)
    # Artwork DNA (ADR 0035): what to keep from a source style and what to change, as the
    # guidance text built by dna.guidance(); the short render hint goes to the image model.
    style_dna: str = Field(default="", max_length=1500)
    style_dna_hint: str = Field(default="", max_length=220)

    @field_validator("avoid_look", "interpretations")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for s in v:
            s = " ".join(str(s).split())[:80]
            if s and s.lower() not in (x.lower() for x in out):
                out.append(s)
        return out


def parse(data: Any) -> ArtDirection:
    """A request's art direction, or the defaults (symbolic, nothing else set)."""
    if isinstance(data, ArtDirection):
        return data
    if isinstance(data, dict) and data:
        clean = {k: v for k, v in data.items() if k in ArtDirection.model_fields}
        try:
            return ArtDirection.model_validate(clean)
        except ValueError:
            pass
    return ArtDirection()


# Modes where showing the subject itself is the point; without settings they start literal.
LITERAL_MODES = frozenset({"fan_art", "character_design", "pattern_texture"})


def for_request(data: Any, mode: str, output_type: str = "") -> ArtDirection:
    """The art direction a run works with: its settings, or (with none) the defaults for
    its mode: symbolic and conceptual, except where the subject itself is the point. A
    headwear slice of a direction designs for the hat, not for the tee's front and back."""
    if data:
        ad = parse(data)
    elif mode in LITERAL_MODES:
        ad = ArtDirection(controls=ArtControls(interpretation="literal"))
    else:
        ad = ArtDirection()
    if output_type == "headwear" and ad.placement != "artwork_only":
        # Also with no placement chosen, so a later review knows the piece is a mark.
        ad = ad.model_copy(update={"placement": "headwear", "garments": ["hat"]})
    if ad.controls.ambition is None:
        # The ambition the output implies (ADR 0038); the person's choice always wins.
        lit = mode in LITERAL_MODES and not data
        guess = "commercial" if lit else amb.default_ambition(output_type, ad.placement)
        ad = ad.model_copy(update={"controls": ad.controls.model_copy(update={"ambition": guess})})
    return ad


def ambition_of(ad: ArtDirection) -> str:
    """The run's creative ambition: the person's, else what the placement implies."""
    return ad.controls.ambition or amb.default_ambition("", ad.placement)


def dials_of(ad: ArtDirection) -> dict[str, int]:
    return amb.effective_dials(ambition_of(ad), ad.controls.dials)


def methods(ad: ArtDirection) -> list[str]:
    """The interpretation methods a batch rotates through."""
    if ad.interpretations:
        return list(ad.interpretations)
    return list(METHODS_FOR[ad.controls.interpretation])


def assign(count: int, ad: ArtDirection, offset: int = 0) -> list[str]:
    """One interpretation method per concept, rotating so a batch covers several."""
    ms = methods(ad)
    return [ms[(i + offset) % len(ms)] for i in range(count)]


def describe(method: str) -> str:
    label, how = INTERPRETATIONS.get(method, (method, ""))
    return f"{label}: {how}" if how else label


def allows_literal(ad: ArtDirection) -> bool:
    """Whether the person allowed literal concepts: the Literal setting, or Literal among
    the interpretation methods they picked."""
    if ad.interpretations:
        return "literal" in ad.interpretations
    return ad.controls.interpretation == "literal"


def _settings(ad: ArtDirection) -> list[tuple[str, str, str]]:
    """(setting, level label, wording) for every setting that is set. Interpretation
    methods picked by hand replace the Interpretation setting, so its wording is left out
    and never contradicts them."""
    out = []
    for key, (_label, levels) in CONTROLS.items():
        level = getattr(ad.controls, key)
        if level is None or (key == "interpretation" and ad.interpretations):
            continue
        out.append((key, levels[level][0], levels[level][1]))
    return out


def avoid_looks(ad: ArtDirection) -> list[str]:
    """The person's looks to avoid, plus what a mature setting keeps out."""
    looks = list(ad.avoid_look)
    have = {x.lower() for x in looks}
    looks += [x for x in vs.avoid_names(ad.styles, vs.lib_for(ad.styles)) if x not in have]
    if ad.controls.maturity == "mature":
        have = {x.lower() for x in looks}
        looks += [x for x in MATURE_AVOID if x not in have]
    return looks[:24]


def garment_lines(ad: ArtDirection) -> list[str]:
    lines = []
    layout = GARMENT_LAYOUT.get(ad.placement, "")
    if layout:
        lines.append(layout)
    if layout and any(g != "hat" for g in ad.garments or ["oversized_tee"]):
        lines.append(DARK_GARMENT)
    if ad.type_layout == "behind" and ad.lettering == "separate" and ad.placement != "headwear":
        lines.append(TYPE_BEHIND)
    return lines


def settings_text(ad: ArtDirection, *, feedback: str = "") -> str:
    """The art direction block every reasoning stage reads."""
    lines = ["ART DIRECTION SETTINGS (the person's choices; every concept must follow them):"]
    lines.append(amb.ambition_text(ambition_of(ad), dials_of(ad)))
    for key, level, words in _settings(ad):
        lines.append(f"- {CONTROLS[key][0]}: {level}: {words}.")
    ms = methods(ad)
    lines.append(
        "- Interpretation methods for this batch: "
        + "; ".join(INTERPRETATIONS[m][0] for m in dict.fromkeys(ms))
        + "."
    )
    if ad.audience.strip():
        lines.append(
            f"- Who it is for (the audience; it does not decide what is drawn): {ad.audience}"
        )
    if ad.subject.strip():
        lines.append(f"- Subject matter to draw from: {ad.subject}")
    if ad.meaning.strip():
        lines.append(f"- Meaning to express: {ad.meaning}")
    looks = avoid_looks(ad)
    if looks:
        lines.append(
            "- Looks to avoid (unless the person explicitly asks for them): "
            + "; ".join(looks)
            + "."
        )
    if ad.reference_guidance.strip():
        lines.append(
            "- From the person's reference images (traits they chose; learn them, never copy "
            "any image, character, logo or text): " + ad.reference_guidance.strip()
        )
    for g in garment_lines(ad):
        lines.append(f"- Garment: {g}")
    block = vs.settings_block(ad.styles, vs.lib_for(ad.styles))
    if block:
        lines.append(block)
    if not allows_literal(ad):
        lines.append("- " + INDEPENDENT)
    else:
        lines.append(
            "- Audience, product, slogan, style, subject and meaning are separate choices; "
            "a literal subject is allowed here, but never a clip-art illustration of the "
            "slogan."
        )
    if ad.style_dna.strip():
        lines.append(ad.style_dna.strip())
    if feedback:
        lines.append(feedback)
    return "\n".join(lines)


def _render_interpretation(ad: ArtDirection, method: str) -> str:
    """How this piece is to be read: the Interpretation setting, or (when the person picked
    methods by hand) the piece's own method."""
    if not ad.interpretations:
        return ad.controls.interpretation
    if method == "literal":
        return "literal"
    if method == "abstract":
        return "abstract"
    return "symbolic" if method in INTERPRETATIONS else ""


def render_rules(ad: ArtDirection, method: str = "") -> str:
    """The short art-direction rule appended to every render instruction, so the image
    model reads the settings even when an art director's prompt underplays them. `method`
    is the piece's interpretation method."""
    parts = []
    c = ad.controls
    how = _render_interpretation(ad, method)
    if how == "symbolic":
        parts.append("conceptual and symbolic, not a literal illustration of the words")
    elif how == "abstract":
        parts.append("abstract: form, texture and space carry the idea")
    ambition_words = amb.render_words(ambition_of(ad), dials_of(ad))
    if ambition_words:
        parts.append(ambition_words)
    if c.maturity == "mature":
        parts.append("mature and serious, realistic adult proportions")
    elif c.maturity == "balanced":
        parts.append("grown-up, no chibi or childish proportions")
    if c.intensity == "extreme":
        parts.append("extreme contrast and drama")
    elif c.intensity == "bold":
        parts.append("bold contrast, strong silhouette")
    elif c.intensity == "subtle":
        parts.append("subtle, restrained contrast")
    if c.detail == "intricate":
        parts.append("intricate engraved-style linework and hatching")
    elif c.detail == "minimal":
        parts.append("minimal elements, generous negative space")
    if c.gym_imagery == "none":
        parts.append("no gym equipment or exercise scenes")
    elif c.gym_imagery == "subtle":
        parts.append("at most one small gym detail")
    if c.anime_influence == "subtle":
        parts.append("only a hint of manga influence")
    elif c.anime_influence == "recognizable":
        parts.append(
            "clearly manga ink: spotted blacks, brush-weight lines, not engraving alone; original"
        )
    elif c.anime_influence == "full_manga":
        parts.append("full manga ink style, original characters")
    out = ""
    if parts:
        out = "Art direction: " + "; ".join(parts) + "."
    garment = (
        " Garment graphic for a dark tee: light inks, the shirt itself is the shadow."
        if ad.placement
        in ("front_emblem_back_print", "back_only", "front_only", "full_front", "front_emblem")
        else ""
    )
    # Looks to avoid fill what is left of the brief's limit (ArtBrief.look), in the order
    # the person gave them; the full list still reaches every reasoning stage.
    if ad.style_dna_hint.strip():
        out = (out + " " + ad.style_dna_hint.strip()).strip()
    room = RENDER_RULES_MAX - len(out) - len(garment) - len(" Avoid: .")
    kept: list[str] = []
    for look in avoid_looks(ad)[:12]:
        if len(", ".join([*kept, look])) > room:
            break
        kept.append(look)
    if kept:
        out += " Avoid: " + ", ".join(kept) + "."
    out = (out + garment).strip()[:RENDER_RULES_MAX]
    style = vs.render_text(ad.styles, vs.lib_for(ad.styles), STYLE_RULE_MAX)
    return f"{style} {out}".strip() if style else out


RENDER_RULES_MAX = 700
STYLE_RULE_MAX = 520
LOOK_MAX = RENDER_RULES_MAX + STYLE_RULE_MAX + 1  # ArtBrief.look


def critique_text(ad: ArtDirection, interpretation: str = "") -> str:
    """What the critic of the finished image compares it with."""
    lines = [amb.ambition_text(ambition_of(ad), dials_of(ad))]
    lines += [f"- {CONTROLS[k][0]}: {level}: {words}." for k, level, words in _settings(ad)]
    if interpretation in INTERPRETATIONS:
        lines.append(f"- This piece's interpretation method: {describe(interpretation)}.")
    looks = avoid_looks(ad)
    if looks:
        lines.append("- Looks to avoid: " + "; ".join(looks) + ".")
    for g in garment_lines(ad):
        if g == GARMENT_LAYOUT["front_emblem_back_print"]:
            g = BACK_PRINT_CRITIQUE
        lines.append(f"- Garment: {g}")
    if ad.audience.strip():
        lines.append(f"- Audience (who wears it, not what is drawn): {ad.audience}")
    lines += vs.critique_lines(ad.styles, vs.lib_for(ad.styles))
    if ad.style_dna.strip():
        lines.append(ad.style_dna.strip())
    return "\n".join(lines)


def short(ad: ArtDirection, *, styles: bool = False) -> str:
    """One line for summaries: "Symbolic · Mature · Bold · Intricate detail ..."."""
    bits = []
    if ad.controls.ambition:
        bits.append(amb.AMBITIONS[ad.controls.ambition][0])
    for key, level, _ in _settings(ad):
        name = CONTROLS[key][0]
        bits.append(level if key in ("interpretation",) else f"{name} {level.lower()}")
    if ad.interpretations:
        bits.append("methods: " + ", ".join(INTERPRETATIONS[m][0] for m in ad.interpretations))
    style = vs.short_text(ad.styles, vs.lib_for(ad.styles)) if styles else ""
    if style:
        bits.append("styles: " + style)
    return " · ".join(bits)


# The art director's review of every concept, before anything is drawn ----------------------

CRITERIA: dict[str, str] = {
    "originality": "not the first image anyone would make; not derivative of a known work",
    "storytelling": "a moment, symbol or tension the viewer completes",
    "literalness": "fails when it is clip art of the slogan's words or a plain picture of the "
    "niche's obvious props; showing a powerful figure or a real moment directly is NOT "
    "too literal (a concept whose interpretation method is literal only fails when it is "
    "clip art of the words)",
    "subject_strength": "fails when an ordinary object or an empty place (paper, checklist, "
    "calendar, compass, clock, chair, empty room, shadow, door, window, arrow, simple "
    "mountain, quote graphic, generic gym equipment) is the entire concept without an "
    "artistic transformation; passes with a compelling figure, creature, character or "
    "transformed subject (exempt for intentional minimalism: logos, small emblems, the "
    "Minimalist ambition)",
    "desirability": "fails when the image would not stop a scroll, would not be worn, or "
    "only works once its explanation is read",
    "cartoon_traits": "fails on unwanted cartoon traits: chibi or childish proportions, cute "
    "mascots, cartoon equipment, oversized eyes, generic cel shading, sticker style "
    "(unless the settings ask for playful)",
    "maturity": "matches the Art maturity setting",
    "streetwear_credibility": "would a premium streetwear label print it; no generic "
    "motivational gym graphic or generic AI fantasy art",
    "composition": "a clear focal point and hierarchy that fits the garment layout",
    "typography_fit": "leaves room for, and works with, the lettering plan",
    "preference_fit": "follows the person's settings, looks to avoid and feedback",
    "production": "can be printed or made as intended (inks, size, garment colour)",
    "style_fit": "when a visual style blend is set: the primary style leads, each style "
    "shapes only what it owns, and the whole reads as one hand rather than a collage",
}
FIX_FIRST = (
    "literalness", "cartoon_traits", "maturity", "preference_fit", "subject_strength",
    "desirability",
)  # fmt: skip


def review_text() -> str:
    return (
        "Art director's review: for every concept fill `checks` with one entry per "
        "criterion, verdict pass, concern or fail, and a short note (what exactly is wrong "
        "and how to fix it):\n"
        + "\n".join(f"- {k}: {v}" for k, v in CRITERIA.items())
        + "\nA concept that fails literalness, cartoon_traits, maturity, preference_fit, "
        "subject_strength or desirability gets verdict revise, replace_subject (keep the "
        "emotion, find a stronger subject) or drop (abandon: the idea cannot be saved): it "
        "is rewritten or replaced before any image is made."
    )


def _checks(review: dict[str, Any], method: str) -> list[dict[str, Any]]:
    """The review's checks, without literalness for a concept meant to be literal (its
    method was chosen by the person or by the Literal setting)."""
    checks = [c for c in review.get("checks") or [] if isinstance(c, dict)]
    if method == "literal":
        checks = [c for c in checks if c.get("criterion") != "literalness"]
    return checks


def needs_revision(review: dict[str, Any] | None, method: str = "") -> list[dict[str, Any]]:
    """The checks that make a selected concept go back for a rewrite. `method` is the
    concept's interpretation method. A failed literalness, cartoon, maturity or preference
    check always does; so does the art director's revise verdict, with its fails and its
    concerns (a concept sent back with concerns only was drawn as it stood before)."""
    if not review:
        return []
    checks = _checks(review, method)
    fails = [c for c in checks if c.get("verdict") == "fail"]
    if any(c.get("criterion") in FIX_FIRST for c in fails):
        return fails
    if review.get("verdict") == "revise":
        return fails + [c for c in checks if c.get("verdict") == "concern"]
    return []


def check_penalty(review: dict[str, Any] | None, method: str = "") -> float:
    """How much the art director's checks pull a concept down in selection."""
    if not review:
        return 0.0
    p = 0.0
    for c in _checks(review, method):
        weight = 1.0 if c.get("criterion") in FIX_FIRST else 0.5
        if c.get("verdict") == "fail":
            p += 0.8 * weight
        elif c.get("verdict") == "concern":
            p += 0.2 * weight
    return round(p, 3)
