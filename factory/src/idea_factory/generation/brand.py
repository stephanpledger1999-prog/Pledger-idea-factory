"""Brand incubation, end to end (ADR 0014, 0018): concept, identity and real images.

One run:
1. the reasoning backend writes a complete brand concept (positioning, mission, vision,
   goals, values, voice, palette, typography, logo concepts, product designs and a first
   collection), with market statements labelled as assumptions or speculation;
2. a `brand` row (stage `concept`) and an append-only `brand_concept` version are stored;
3. the image backend renders every logo concept and product design; each becomes an
   artwork record linked to the brand, so the identity is images, not only text;
4. the product designs are grouped into the brand's first collection.

Nothing here registers names, domains or trademarks, or contacts anyone (B-09). The name
is a working name only; no availability or trademark check has been made.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.generation.art import LICENSE_TERMS
from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
from idea_factory.knowledge.assets import StoredFile
from idea_factory.ops.dispatch import dispatch

CONCEPT_WORKFLOW = "brand_concept"
RENDER_WORKFLOW = "brand_render"
PROMPT_VERSION = "brand-concept-v1"

SYSTEM_PROMPT = (
    "You are a brand strategist and creative director inventing new brands for a creative "
    "studio. Brands are future ventures in their own right, not sub-brands of the studio, "
    "and are not bound to its colors or equipment. Be specific: a brand that could swap "
    "its name with a competitor's has failed. Label every market statement honestly as an "
    "assumption or speculation; never claim research you have not done. The name is a "
    "working name: you have not checked trademarks or domains and must not say otherwise. "
    "Reply with JSON that matches the provided schema and nothing else."
)


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Value(_M):
    name: str = Field(min_length=2, max_length=40)
    meaning: str = Field(min_length=10, max_length=240)


class Swatch(_M):
    hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    name: str = Field(min_length=2, max_length=40)
    role: str = Field(min_length=2, max_length=60)


class Visual(_M):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=20, max_length=500)
    render_prompt: str = Field(min_length=40, max_length=1500)


class ProductDesign(Visual):
    product_type: str = Field(min_length=3, max_length=60)


class Statement(_M):
    statement: str = Field(min_length=10, max_length=300)
    provenance: Literal["assumption", "speculation"]


class BrandConcept(_M):
    working_name: str = Field(min_length=2, max_length=40)
    tagline: str = Field(min_length=5, max_length=100)
    category: str = Field(min_length=3, max_length=80)
    audience: str = Field(min_length=10, max_length=300)
    insight: str = Field(min_length=20, max_length=500)
    positioning: str = Field(min_length=20, max_length=400)
    mission: str = Field(min_length=20, max_length=300)
    vision: str = Field(min_length=20, max_length=300)
    goals: list[str] = Field(min_length=3, max_length=5)
    values: list[Value] = Field(min_length=3, max_length=6)
    personality: list[str] = Field(min_length=3, max_length=6)
    voice: str = Field(min_length=20, max_length=400)
    voice_examples: list[str] = Field(min_length=2, max_length=4)
    palette: list[Swatch] = Field(min_length=3, max_length=6)
    typography: str = Field(min_length=20, max_length=300)
    visual_direction: str = Field(min_length=20, max_length=500)
    logo_concepts: list[Visual] = Field(min_length=3, max_length=3)
    product_designs: list[ProductDesign] = Field(min_length=3, max_length=3)
    collection_name: str = Field(min_length=3, max_length=60)
    collection_story: str = Field(min_length=20, max_length=500)
    market_statements: list[Statement] = Field(min_length=2, max_length=6)


def concept_json_schema() -> dict[str, Any]:
    return BrandConcept.model_json_schema()


def build_concept_prompt(direction: str, existing_brands: list[str]) -> str:
    parts = [
        "Invent one complete, original brand.",
        f"Direction: {direction}" if direction else "Direction: your choice. Surprise us.",
        "Give: a working name, tagline, category, audience, the insight it is built on, "
        "positioning, mission, vision, 3 to 5 goals, 3 to 6 values with what each means in "
        "practice, personality traits, voice with example lines, a palette of 3 to 6 named "
        "hex colors with roles, typography direction and overall visual direction.",
        "Then exactly 3 logo concepts that differ in approach (for example wordmark, "
        "symbol, emblem). Each render_prompt describes a clean logo on a plain background, "
        "the exact spelling of any lettering, the palette, and 'flat vector style, no "
        "mockup'. Lettering may only be the brand name or the full tagline, word for word, "
        "never shortened.",
        "Then exactly 3 product designs that form the first collection, each a different "
        "product type, with a render_prompt for a realistic product photograph that uses "
        "the brand's palette and marks.",
        "Then the collection name and story, and 2 to 6 market statements labelled "
        "'assumption' or 'speculation'.",
    ]
    if existing_brands:
        parts.append("Existing brands, do not resemble them: " + ", ".join(existing_brands))
    return "\n\n".join(parts)


@dataclass(frozen=True)
class BrandRequest:
    business_id: str
    environment: str
    reasoning_backend: str
    reasoning_model: str
    image_backend: str
    category: str
    idempotency_key: str
    asset_root: str
    direction: str = ""
    reasoning_effort: str | None = None
    existing_brands: tuple[str, ...] = ()


@DBOS.step()
def store_concept_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    req = BrandRequest(**req_fields)
    try:
        concept = BrandConcept.model_validate(result.get("structured_output"))
    except ValidationError as exc:
        return {"error": str(exc.errors(include_url=False))[:800]}
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        found = conn.execute(
            "SELECT brand_id FROM brand_concept WHERE operation_id = %s", (UUID(operation_id),)
        ).fetchone()
        if found is not None:
            return {"brand_id": str(found[0]), "concept": concept.model_dump()}
        with conn.transaction():
            ws = conn.execute(
                "SELECT workspace_id FROM business WHERE id = %s", (UUID(req.business_id),)
            ).fetchone()
            if ws is None:
                raise ValueError("unknown business")
            brand = conn.execute(
                """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
                   VALUES (%s, %s, %s, 'concept') RETURNING id""",
                (ws[0], UUID(req.business_id), concept.working_name),
            ).fetchone()
            if brand is None:
                raise RuntimeError("brand insert returned nothing")
            conn.execute(
                """INSERT INTO brand_concept (brand_id, business_id, version, concept,
                       prompt_version, operation_id) VALUES (%s, %s, 1, %s, %s, %s)""",
                (
                    brand[0],
                    UUID(req.business_id),
                    Jsonb(concept.model_dump()),
                    PROMPT_VERSION,
                    UUID(operation_id),
                ),
            )
    return {"brand_id": str(brand[0]), "concept": concept.model_dump()}


@DBOS.step()
def record_brand_art_step(
    req_fields: dict[str, Any],
    brand_id: str,
    kind: str,
    visual: dict[str, Any],
    prompt: str,
    operation_id: str,
    result: dict[str, Any],
) -> str | None:
    req = BrandRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    art = ArtworkInput(
        business_id=UUID(req.business_id),
        title=visual["name"],
        description=visual["description"],
        mode=f"brand_{kind}",
        style="brand identity" if kind == "logo" else "brand product photograph",
        subject=visual.get("product_type") or "logo",
        prompt=prompt,
        brief={**visual, "prompt_version": PROMPT_VERSION},
        provider=req.image_backend,
        model=result.get("model"),
        parameters={"thread_id": result.get("thread_id")},
        ip_basis="original",
        product_applications=[visual["product_type"]] if visual.get("product_type") else [],
        tags={"category": [f"brand {kind}"]},
        brand_id=UUID(brand_id),
        created_by=RENDER_WORKFLOW,
        operation_id=UUID(operation_id),
        provider_ref=result.get("thread_id"),
        license_terms=LICENSE_TERMS,
    )
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return str(record_artwork(conn, Path(req.asset_root), StoredFile(**images[-1]), art))


@DBOS.step()
def collection_step(
    req_fields: dict[str, Any], brand_id: str, name: str, story: str, artwork_ids: list[str]
) -> str:
    req = BrandRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        found = conn.execute(
            "SELECT id FROM collection WHERE brand_id = %s AND name = %s",
            (UUID(brand_id), name),
        ).fetchone()
        if found is not None:
            return str(found[0])
        with conn.transaction():
            row = conn.execute(
                """INSERT INTO collection (business_id, brand_id, name, concept, created_by)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                (UUID(req.business_id), UUID(brand_id), name, story, CONCEPT_WORKFLOW),
            ).fetchone()
            if row is None:
                raise RuntimeError("collection insert returned nothing")
            for pos, art_id in enumerate(artwork_ids):
                conn.execute(
                    """INSERT INTO collection_member (collection_id, business_id, artwork_id,
                           role, position) VALUES (%s, %s, %s, 'product', %s)""",
                    (row[0], UUID(req.business_id), UUID(art_id), pos),
                )
    return str(row[0])


