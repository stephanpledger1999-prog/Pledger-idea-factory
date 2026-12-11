"""Raw discovery workflow: constraint card -> durable dispatch -> validate -> store (V-01).

Each generation call goes through `dispatch`, so it is reserved, armed and settled in the
ledger, stopped by controls, and routed only to an authorized backend. When the output
is not a usable batch, the workflow asks again (a new operation each time) up to
`max_parse_attempts`; every failed output is recorded and none is stored as an idea.

Storing is idempotent per operation, because DBOS steps are at-least-once.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS

from idea_factory.generation.ingest import ingest_batch, record_failure
from idea_factory.generation.prompts import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    ConstraintCard,
    build_prompt,
)
from idea_factory.generation.schema import batch_json_schema, parse_batch
from idea_factory.knowledge.embeddings import (
    DEFAULT_MODEL,
    Embedder,
    EmbedderUnavailable,
    LinkResult,
    Thresholds,
    embed_idea,
    get_embedder,
    link_idea,
    thresholds_for,
    with_lexical,
)
from idea_factory.knowledge.ideas import Lane, Origin
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "raw_discovery"


@dataclass(frozen=True)
class DiscoveryRequest:
    business_id: str
    environment: str
    lane: str
    count: int
    business_profile: str
    backend: str
    model: str
    category: str
    budget_ids: list[int]
    estimate_usd: str
    idempotency_key: str
    effort: str | None = None
    focus: str | None = None
    avoid_titles: list[str] = field(default_factory=list)
    existing_themes: list[str] = field(default_factory=list)
    max_parse_attempts: int = 2
    embedder: str = "hashing-v1-512"
    strategy: str = "gift_product"
    overused_structures: list[str] = field(default_factory=list)
    # Business concepts on selected equipment: every idea says what it sells and which
    # machine makes each item.
    offer: bool = False


def build_payload(req: DiscoveryRequest) -> dict[str, Any]:
    card = ConstraintCard(
        lane=Lane(req.lane),
        count=req.count,
        business_profile=req.business_profile,
        focus=req.focus,
        avoid_titles=tuple(req.avoid_titles),
        existing_themes=tuple(req.existing_themes),
        strategy=req.strategy,
        overused_structures=tuple(req.overused_structures),
        offer=req.offer,
    )
    return {
        "prompt": build_prompt(card),
        "system_prompt": SYSTEM_PROMPT,
        "json_schema": batch_json_schema(req.count, offer=req.offer),
        "model": req.model,
        "effort": req.effort,
        "workflow": WORKFLOW,
    }


def handle_result(
    conn: psycopg.Connection,
    req: DiscoveryRequest,
    operation_id: str,
    result: dict[str, Any],
    attempt: int,
) -> dict[str, Any]:
    """Validate and store one successful backend result. Safe to repeat for one operation."""
    op = UUID(operation_id)
    seen = conn.execute(
        """SELECT (SELECT count(DISTINCT idea_id) FROM idea_version WHERE operation_id = %s),
                  (SELECT count(*) FROM generation_failure WHERE operation_id = %s)""",
        (op, op),
    ).fetchone()
    if seen is not None and (seen[0] or seen[1]):
        return {
            "stored": int(seen[0]),
            "failures": int(seen[1]),
            "usable": bool(seen[0]),
            "replayed": True,
        }
    parsed = parse_batch(
        result.get("structured_output"), result.get("text"), max_items=req.count, offer=req.offer
    )
    origin = Origin(
        created_by=WORKFLOW,
        model=result.get("model") or req.model,
        prompt_version=PROMPT_VERSION,
        operation_id=op,
    )
    if parsed.fatal is not None:
        record_failure(
            conn,
            business_id=UUID(req.business_id),
            environment=req.environment,
            workflow=WORKFLOW,
            attempt=attempt,
            errors=parsed.fatal,
            raw_output=(result.get("text") or "")[:20000],
            operation_id=op,
        )
        return {"stored": 0, "failures": 1, "usable": False, "replayed": False}
    ingested = ingest_batch(
        conn,
        parsed,
        business_id=UUID(req.business_id),
        environment=req.environment,
        lane=Lane(req.lane),
        origin=origin,
        workflow=WORKFLOW,
        attempt=attempt,
        strategy=req.strategy,
    )
    embedder, thresholds = _embedder(conn, req.environment, req.embedder)
    hashing = get_embedder(DEFAULT_MODEL)
    also = with_lexical(conn, req.environment, embedder)
    near_duplicates = variants = 0
    for idea_id in ingested.created:
        if embedder.name != hashing.name:
            # The lexical vector too: a fallback, and comparable with older ideas.
            embed_idea(conn, idea_id, hashing)
        link = link_idea(conn, idea_id, embedder, thresholds)
        for extra, extra_t in also:
            # "Both": the word-overlap check runs too; it can still mark a copy.
            more = link_idea(conn, idea_id, extra, extra_t)
            link = LinkResult(link.duplicate_of or more.duplicate_of, link.edges + more.edges)
        if link.duplicate_of is not None:
            near_duplicates += 1
        elif any(kind == "variant_of" for _, kind, _ in link.edges):
            variants += 1
    return {
        "stored": len(ingested.created) + len(ingested.exact_duplicates),
        "near_duplicates": near_duplicates,
        "variants": variants,
        "distinct": len(ingested.created) - near_duplicates - variants,
        "exact_duplicates": len(ingested.exact_duplicates),
        "failures": ingested.failures,
        "usable": bool(ingested.created or ingested.exact_duplicates),
        "replayed": False,
    }


@DBOS.step()
def store_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any], attempt: int
) -> dict[str, Any]:
    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url, autocommit=True) as conn:
        return handle_result(conn, DiscoveryRequest(**req_fields), operation_id, result, attempt)


@DBOS.workflow()
def raw_discovery(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = DiscoveryRequest(**req_fields)
    payload = build_payload(req)
    summary: dict[str, Any] = {"status": "not_started", "attempts": []}
    for attempt in range(1, req.max_parse_attempts + 1):
        outcome = dispatch(
            {
                "environment": req.environment,
                "backend": req.backend,
                "category": req.category,
                "workflow": WORKFLOW,
                "estimate_usd": req.estimate_usd,
                "budget_ids": req.budget_ids,
                "idempotency_key": f"{req.idempotency_key}/parse{attempt}",
                "payload": payload,
            }
        )
        status = outcome.get("status")
        if status != "succeeded":
            # Deferred (usage limit), stopped by controls, not reserved, failed or uncertain:
            # nothing is retried here; the scheduler decides when to try again.
            summary["attempts"].append({"dispatch": status})
            summary["status"] = status
            summary["detail"] = {k: v for k, v in outcome.items() if k != "result"}
            return summary
        stored = store_step(asdict(req), outcome["operation_id"], outcome["result"], attempt)
        summary["attempts"].append(stored)
        if stored["usable"]:
            summary["status"] = "stored"
            return summary
    summary["status"] = "unusable_output"
    return summary


def _embedder(conn: psycopg.Connection, env: str, name: str) -> tuple[Embedder, Thresholds]:
    """The requested model with its calibrated thresholds; the hashing model when the
    requested one is uncalibrated or can't run here (ADR 0024)."""
    t = thresholds_for(conn, env, name)
    if t is None:
        return get_embedder(DEFAULT_MODEL), Thresholds()
    emb = get_embedder(name)
    try:
        emb.embed(["warm up"])
    except EmbedderUnavailable:
        return get_embedder(DEFAULT_MODEL), Thresholds()
    return emb, t
