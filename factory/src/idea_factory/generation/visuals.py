"""Visual concepts for ideas, and edits of existing assets (V-07).

A brief is built from the idea record and the business's visual style, sent through
durable dispatch to the image backend, and every returned file is stored as an asset
with full lineage (brief, prompt, provider, operation, thread, license terms).
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.knowledge.assets import AssetLineage, StoredFile, asset_path, record_asset
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "visual_concept"
PROMPT_VERSION = "visual-concept-v1"
LICENSE_TERMS = (
    "Generated with OpenAI image generation through Codex on a ChatGPT plan; subject to "
    "OpenAI's terms at generation time. No trademark or copyright clearance has been done."
)


@dataclass(frozen=True)
class VisualRequest:
    business_id: str
    environment: str
    backend: str
    category: str
    idempotency_key: str
    asset_root: str
    kind: str = "concept"
    idea_id: str | None = None
    parent_asset_id: str | None = None
    instruction: str | None = None  # for edits, or to override the idea-based brief
    style: str = ""


def idea_brief(conn: psycopg.Connection, idea_id: UUID, style: str) -> str:
    row = conn.execute(
        """SELECT v.title, v.summary, v.body->>'description',
                  array_agg(f.facet || '=' || f.value ORDER BY f.facet)
                    FILTER (WHERE f.facet IN ('product_type', 'medium'))
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           LEFT JOIN idea_facet f ON f.idea_id = i.id
           WHERE i.id = %s GROUP BY v.title, v.summary, v.body""",
        (idea_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no idea {idea_id}")
    title, summary, description, facets = row
    parts = [
        f"Product concept: {title}.",
        summary,
        description or "",
        f"Facets: {', '.join(facets or [])}." if facets else "",
        "Show it as a realistic product photograph on a plain background, the product "
        "centred and fully visible, with any personalization text legible and spelled "
        "exactly as written.",
        f"Visual style: {style}" if style else "",
        "Square image. No watermarks, no real brand logos, no real people's likenesses.",
    ]
    return " ".join(p.strip() for p in parts if p and p.strip())


@DBOS.step()
def prepare_step(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = VisualRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        inputs: list[str] = []
        if req.parent_asset_id:
            inputs.append(str(asset_path(conn, Path(req.asset_root), UUID(req.parent_asset_id))))
        if req.instruction:
            brief = req.instruction
        elif req.idea_id:
            brief = idea_brief(conn, UUID(req.idea_id), req.style)
        else:
            raise ValueError("a visual request needs an idea or an instruction")
    if req.parent_asset_id:
        brief = (
            "Edit the attached image. " + brief + " Keep everything not mentioned exactly as it is."
        )
    return {"brief": brief, "prompt": image_prompt(brief), "input_images": inputs}


@DBOS.step()
def record_step(
    req_fields: dict[str, Any], prepared: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> list[str]:
    req = VisualRequest(**req_fields)
    lineage = AssetLineage(
        business_id=UUID(req.business_id),
        idea_id=UUID(req.idea_id) if req.idea_id else None,
        parent_id=UUID(req.parent_asset_id) if req.parent_asset_id else None,
        kind="edit" if req.parent_asset_id else req.kind,
        brief=prepared["brief"],
        prompt=prepared["prompt"],
        prompt_version=PROMPT_VERSION,
        provider=req.backend,
        model=result.get("model"),
        operation_id=UUID(operation_id),
        provider_ref=result.get("thread_id"),
        license_terms=LICENSE_TERMS,
        created_by=WORKFLOW,
    )
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return [str(record_asset(conn, StoredFile(**img), lineage)) for img in result["images"]]


@DBOS.workflow()
def visual_concept(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = VisualRequest(**req_fields)
    prepared = prepare_step(asdict(req))
    outcome = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {
                "prompt": prepared["prompt"],
                "input_images": prepared["input_images"],
                "workflow": WORKFLOW,
            },
            # An image call that may have run should not be silently repeated.
            "max_attempts": 1,
        }
    )
    if outcome.get("status") != "succeeded":
        return {
            "status": outcome.get("status"),
            "detail": outcome.get("reason") or outcome.get("error"),
        }
    ids = record_step(asdict(req), prepared, outcome["operation_id"], outcome["result"])
    return {"status": "stored", "assets": ids}
