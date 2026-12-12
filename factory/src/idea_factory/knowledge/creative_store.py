"""Storage for the Creative Intelligence Engine (ADR 0030): concepts, niche maps,
proposed strategies and image evaluations."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import niches as nm
from idea_factory.generation.creative.strategies import CreativeStrategy


def niche_map(conn: psycopg.Connection, business: UUID, key: str) -> nm.NicheMap | None:
    """A stored map (model-written or edited by a person) wins over the curated one."""
    row = conn.execute(
        "SELECT label, angles FROM creative_niche WHERE business_id = %s AND key = %s",
        (business, key),
    ).fetchone()
    if row and isinstance(row[1], list) and row[1]:
        return nm.NicheMap(key, row[0], tuple(str(a) for a in row[1]))
    return nm.CURATED.get(key)


def save_niche(
    conn: psycopg.Connection, business: UUID, key: str, label: str, angles: list[str], source: str
) -> None:
    conn.execute(
        """INSERT INTO creative_niche (business_id, key, label, angles, source)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (business_id, key) DO UPDATE SET angles = EXCLUDED.angles,
               label = EXCLUDED.label, source = EXCLUDED.source, updated_at = now()
           WHERE creative_niche.source <> 'person'""",
        (business, key, label[:120], Jsonb(angles[:24]), source),
    )


def angle_usage(conn: psycopg.Connection, business: UUID, niche: str) -> dict[str, int]:
    rows = conn.execute(
        """SELECT angle, count(*) FROM creative_concept
           WHERE business_id = %s AND niche = %s AND selected GROUP BY angle""",
        (business, niche),
    ).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def strategy_usage(conn: psycopg.Connection, business: UUID) -> dict[str, int]:
    rows = conn.execute(
        """SELECT strategy, count(*) FROM creative_concept
           WHERE business_id = %s AND selected AND created_at > now() - interval '30 days'
           GROUP BY strategy""",
        (business,),
    ).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def active_strategies(conn: psycopg.Connection, business: UUID) -> list[CreativeStrategy]:
    rows = conn.execute(
        """SELECT name, label, method FROM creative_strategy
           WHERE business_id = %s AND status = 'active' ORDER BY created_at""",
        (business,),
    ).fetchall()
    return [CreativeStrategy(r[0], r[1], r[2], (), "") for r in rows]


def propose_strategies(
    conn: psycopg.Connection, business: UUID, proposed: list[dict[str, Any]], by: str
) -> int:
    from idea_factory.generation.creative.strategies import BY_NAME

    n = 0
    for p in proposed:
        if p["name"] in BY_NAME:
            continue
        cur = conn.execute(
            """INSERT INTO creative_strategy (business_id, name, label, method, proposed_by)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (business, p["name"], p["label"], p["method"], by),
        )
        n += cur.rowcount
    return n


def save_concepts(
    conn: psycopg.Connection,
    business: UUID,
    *,
    run_id: UUID | None,
    batch_key: str,
    output_type: str,
    intent: str,
    quality_mode: str,
    niche: str,
    concepts: list[dict[str, Any]],
    reviews: dict[int, dict[str, Any]],
    scores: dict[int, float],
    selected: dict[int, dict[str, Any]],
    version: str,
) -> dict[int, str]:
    """Store a batch (idempotent per batch key and ref); returns ref -> concept id."""
    out: dict[int, str] = {}
    for c in concepts:
        ref = int(c["ref"])
        row = conn.execute(
            """INSERT INTO creative_concept (business_id, run_id, batch_key, ref, output_type,
                   intent, quality_mode, title, strategy, niche, angle, concept, fingerprint,
                   review, score, selected, selection, version)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (batch_key, ref) DO UPDATE SET review = EXCLUDED.review,
                   score = EXCLUDED.score, selected = EXCLUDED.selected,
                   selection = EXCLUDED.selection
               RETURNING id""",
            (
                business,
                run_id,
                batch_key,
                ref,
                output_type,
                intent,
                quality_mode,
                c["title"][:100],
                c["strategy"][:60],
                niche,
                (c.get("angle") or "")[:160],
                Jsonb({k: v for k, v in c.items() if k != "fingerprint"}),
                Jsonb(c.get("fingerprint") or {}),
                Jsonb(reviews.get(ref)),
                scores.get(ref),
                ref in selected,
                Jsonb(selected.get(ref)),
                version,
            ),
        ).fetchone()
        assert row is not None  # noqa: S101
        out[ref] = str(row[0])
    return out


def revise_concept(conn: psycopg.Connection, concept_id: UUID, concept: dict[str, Any]) -> None:
    """Replace a concept with the rewrite the art director asked for (ADR 0033). The
    original stays readable in concept.revision (title and idea) and in the review."""
    conn.execute(
        """UPDATE creative_concept SET title = %s, concept = %s, fingerprint = %s
           WHERE id = %s""",
        (
            str(concept["title"])[:100],
            Jsonb({k: v for k, v in concept.items() if k != "fingerprint"}),
            Jsonb(concept.get("fingerprint") or {}),
            concept_id,
        ),
    )


def link_concept(conn: psycopg.Connection, concept_id: str, artwork_id: str) -> None:
    conn.execute(
        "UPDATE creative_concept SET artwork_id = %s WHERE id = %s AND artwork_id IS NULL",
        (UUID(artwork_id), UUID(concept_id)),
    )


def save_evaluation(
    conn: psycopg.Connection,
    business: UUID,
    artwork_id: UUID,
    kind: str,
    scores: dict[str, Any],
    overall: float | None,
    evaluator: str,
    operation_id: UUID | None = None,
) -> None:
    conn.execute(
        """INSERT INTO artwork_evaluation (artwork_id, business_id, kind, scores, overall,
               evaluator, operation_id) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (artwork_id, business, kind, Jsonb(scores), overall, evaluator, operation_id),
    )


def latest_evaluation(
    conn: psycopg.Connection, artwork_id: UUID, kind: str
) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT scores, overall, evaluator, created_at FROM artwork_evaluation
           WHERE artwork_id = %s AND kind = %s ORDER BY created_at DESC, id DESC LIMIT 1""",
        (artwork_id, kind),
    ).fetchone()
    if row is None:
        return None
    return {
        "scores": row[0],
        "overall": float(row[1]) if row[1] is not None else None,
        "evaluator": row[2],
        "created_at": row[3].isoformat(),
    }
