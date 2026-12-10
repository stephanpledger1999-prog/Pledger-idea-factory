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
is a working name only. A preliminary screening (ADR 0020) compares the name, alternatives
and slogans with the brands already in the factory and asks the reasoning model what it
knows of conflicting marks; it is recorded with what was not checked (no live trademark,
domain or social-handle search) and is never legal clearance.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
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
    # Fuller identity (ADR 0020). Optional so concepts stored before stay valid.
    name_alternatives: list[str] = Field(default_factory=list, max_length=6)
    philosophy: str = Field(default="", max_length=500)
    story: str = Field(default="", max_length=900)
    differentiation: str = Field(default="", max_length=500)
    slogans: list[str] = Field(default_factory=list, max_length=6)
    visual_guidelines: list[str] = Field(default_factory=list, max_length=10)
    signature_artwork: str = Field(default="", max_length=400)
    clothing_collection: list[str] = Field(default_factory=list, max_length=8)
    headwear_designs: list[str] = Field(default_factory=list, max_length=6)
    packaging_concepts: list[str] = Field(default_factory=list, max_length=5)
    marketing_concepts: list[str] = Field(default_factory=list, max_length=6)
    future_collections: list[str] = Field(default_factory=list, max_length=6)


def concept_json_schema() -> dict[str, Any]:
    return BrandConcept.model_json_schema()


def build_concept_prompt(
    direction: str, existing_brands: list[str], source: dict[str, Any] | None = None
) -> str:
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
    parts.append(
        "Also give: 2 to 5 alternative names, the brand philosophy, its story, competitive "
        "differentiation, 3 to 6 slogans, visual identity guidelines (rules a designer can "
        "follow), the role of its signature artwork, a clothing collection and headwear "
        "designs (one line each), packaging concepts, marketing concepts and potential "
        "future collections."
    )
    if source:
        parts.append(source_section(source))
    if existing_brands:
        parts.append("Existing brands, do not resemble them: " + ", ".join(existing_brands))
    return "\n\n".join(parts)


NAME_MODES = {
    "source": "Use the source's own name as the brand name, exactly: “{title}”. Still offer "
    "alternative names.",
    "alternatives": "Do not use the source's name as the brand name; invent a better one and "
    "offer alternatives.",
    "either": "Use the source's name “{title}” if it is the strongest brand name, otherwise "
    "invent a better one; offer alternatives either way.",
}


def source_section(source: dict[str, Any]) -> str:
    """Prompt text for developing a brand from an existing artwork, idea or project."""
    opts = source.get("options") or {}
    title = source.get("title", "")
    lines = [
        f"SOURCE. This brand is developed from an existing {source.get('kind')}: “{title}”.",
        "Its creative profile (from the actual work): " + str(source.get("profile", ""))[:3000],
        NAME_MODES.get(opts.get("name_mode", "either"), NAME_MODES["either"]).format(title=title),
    ]
    if opts.get("identity", "preserve") == "preserve":
        lines.append(
            "Preserve the source's creative identity: its subject, emotional tone, "
            "symbols and palette are the brand's foundation."
        )
    else:
        lines.append(
            "Explore an alternative brand identity: keep the source's core idea but "
            "take the visual identity somewhere new."
        )
    if opts.get("artwork_role", "signature") == "signature":
        lines.append(
            "The source artwork is the brand's signature design: product designs "
            "feature it, and the logo concepts are built to sit beside it."
        )
    else:
        lines.append(
            "The source artwork is inspiration for the whole brand, not a design "
            "that must appear on products."
        )
    if source.get("variant_of"):
        lines.append(
            "Other concepts already developed from this source (make this one "
            "clearly different): " + ", ".join(source["variant_of"]) + "."
        )
    return "\n".join(lines)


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
    # Developing a brand from existing work (ADR 0020): kind, id, title, profile, image
    # path, options (name_mode, identity, artwork_role), variant_of.
    source: dict[str, Any] = field(default_factory=dict)
    run_id: str | None = None
    created_by: str = "brand_concept"
    # Exclusion screening for runs (ADR 0020): visual (bool), eval_backend, eval_model.
    screen: dict[str, Any] = field(default_factory=dict)
    # IP the references carry when there is no single source (a multi-selection).
    inherited_ip: dict[str, Any] | None = None


