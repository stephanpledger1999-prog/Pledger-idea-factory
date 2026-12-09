"""Budget reservation ledger: reserve, arm, settle, release, sweep (ADR 0006, ADR 0007).

Every external operation, paid or subscription-backed, goes through reserve and arm,
so pause, stop and emergency stop block all new external calls. Subscription-backed
operations reserve $0 against no money budget.

All functions take an open psycopg connection in autocommit mode and run their own
short transactions. Guarantees are verified by tests G-01, G-02, G-04, G-07, G-08.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import psycopg

from idea_factory.ops.controls import Mode


class LedgerError(RuntimeError):
    pass


class ControlsNotRunning(LedgerError):
    """Reservations are refused while paused, stopped or in emergency."""


class BudgetExceeded(LedgerError):
    def __init__(self, budget_id: int, available: Decimal, requested: Decimal) -> None:
        super().__init__(
            f"budget {budget_id}: requested {requested} but only {available} available"
        )
        self.budget_id, self.available, self.requested = budget_id, available, requested


class InvalidState(LedgerError):
    pass


@dataclass(frozen=True)
class OperationSpec:
    environment: str
    backend: str
    category: str  # spending_category name
    workflow: str
    estimate_usd: Decimal  # worst case (ADR 0007)
    budget_ids: Sequence[int]
    idempotency_key: str
    retry_of: UUID | None = None


@dataclass(frozen=True)
class Reservation:
    operation_id: UUID
    epoch: int


def reserve(conn: psycopg.Connection, spec: OperationSpec) -> Reservation:
    if spec.estimate_usd < 0:
        raise ValueError("estimate must not be negative")
    with conn.transaction():
        # Budget rows first (ascending id), control_state last: the FOR SHARE lock on
        # control_state is then held only for the few statements below, so an emergency
        # stop never waits behind a queue of reservers contending for a hot budget row
        # (found by test G-08; ADR 0006 updated).
        budgets = conn.execute(
            """SELECT id, environment, category, limit_usd, reserved_usd, settled_usd
               FROM budget WHERE id = ANY(%s) ORDER BY id FOR UPDATE""",
            (list(spec.budget_ids),),
        ).fetchall()
        if len(budgets) != len(set(spec.budget_ids)):
            raise LedgerError(f"unknown budget ids in {list(spec.budget_ids)}")
        for bid, env, category, limit_usd, reserved, settled in budgets:
            if env != spec.environment:
                raise LedgerError(f"budget {bid} belongs to {env}, not {spec.environment}")
            if category is not None and category != spec.category:
                raise LedgerError(f"budget {bid} is for {category}, not {spec.category}")
            available = limit_usd - reserved - settled
            if spec.estimate_usd > available:
                raise BudgetExceeded(bid, available, spec.estimate_usd)
        row = conn.execute(
            "SELECT mode, epoch FROM control_state WHERE environment = %s FOR SHARE",
            (spec.environment,),
        ).fetchone()
        if row is None:
            raise LedgerError(f"no control_state row for {spec.environment}")
        mode, epoch = row
        if mode != Mode.RUNNING:
            raise ControlsNotRunning(f"controls are {mode}")
        if budgets:
            conn.execute(
                "UPDATE budget SET reserved_usd = reserved_usd + %s WHERE id = ANY(%s)",
                (spec.estimate_usd, [b[0] for b in budgets]),
            )
        op = conn.execute(
            """INSERT INTO external_operation
                 (environment, backend, category, workflow, state, reservation_usd,
                  epoch_at_reserve, idempotency_key, retry_of, attempt)
               VALUES (%s, %s, %s, %s, 'reserved', %s, %s, %s, %s,
                       COALESCE((SELECT attempt + 1 FROM external_operation WHERE id = %s), 1))
               RETURNING id""",
            (
                spec.environment,
                spec.backend,
                spec.category,
                spec.workflow,
                spec.estimate_usd,
                epoch,
                spec.idempotency_key,
                spec.retry_of,
                spec.retry_of,
            ),
        ).fetchone()
        assert op is not None  # noqa: S101 (INSERT … RETURNING always returns a row)
        for b in budgets:
            conn.execute(
                "INSERT INTO operation_budget (operation_id, budget_id) VALUES (%s, %s)",
                (op[0], b[0]),
            )
        return Reservation(op[0], epoch)


def arm(conn: psycopg.Connection, operation_id: UUID) -> bool:
    """Commit to sending. Returns False (and releases the reservation) if controls changed.

    The caller sends the request only after this returns True.
    """
    with conn.transaction():
        op = _lock_operation(conn, operation_id)
        ctrl = conn.execute(
            "SELECT mode, epoch FROM control_state WHERE environment = %s FOR SHARE",
            (op["environment"],),
        ).fetchone()
        assert ctrl is not None  # noqa: S101
        if op["state"] != "reserved":
            return False  # swept, cancelled or already armed elsewhere: never send
        if ctrl[0] != Mode.RUNNING or ctrl[1] != op["epoch_at_reserve"]:
            _release(conn, operation_id, op["reservation_usd"], "cancelled", "controls changed")
            return False
        conn.execute(
            "UPDATE external_operation SET state = 'armed', armed_at = now() WHERE id = %s",
            (operation_id,),
        )
        return True


def settle(
    conn: psycopg.Connection,
    operation_id: UUID,
    actual_usd: Decimal,
    *,
    succeeded: bool,
    detail: str | None = None,
) -> None:
    """Record the outcome of an armed (or uncertain, when reconciling) operation."""
    if actual_usd < 0:
        raise ValueError("actual cost must not be negative")
    with conn.transaction():
        op = _lock_operation(conn, operation_id)
        if op["state"] not in ("armed", "uncertain"):
            raise InvalidState(f"cannot settle operation in state {op['state']}")
        reservation = Decimal(str(op["reservation_usd"]))
        within = min(actual_usd, reservation)
        overrun = actual_usd - within
        conn.execute(
            """UPDATE budget b SET reserved_usd = reserved_usd - %s,
                                   settled_usd = settled_usd + %s,
                                   overrun_usd = overrun_usd + %s
               FROM (SELECT budget_id FROM operation_budget WHERE operation_id = %s
                     ORDER BY budget_id) ob
               WHERE b.id = ob.budget_id""",
            (reservation, within, overrun, operation_id),
        )
        conn.execute(
            """UPDATE external_operation
               SET state = %s, actual_usd = %s, finished_at = now(), detail = %s
               WHERE id = %s""",
            ("succeeded" if succeeded else "failed", actual_usd, detail, operation_id),
        )


def mark_uncertain(conn: psycopg.Connection, operation_id: UUID, detail: str) -> None:
    """An armed operation whose outcome is unknown keeps its full reservation counted."""
    with conn.transaction():
        op = _lock_operation(conn, operation_id)
        if op["state"] != "armed":
            raise InvalidState(f"only armed operations can become uncertain, not {op['state']}")
        conn.execute(
            "UPDATE external_operation SET state = 'uncertain', detail = %s WHERE id = %s",
            (detail, operation_id),
        )


def release(conn: psycopg.Connection, operation_id: UUID, detail: str) -> bool:
    """Cancel a reserved (not yet armed) operation and free its reservation."""
    with conn.transaction():
        op = _lock_operation(conn, operation_id)
        if op["state"] != "reserved":
            return False
        _release(conn, operation_id, op["reservation_usd"], "cancelled", detail)
        return True


def sweep_stale_reservations(conn: psycopg.Connection, environment: str, ttl: timedelta) -> int:
    """Cancel reservations older than ttl that were never armed (G-04)."""
    swept = 0
    with conn.transaction():
        rows = conn.execute(
            """SELECT id, reservation_usd FROM external_operation
               WHERE environment = %s AND state = 'reserved' AND created_at < now() - %s
               ORDER BY id FOR UPDATE SKIP LOCKED""",
            (environment, ttl),
        ).fetchall()
        for op_id, amount in rows:
            _release(conn, op_id, amount, "cancelled", "reservation expired before arming")
            swept += 1
    return swept


def _lock_operation(conn: psycopg.Connection, operation_id: UUID) -> dict[str, object]:
    cur = conn.execute(
        """SELECT environment, state, reservation_usd, epoch_at_reserve
           FROM external_operation WHERE id = %s FOR UPDATE""",
        (operation_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise LedgerError(f"unknown operation {operation_id}")
    return dict(
        zip(("environment", "state", "reservation_usd", "epoch_at_reserve"), row, strict=True)
    )


def _release(
    conn: psycopg.Connection, operation_id: UUID, amount: object, state: str, detail: str
) -> None:
    conn.execute(
        """UPDATE budget b SET reserved_usd = reserved_usd - %s
           FROM (SELECT budget_id FROM operation_budget WHERE operation_id = %s
                 ORDER BY budget_id) ob
           WHERE b.id = ob.budget_id""",
        (amount, operation_id),
    )
    conn.execute(
        "UPDATE external_operation SET state = %s, detail = %s, finished_at = now() WHERE id = %s",
        (state, detail, operation_id),
    )
