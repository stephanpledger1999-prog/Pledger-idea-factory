"""Concept boards, lasting creative preferences and brand creative profiles (ADR 0039)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import interpretation as ip
from idea_factory.generation.creative import psychology as psy

BOARD_SHOWN = 6  # the strongest concepts shown first; the rest wait under "More"
STATES = ("shown", "more", "chosen", "rejected")


class BoardError(Exception):
    pass


# Boards ------------------------------------------------------------------------------------


def create_board(
    conn: psycopg.Connection,
    business: UUID,
    *,
    run_id: UUID | None,
    brand_id: UUID | None,
    project_id: UUID | None,
    direction_id: UUID | None,
    title: str,
    request: dict[str, Any],
    config: dict[str, Any],
    study: dict[str, Any],
    by: str,
) -> UUID:
    row = conn.execute(
        """INSERT INTO creative_board (business_id, run_id, brand_id, project_id, direction_id,
               title, request, config, study, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business, run_id, brand_id, project_id, direction_id, title[:200], Jsonb(request),
            Jsonb(config), Jsonb(study), by,
        ),
    ).fetchone()  # fmt: skip
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def board_for_run(conn: psycopg.Connection, run_id: UUID) -> UUID | None:
    row = conn.execute(
        "SELECT id FROM creative_board WHERE run_id = %s ORDER BY created_at LIMIT 1", (run_id,)
    ).fetchone()
    return UUID(str(row[0])) if row else None


def place(
    conn: psycopg.Connection,
    board: UUID,
    ranked: list[str],
    *,
    origin: dict[str, Any] | None = None,
    shown: int = BOARD_SHOWN,
) -> None:
    """Put concepts on a board in rank order: the first `shown` (counting concepts already
    shown) are shown, the rest wait under More. A concept already on the board keeps its
    state (a person's choice is never undone by a later step)."""
    have = conn.execute(
        """SELECT count(*) FILTER (WHERE board_state IN ('shown', 'chosen')),
                  coalesce(max(board_rank), -1)
           FROM creative_concept WHERE board_id = %s""",
        (board,),
    ).fetchone()
    visible, rank = (int(have[0]), int(have[1])) if have else (0, -1)
    for cid in ranked:
        rank += 1
        state = "shown" if visible < shown else "more"
        cur = conn.execute(
            """UPDATE creative_concept SET board_id = %s, board_rank = %s,
                   board_state = %s, origin = origin || %s
               WHERE id = %s AND (board_id IS NULL OR board_id = %s) AND board_state IS NULL""",
            (board, rank, state, Jsonb(origin or {}), UUID(cid), board),
        )
        if cur.rowcount and state == "shown":
            visible += 1
    conn.execute("UPDATE creative_board SET updated_at = now() WHERE id = %s", (board,))


def set_state(conn: psycopg.Connection, board: UUID, concept: UUID, state: str) -> None:
    if state not in STATES:
        raise BoardError(f"unknown state {state}")
    cur = conn.execute(
        """UPDATE creative_concept SET board_state = %s WHERE id = %s AND board_id = %s
           AND artwork_id IS NULL""",
        (state, concept, board),
    )
    if not cur.rowcount:
        raise BoardError("no such concept on this board, or it is already drawn")
    conn.execute("UPDATE creative_board SET updated_at = now() WHERE id = %s", (board,))


def board(conn: psycopg.Connection, business: UUID, board_id: UUID) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT id, run_id, brand_id, project_id, direction_id, title, status, request,
                  config, study, created_by, created_at, updated_at
           FROM creative_board WHERE id = %s AND business_id = %s""",
        (board_id, business),
    ).fetchone()
    if row is None:
        return None
    keys = (
        "id", "run_id", "brand_id", "project_id", "direction_id", "title", "status",
        "request", "config", "study", "created_by", "created_at", "updated_at",
    )  # fmt: skip
    return dict(zip(keys, row, strict=True))


def board_concepts(conn: psycopg.Connection, board_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT c.id, c.title, c.concept, c.fingerprint, c.review, c.score, c.board_state,
                  c.board_rank, c.origin, c.artwork_id, a.title, c.batch_key, c.ref
           FROM creative_concept c LEFT JOIN artwork a ON a.id = c.artwork_id
           WHERE c.board_id = %s ORDER BY c.board_rank, c.created_at""",
        (board_id,),
    ).fetchall()
    out = []
    for r in rows:
        concept = {**(r[2] or {}), "fingerprint": r[3] or {}}
        out.append(
            {
                "id": str(r[0]),
                "title": r[1],
                "concept": concept,
                "review": r[4],
                "score": float(r[5]) if r[5] is not None else None,
                "state": r[6],
                "rank": r[7],
                "origin": r[8] or {},
                "artwork_id": str(r[9]) if r[9] else None,
                "artwork_title": r[10],
                "batch_key": r[11],
                "ref": r[12],
                "card": ip.card(concept),
            }
        )
    return out


