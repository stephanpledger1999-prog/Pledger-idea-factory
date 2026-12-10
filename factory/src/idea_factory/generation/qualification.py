"""Automatic qualification: raw -> qualified (pipeline layer 2, ADR 0008, 0018).

1. Scoring: the reasoning backend scores eligible raw ideas on a fixed rubric, in batches,
   through durable dispatch. Scores are stored per idea and rubric version.
2. Selection is code, not the model: ideas that are duplicates, variants or structural
   repeats are not eligible; the rest are ranked by a weighted overall score, and the top
   share of each lane (at or above a minimum score) is promoted, so every lane keeps its
   place in the 35/30/35 split. Every promotion is a layer event with its reason.

A score is a model's judgement (an assumption), not evidence that anyone will buy.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge.ideas import Layer, move_layer
from idea_factory.knowledge.structure import stats
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "qualification"
RUBRIC_VERSION = "qualify-v1"
WEIGHTS = {
    "originality": 1.5,
    "desirability": 1.25,
    "creative_quality": 1.25,
    "clarity": 0.75,
    "commercial_potential": 1.0,
    "feasibility": 0.5,
}

SYSTEM_PROMPT = (
    "You are a demanding reviewer for a creative studio's idea pipeline. Score each idea "
    "on the rubric from 1 (poor) to 5 (exceptional). Most ideas deserve 2 or 3; reserve 5 "
    "for ideas that are truly unusual and compelling. Scores are your judgement, not "
    "evidence of demand. Reply with JSON that matches the provided schema and nothing else."
)


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int = Field(ge=0)
    originality: int = Field(ge=1, le=5)
    desirability: int = Field(ge=1, le=5)
    creative_quality: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    commercial_potential: int = Field(ge=1, le=5)
    feasibility: int = Field(ge=1, le=5)
    rationale: str = Field(min_length=10, max_length=300)


class _Scores(BaseModel):
    scores: list[Score]


def scores_json_schema(n: int) -> dict[str, Any]:
    item = Score.model_json_schema()
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scores"],
        "properties": {"scores": {"type": "array", "minItems": n, "maxItems": n, "items": item}},
    }


def build_prompt(items: list[dict[str, Any]]) -> str:
    lines = [
        "Rubric (1 to 5 each):",
        "- originality: how different it is from what already exists, in shape not wording",
        "- desirability: how strongly the intended buyer would want it",
        "- creative_quality: artistic and design ambition, craft, emotional pull",
        "- clarity: how clearly the idea is defined and could be briefed to a maker",
        "- commercial_potential: plausible margin, repeatability and reach",
        "- feasibility: how plausibly a small studio could make it, with any process or a "
        "partner (no equipment is assumed owned)",
        "Give a one-sentence rationale per idea. Use the ref numbers.",
        "",
    ]
    for it in items:
        lines.append(
            f"ref {it['ref']}: {it['title']} [{it['product_type']}, {it['lane']}] "
            f"{it['summary']} {it['description'][:500]}"
        )
    return "\n".join(lines)


def overall(s: Score | dict[str, Any]) -> Decimal:
    d = s.model_dump() if isinstance(s, Score) else s
    total = sum(d[k] * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values())
    return Decimal(str(round(total, 2)))


def eligible(conn: psycopg.Connection, business_id: UUID, limit: int) -> list[dict[str, Any]]:
    """Raw, active, not a variant, duplicate or structural repeat, not yet scored on this
    rubric; oldest first. Repeats are excluded before the limit so they cannot fill it."""
    repeats = list(stats(conn, business_id).repeats)
    rows = conn.execute(
        """SELECT i.id, i.lane::text, v.title, v.summary, coalesce(v.body->>'description', ''),
                  coalesce((SELECT f.value FROM idea_facet f WHERE f.idea_id = i.id
                            AND f.facet = 'product_type' ORDER BY f.value LIMIT 1), 'other')
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE i.business_id = %s AND i.status = 'active' AND i.layer = 'raw'
             AND NOT EXISTS (SELECT 1 FROM idea_edge e WHERE e.source_id = i.id
                             AND e.kind IN ('variant_of', 'duplicate_of'))
             AND NOT EXISTS (SELECT 1 FROM idea_score s WHERE s.idea_id = i.id
                             AND s.rubric_version = %s)
             AND NOT (i.id = ANY(%s::uuid[]))
           ORDER BY i.created_at LIMIT %s""",
        (business_id, RUBRIC_VERSION, repeats, limit),
    ).fetchall()
    return [
        {
            "ref": n,
            "idea_id": str(r[0]),
            "lane": r[1],
            "title": r[2],
            "summary": r[3],
            "description": r[4],
            "product_type": r[5],
        }
        for n, r in enumerate(rows)
    ]


@dataclass(frozen=True)
class ScoreRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    items: list[dict[str, Any]]
    effort: str | None = None


@DBOS.step()
def store_scores_step(req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]) -> int:
    req = ScoreRequest(**req_fields)
    refs = {int(it["ref"]): UUID(it["idea_id"]) for it in req.items}
    try:
        scores = _Scores.model_validate(result.get("structured_output")).scores
    except ValidationError:
        return -1
    n = 0
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        for s in scores:
            if s.ref not in refs:
                continue
            cur = conn.execute(
                """INSERT INTO idea_score (idea_id, business_id, rubric_version, scores,
                       overall, rationale, scorer, operation_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (idea_id, rubric_version) DO NOTHING""",
                (
                    refs[s.ref],
                    UUID(req.business_id),
                    RUBRIC_VERSION,
                    Jsonb(s.model_dump(exclude={"ref", "rationale"})),
                    overall(s),
                    s.rationale,
                    result.get("model") or req.model,
                    UUID(operation_id),
                ),
            )
            n += cur.rowcount
    return n


@DBOS.workflow()
def score_ideas(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = ScoreRequest(**req_fields)
    items = [
        {k: it[k] for k in ("ref", "title", "summary", "description", "product_type", "lane")}
        for it in req.items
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
                "prompt": build_prompt(items),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": scores_json_schema(len(items)),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status"), "scored": 0}
    n = store_scores_step(dict(req.__dict__), outcome["operation_id"], outcome["result"])
    return {"status": "stored" if n >= 0 else "unusable_output", "scored": max(n, 0)}


def promote(
    conn: psycopg.Connection,
    business_id: UUID,
    *,
    share: float = 0.15,
    min_overall: float = 3.5,
    actor: str = WORKFLOW,
) -> list[tuple[UUID, str, Decimal]]:
    """Promote the top `share` of scored raw ideas in each lane, at or above `min_overall`."""
    repeats = stats(conn, business_id).repeats
    rows = conn.execute(
        """SELECT i.id, i.lane::text, s.overall, s.rationale, i.layer <> 'raw'
           FROM idea_score s JOIN idea i ON i.id = s.idea_id
           WHERE s.business_id = %s AND s.rubric_version = %s AND i.status = 'active'
           ORDER BY s.overall DESC, i.created_at""",
        (business_id, RUBRIC_VERSION),
    ).fetchall()
    # The share is of everything scored in the lane, so running this again does not keep
    # promoting the best of what is left.
    by_lane: dict[str, list[tuple[UUID, Decimal, str]]] = {}
    scored: dict[str, int] = {}
    already: dict[str, int] = {}
    for idea_id, lane, score, why, moved in rows:
        scored[lane] = scored.get(lane, 0) + 1
        if moved:
            already[lane] = already.get(lane, 0) + 1
        elif idea_id not in repeats:
            by_lane.setdefault(lane, []).append((idea_id, score, why))
    promoted: list[tuple[UUID, str, Decimal]] = []
    for lane, items in by_lane.items():
        quota = max(1, int(scored[lane] * share)) - already.get(lane, 0)
        for idea_id, score, why in items[: max(quota, 0)]:
            if float(score) < min_overall:
                break
            move_layer(
                conn,
                idea_id,
                Layer.QUALIFIED,
                reason=f"{RUBRIC_VERSION} overall {score} (top {share:.0%} of {lane}): {why}",
                actor=actor,
            )
            promoted.append((idea_id, lane, score))
    return promoted
