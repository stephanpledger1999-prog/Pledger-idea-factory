from __future__ import annotations

import uuid
from decimal import Decimal

import psycopg

from idea_factory.ops.controls import ensure_control_row
from idea_factory.ops.ledger import OperationSpec

ENV = "development"


def setup_env(conn: psycopg.Connection) -> None:
    ensure_control_row(conn, ENV)


def make_budget(
    conn: psycopg.Connection,
    limit: str,
    *,
    key: str | None = None,
    category: str | None = "metered_api",
    kind: str = "global_month",
) -> int:
    row = conn.execute(
        """INSERT INTO budget (environment, scope_kind, scope_key, category, limit_usd)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (ENV, kind, key or uuid.uuid4().hex, category, Decimal(limit)),
    ).fetchone()
    assert row is not None
    return int(row[0])


def spec(budget_ids: list[int], estimate: str, category: str = "metered_api") -> OperationSpec:
    return OperationSpec(
        environment=ENV,
        backend="mock",
        category=category,
        workflow="test",
        estimate_usd=Decimal(estimate),
        budget_ids=budget_ids,
        idempotency_key=uuid.uuid4().hex,
    )


def budget_totals(conn: psycopg.Connection, budget_id: int) -> tuple[Decimal, Decimal, Decimal]:
    row = conn.execute(
        "SELECT limit_usd, reserved_usd, settled_usd FROM budget WHERE id = %s", (budget_id,)
    ).fetchone()
    assert row is not None
    return row[0], row[1], row[2]


def make_business(conn: psycopg.Connection, name: str = "pledger") -> uuid.UUID:
    """A workspace plus one operating business; returns the business id."""
    row = conn.execute(
        "INSERT INTO workspace (name, environment) VALUES (%s, %s) RETURNING id",
        (f"ws-{uuid.uuid4().hex[:6]}", ENV),
    ).fetchone()
    assert row is not None
    biz = conn.execute(
        "INSERT INTO business (workspace_id, name, kind) VALUES (%s, %s, 'operating') RETURNING id",
        (row[0], name),
    ).fetchone()
    assert biz is not None
    return biz[0]  # type: ignore[no-any-return]
