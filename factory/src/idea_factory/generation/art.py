"""Standalone artwork generation (ADR 0018).

Two kinds of call per run, both through durable dispatch:
1. the reasoning backend writes structured art briefs for one creative mode, steered away
   from styles the library already over-uses;
2. the image backend renders each brief. Every result becomes an `artwork` record with
   its master file, thumbnail, measured palette, tags, prompt, provider and IP basis.

Modes are directions, not limits: each asks the model to invent its own categories,
styles and subjects within the direction, and `open_exploration` has no direction at all.
Fan art is a separate mode that must name the franchise and owner it draws on; nothing
here can mark artwork as cleared for commercial use.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
from idea_factory.knowledge.assets import StoredFile
from idea_factory.ops.dispatch import dispatch

BRIEF_WORKFLOW = "art_briefs"
RENDER_WORKFLOW = "art_render"
PROMPT_VERSION = "art-brief-v2"
LICENSE_TERMS = (
    "Generated with OpenAI image generation through Codex on a ChatGPT plan; subject to "
    "OpenAI's terms at generation time. No trademark or copyright clearance has been done."
)

ART_MODES: dict[str, str] = {
    "open_exploration": "Anything at all. Invent categories, styles and subjects nobody "
    "asked for. Surprise.",
    "fine_art": "Fine art: painting and drawing traditions (oil, watercolor, ink, gouache, "
    "Renaissance-inspired, impressionist, Japanese-inspired and others), landscapes, still "
    "life, portraits of invented people, historical scenes.",
    "original_anime": "Original anime and manga artwork: invented characters, worlds and "
    "scenes, from classic cel style to cinematic and painterly. Never existing franchises.",
    "fan_art": "Fan art of existing anime, games, comics, films and TV: portraits, "
    "alternative interpretations, redesigns, battle scenes. Name the franchise and its "
    "owner in ip_references for every piece.",
    "character_design": "Original character design: invented heroes, villains, creatures "
    "and mascots, shown clearly enough to be redrawn consistently later.",
    "speculative": "Dark fantasy, high fantasy, science fiction, horror, gothic and "
    "mythological artwork, with invented worlds and creatures.",
    "faith": "Christian and biblical artwork: scenes, symbols, scripture-inspired imagery, "
    "in traditional and contemporary styles, respectful in tone.",
    "machines": "Automotive, aviation, motorcycle and military-inspired artwork.",
    "nature": "Nature, wildlife and landscape artwork.",
    "abstract_surreal": "Abstract, surreal and minimal artwork.",
    "pattern_texture": "Seamless patterns, textures and luxury surface designs that tile.",
    "typography": "Typography and lettering art: words and letterforms as the artwork.",
    "tattoo_graphic": "Tattoo-inspired art, graphic illustration, linework and flash sheets.",
    "apparel_graphic": "Artwork composed for garments and headwear: chest prints, back "
    "pieces, sleeve graphics, hat-front marks, all-over prints.",
    "gym_apparel": "Gym, strength and training apparel art for people who actually train: "
    "explore the culture (powerlifting meets, bodybuilding stages, garage gyms, gym humour and "
    "slang, personal records, training arcs, discipline, resilience, transformation, "
    "old-school strongmen, mythology, original anime and manga characters, minimalist "
    "athletic identities, premium fitness streetwear). Choose placement, garment colour and "
    "decoration per concept: chest marks, full fronts, back pieces, sleeves and hats; light "
    "and dark garments. Lettering may be part of an illustration when the idea is built on "
    "words. Never default to a muscular figure + barbell + motivational slogan.",
    "graphic_design": "Graphic design: marks, emblems, badges, crests, monograms, icons, "
    "lettermarks and typographic lockups with a real idea behind them; clean, scalable, "
    "few colours.",
    "merch_design": "Merchandise designs for existing products (drinkware, stickers, patches, "
    "signs, decor, engraved goods, bags): original graphics with clean edges that suit the "
    "product and its decoration method.",
    "engraving": "Artwork for laser engraving: single-tone linework, hatching, stippling and "
    "woodcut storytelling with strong silhouettes, made to look beautiful burned into wood, "
    "slate, leather, metal or glass.",
}

SYSTEM_PROMPT = (
    "You are the art director of an independent creative studio that makes original artwork "
    "and designs, then applies them to products. You write precise briefs an image model can "
    "render, with a real idea behind every piece. You never claim rights you do not have: "
    "when a piece draws on an existing franchise, character, logo or artist, you say so in "
    "ip_basis and ip_references. Reply with JSON that matches the provided schema and "
    "nothing else."
)


class IpReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work: str = Field(min_length=1, max_length=120)
    owner: str = Field(min_length=1, max_length=120)
    elements: str = Field(min_length=1, max_length=200)


class Typography(BaseModel):
    """Lettering in a piece: the exact text (empty = no text at all) and how it is drawn."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", max_length=80)
    lettering: str = Field(default="", max_length=160)
    placement: str = Field(default="", max_length=160)
    integration: str = Field(default="", max_length=200)


class Decision(BaseModel):
    """One art-direction decision and the reason for it (pipeline v2, ADR 0032)."""

    model_config = ConfigDict(extra="forbid")

    aspect: Literal[
        "composition", "hierarchy", "typography", "color", "illustration", "symbolism",
        "light", "texture", "space", "production", "interpretation", "garment",
    ]  # fmt: skip
    choice: str = Field(min_length=3, max_length=240)
    purpose: str = Field(min_length=10, max_length=240)
    knowledge: list[str] = Field(default_factory=list, max_length=3)


class ArtBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=100)
    description: str = Field(min_length=30, max_length=800)
    style: str = Field(min_length=3, max_length=80)
    subject: str = Field(min_length=3, max_length=120)
    mood: str = Field(min_length=3, max_length=80)
    palette: list[str] = Field(min_length=2, max_length=6)
    composition: str = Field(min_length=10, max_length=400)
    categories: list[str] = Field(min_length=1, max_length=4)
    techniques: list[str] = Field(default_factory=list, max_length=4)
    ip_basis: Literal["original", "fan_art", "public_domain", "reference_inspired"]
    ip_references: list[IpReference] = Field(default_factory=list, max_length=5)
    product_applications: list[str] = Field(default_factory=list, max_length=8)
    characters: list[str] = Field(default_factory=list, max_length=4)
    topic: str = Field(default="", max_length=80)
    aspect: Literal["square", "portrait", "landscape"]
    render_prompt: str = Field(min_length=40, max_length=2000)
    # Art direction from the Creative Intelligence Engine (ADR 0030); optional for briefs
    # written directly.
    audience: str = Field(default="", max_length=200)
    message: str = Field(default="", max_length=240)
    emotional_objective: str = Field(default="", max_length=160)
    visual_hierarchy: str = Field(default="", max_length=300)
    medium: str = Field(default="", max_length=120)
    background: str = Field(default="", max_length=200)
    typography: Typography | None = None
    strategy: str = Field(default="", max_length=60)
    concept_ref: int | None = None
    concept_id: str | None = None
    template: str = Field(default="", max_length=40)
    fingerprint: dict[str, str] | None = None
    prompt_version: str = Field(default="", max_length=120)
    brief_source: str = Field(default="", max_length=40)
    refinement: dict[str, Any] | None = None  # the edit a refined revision applied
    # Pipeline v2: every key decision with its purpose and the knowledge it applies.
    decisions: list[Decision] | None = Field(default=None, max_length=8)
    engine: str = Field(default="", max_length=20)  # "v2" for pipeline v2 briefs
    # Art direction settings (ADR 0033): the rule added to the render instruction, the
    # concept's interpretation method and the settings it was made with.
    look: str = Field(default="", max_length=1221)  # art_direction.LOOK_MAX
    interpretation: str = Field(default="", max_length=20)
    art_direction: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _honest_ip(self) -> ArtBrief:
        if self.ip_basis in ("fan_art", "reference_inspired") and not self.ip_references:
            raise ValueError("fan art and reference-inspired work must name what it draws on")
        if self.ip_basis == "original" and self.ip_references:
            # It names a source, so it is not purely original.
            self.ip_basis = "reference_inspired"
        return self


# Fields the engine fills in itself; never asked of a model.
INTERNAL_FIELDS = (
    "concept_ref", "concept_id", "template", "fingerprint", "prompt_version", "brief_source",
    "refinement", "engine", "look", "interpretation", "art_direction",
)  # fmt: skip


def briefs_json_schema(n: int) -> dict[str, Any]:
    item = ArtBrief.model_json_schema()
    defs = item.pop("$defs", {})
    for k in INTERNAL_FIELDS:
        item["properties"].pop(k, None)
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["briefs"],
        "properties": {"briefs": {"type": "array", "minItems": 1, "maxItems": n, "items": item}},
        "$defs": defs,
    }


def build_brief_prompt(
    mode: str,
    count: int,
    avoid_styles: list[str],
    recent_titles: list[str],
    extra: str = "",
    *,
    legacy: bool = False,
) -> str:
    from idea_factory.generation.creative import legacy as old

    direction = old.LEGACY_GYM if legacy and mode == "gym_apparel" else ART_MODES[mode]
    text_rule = (
        old.LEGACY_TEXT_RULE
        if legacy
        else "Lettering is welcome whenever the idea is built on words or the direction asks "
        "for it, including inside an illustration; put the exact words in typography.text "
        "(empty when the piece has no text) and spell them exactly."
    )
    parts = [
        f"Creative mode: {mode}. {direction}",
        f"Write {count} artwork briefs. Each must be a different style, subject and "
        "composition; do not make variations of one idea. Aim for work that is visually "
        "impressive and emotionally engaging, with a clear focal point and story.",
        "Invent the categories yourself (1 to 4 per piece, short names). They may be new.",
        "render_prompt is the full instruction for the image model: subject, setting, "
        "composition, camera or viewpoint, lighting, palette, medium and finish. Add no "
        "signature or watermark. " + text_rule,
        "ip_basis: 'original' when nothing existing is referenced; 'fan_art' when it shows "
        "existing characters or worlds; 'reference_inspired' when it borrows a recognisable "
        "element; 'public_domain' only for genuinely public-domain sources. List every "
        "franchise, character, artist or brand drawn on in ip_references with its owner.",
        "product_applications: products this piece could suit (for example poster, canvas, "
        "t-shirt back print, hat front, tumbler wrap, phone case, sticker), or none.",
    ]
    if mode == "fan_art":
        parts.append("Every brief in this mode must have ip_basis 'fan_art'.")
    elif mode in ("original_anime", "character_design"):
        parts.append("These must be original: no existing characters, logos or franchises.")
    if avoid_styles:
        parts.append(
            "The library already has many pieces in these styles; avoid them: "
            + ", ".join(avoid_styles[:10])
            + "."
        )
    if recent_titles:
        parts.append(
            "Recent titles, do not repeat or lightly rework: " + "; ".join(recent_titles[:30]) + "."
        )
    if extra:
        parts.append(extra)
    parts.append('Return {"briefs": [...]}.')
    return "\n\n".join(parts)


