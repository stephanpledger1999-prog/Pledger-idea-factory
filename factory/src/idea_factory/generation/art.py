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
from dataclasses import asdict, dataclass, field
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
PROMPT_VERSION = "art-brief-v1"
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
    "gym_apparel": "Gym and training apparel art: bold, high-contrast designs that read from "
    "across a gym and look powerful on a black shirt: struggle, discipline, power, "
    "transformation. Big back prints and chest hits; clean edges a screen printer can "
    "separate; dramatic lighting, strong silhouettes; text only when it is part of the "
    "design and spelled exactly. Portrait or square, never landscape. The art stands on a "
    "plain solid background with clear space around it (no full-bleed scene, no gradient "
    "or texture behind it), so it can be cut out cleanly for a shirt.",
}

SYSTEM_PROMPT = (
    "You are the art director of a creative studio that makes original artwork for its "
    "own sake and later applies it to products. You write precise briefs that an image "
    "model can render. You never claim rights you do not have: when a piece draws on an "
    "existing franchise, character, logo or artist, you say so in ip_basis and "
    "ip_references. Reply with JSON that matches the provided schema and nothing else."
)


class IpReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work: str = Field(min_length=1, max_length=120)
    owner: str = Field(min_length=1, max_length=120)
    elements: str = Field(min_length=1, max_length=200)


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

    @model_validator(mode="after")
    def _honest_ip(self) -> ArtBrief:
        if self.ip_basis in ("fan_art", "reference_inspired") and not self.ip_references:
            raise ValueError("fan art and reference-inspired work must name what it draws on")
        if self.ip_basis == "original" and self.ip_references:
            # It names a source, so it is not purely original.
            self.ip_basis = "reference_inspired"
        return self


def briefs_json_schema(n: int) -> dict[str, Any]:
    item = ArtBrief.model_json_schema()
    defs = item.pop("$defs", {})
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["briefs"],
        "properties": {"briefs": {"type": "array", "minItems": 1, "maxItems": n, "items": item}},
        "$defs": defs,
    }


def build_brief_prompt(
    mode: str, count: int, avoid_styles: list[str], recent_titles: list[str], extra: str = ""
) -> str:
    direction = ART_MODES[mode]
    parts = [
        f"Creative mode: {mode}. {direction}",
        f"Write {count} artwork briefs. Each must be a different style, subject and "
        "composition; do not make variations of one idea. Aim for work that is visually "
        "impressive and emotionally engaging, with a clear focal point and story.",
        "Invent the categories yourself (1 to 4 per piece, short names). They may be new.",
        "render_prompt is the full instruction for the image model: subject, setting, "
        "composition, camera or viewpoint, lighting, palette, medium and finish. Add no "
        "signature or watermark. Only typography pieces contain text; spell it exactly.",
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
    return image_prompt(f"{brief.render_prompt.strip()} {ASPECT_WORDS[brief.aspect]}")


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
) -> str | None:
    req = ArtRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    b = ArtBrief.model_validate(brief)
    art = ArtworkInput(
        business_id=UUID(req.business_id),
        title=b.title,
        description=b.description,
        mode=req.mode,
        style=b.style,
        subject=b.subject,
        mood=b.mood,
        prompt=render_instruction(b),
        brief={**brief, "prompt_version": PROMPT_VERSION},
        provider=req.image_backend,
        model=result.get("model"),
        parameters={"aspect": b.aspect, "thread_id": result.get("thread_id")},
        ip_basis=b.ip_basis,
        ip_references=[r.model_dump() for r in b.ip_references],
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


@DBOS.workflow()
def art_generation(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = ArtRequest(**req_fields)
    summary: dict[str, Any] = {"status": "not_started", "artworks": [], "not_rendered": []}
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
                    req.count,
                    req.avoid_styles,
                    req.recent_titles,
                    req.extra_direction,
                ),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": briefs_json_schema(req.count),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": BRIEF_WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        summary["status"] = f"briefs_{outcome.get('status')}"
        return summary
    parsed = parse_briefs_step(
        outcome["result"], req.mode, bool(req.universe_id), req.topic_routes or None
    )
    summary["rejected_briefs"] = parsed["rejected"]
    # Never render more than asked: the count is also what mode caps allowed.
    summary["surplus_briefs"] = max(0, len(parsed["briefs"]) - req.count)
    for n, brief in enumerate(parsed["briefs"][: req.count]):
        b = ArtBrief.model_validate(brief)
        refs = universe_refs_step(asdict(req), b.characters) if req.universe_id else None
        payload: dict[str, Any] = {"prompt": render_instruction(b), "workflow": RENDER_WORKFLOW}
        if refs and refs["paths"]:
            payload["input_images"] = refs["paths"]
            payload["prompt"] = render_instruction(b) + (
                " The attached images are character reference sheets: keep those characters"
                " exactly as shown (face, outfit, signature details)."
            )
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
        status = out.get("status")
        if status == "succeeded":
            art_id = record_art_step(
                asdict(req),
                brief,
                out["operation_id"],
                out["result"],
                refs["ids"] if refs else None,
            )
            if art_id:
                summary["artworks"].append({"id": art_id, "title": b.title})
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