@DBOS.step()
def store_concept_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    req = BrandRequest(**req_fields)
    try:
        concept = BrandConcept.model_validate(result.get("structured_output"))
    except ValidationError as exc:
        return {"error": str(exc.errors(include_url=False))[:800]}
    src = req.source or {}
    if (src.get("options") or {}).get("name_mode") == "source" and src.get("title"):
        title = str(src["title"])[:40]
        if concept.working_name != title:
            concept.name_alternatives = [concept.working_name, *concept.name_alternatives][:6]
            concept.working_name = title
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
            if src.get("id"):
                col = {"artwork": "artwork_id", "idea": "idea_id", "project": "collection_id"}[
                    src["kind"]
                ]
                relation = (
                    "signature"
                    if (src.get("options") or {}).get("artwork_role", "signature") == "signature"
                    and src["kind"] == "artwork"
                    else "inspiration"
                )
                conn.execute(
                    f"""INSERT INTO brand_source (brand_id, business_id, {col}, relation,
                            options, run_id, created_by)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)""",  # noqa: S608
                    (
                        brand[0],
                        UUID(req.business_id),
                        UUID(src["id"]),
                        relation,
                        Jsonb(src.get("options") or {}),
                        UUID(req.run_id) if req.run_id else None,
                        req.created_by,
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
    inherited = (req.source or {}).get("inherited_ip") or req.inherited_ip
    src = req.source or {}
    parent = UUID(str(src["id"])) if src.get("kind") == "artwork" and src.get("id") else None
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
        ip_basis=(inherited or {}).get("basis", "original"),
        ip_references=list((inherited or {}).get("references", [])),
        commercial_status=(inherited or {}).get("commercial_status"),
        product_applications=[visual["product_type"]] if visual.get("product_type") else [],
        tags={"category": [f"brand {kind}"]},
        brand_id=UUID(brand_id),
        # A brand developed from one artwork: its logo and product images derive from it.
        parent_artwork_id=parent,
        relation_to_parent="derived" if parent else None,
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
    # calls: external calls this workflow made, so a run can keep to its call limit.
    summary: dict[str, Any] = {"status": "not_started", "logos": [], "products": [], "calls": 1}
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
                "prompt": build_concept_prompt(
                    req.direction, list(req.existing_brands), req.source or None
                ),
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
    summary["screening"] = screen_names(req, brand_id, concept)
    summary["calls"] += 1
    palette = _palette_words(concept)
    jobs = [("logo", v) for v in concept["logo_concepts"]] + [
        ("product", v) for v in concept["product_designs"]
    ]
    skip: set[int] = set()
    if req.run_id:
        # The run's exclusions apply to the brand itself and to every design, before
        # anything is rendered (the same keyword + model checks as artwork briefs).
        check = _screen_concept(req, concept, jobs)
        summary["calls"] += check.get("calls", 0)
        if check["status"] != "ok":
            summary["status"] = check["status"]
            summary["excluded"] = check.get("findings", [])
            return summary
        skip = set(check["skip"])
        if skip:
            summary["excluded_designs"] = [
                {"name": jobs[i][1]["name"], "findings": check["by_job"][i]} for i in sorted(skip)
            ]
    for n, (kind, visual) in enumerate(jobs):
        if n in skip:
            continue
        prompt = image_prompt(
            f"{visual['render_prompt']} Brand: {concept['working_name']}. "
            f"Palette: {palette}. Square image."
        )
        payload: dict[str, Any] = {"prompt": prompt, "workflow": RENDER_WORKFLOW}
        src_img = (req.source or {}).get("image_path")
        if src_img:
            signature = (req.source.get("options") or {}).get(
                "artwork_role", "signature"
            ) == "signature"
            payload["input_images"] = [src_img]
            payload["prompt"] = prompt + (
                " The attached image is the brand's signature artwork: "
                + (
                    "feature it faithfully on the product."
                    if kind == "product" and signature
                    else "match its identity (palette, line, attitude) without copying it."
                )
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
        summary["calls"] += 1
        if out.get("status") == "succeeded":
            art_id = record_brand_art_step(
                asdict(req),
                brand_id,
                kind,
                visual,
                payload["prompt"],
                out["operation_id"],
                out["result"],
            )
            if art_id:
                looked = req.run_id and req.screen.get("visual")
                if looked:
                    summary["calls"] += 1
                if looked and _visual_blocked(req, art_id, visual["name"], n):
                    summary.setdefault("quarantined", []).append(
                        {"id": art_id, "name": visual["name"]}
                    )
                    continue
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


def concept_text(concept: dict[str, Any]) -> str:
    parts = [
        concept["working_name"],
        concept["tagline"],
        concept["category"],
        concept["positioning"],
        concept["mission"],
        concept["vision"],
        concept["audience"],
        "Values: " + "; ".join(v["name"] for v in concept["values"]),
        concept.get("story", ""),
        concept["visual_direction"],
        "Slogans: " + "; ".join(concept.get("slogans", [])),
        "Products: " + "; ".join(concept.get("clothing_collection", [])),
        concept["collection_story"],
    ]
    return " ".join(p for p in parts if p)


def _screen_concept(
    req: BrandRequest, concept: dict[str, Any], jobs: list[tuple[str, dict[str, Any]]]
) -> dict[str, Any]:
    """Keyword + model exclusion check of the concept (ref 0) and each design (ref n+1).
    Fails closed: if the model check cannot run, nothing is rendered."""
    from idea_factory.generation.art import brief_keyword_step, brief_verdict_step
    from idea_factory.generation.constraints import evaluate_outputs

    assert req.run_id is not None  # noqa: S101
    items = [{"ref": 0, "title": concept["working_name"], "text": concept_text(concept)}] + [
        {
            "ref": n + 1,
            "title": v["name"],
            "text": f"{v['name']}. {v['description']} {v['render_prompt']}",
        }
        for n, (_kind, v) in enumerate(jobs)
    ]
    screen = brief_keyword_step(req.run_id, items)
    structured = None
    if screen["prompt"]:
        ev = evaluate_outputs(
            {
                "environment": req.environment,
                "backend": req.screen.get("eval_backend", req.reasoning_backend),
                "model": req.screen.get("eval_model", req.reasoning_model),
                "effort": None,
                "category": req.category,
                "idempotency_key": f"{req.idempotency_key}/screen",
                "prompt": screen["prompt"],
            }
        )
        if ev.get("status") != "succeeded":
            return {"status": f"evaluation_{ev.get('status')}", "calls": 1}
        structured = ev.get("structured")
    verdicts = brief_verdict_step(req.run_id, items, screen["hits"], structured)
    calls = 1 if screen["prompt"] else 0
    whole = verdicts.get("0", {})
    if whole.get("blocked"):
        return {"status": "excluded", "findings": whole.get("findings", []), "calls": calls}
    by_job = {n: verdicts.get(str(n + 1), {}).get("findings", []) for n in range(len(jobs))}
    skip = [n for n in range(len(jobs)) if verdicts.get(str(n + 1), {}).get("blocked")]
    return {"status": "ok", "skip": skip, "by_job": by_job, "calls": calls}


def _visual_blocked(req: BrandRequest, art_id: str, name: str, n: int) -> bool:
    from idea_factory.generation.art import apply_visual_step, visual_inputs_step
    from idea_factory.generation.constraints import visual_check

    assert req.run_id is not None  # noqa: S101
    vin = visual_inputs_step(req.run_id, art_id, req.asset_root)
    if vin["skip"]:
        return False
    check = visual_check(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "idempotency_key": f"{req.idempotency_key}/look{n}",
            "prompt": vin["prompt"],
            "image_path": vin["path"],
        }
    )
    return bool(apply_visual_step(req.run_id, art_id, name, check))


SCREEN_WORKFLOW = "name_screening"
SCREEN_METHOD = (
    "preliminary: compared with brands already in the factory, plus the reasoning model's "
    "own knowledge of existing marks; no live trademark, domain or social-handle search"
)
STILL_NEEDED = (
    "Before launch: a trademark search (USPTO and the markets you sell in), domain and "
    "social handle checks, and review by a trademark attorney. Not legal clearance."
)


class NameFinding(_M):
    subject: str = Field(min_length=1, max_length=120)
    kind: Literal["brand_name", "slogan", "product_name"]
    risk: Literal["low", "medium", "high", "unknown"]
    findings: list[str] = Field(max_length=6)


class NameScreen(_M):
    items: list[NameFinding]


def local_name_conflicts(names: list[str], existing: list[str]) -> dict[str, list[str]]:
    import difflib

    out: dict[str, list[str]] = {}
    for n in names:
        for e in existing:
            if difflib.SequenceMatcher(None, n.lower(), e.lower()).ratio() >= 0.85:
                out.setdefault(n, []).append(f"close to existing factory brand “{e}”")
    return out


@DBOS.step()
def existing_names_step(business_id: str, brand_id: str) -> list[str]:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return [
            r[0]
            for r in conn.execute(
                "SELECT name FROM brand WHERE business_id = %s AND id <> %s",
                (UUID(business_id), UUID(brand_id)),
            )
        ]


@DBOS.step()
def store_screening_step(
    business_id: str,
    brand_id: str,
    subjects: list[dict[str, str]],
    structured: Any,
    local: dict[str, list[str]],
    operation_id: str | None,
) -> dict[str, int]:
    model: dict[str, NameFinding] = {}
    try:
        if structured is not None:
            model = {i.subject: i for i in NameScreen.model_validate(structured).items}
    except ValidationError:
        model = {}
    counts: dict[str, int] = {}
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if conn.execute(
            "SELECT 1 FROM name_screening WHERE brand_id = %s AND "
            "operation_id IS NOT DISTINCT FROM %s LIMIT 1",
            (UUID(brand_id), UUID(operation_id) if operation_id else None),
        ).fetchone():
            return {"replayed": 1}
        for sub in subjects:
            f = model.get(sub["subject"])
            findings = list(local.get(sub["subject"], [])) + (f.findings if f else [])
            risk = f.risk if f else "unknown"
            if local.get(sub["subject"]) and risk in ("low", "unknown"):
                risk = "medium"
            conn.execute(
                """INSERT INTO name_screening (business_id, brand_id, subject, kind, risk,
                       findings, method, still_needed, operation_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    UUID(business_id),
                    UUID(brand_id),
                    sub["subject"],
                    sub["kind"],
                    risk,
                    Jsonb(findings),
                    SCREEN_METHOD,
                    STILL_NEEDED,
                    UUID(operation_id) if operation_id else None,
                ),
            )
            counts[risk] = counts.get(risk, 0) + 1
    return counts


def screen_names(req: BrandRequest, brand_id: str, concept: dict[str, Any]) -> dict[str, Any]:
    """Preliminary availability and rights screening of the generated names and slogans."""
    subjects = [{"subject": concept["working_name"], "kind": "brand_name"}]
    subjects += [
        {"subject": n, "kind": "brand_name"} for n in concept.get("name_alternatives", [])[:5]
    ]
    subjects += [
        {"subject": t, "kind": "slogan"}
        for t in [concept["tagline"], *concept.get("slogans", [])[:5]]
    ]
    subjects = list({s["subject"]: s for s in subjects}.values())
    existing = existing_names_step(req.business_id, brand_id)
    local = local_name_conflicts(
        [s["subject"] for s in subjects if s["kind"] == "brand_name"], existing
    )
    prompt = (
        "NAME SCREENING. For each name or slogan below, say what you know of existing "
        "trademarks, companies, products or famous phrases it could conflict with in "
        "apparel, merchandise and lifestyle goods, and rate the risk low, medium or high "
        "(unknown if you cannot judge). Do not claim to have searched any registry: this is "
        "a first look from your own knowledge.\n"
        + "\n".join(f"- {s['kind']}: {s['subject']}" for s in subjects)
        + '\nReturn {"items": [{"subject", "kind", "risk", "findings"}]}, one per line above.'
    )
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": req.category,
            "workflow": SCREEN_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/screen-names",
            "payload": {
                "prompt": prompt,
                "system_prompt": "You give careful, honest first-look naming risk notes. "
                "Reply with JSON that matches the schema and nothing else.",
                "json_schema": NameScreen.model_json_schema(),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": SCREEN_WORKFLOW,
            },
        }
    )
    ok = out.get("status") == "succeeded"
    counts = store_screening_step(
        req.business_id,
        brand_id,
        subjects,
        out["result"].get("structured_output") if ok else None,
        local,
        out.get("operation_id") if ok else None,
    )
    return {"status": out.get("status"), "risk_counts": counts}