def concepts_by_id(
    conn: psycopg.Connection, business: UUID, ids: list[UUID]
) -> list[dict[str, Any]]:
    """Stored concepts (with their review) in the order asked, for drawing them."""
    rows = conn.execute(
        """SELECT id, concept, fingerprint, review, score, board_id, artwork_id
           FROM creative_concept WHERE business_id = %s AND id = ANY(%s)""",
        (business, ids),
    ).fetchall()
    found = {
        UUID(str(r[0])): {
            **(r[1] or {}),
            "fingerprint": r[2] or {},
            "concept_id": str(r[0]),
            "stored_review": r[3],
            "stored_score": float(r[4]) if r[4] is not None else None,
            "board_id": str(r[5]) if r[5] else None,
            "artwork_id": str(r[6]) if r[6] else None,
        }
        for r in rows
    }
    return [found[i] for i in ids if i in found]


def list_boards(conn: psycopg.Connection, business: UUID, limit: int = 30) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT b.id, b.title, b.status, b.created_by, b.created_at, b.updated_at, b.brand_id,
                  br.name,
                  count(c.id) FILTER (WHERE c.board_state = 'shown'),
                  count(c.id) FILTER (WHERE c.board_state = 'chosen'),
                  count(c.id) FILTER (WHERE c.artwork_id IS NOT NULL),
                  count(c.id)
           FROM creative_board b
           LEFT JOIN brand br ON br.id = b.brand_id
           LEFT JOIN creative_concept c ON c.board_id = b.id
           WHERE b.business_id = %s AND b.status = 'open'
           GROUP BY b.id, br.name ORDER BY b.updated_at DESC LIMIT %s""",
        (business, limit),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "title": r[1],
            "status": r[2],
            "created_by": r[3],
            "created_at": r[4],
            "updated_at": r[5],
            "brand_id": str(r[6]) if r[6] else None,
            "brand": r[7],
            "shown": r[8],
            "chosen": r[9],
            "drawn": r[10],
            "total": r[11],
        }
        for r in rows
    ]


def archive_board(conn: psycopg.Connection, business: UUID, board_id: UUID) -> bool:
    cur = conn.execute(
        """UPDATE creative_board SET status = 'archived', updated_at = now()
           WHERE id = %s AND business_id = %s""",
        (board_id, business),
    )
    return bool(cur.rowcount)


# Lasting preferences ------------------------------------------------------------------------


def add_preference(
    conn: psycopg.Connection,
    business: UUID,
    *,
    scope: str,
    statement: str,
    actor: str,
    brand_id: UUID | None = None,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
    audience: str | None = None,
    source_text: str = "",
    concept_id: UUID | None = None,
) -> str | None:
    """Save one lasting preference; an identical active one in the same scope is not
    repeated. Returns its id (None when it was a repeat)."""
    statement = " ".join(statement.split())[:300]
    if len(statement) < 3:
        return None
    dup = conn.execute(
        """SELECT id FROM creative_preference WHERE business_id = %s AND active
           AND scope = %s AND lower(statement) = lower(%s)
           AND brand_id IS NOT DISTINCT FROM %s AND project_id IS NOT DISTINCT FROM %s
           AND direction_id IS NOT DISTINCT FROM %s AND audience IS NOT DISTINCT FROM %s""",
        (business, scope, statement, brand_id, project_id, direction_id, audience),
    ).fetchone()
    if dup:
        return None
    row = conn.execute(
        """INSERT INTO creative_preference (business_id, scope, brand_id, project_id,
               direction_id, audience, statement, source_text, concept_id, actor)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business, scope, brand_id, project_id, direction_id, audience, statement,
            source_text[:600], concept_id, actor,
        ),
    ).fetchone()  # fmt: skip
    return str(row[0]) if row else None