def parse_briefs(
    data: Any,
    mode: str,
    require_original: bool = False,
    topic_routes: dict[str, str] | None = None,
) -> tuple[list[ArtBrief], list[dict[str, Any]]]:
    """Validate briefs. With `topic_routes` (topic name -> original or fan_art), every
    brief must name one of the run's topics, once, and follow that topic's route."""
    good: list[ArtBrief] = []
    bad: list[dict[str, Any]] = []
    seen_topics: set[str] = set()
    items = data.get("briefs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return [], [{"error": "no briefs array"}]
    for i, raw in enumerate(items):
        try:
            brief = ArtBrief.model_validate(raw)
        except ValidationError as exc:
            bad.append({"item": i, "error": str(exc.errors(include_url=False))[:500]})
            continue
        if mode == "fan_art" and brief.ip_basis != "fan_art":
            bad.append({"item": i, "error": "fan art mode needs ip_basis fan_art"})
            continue
        if topic_routes:
            route = topic_routes.get(brief.topic)
            if route is None or brief.topic in seen_topics:
                bad.append({"item": i, "error": f"topic {brief.topic!r} missing or repeated"})
                continue
            if route == "fan_art" and (brief.ip_basis != "fan_art" or not brief.ip_references):
                bad.append({"item": i, "error": "fan-art route needs fan_art with references"})
                continue
            if route == "original" and brief.ip_basis != "original":
                bad.append({"item": i, "error": "original route must be original"})
                continue
            seen_topics.add(brief.topic)
        if (
            mode in ("original_anime", "character_design") or require_original
        ) and brief.ip_basis != "original":
            bad.append({"item": i, "error": f"{mode} must be original"})
            continue
        good.append(brief)
    return good, bad


ASPECT_WORDS = {
    "square": "Square image (1:1).",
    "portrait": "Portrait orientation (2:3).",
    "landscape": "Landscape orientation (3:2).",
}


def render_instruction(brief: ArtBrief) -> str:
    """The image instruction: the brief's prompt, its aspect, then fixed rules of its
    output template (background, mockup or not) and the lettering rule (exactly this
    text, or none). Briefs from before the templates keep their old instruction."""
    from idea_factory.generation.creative import templates as tp

    parts = [brief.render_prompt.strip(), ASPECT_WORDS[brief.aspect]]
    if brief.template:
        t = tp.TEMPLATES.get(brief.template.split("@", 1)[0])
        if t is not None and t.render_rules:
            parts.append(t.render_rules)
    if brief.look:
        # The person's art direction settings (ADR 0033), in fixed words.
        parts.append(brief.look)
    if brief.typography is not None:
        parts.append(tp.text_rule(brief.typography.text))
    return image_prompt(" ".join(parts))


@dataclass(frozen=True)
class ArtRequest:
    business_id: str
    environment: str
    mode: str
    count: int
    reasoning_backend: str
    reasoning_model: str
    image_backend: str
    category: str
    idempotency_key: str
    asset_root: str
    reasoning_effort: str | None = None
    image_model: str | None = None
    avoid_styles: list[str] = field(default_factory=list)
    recent_titles: list[str] = field(default_factory=list)
    extra_direction: str = ""
    universe_id: str | None = None
    brand_id: str | None = None
    topic_routes: dict[str, str] = field(default_factory=dict)  # topic name -> route
    # Creative Intelligence Engine (ADR 0030). "quick" keeps the one-call briefs.
    quality_mode: str = "quick"
    output_type: str = "artwork"
    areas: list[str] = field(default_factory=list)
    # Creative DNA: whose taste steers the concepts ({"actor", "brand_id", "project_id"}).
    taste_of: dict[str, str] = field(default_factory=dict)
    legacy: bool = False  # the pre-engine prompts, for the benchmark only
    # Artistic intelligence (ADR 0032): "v2" adds the creative study, the knowledge base,
    # the critique panel, purposeful art direction and the observation-based image
    # critique; "v1" is the ADR 0030 engine (benchmark baseline).
    engine: str = "v1"
    critic_backend: str = ""  # who looks at finished art; "" = image_backend
    critic_model: str | None = None  # model name when the critic is the Claude CLI
    # Advanced art direction: knowledge entries to build on or keep out.
    art_knowledge: dict[str, list[str]] = field(default_factory=dict)
    # Art direction settings (ADR 0033), as GenerationConfig.art_direction (v2 only).
    art_direction: dict[str, Any] = field(default_factory=dict)
    # Set by generation runs (ADR 0020): exclusion checks, references, lineage, projects.
    run_id: str | None = None
    run_ctx: dict[str, Any] = field(default_factory=dict)


@DBOS.step()
def parse_briefs_step(
    result: dict[str, Any],
    mode: str,
    require_original: bool = False,
    topic_routes: dict[str, str] | None = None,
) -> dict[str, Any]:
    good, bad = parse_briefs(result.get("structured_output"), mode, require_original, topic_routes)
    return {"briefs": [b.model_dump() for b in good], "rejected": bad}


@DBOS.step()
def universe_refs_step(req_fields: dict[str, Any], names: list[str]) -> dict[str, Any]:
    """Reference sheets and ids for the universe characters a brief names."""
    from idea_factory.generation.universe import reference_images, universe_bible

    req = ArtRequest(**req_fields)
    if not req.universe_id or not names:
        return {"paths": [], "ids": []}
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        bible = universe_bible(conn, UUID(req.universe_id))
        paths, ids = reference_images(conn, Path(req.asset_root), bible, names)
    return {"paths": paths, "ids": [str(i) for i in ids]}


@DBOS.step()
def record_art_step(
    req_fields: dict[str, Any],
    brief: dict[str, Any],
    operation_id: str,
    result: dict[str, Any],
    character_ids: list[str] | None = None,
    prompt: str | None = None,
) -> str | None:
    req = ArtRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    b = ArtBrief.model_validate(brief)
    ctx = req.run_ctx or {}
    ip_basis, ip_refs = b.ip_basis, [r.model_dump() for r in b.ip_references]
    inherited = ctx.get("inherited_ip")
    commercial = None
    if inherited:
        # Derived from fan art or reference-inspired work: the derivative inherits it and
        # is never more cleared than its sources.
        order = {"original": 0, "public_domain": 1, "reference_inspired": 2, "fan_art": 4}
        if order[inherited["basis"]] > order.get(ip_basis, 0):
            ip_basis = inherited["basis"]
        ip_refs = (ip_refs + list(inherited["references"]))[:5]
        commercial = inherited.get("commercial_status")
    parent = ctx.get("parent_artwork_id")
    art = ArtworkInput(
        business_id=UUID(req.business_id),
        title=b.title,
        description=b.description,
        mode=req.mode,
        style=b.style,
        subject=b.subject,
        mood=b.mood,
        prompt=prompt or render_instruction(b),
        brief={**brief, "prompt_version": brief.get("prompt_version") or PROMPT_VERSION},
        provider=req.image_backend,
        model=result.get("model"),
        parameters={
            "aspect": b.aspect,
            "thread_id": result.get("thread_id"),
            **(
                {
                    "run_id": req.run_id,
                    "references": [
                        {k: r[k] for k in ("title", "role", "strength", "member_id") if k in r}
                        for r in ctx.get("reference_images", [])
                    ],
                }
                if req.run_id
                else {}
            ),
        },
        ip_basis=ip_basis,
        ip_references=ip_refs,
        commercial_status=commercial,
        parent_artwork_id=UUID(parent) if parent else None,
        relation_to_parent=ctx.get("relation") if parent else None,
        product_applications=b.product_applications,
        tags={
            "category": b.categories,
            "technique": b.techniques,
            "theme": [b.mood, *([f"topic: {b.topic}"] if b.topic else [])],
        },
        universe_id=UUID(req.universe_id) if req.universe_id else None,
        brand_id=UUID(req.brand_id) if req.brand_id else None,
        character_ids=[UUID(c) for c in character_ids or []],
        created_by=RENDER_WORKFLOW,
        operation_id=UUID(operation_id),
        provider_ref=result.get("thread_id"),
        license_terms=LICENSE_TERMS,
    )
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return str(record_artwork(conn, Path(req.asset_root), StoredFile(**images[-1]), art))


def brief_text(b: ArtBrief) -> str:
    return (
        f"{b.title}. {b.description} Style: {b.style}. Subject: {b.subject}. Mood: {b.mood}. "
        f"Categories: {', '.join(b.categories)}. Composition: {b.composition}. "
        f"Render: {b.render_prompt}"
        # The words that will be lettered are screened too: they go into the render
        # instruction separately from render_prompt.
        + (f' Lettering: "{b.typography.text}".' if b.typography and b.typography.text else "")
    )


@DBOS.step()
def brief_keyword_step(run_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    from idea_factory.generation.screening import eval_prompt, keyword_screen

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        hits = keyword_screen(conn, UUID(run_id), items)
        prompt = eval_prompt(conn, UUID(run_id), items, categorize=True)
    return {"hits": {str(k): v for k, v in hits.items()}, "prompt": prompt}


@DBOS.step()
def brief_verdict_step(
    run_id: str, items: list[dict[str, Any]], hits: dict[str, Any], structured: Any
) -> dict[str, Any]:
    from idea_factory.generation.screening import apply_verdicts

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        out = apply_verdicts(
            conn,
            UUID(run_id),
            items,
            {int(k): v for k, v in hits.items()},
            structured,
            action="rejected_brief",
        )
    return {str(k): v for k, v in out.items()}


@DBOS.step()
def mark_replaced_step(original_id: str, replacement_id: str) -> None:
    """Record on a rejected original's brief that a spare replaced it (ADR 0038)."""
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute(
            "UPDATE artwork SET brief = brief || jsonb_build_object('replaced_by', %s::text) "
            "WHERE id = %s",
            (replacement_id, UUID(original_id)),
        )


@DBOS.step()
def link_art_step(req_fields: dict[str, Any], art_id: str, areas: list[str]) -> str:
    from idea_factory.generation.screening import link_output

    req = ArtRequest(**req_fields)
    ctx = req.run_ctx
    assert req.run_id is not None  # noqa: S101
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return link_output(
            conn,
            UUID(req.run_id),
            kind="artwork",
            item_id=UUID(art_id),
            output_type=ctx.get("output_type", "artwork"),
            novelty=ctx.get("novelty", "new_concept"),
            areas=areas,
            blocked=False,
            source_member_ids=ctx.get("source_member_ids"),
            source_ids=ctx.get("source_ids"),
            categorize=bool(ctx.get("categorize", True)),
            extra_project=UUID(ctx["extra_project"]) if ctx.get("extra_project") else None,
        )


@DBOS.step()
def visual_inputs_step(run_id: str, art_id: str, asset_root: str) -> dict[str, Any]:
    from idea_factory.generation import constraints as cs
    from idea_factory.generation.runs import run_constraints

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        tax, eff = run_constraints(conn, UUID(run_id))
        row = conn.execute(
            "SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id "
            "WHERE w.id = %s",
            (UUID(art_id),),
        ).fetchone()
    if not (eff.excluded or eff.keywords) or row is None:
        return {"skip": True}
    return {
        "skip": False,
        "prompt": cs.visual_check_prompt(tax, eff),
        "path": str(Path(asset_root) / row[0]),
    }


@DBOS.step()
def apply_visual_step(run_id: str, art_id: str, title: str, check: dict[str, Any]) -> bool:
    from idea_factory.generation.screening import apply_visual

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if check.get("status") != "succeeded":
            # Strict exclusions can't be confirmed: hold the piece rather than trust it.
            return apply_visual(
                conn,
                UUID(run_id),
                UUID(art_id),
                title,
                [
                    {
                        "rule": r,
                        "severity": "core",
                        "reason": f"visual check could not run ({check.get('status')}); held until "
                        "a person or a later check confirms it",
                    }
                    for r in _strict_rules(conn, UUID(run_id))
                ][:1],
            )
        return apply_visual(conn, UUID(run_id), UUID(art_id), title, check["violations"])


def _strict_rules(conn: psycopg.Connection, run_id: UUID) -> list[str]:
    from idea_factory.generation.runs import run_constraints

    _, eff = run_constraints(conn, run_id)
    return [r["area"] for r in eff.excluded_roots() if r["strength"] == "strict"] + [
        k["keyword"] for k in eff.keywords if k["strength"] == "strict"
    ]


def reference_instruction(refs: list[dict[str, Any]], novelty: str) -> str:
    from idea_factory.generation.runs import ROLE_ASPECT, _strength_words

    lines = []
    for n, r in enumerate(refs, start=1):
        aspect = ROLE_ASPECT.get(r.get("role", "supporting"), ROLE_ASPECT["supporting"])
        lines.append(
            f"Attached image {n} (“{r.get('title', '')}”) is a {r.get('role', 'supporting')} "
            f"reference: take {aspect}; {_strength_words(float(r.get('strength', 0.5)))}."
        )
    if novelty == "variation":
        lines.append("Make a variation of attached image 1, recognisably the same piece.")
    elif novelty == "combination":
        lines.append("Fuse the attached images into one new coherent piece; do not collage.")
    else:
        lines.append("Create a new composition: do not reproduce or trace any attached image.")
    return " ".join(lines)


def _direct_briefs(req: ArtRequest, summary: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The one-call briefs (quick mode, topic runs, and the legacy benchmark arm)."""
    from idea_factory.generation.creative import legacy as old
    from idea_factory.generation.creative import templates as tp

    n = req.count + (1 if req.run_id else 0)  # spares when briefs are screened
    extra = req.extra_direction
    ad = None
    if req.engine == "v2" and not req.legacy:
        # Art direction settings (ADR 0033) also steer the one-call briefs.
        from idea_factory.generation.creative import art_direction as adm

        ad = adm.for_request(req.art_direction, req.mode, req.output_type)
        extra = f"{extra}\n\n{adm.settings_text(ad)}".strip()
    outcome = dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": req.category,
            "workflow": BRIEF_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/briefs",
            "payload": {
                "prompt": build_brief_prompt(
                    req.mode,
                    n,
                    req.avoid_styles,
                    req.recent_titles,
                    extra,
                    legacy=req.legacy,
                ),
                "system_prompt": old.LEGACY_SYSTEM_PROMPT if req.legacy else SYSTEM_PROMPT,
                "json_schema": briefs_json_schema(n),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": BRIEF_WORKFLOW,
            },
        }
    )
    summary["calls"] += 1
    if outcome.get("status") != "succeeded":
        summary["status"] = f"briefs_{outcome.get('status')}"
        return None
    parsed = parse_briefs_step(
        outcome["result"], req.mode, bool(req.universe_id), req.topic_routes or None
    )
    summary["rejected_briefs"] = parsed["rejected"]
    briefs: list[dict[str, Any]] = []
    for b in parsed["briefs"]:
        if req.legacy:
            # Exactly the old instruction: no template rules, no lettering rule.
            b = {**b, "typography": None, "template": "", "prompt_version": old.LEGACY_VERSION}
        else:
            typ = b.get("typography") or {}
            t = tp.choose(req.mode, req.output_type, typography_led=bool(typ.get("text")))
            b = {**b, "template": t.key, "prompt_version": f"{PROMPT_VERSION}/{t.key}"}
            if req.engine == "v2":
                # Reviewed with the v2 critique (also when a resumed run still owes it).
                b["engine"] = "v2"
            if ad is not None:
                from idea_factory.generation.creative import art_direction as adm

                # The settings it was made with, inferred ones included, so the review
                # scores against the same ambition (ADR 0038); the fixed render rule only
                # when the person set any (ADR 0033).
                b["art_direction"] = ad.model_dump(mode="json")
                if req.art_direction:
                    b["look"] = adm.render_rules(ad, str(b.get("interpretation") or ""))
        briefs.append(b)
    return briefs


@DBOS.workflow()
def finish_reviews(req_fields: dict[str, Any], art_ids: list[str]) -> dict[str, Any]:
    """Quality reviews a stopped run still owes (ADR 0030, 0032): the originals were kept, so
    a resume reviews them instead of rendering them again. Stops at the first deferred
    or stopped call; what is left waits for the next resume."""
    from idea_factory.generation.creative import engine

    req = ArtRequest(**req_fields)
    out: dict[str, Any] = {"status": "done", "reviewed": [], "calls": 0}
    for i, art_id in enumerate(art_ids):
        # The review owed is the one of the pipeline that made the piece (ADR 0032), by
        # the run's critic, whatever the engine setting is now.
        made_by = engine.brief_engine_step(art_id)
        rv = engine.review(replace(req, engine=made_by), art_id, f"resume-review{i}")
        out["calls"] += 1
        if rv.get("status") == "succeeded":
            out["reviewed"].append(art_id)
        elif rv.get("status") in STOPPING:
            out["status"] = f"review_{rv['status']}"
            break
    return out


@DBOS.workflow()
def art_generation(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.generation.creative import director as dr
    from idea_factory.generation.creative import engine
    from idea_factory.generation.creative import modes as qm

    req = ArtRequest(**req_fields)
    ctx = req.run_ctx or {}
    quality = qm.get(req.quality_mode)
    summary: dict[str, Any] = {
        "status": "not_started",
        "artworks": [],
        "not_rendered": [],
        "calls": 0,
        "quality_mode": quality.name,
    }
    # Topic runs already assign one topic per brief; universe art names its cast in the
    # brief so reference sheets attach (the review still applies); the legacy arm is the
    # old system.
    concept_stage = (
        quality.concept_stage and not req.topic_routes and not req.universe_id and not req.legacy
    )
    if concept_stage:
        stage = engine.concept_stage(req, req_fields, quality.name)
        summary["calls"] += stage["calls"]
        summary["concepts"] = stage.get("concepts")
        summary["rejected_briefs"] = stage["rejected"]
        if stage["status"] == "board":
            # A concept board (ADR 0039): the person chooses before anything is drawn.
            summary["status"] = "board_ready"
            summary["board_id"] = stage["board_id"]
            return summary
        if stage["status"] != "ok":
            summary["status"] = stage["status"]
            return summary
        briefs: list[dict[str, Any]] = stage["briefs"]
    else:
        direct = _direct_briefs(req, summary)
        if direct is None:
            return summary
        briefs = direct
    areas_by_brief: dict[int, list[str]] = {}
    if req.run_id and briefs:
        # Exclusions before anything is rendered: keyword, then the model's judgement.
        items = [
            {"ref": i, "title": raw["title"], "text": brief_text(ArtBrief.model_validate(raw))}
            for i, raw in enumerate(briefs)
        ]
        screen = brief_keyword_step(req.run_id, items)
        structured = None
        if screen["prompt"]:
            ev = evaluate_outputs_child(req, screen["prompt"])
            summary["calls"] += 1
            if ev.get("status") != "succeeded":
                # Fail closed: nothing is rendered unchecked.
                summary["status"] = f"evaluation_{ev.get('status')}"
                return summary
            structured = ev.get("structured")
        verdicts = brief_verdict_step(req.run_id, items, screen["hits"], structured)
        kept: list[dict[str, Any]] = []
        summary["excluded_briefs"] = []
        for i, raw in enumerate(briefs):
            v = verdicts.get(str(i), {})
            if v.get("blocked"):
                summary["excluded_briefs"].append(
                    {"title": raw["title"], "findings": v.get("findings", [])}
                )
                continue
            areas_by_brief[len(kept)] = v.get("areas", [])
            kept.append(raw)
        briefs = kept
    # Never render more than asked: the count is also what mode caps allowed. A spare is
    # rendered only to replace a piece the art director rejected (ADR 0038), within the
    # mode's redo allowance and caps.
    summary["surplus_briefs"] = max(0, len(briefs) - req.count)
    queue: list[tuple[int, dict[str, Any]]] = list(enumerate(briefs[: req.count]))
    # A spare's queue number -> the index in summary["artworks"] of the piece it replaces.
    replacing: dict[int, int] = {}
    spare_briefs = list(briefs[req.count :])
    replacements = req.count * quality.redo if (req.engine == "v2" and not req.legacy) else 0
    while queue:
        n, brief = queue.pop(0)
        if ctx.get("aspect") in ("square", "portrait", "landscape"):
            brief = {**brief, "aspect": ctx["aspect"]}
        b = ArtBrief.model_validate(brief)
        refs = universe_refs_step(asdict(req), b.characters) if req.universe_id else None
        payload: dict[str, Any] = {"prompt": render_instruction(b), "workflow": RENDER_WORKFLOW}
        inputs: list[str] = []
        notes: list[str] = []
        if refs and refs["paths"]:
            inputs += refs["paths"]
            notes.append(
                "The attached images are character reference sheets: keep those characters"
                " exactly as shown (face, outfit, signature details)."
            )
        ref_images = ctx.get("reference_images") or []
        if ref_images:
            inputs = [r["path"] for r in ref_images] + inputs
            notes.insert(0, reference_instruction(ref_images, ctx.get("novelty", "new_concept")))
        if inputs:
            payload["input_images"] = inputs
            payload["prompt"] = render_instruction(b) + " " + " ".join(notes)
        out = dispatch(
            {
                "environment": req.environment,
                "backend": req.image_backend,
                "category": req.category,
                "workflow": RENDER_WORKFLOW,
                "estimate_usd": "0",
                "budget_ids": [],
                "idempotency_key": f"{req.idempotency_key}/render{n}",
                "payload": payload,
                "max_attempts": 1,
            }
        )
        summary["calls"] += 1
        status = out.get("status")
        if status == "succeeded":
            art_id = record_art_step(
                asdict(req),
                brief,
                out["operation_id"],
                out["result"],
                refs["ids"] if refs else None,
                payload["prompt"],
            )
            if art_id:
                entry: dict[str, Any] = {"id": art_id, "title": b.title}
                if n in replacing:
                    entry["spare"] = True
                if b.concept_id:
                    engine.link_concept_step(b.concept_id, art_id)
                if req.run_id:
                    entry["state"] = link_art_step(asdict(req), art_id, areas_by_brief.get(n, []))
                    if ctx.get("visual_check"):
                        vin = visual_inputs_step(req.run_id, art_id, req.asset_root)
                        if not vin["skip"]:
                            check = visual_check_child(req, vin, n)
                            summary["calls"] += 1
                            if apply_visual_step(req.run_id, art_id, b.title, check):
                                entry["state"] = "quarantined"
                            if check.get("status") in (
                                "deferred",
                                "stopped_by_controls",
                                "not_reserved",
                            ):
                                summary["artworks"].append(entry)
                                summary["status"] = f"visual_check_{check.get('status')}"
                                return summary
                if not req.legacy:
                    entry["technical"] = engine.technical_step(
                        req.business_id, art_id, req.asset_root, b.product_applications
                    )
                stop = None
                if quality.director and entry.get("state") != "quarantined":
                    # Originals still to render keep their room under the mode's caps.
                    outstanding = len(queue)
                    if req.engine == "v2" and not req.legacy:
                        stop = _review_and_refine_v2(
                            req, art_id, brief, n, quality, entry, summary, outstanding
                        )
                    else:
                        stop = _review_and_refine(
                            req, art_id, brief, n, quality, entry, summary, dr, outstanding
                        )
                summary["artworks"].append(entry)
                if n in replacing:
                    # The rejected original stays in the library but is not handed over;
                    # its brief records the replacement so a resumed run counts it too.
                    original = summary["artworks"][replacing[n]]
                    original["replaced"] = True
                    entry["replaces"] = original["id"]
                    mark_replaced_step(original["id"], art_id)
                if stop:
                    summary["status"] = stop
                    return summary
                if entry.get("replace") and spare_briefs and replacements > 0:
                    if engine.refine_allowed_step(
                        req.business_id, req.environment, req.mode, len(queue)
                    ):
                        replacements -= 1
                        spare = spare_briefs.pop(0)
                        entry["replaced_by"] = spare.get("title")
                        sn = req.count + len(summary.get("replacements", []))
                        replacing[sn] = len(summary["artworks"]) - 1
                        queue.append((sn, spare))
                        summary.setdefault("replacements", []).append(
                            {"rejected": art_id, "with": spare.get("title")}
                        )
                    else:
                        entry["replace_status"] = "mode_cap_reached"
            continue
        summary["not_rendered"].append(
            {"title": b.title, "status": status, "detail": out.get("error") or out.get("reason")}
        )
        if status != "failed":
            # Deferred (limit), stopped or uncertain: stop the run; the rest can wait.
            summary["status"] = f"render_{status}"
            return summary
    summary["status"] = "done" if summary["artworks"] else "no_artwork"
    return summary


STOPPING = ("deferred", "stopped_by_controls", "not_reserved", "uncertain", "uncertain_no_retry")


def _review_and_refine(
    req: ArtRequest,
    art_id: str,
    brief: dict[str, Any],
    n: int,
    quality: Any,
    entry: dict[str, Any],
    summary: dict[str, Any],
    dr: Any,
    outstanding: int = 0,
) -> str | None:
    """Vision review, then at most `quality.refine` targeted fixes of a whole-image,
    lettering or colour problem. The original is always kept; a fix is a new revision."""
    from idea_factory.generation.creative import engine

    rv = engine.review(req, art_id, f"review{n}")
    summary["calls"] += 1
    if rv.get("status") != "succeeded":
        entry["review"] = {"status": rv.get("status")}
        return f"review_{rv['status']}" if rv.get("status") in STOPPING else None
    entry["review"] = {"overall": rv["review"]["overall"], "summary": rv["review"]["summary"]}
    current, current_review = art_id, rv["review"]
    for attempt in range(quality.refine):
        edit = dr.refinement(current_review)
        if edit is None:
            break
        # A fix is a new artwork of this mode: it needs room under the mode's caps.
        if not engine.refine_allowed_step(req.business_id, req.environment, req.mode, outstanding):
            entry.setdefault("refinements", []).append({"status": "mode_cap_reached"})
            break
        out = dispatch(
            {
                "environment": req.environment,
                "backend": req.image_backend,
                "category": req.category,
                "workflow": RENDER_WORKFLOW,
                "estimate_usd": "0",
                "budget_ids": [],
                "idempotency_key": f"{req.idempotency_key}/refine{n}-{attempt}",
                "payload": {
                    "prompt": image_prompt(dr.refine_instruction(edit, rv["expected_text"])),
                    "input_images": [rv["path"]],
                    "workflow": RENDER_WORKFLOW,
                },
                "max_attempts": 1,
            }
        )
        summary["calls"] += 1
        if out.get("status") != "succeeded":
            entry.setdefault("refinements", []).append({"status": out.get("status")})
            return f"render_{out.get('status')}" if out.get("status") in STOPPING else None
        fields = asdict(req)
        fields["run_ctx"] = {
            **(req.run_ctx or {}),
            "parent_artwork_id": current,
            "relation": "revision",
            "reference_images": [],
        }
        refined_brief = {**brief, "refinement": edit, "concept_id": None}
        new_id = record_art_step(
            fields, refined_brief, out["operation_id"], out["result"], None,
            dr.refine_instruction(edit, rv["expected_text"]),
        )  # fmt: skip
        if not new_id:
            break
        record: dict[str, Any] = {"id": new_id, "edit": edit}
        gate = _gate_revision(req, fields, new_id, brief, f"{n}-r{attempt}", entry, record, summary)
        if gate == "held":
            break
        if gate:
            entry["best"] = current
            return gate
        if not req.legacy:
            record["technical"] = engine.technical_step(
                req.business_id, new_id, req.asset_root, brief.get("product_applications") or []
            )
        again = engine.review(req, new_id, f"review{n}-r{attempt}")
        summary["calls"] += 1
        if again.get("status") == "succeeded":
            record["overall"] = again["review"]["overall"]
            if again["review"]["overall"] > current_review["overall"]:
                current, current_review, rv = new_id, again["review"], again
        entry.setdefault("refinements", []).append(record)
        if again.get("status") in STOPPING:
            return f"review_{again['status']}"
    entry["best"] = current
    return None


def _gate_revision(
    req: ArtRequest,
    fields: dict[str, Any],
    new_id: str,
    brief: dict[str, Any],
    label: str,
    entry: dict[str, Any],
    record: dict[str, Any],
    summary: dict[str, Any],
) -> str | None:
    """Link a revision to its run and pass it through the run's exclusion gate (a fix is a
    new image: the same gate as the original). Returns None to go on, "held" when the
    revision was quarantined, or the status that stops the run."""
    if not req.run_id:
        return None
    link_art_step(fields, new_id, [])
    if not (req.run_ctx or {}).get("visual_check"):
        return None
    vin = visual_inputs_step(req.run_id, new_id, req.asset_root)
    if vin["skip"]:
        return None
    check = visual_check_child(req, vin, label)
    summary["calls"] += 1
    held = apply_visual_step(req.run_id, new_id, str(brief.get("title", "")), check)
    if held:
        record["state"] = "quarantined"
        entry.setdefault("refinements", []).append(record)
    if check.get("status") in ("deferred", "stopped_by_controls", "not_reserved"):
        if not held:
            entry.setdefault("refinements", []).append(record)
        return f"visual_check_{check.get('status')}"
    return "held" if held else None


def _review_and_refine_v2(
    req: ArtRequest,
    art_id: str,
    brief: dict[str, Any],
    n: int,
    quality: Any,
    entry: dict[str, Any],
    summary: dict[str, Any],
    outstanding: int = 0,
) -> str | None:
    """Pipeline v2 (ADR 0032): the observation-based critique of the image, then at most
    `quality.refine` targeted fixes chosen from named problems (never from a score).

    A region fix edits only the critic's box: the model sees the artwork and the area
    highlighted, and its pixels are composited onto the original so everything outside
    the box is unchanged (checked pixel for pixel). Other fixes edit the whole image with
    the strengths to preserve named. A revision replaces the original as the best version
    only when its own critique says the problem is gone and nothing preserved got worse;
    the original is always kept."""
    from idea_factory.generation.creative import critic as cr
    from idea_factory.generation.creative import engine
    from idea_factory.knowledge import studio_area as sa

    rv = engine.review(req, art_id, f"review{n}")
    summary["calls"] += 1
    if rv.get("status") != "succeeded":
        entry["review"] = {"status": rv.get("status")}
        return f"review_{rv['status']}" if rv.get("status") in STOPPING else None
    entry["review"] = {"summary": rv["review"]["summary"], "counts": rv["review"]["counts"]}
    current, current_review = art_id, rv["review"]
    # The art director's verdict (ADR 0038): a weak idea is recomposed or replaced, not
    # polished; only a piece worth keeping gets targeted fixes.
    verdict = rv["review"].get("art_director")
    act = verdict["action"] if verdict else None
    attempts = quality.refine
    if verdict:
        entry["review"]["score"] = verdict["score"]
        entry["review"]["verdict"] = verdict["verdict"]
        entry["review"]["target"] = verdict["target"]
        spare = bool(entry.get("spare"))
        if spare and act in ("replace", "recompose"):
            # A spare already is the piece's one redo: it is kept as drawn (its review
            # says what is wrong) and gets only the mode's own refinements.
            act = "fix"
        if act == "replace":
            entry["replace"] = True
            entry["best"] = current
            return None
        if act == "recompose":
            entry["best"] = current
            return _recompose_v2(
                req, art_id, brief, n, quality, entry, summary, outstanding, rv["review"]
            )
        if act == "fix":
            attempts = quality.refine if spare else max(quality.refine, quality.redo)
    for attempt in range(attempts):
        fix = cr.needs_fix(current_review)
        if act == "keep" and fix is not None and not _technical_fix(current_review, fix):
            # An approved piece is not reworked for taste; only wrong lettering or a
            # major defect is fixed.
            fix = None
        if fix is None:
            break
        if not engine.refine_allowed_step(req.business_id, req.environment, req.mode, outstanding):
            entry.setdefault("refinements", []).append({"status": "mode_cap_reached"})
            break
        preserve = list(current_review.get("preserve") or [])
        region = None
        if fix["scope"] == "region" and fix.get("box"):
            region = engine.region_inputs_step(rv["path"], fix["box"], req.asset_root)
            if not region["ok"]:
                region = None  # an unusable box: the fix is described for the whole image
        if region:
            instruction = sa.compile_area_instruction(
                f"{fix['target']}: {fix['instruction']}",
                keep="; ".join(preserve)[: sa.MAX_TEXT],
            )
            inputs = [rv["path"], region["highlight_path"]]
        else:
            instruction = cr.refine_instruction(fix, rv["expected_text"], preserve)
            inputs = [rv["path"]]
        out = dispatch(
            {
                "environment": req.environment,
                "backend": req.image_backend,
                "category": req.category,
                "workflow": RENDER_WORKFLOW,
                "estimate_usd": "0",
                "budget_ids": [],
                "idempotency_key": f"{req.idempotency_key}/refine{n}-{attempt}",
                "payload": {
                    "prompt": image_prompt(instruction),
                    "input_images": inputs,
                    "workflow": RENDER_WORKFLOW,
                },
                "max_attempts": 1,
            }
        )
        summary["calls"] += 1
        if out.get("status") != "succeeded":
            entry.setdefault("refinements", []).append({"status": out.get("status")})
            return f"render_{out.get('status')}" if out.get("status") in STOPPING else None
        result = out["result"]
        refinement: dict[str, Any] = {
            "fix": fix,
            "preserve": preserve,
            "scope": "region" if region else fix["scope"],
            "critic": current_review.get("critic"),
        }
        if region:
            composed = engine.region_composite_step(
                rv["path"], result, region["mask_path"], req.asset_root
            )
            if composed is None:
                break
            result = composed
            refinement["region"] = {
                "pixels": region["pixels"],
                "share": region["share"],
                "checks": composed["region_checks"],
            }
        fields = asdict(req)
        fields["run_ctx"] = {
            **(req.run_ctx or {}),
            "parent_artwork_id": current,
            "relation": "revision",
            "reference_images": [],
        }
        refined_brief = {**brief, "refinement": refinement, "concept_id": None}
        new_id = record_art_step(
            fields, refined_brief, out["operation_id"], result, None, instruction
        )
        if not new_id:
            break
        record: dict[str, Any] = {"id": new_id, "fix": fix, "scope": refinement["scope"]}
        if region:
            record["outside_unchanged"] = refinement["region"]["checks"]["outside_unchanged"]
        gate = _gate_revision(req, fields, new_id, brief, f"{n}-r{attempt}", entry, record, summary)
        if gate == "held":
            break
        if gate:
            entry["best"] = current
            return gate
        record["technical"] = engine.technical_step(
            req.business_id, new_id, req.asset_root, brief.get("product_applications") or []
        )
        again = engine.review(
            req, new_id, f"review{n}-r{attempt}", check={"fix": fix, "preserve": preserve}
        )
        summary["calls"] += 1
        kept = False
        if again.get("status") == "succeeded":
            record["counts"] = again["review"]["counts"]
            record["fix_check"] = again["review"].get("fix_check")
            kept = cr.kept(again["review"])
            dec = again["review"].get("art_director") or {}
            before = current_review.get("score")
            if (
                kept
                and dec
                and (
                    dec.get("action") == "replace"
                    or (before is not None and (dec.get("score") or 0) < before)
                )
            ):
                # The fix worked but the art director rejects the result (ADR 0038): the
                # earlier version stays selected.
                kept = False
                record["rejected_by_director"] = dec.get("verdict")
            if kept:
                current, current_review, rv = new_id, again["review"], again
        record["kept"] = kept
        entry.setdefault("refinements", []).append(record)
        if again.get("status") in STOPPING:
            entry["best"] = current
            return f"review_{again['status']}"
        if not kept:
            break  # a fix that did not hold is not retried blindly
    entry["best"] = current
    return None


def _technical_fix(review: dict[str, Any], fix: dict[str, Any]) -> bool:
    """Whether a fix repairs a fault (lettering, a major defect) rather than taste."""
    if review.get("spelling_ok") is False:
        return True
    majors = [d for d in review.get("defects") or [] if d["severity"] in ("major", "critical")]
    return bool(majors) and fix.get("dimension") in ("execution", "technical", "typography")


def _recompose_v2(
    req: ArtRequest,
    art_id: str,
    brief: dict[str, Any],
    n: int,
    quality: Any,
    entry: dict[str, Any],
    summary: dict[str, Any],
    outstanding: int,
    review: dict[str, Any],
) -> str | None:
    """A fresh render of the same concept with the art director's redirect (a new
    composition, or the parts to redo), for a major revision or a replaced composition
    (ADR 0038). The new image is a revision of the original (which is kept); it becomes
    the best version only if its own rubric score is higher."""
    from idea_factory.generation.creative import engine

    first = entry["review"]
    if quality.redo < 1:
        entry["recompose"] = {"status": "not_in_mode"}
        return None
    if not engine.refine_allowed_step(req.business_id, req.environment, req.mode, outstanding):
        entry["recompose"] = {"status": "mode_cap_reached"}
        return None
    redirect = str(review.get("redirect") or "").strip() or (
        "keep the subject and its emotion; build a stronger, more dramatic composition with "
        "a clearer focal point, more scale and a decisive moment"
    )
    b = ArtBrief.model_validate(brief)
    instruction = (
        render_instruction(b)
        + " Art director's redirect for this new version (a fresh composition, not an "
        "edit of an earlier image): " + redirect
    )
    # The same references as the first render: character sheets keep a universe's cast,
    # the person's reference images keep their look.
    payload: dict[str, Any] = {"prompt": instruction, "workflow": RENDER_WORKFLOW}
    refs = universe_refs_step(asdict(req), b.characters) if req.universe_id else None
    inputs: list[str] = []
    notes: list[str] = []
    if refs and refs["paths"]:
        inputs += refs["paths"]
        notes.append(
            "The attached images are character reference sheets: keep those characters"
            " exactly as shown (face, outfit, signature details)."
        )
    ctx = req.run_ctx or {}
    ref_images = ctx.get("reference_images") or []
    if ref_images:
        inputs = [r["path"] for r in ref_images] + inputs
        notes.insert(0, reference_instruction(ref_images, ctx.get("novelty", "new_concept")))
    if inputs:
        payload["input_images"] = inputs
        instruction = instruction + " " + " ".join(notes)
        payload["prompt"] = instruction
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "workflow": RENDER_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/recompose{n}",
            "payload": payload,
            "max_attempts": 1,
        }
    )
    summary["calls"] += 1
    if out.get("status") != "succeeded":
        entry["recompose"] = {"status": out.get("status")}
        return f"render_{out.get('status')}" if out.get("status") in STOPPING else None
    fields = asdict(req)
    fields["run_ctx"] = {
        **(req.run_ctx or {}),
        "parent_artwork_id": art_id,
        "relation": "revision",
        "reference_images": [],
    }
    refinement = {"scope": "recompose", "redirect": redirect, "verdict": first.get("verdict")}
    new_id = record_art_step(
        fields, {**brief, "refinement": refinement, "concept_id": None},
        out["operation_id"], out["result"], refs["ids"] if refs else None, instruction,
    )  # fmt: skip
    if not new_id:
        entry["recompose"] = {"status": "not_recorded"}
        return None
    record: dict[str, Any] = {"id": new_id, "scope": "recompose", "redirect": redirect}
    gate = _gate_revision(req, fields, new_id, brief, f"{n}-recompose", entry, record, summary)
    if gate == "held":
        entry["recompose"] = record
        return None
    if gate:
        entry["recompose"] = record
        return gate
    record["technical"] = engine.technical_step(
        req.business_id, new_id, req.asset_root, brief.get("product_applications") or []
    )
    again = engine.review(req, new_id, f"review{n}-recompose")
    summary["calls"] += 1
    if again.get("status") == "succeeded":
        dec = again["review"].get("art_director") or {}
        record["score"] = dec.get("score")
        record["verdict"] = dec.get("verdict")
        better = (dec.get("score") or 0) > (first.get("score") or 0)
        record["kept"] = better
        if better:
            entry["best"] = new_id
        # One redo per piece: a recomposition that still fails is kept for the person to
        # see, not replaced as well (so a piece costs at most one extra render).
    elif again.get("status") in STOPPING:
        entry["recompose"] = record
        return f"review_{again['status']}"
    entry["recompose"] = record
    return None


def evaluate_outputs_child(req: ArtRequest, prompt: str) -> dict[str, Any]:
    from idea_factory.generation.constraints import evaluate_outputs

    ctx = req.run_ctx
    return evaluate_outputs(
        {
            "environment": req.environment,
            "backend": ctx.get("eval_backend", req.reasoning_backend),
            "model": ctx.get("eval_model", req.reasoning_model),
            "effort": ctx.get("eval_effort"),
            "category": req.category,
            "idempotency_key": f"{req.idempotency_key}/screen",
            "prompt": prompt,
        }
    )


def visual_check_child(req: ArtRequest, vin: dict[str, Any], n: int | str) -> dict[str, Any]:
    from idea_factory.generation.constraints import visual_check

    return visual_check(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "idempotency_key": f"{req.idempotency_key}/look{n}",
            "prompt": vin["prompt"],
            "image_path": vin["path"],
        }
    )
