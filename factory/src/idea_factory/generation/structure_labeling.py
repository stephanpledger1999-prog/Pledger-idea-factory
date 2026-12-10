"""Structure labelling workflow: label ideas' structure through durable dispatch (ADR 0018).

Runs on the reasoning backend like any other workflow (controls, routing, usage gate).
Labels are stored idempotently per idea; a repeated step stores nothing new.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import ValidationError

from idea_factory.knowledge.structure import (
    SYSTEM_PROMPT,
    build_label_prompt,
    labels_json_schema,
    parse_labels,
    store_labels,
)
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "structure_labeling"


@dataclass(frozen=True)
class LabelRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    items: list[dict[str, Any]]  # ref, idea_id, title, summary, product_type
    effort: str | None = None


@DBOS.step()
def store_labels_step(req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]) -> int:
    req = LabelRequest(**req_fields)
    refs = {int(it["ref"]): (UUID(str(it["idea_id"])), it["product_type"]) for it in req.items}
    data = result.get("structured_output")
    try:
        labels = parse_labels(data, set(refs))
    except ValidationError:
        return -1
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return store_labels(
            conn,
            UUID(req.business_id),
            labels,
            refs,
            labelled_by=result.get("model") or req.model,
            operation_id=UUID(operation_id),
        )


@DBOS.workflow()
def structure_labeling(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = LabelRequest(**req_fields)
    prompt_items = [
        {k: it[k] for k in ("ref", "title", "summary", "product_type")} for it in req.items
    ]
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
                "prompt": build_label_prompt(prompt_items),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": labels_json_schema(len(prompt_items)),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status"), "labelled": 0}
    stored = store_labels_step({**req.__dict__}, outcome["operation_id"], outcome["result"])
    return {"status": "stored" if stored >= 0 else "unusable_output", "labelled": max(stored, 0)}