def retire_preference(conn: psycopg.Connection, business: UUID, pref: UUID, by: str) -> bool:
    cur = conn.execute(
        """UPDATE creative_preference SET active = false, retired_by = %s, retired_at = now()
           WHERE id = %s AND business_id = %s AND active""",
        (by, pref, business),
    )
    return bool(cur.rowcount)


def preferences(
    conn: psycopg.Connection,
    business: UUID,
    *,
    brand_id: UUID | None = None,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
    audience: str | None = None,
    everything: bool = True,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """Active preferences that apply to this work, newest first."""
    rows = conn.execute(
        """SELECT p.id, p.scope, p.statement, p.source_text, p.actor, p.created_at,
                  p.brand_id, b.name, p.project_id, p.direction_id, p.audience
           FROM creative_preference p LEFT JOIN brand b ON b.id = p.brand_id
           WHERE p.business_id = %s AND p.active AND (
               (p.scope = 'everything' AND %s)
               OR (p.scope = 'brand' AND p.brand_id = %s)
               OR (p.scope = 'project' AND p.project_id = %s)
               OR (p.scope = 'direction' AND p.direction_id = %s)
               OR (p.scope = 'audience' AND p.audience = %s))
           ORDER BY p.created_at DESC LIMIT %s""",
        (business, everything, brand_id, project_id, direction_id, audience, limit),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "scope": r[1],
            "statement": r[2],
            "source_text": r[3],
            "actor": r[4],
            "created_at": r[5],
            "brand_id": str(r[6]) if r[6] else None,
            "brand": r[7],
            "project_id": str(r[8]) if r[8] else None,
            "direction_id": str(r[9]) if r[9] else None,
            "audience": r[10],
        }
        for r in rows
    ]


def all_preferences(
    conn: psycopg.Connection, business: UUID, limit: int = 200
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT p.id, p.scope, p.statement, p.source_text, p.actor, p.created_at,
                  b.name, c.name, d.name, p.audience
           FROM creative_preference p
           LEFT JOIN brand b ON b.id = p.brand_id
           LEFT JOIN collection c ON c.id = p.project_id
           LEFT JOIN creative_direction d ON d.id = p.direction_id
           WHERE p.business_id = %s AND p.active ORDER BY p.created_at DESC LIMIT %s""",
        (business, limit),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "scope": r[1],
            "statement": r[2],
            "source_text": r[3],
            "actor": r[4],
            "created_at": r[5],
            "where": r[6] or r[7] or r[8] or (r[9] or "").replace("_", " ") or "everything",
        }
        for r in rows
    ]


SCOPE_LABEL = {
    "brand": "for this brand",
    "project": "for this project",
    "direction": "for this creative direction",
    "audience": "for this audience",
    "everything": "for all work",
}


def preferences_text(prefs: list[dict[str, Any]]) -> str:
    """The remembered preferences, for the study and every concept call."""
    if not prefs:
        return ""
    lines = [f"- {p['statement']} ({SCOPE_LABEL.get(p['scope'], p['scope'])})" for p in prefs[:20]]
    return (
        "REMEMBERED PREFERENCES (the person's lasting feedback on earlier concepts; follow "
        "them unless the request says otherwise):\n" + "\n".join(lines)
    )


# Brand creative profiles ---------------------------------------------------------------------


def brand_profile(
    conn: psycopg.Connection, business: UUID, brand_id: UUID | None
) -> psy.CreativeProfile | None:
    if brand_id is None:
        return None
    row = conn.execute(
        "SELECT profile FROM brand_creative_world WHERE business_id = %s AND brand_id = %s",
        (business, brand_id),
    ).fetchone()
    if row is None:
        return None
    try:
        return psy.CreativeProfile.model_validate(row[0])
    except ValueError:
        return None


def save_brand_profile(
    conn: psycopg.Connection,
    business: UUID,
    brand_id: UUID,
    profile: psy.CreativeProfile,
    by: str,
) -> None:
    conn.execute(
        """INSERT INTO brand_creative_world (business_id, brand_id, profile, version, updated_by)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (business_id, brand_id) DO UPDATE SET profile = EXCLUDED.profile,
               version = EXCLUDED.version, updated_by = EXCLUDED.updated_by,
               updated_at = now()""",
        (business, brand_id, Jsonb(profile.model_dump()), psy.PROFILE_VERSION, by),
    )
