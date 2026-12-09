"""Brand ownership moves between businesses (ADR 0015; acceptance T-03).

A move changes brand.business_id and records a brand_move event in one transaction.
Records belonging to a brand reference brand_id, so they move with it; nothing is copied.
Requires the workspace owner connection (not factory_app), because a move crosses
two businesses.
"""

from __future__ import annotations

from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb


def move_brand(
    conn: psycopg.Connection, brand_id: UUID, to_business_id: UUID, *, actor: str, reason: str
) -> int:
    if not actor or not reason:
        raise ValueError("actor and reason are required")
    with conn.transaction():
        row = conn.execute(
            """SELECT b.business_id, b.workspace_id, w.environment
               FROM brand b JOIN workspace w ON w.id = b.workspace_id
               WHERE b.id = %s FOR UPDATE OF b""",
            (brand_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown brand {brand_id}")
        from_business, workspace_id, environment = row
        target = conn.execute(
            "SELECT workspace_id FROM business WHERE id = %s", (to_business_id,)
        ).fetchone()
        if target is None or target[0] != workspace_id:
            raise ValueError("target business must exist in the same workspace")
        if from_business == to_business_id:
            raise ValueError("brand already belongs to that business")
        conn.execute("UPDATE brand SET business_id = %s WHERE id = %s", (to_business_id, brand_id))
        move = conn.execute(
            """INSERT INTO brand_move (brand_id, from_business_id, to_business_id, moved_by, reason)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (brand_id, from_business, to_business_id, actor, reason),
        ).fetchone()
        assert move is not None  # noqa: S101
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'brand.move', %s, %s)""",
            (
                environment,
                actor,
                str(brand_id),
                Jsonb({"from": str(from_business), "to": str(to_business_id), "reason": reason}),
            ),
        )
        return int(move[0])
