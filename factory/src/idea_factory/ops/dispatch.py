"""Durable dispatch of one external call: reserve, arm, send, settle (ADR 0004, 0006, 0007).

Built on DBOS Transact (open-source library; no DBOS cloud service is used):
- `reserve` runs as a DBOS datasource transaction: its effect and DBOS's record of it
  commit together, so a recovered workflow never reserves twice (G-06).
- `call_provider` is a DBOS step (at-least-once). It reads its operation row first:
  succeeded -> return the stored result, never resend; armed -> the previous attempt may
  have sent: mark uncertain, keep the reservation counted; reserved -> arm, send, settle (G-05).
- Controls are checked at every step boundary; stop and emergency end the workflow (G-09).

Providers are plain callables `(payload) -> (result, actual_cost)`; real adapters plug in here.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS, SQLAlchemyDatasource
from psycopg.types.json import Jsonb
from sqlalchemy import text

from idea_factory.ops import ledger
from idea_factory.ops.controls import Mode, current_mode

Provider = Callable[[dict[str, Any]], tuple[dict[str, Any], Decimal]]

_providers: dict[str, Provider] = {}
_fault_hooks: dict[str, Callable[[], None]] = {}
_ds: SQLAlchemyDatasource | None = None


def register_provider(backend: str, provider: Provider) -> None:
    _providers[backend] = provider


def set_fault_hook(point: str, hook: Callable[[], None]) -> None:
    """Test-only: run `hook` at a named point (used to kill the process)."""
    _fault_hooks[point] = hook


def _fault(point: str) -> None:
    hook = _fault_hooks.get(point)
    if hook:
        hook()


def init_datasource(database_url: str) -> SQLAlchemyDatasource:
    global _ds
    url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    _ds = SQLAlchemyDatasource.create(url)
    return _ds


def _app_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


@dataclass(frozen=True)
class DispatchRequest:
    environment: str
    backend: str
    category: str
    workflow: str
    estimate_usd: str  # Decimal as string: workflow inputs are serialized
    budget_ids: list[int]
    idempotency_key: str
    payload: dict[str, Any]
    max_attempts: int = 2


def _reserve_tx(req: DispatchRequest, attempt_key: str, retry_of: str | None) -> str:
    assert _ds is not None  # noqa: S101
    session = _ds.sql_session()
    # Begin the DBOS-managed transaction first, so the ledger's own transaction blocks
    # become savepoints inside it instead of committing independently.
    session.execute(text("SELECT 1"))
    raw = session.connection().connection.driver_connection
    if not isinstance(raw, psycopg.Connection) or (
        raw.info.transaction_status is not psycopg.pq.TransactionStatus.INTRANS
    ):
        raise RuntimeError("reserve must run inside the DBOS datasource transaction")
    spec = ledger.OperationSpec(
        environment=req.environment,
        backend=req.backend,
        category=req.category,
        workflow=req.workflow,
        estimate_usd=Decimal(req.estimate_usd),
        budget_ids=req.budget_ids,
        idempotency_key=attempt_key,
        retry_of=UUID(retry_of) if retry_of else None,
    )
    reservation = ledger.reserve(raw, spec)  # runs as a savepoint inside the DBOS transaction
    _fault("after_reserve_before_commit")
    return str(reservation.operation_id)


@DBOS.step()
def controls_running(environment: str) -> bool:
    with psycopg.connect(_app_url(), autocommit=True) as conn:
        return current_mode(conn, environment)[0] is Mode.RUNNING


class ProviderDeferred(Exception):
    """The provider cannot take work now (for example a usage limit); nothing was charged."""

    def __init__(self, reason: str, retry_after: str | None = None) -> None:
        super().__init__(reason)
        self.retry_after = retry_after


class ProviderUncertain(Exception):
    """The call may have been charged (for example paid overage); keep it counted."""


@DBOS.step()
def call_provider(operation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return call_provider_impl(_app_url(), operation_id, payload)


def call_provider_impl(app_url: str, operation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Arm, send and settle one operation. Sends only after a committed arm (G-03)."""
    op = UUID(operation_id)
    with psycopg.connect(app_url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT state, backend, result FROM external_operation WHERE id = %s", (op,)
        ).fetchone()
        if row is None:
            raise ledger.LedgerError(f"unknown operation {op}")
        state, backend, stored = row
        if state == "succeeded":
            return {"status": "succeeded", "result": stored}
        if state == "armed":
            ledger.mark_uncertain(conn, op, "step recovered after arming; outcome unknown")
            return {"status": "uncertain"}
        if state != "reserved":
            return {"status": state}
        if not ledger.arm(conn, op):
            return {"status": "cancelled"}
        _fault("after_arm_before_send")
        provider = _providers[backend]
        try:
            result, cost = provider(payload)
        except ProviderDeferred as exc:
            ledger.settle(conn, op, Decimal(0), succeeded=False, detail=f"deferred: {exc}")
            return {"status": "deferred", "reason": str(exc), "retry_after": exc.retry_after}
        except ProviderUncertain as exc:
            ledger.mark_uncertain(conn, op, f"provider reported possible charge: {exc}")
            return {"status": "uncertain_no_retry", "reason": str(exc)}
        except Exception as exc:  # noqa: BLE001 (provider errors become failed operations)
            ledger.settle(conn, op, Decimal(0), succeeded=False, detail=f"provider error: {exc}")
            return {"status": "failed", "error": str(exc)}
        _fault("after_send_before_settle")
        with conn.transaction():
            conn.execute(
                "UPDATE external_operation SET result = %s WHERE id = %s", (Jsonb(result), op)
            )
            ledger.settle(conn, op, cost, succeeded=True)
        _fault("after_settle")
        return {"status": "succeeded", "result": result}


@DBOS.workflow()
def dispatch(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = DispatchRequest(**req_fields)
    reserve = _ds_transaction()
    retry_of: str | None = None
    outcome: dict[str, Any] = {"status": "not_started"}
    for attempt in range(1, req.max_attempts + 1):
        if not controls_running(req.environment):
            return {"status": "stopped_by_controls", "attempt": attempt}
        try:
            op_id = reserve(req, f"{req.idempotency_key}#{attempt}", retry_of)
        except (ledger.ControlsNotRunning, ledger.BudgetExceeded) as exc:
            return {"status": "not_reserved", "reason": str(exc), "attempt": attempt}
        _fault("after_reserve_committed")
        if not controls_running(req.environment):
            return {"status": "stopped_by_controls", "attempt": attempt}
        outcome = call_provider(op_id, req.payload) | {"operation_id": op_id, "attempt": attempt}
        if outcome["status"] != "uncertain":
            return outcome
        retry_of = op_id  # uncertain: a new operation with its own reservation
    return outcome


_reserve_registered: Callable[[DispatchRequest, str, str | None], str] | None = None


def _ds_transaction() -> Callable[[DispatchRequest, str, str | None], str]:
    global _reserve_registered
    if _reserve_registered is None:
        raise RuntimeError("call setup_dispatch(database_url) before DBOS.launch()")
    return _reserve_registered


def setup_dispatch(database_url: str) -> None:
    """Create the datasource and register the reserve transaction. Call before DBOS.launch()."""
    global _reserve_registered
    ds = init_datasource(database_url)
    _reserve_registered = ds.transaction(isolation_level="READ COMMITTED", name="reserve")(
        _reserve_tx
    )
