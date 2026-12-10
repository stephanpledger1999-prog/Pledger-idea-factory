"""Creative operating modes: each kind of creative work switched, limited and prioritized
on its own, so the factory can run art-only, ideas-only or anything in between (ADR 0018).

A limit of 0 means "no cap of its own" (the subscription usage gate and budgets still apply).
Counts use UTC days and ISO weeks. `schedule` is stored for later; scheduled and unattended
runs stay off until Stephan enables them, so nothing here starts work by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg

from idea_factory.generation.art import ART_MODES

KINDS = ("ideas", "artwork", "brand", "universe", "adaptation")


def default_modes() -> list[tuple[str, str]]:
    """(name, kind) for every mode `setup` creates."""
    return (
        [("ideas", "ideas")]
        + [(m, "artwork") for m in ART_MODES]
        + [("brand", "brand"), ("universe", "universe"), ("adaptation", "adaptation")]
    )


PRESETS: dict[str, set[str]] = {
    "all": set(KINDS),
    "art-only": {"artwork", "adaptation", "universe"},
    "ideas-only": {"ideas"},
    "brands-only": {"brand"},
}


@dataclass(frozen=True)
class Mode:
    name: str
    kind: str
    enabled: bool
    priority: int
    daily_limit: int
    weekly_limit: int
    schedule: str | None
    quality_min: Decimal | None
    settings: dict[str, Any]


@dataclass(frozen=True)
class Allowance:
    allowed: int  # how many more items may be made now
    reason: str


def seed(conn: psycopg.Connection, env: str, *, by: str) -> int:
    """Create missing modes, enabled, with no caps of their own. Existing rows are kept."""
    n = 0
    for name, kind in default_modes():
        cur = conn.execute(
            """INSERT INTO creative_mode (environment, name, kind, enabled, updated_by)
               VALUES (%s, %s, %s, true, %s) ON CONFLICT DO NOTHING""",
            (env, name, kind, by),
        )
        n += cur.rowcount
    return n


def get(conn: psycopg.Connection, env: str, name: str) -> Mode | None:
    row = conn.execute(
        """SELECT name, kind, enabled, priority, daily_limit, weekly_limit, schedule,
                  quality_min, settings
           FROM creative_mode WHERE environment = %s AND name = %s""",
        (env, name),
    ).fetchone()
    return None if row is None else Mode(*row)


def all_modes(conn: psycopg.Connection, env: str) -> list[Mode]:
    rows = conn.execute(
        """SELECT name, kind, enabled, priority, daily_limit, weekly_limit, schedule,
                  quality_min, settings
           FROM creative_mode WHERE environment = %s ORDER BY kind, priority DESC, name""",
        (env,),
    ).fetchall()
    return [Mode(*r) for r in rows]


def update(conn: psycopg.Connection, env: str, name: str, *, by: str, **fields: Any) -> None:
    allowed = {"enabled", "priority", "daily_limit", "weekly_limit", "schedule", "quality_min"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"cannot set {sorted(bad)}")
    if not fields:
        return
    sets = ", ".join(f"{k} = %s" for k in fields)
    cur = conn.execute(
        f"UPDATE creative_mode SET {sets}, updated_by = %s, updated_at = now() "  # noqa: S608
        "WHERE environment = %s AND name = %s",
        (*fields.values(), by, env, name),
    )
    if cur.rowcount == 0:
        raise ValueError(f"no mode {name!r}; run setup")


def apply_preset(conn: psycopg.Connection, env: str, preset: str, *, by: str) -> None:
    kinds = PRESETS[preset]
    conn.execute(
        """UPDATE creative_mode SET enabled = (kind = ANY(%s)), updated_by = %s,
               updated_at = now() WHERE environment = %s""",
        (list(kinds), by, env),
    )


_COUNTS = {
    "ideas": "SELECT count(*) FROM idea WHERE business_id = %s AND created_at >= %s",
    "artwork": "SELECT count(*) FROM artwork WHERE business_id = %s AND created_at >= %s"
    " AND mode = %s AND relation_to_parent IS DISTINCT FROM 'colorway'",
    "brand": "SELECT count(*) FROM brand WHERE business_id = %s AND created_at >= %s",
    "universe": "SELECT count(*) FROM universe WHERE business_id = %s AND created_at >= %s",
    # Product adaptations plus colour versions of artwork (ADR 0019).
    "adaptation": "SELECT (SELECT count(*) FROM product_adaptation WHERE business_id = %(b)s"
    " AND created_at >= %(t)s) + (SELECT count(*) FROM artwork WHERE business_id = %(b)s"
    " AND created_at >= %(t)s AND relation_to_parent = 'colorway')",
}


def _made_since(conn: psycopg.Connection, mode: Mode, business: UUID, since: str) -> int:
    start = conn.execute(f"SELECT {since}").fetchone()
    assert start is not None  # noqa: S101
    params: tuple[Any, ...] | dict[str, Any] = (business, start[0])
    if mode.kind == "artwork":
        params = (business, start[0], mode.name)
    elif mode.kind == "adaptation":
        params = {"b": business, "t": start[0]}
    row = conn.execute(_COUNTS[mode.kind], params).fetchone()
    return int(row[0]) if row else 0


DAY = "date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"
WEEK = "date_trunc('week', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"


def allowance(
    conn: psycopg.Connection, env: str, name: str, business: UUID, wanted: int
) -> Allowance:
    """How many of `wanted` items the mode allows now. A missing mode row allows all,
    so a database that predates modes keeps working until `setup` seeds them."""
    mode = get(conn, env, name)
    if mode is None:
        return Allowance(wanted, "mode not configured; no cap of its own")
    if not mode.enabled:
        return Allowance(0, f"mode {name!r} is switched off")
    room = wanted
    parts = []
    for limit, since, label in (
        (mode.daily_limit, DAY, "today"),
        (mode.weekly_limit, WEEK, "this week"),
    ):
        if limit:
            made = _made_since(conn, mode, business, since)
            room = min(room, max(0, limit - made))
            parts.append(f"{made}/{limit} {label}")
    reason = ", ".join(parts) if parts else "no cap of its own"
    return Allowance(room, reason)