def _palette_words(concept: dict[str, Any]) -> str:
    return ", ".join(f"{s['name']} {s['hex']}" for s in concept["palette"])


@DBOS.workflow()
def brand_incubation(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = BrandRequest(**req_fields)
    summary: dict[str, Any] = {"status": "not_started", "logos": [], "products": []}
    outcome = dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": req.category,
            "workflow": CONCEPT_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/concept",
            "payload": {
                "prompt": build_concept_prompt(req.direction, list(req.existing_brands)),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": concept_json_schema(),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": CONCEPT_WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        summary["status"] = f"concept_{outcome.get('status')}"
        return summary
    stored = store_concept_step(asdict(req), outcome["operation_id"], outcome["result"])
    if "error" in stored:
        summary["status"] = "concept_invalid"
        summary["error"] = stored["error"]
        return summary
    brand_id, concept = stored["brand_id"], stored["concept"]
    summary.update(brand_id=brand_id, name=concept["working_name"])
    palette = _palette_words(concept)
    jobs = [("logo", v) for v in concept["logo_concepts"]] + [
        ("product", v) for v in concept["product_designs"]
    ]
    for n, (kind, visual) in enumerate(jobs):
        prompt = image_prompt(
            f"{visual['render_prompt']} Brand: {concept['working_name']}. "
            f"Palette: {palette}. Square image."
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
                "payload": {"prompt": prompt, "workflow": RENDER_WORKFLOW},
                "max_attempts": 1,
            }
        )
        if out.get("status") == "succeeded":
            art_id = record_brand_art_step(
                asdict(req), brand_id, kind, visual, prompt, out["operation_id"], out["result"]
            )
            if art_id:
                summary["logos" if kind == "logo" else "products"].append(
                    {"id": art_id, "name": visual["name"]}
                )
            continue
        summary.setdefault("not_rendered", []).append(
            {"name": visual["name"], "status": out.get("status")}
        )
        if out.get("status") != "failed":
            summary["status"] = f"render_{out.get('status')}"
            break
    if summary["products"]:
        summary["collection_id"] = collection_step(
            asdict(req),
            brand_id,
            concept["collection_name"],
            concept["collection_story"],
            [p["id"] for p in summary["products"]],
        )
    if summary["status"] == "not_started":
        if not summary["logos"] and not summary["products"]:
            summary["status"] = "no_images"  # every render failed: not a finished brand
        elif summary.get("not_rendered"):
            summary["status"] = "partial"
        else:
            summary["status"] = "done"
    return summary
