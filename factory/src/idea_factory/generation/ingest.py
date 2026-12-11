"""Store a validated generation batch: ideas, claims and facets; record failures (V-01).

Exact repeats (same normalized content) are stored and linked as duplicates, because how
often a concept recurs is itself a signal for the generated-versus-distinct metric.
Near-duplicates are found later by embeddings (V-04).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.schema import BatchParse, GeneratedIdea
from idea_factory.knowledge.ideas import (
    ClaimInput,
    IdeaContent,
    Lane,
    Origin,
    Provenance,
    content_hash,
    create_idea,
    mark_duplicate,
)
from idea_factory.knowledge.themes import assign_themes


@dataclass
class IngestResult:
    created: list[UUID] = field(default_factory=list)
    exact_duplicates: list[UUID] = field(default_factory=list)
    failures: int = 0


def to_content(idea: GeneratedIdea) -> IdeaContent:
    # The strategy is a facet, not content: keeping it out of the body keeps the content
    # hash (exact-duplicate detection) the same whichever strategy produced the idea.
    body: dict[str, Any] = {
        "description": idea.description,
        "suggested_themes": idea.suggested_themes,
    }
    if idea.offer is not None:
        body["offer"] = idea.offer.model_dump()
    return IdeaContent(
        title=idea.title,
        summary=idea.summary,
        body=body,
        claims=tuple(
            ClaimInput(
                field=c.field,
                statement=c.statement,
                provenance=Provenance(c.provenance),
                confidence=c.confidence,
                inputs=c.inputs,
                value=(
                    {"relabelled_from": "estimate", "reason": "no inputs given"}
                    if c.relabelled
                    else None
                ),
            )
            for c in idea.claims
        ),
    )


def _facets(idea: GeneratedIdea, strategy: str | None = None) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = [
        ("product_type", idea.product_type),
        ("price_band", idea.price_band),
    ]
    if strategy:
        from idea_factory.generation.strategies import STRATEGIES

        known = STRATEGIES.get(strategy)
        pairs.append(("strategy", known.facet_value if known else strategy))
    pairs += [("occasion", v) for v in dict.fromkeys(idea.occasions)]
    pairs += [("audience", v) for v in dict.fromkeys(idea.audiences)]
    pairs += [("medium", v) for v in dict.fromkeys(idea.media)]
    return pairs


def record_failure(
    conn: psycopg.Connection,
    *,
    business_id: UUID,
    environment: str,
    workflow: str,
    attempt: int,
    errors: list[dict[str, Any]],
    raw_output: str | None,
    operation_id: UUID | None = None,
) -> None:
    conn.execute(
        """INSERT INTO generation_failure (business_id, environment, workflow, operation_id,
               attempt, raw_output, errors) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (business_id, environment, workflow, operation_id, attempt, raw_output, Jsonb(errors)),
    )


def ingest_batch(
    conn: psycopg.Connection,
    parsed: BatchParse,
    *,
    business_id: UUID,
    environment: str,
    lane: Lane,
    origin: Origin,
    workflow: str,
    attempt: int,
    strategy: str | None = None,
) -> IngestResult:
    result = IngestResult()
    if parsed.fatal is not None:
        record_failure(
            conn,
            business_id=business_id,
            environment=environment,
            workflow=workflow,
            attempt=attempt,
            errors=parsed.fatal,
            raw_output=None,
            operation_id=origin.operation_id,
        )
        result.failures += 1
        return result
    for bad in parsed.invalid:
        record_failure(
            conn,
            business_id=business_id,
            environment=environment,
            workflow=workflow,
            attempt=attempt,
            errors=[{"item": bad.index}, *bad.errors],
            raw_output=str(bad.raw)[:20000],
            operation_id=origin.operation_id,
        )
        result.failures += 1
    for gen in parsed.valid:
        content = to_content(gen)
        existing = conn.execute(
            """SELECT v.idea_id FROM idea_version v JOIN idea i ON i.id = v.idea_id
               WHERE v.business_id = %s AND v.content_hash = %s AND i.status = 'active'
               ORDER BY v.created_at LIMIT 1""",
            (business_id, content_hash(content)),
        ).fetchone()
        idea_id = create_idea(
            conn,
            business_id=business_id,
            environment=environment,
            lane=lane,
            content=content,
            origin=origin,
        )
        with conn.transaction():
            for facet, value in _facets(gen, strategy):
                conn.execute(
                    """INSERT INTO idea_facet (idea_id, business_id, facet, value, assigned_by)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (idea_id, business_id, facet, value, origin.model or origin.created_by),
                )
        assign_themes(conn, idea_id, gen.suggested_themes, actor=origin.model or origin.created_by)
        if existing is not None:
            mark_duplicate(conn, idea_id, existing[0], score=1.0, actor="exact-hash")
            result.exact_duplicates.append(idea_id)
        else:
            result.created.append(idea_id)
    return result
