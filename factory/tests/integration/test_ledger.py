"""Reservation ledger and controls (ADR 0006/0007): G-01, G-02, G-04, G-07, G-08, G-09."""

from __future__ import annotations

import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from idea_factory.ops.controls import Mode, current_mode, emergency_stop, set_mode
from idea_factory.ops.ledger import (
    BudgetExceeded,
    ControlsNotRunning,
    InvalidState,
    arm,
    mark_uncertain,
    release,
    reserve,
    settle,
    sweep_stale_reservations,
)
from tests.integration.helpers import ENV, budget_totals, make_budget, setup_env, spec

pytestmark = pytest.mark.integration


def test_reserve_arm_settle_moves_money_from_reserved_to_settled(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00")
    r = reserve(conn, spec([b], "0.30"))
    assert budget_totals(conn, b) == (Decimal("1.00"), Decimal("0.30"), Decimal("0"))
    assert arm(conn, r.operation_id)
    settle(conn, r.operation_id, Decimal("0.12"), succeeded=True)
    assert budget_totals(conn, b) == (Decimal("1.00"), Decimal("0"), Decimal("0.12"))


def test_reservation_refused_when_budget_insufficient(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "0.10")
    with pytest.raises(BudgetExceeded):
        reserve(conn, spec([b], "0.11"))
    assert budget_totals(conn, b)[1] == 0


def test_all_budgets_checked_and_locked_together(conn: psycopg.Connection) -> None:
    setup_env(conn)
    month = make_budget(conn, "10.00")
    day = make_budget(conn, "0.50", kind="global_day")
    reserve(conn, spec([month, day], "0.40"))
    with pytest.raises(BudgetExceeded) as exc:
        reserve(conn, spec([day, month], "0.20"))
    assert exc.value.budget_id == day
    assert budget_totals(conn, month)[1] == Decimal("0.40")  # nothing partially reserved


def test_budget_category_mismatch_rejected(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00", category="image_generation")
    with pytest.raises(Exception, match="image_generation"):
        reserve(conn, spec([b], "0.10", category="metered_api"))


def test_overrun_recorded_not_blocking(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00")
    r = reserve(conn, spec([b], "0.10"))
    arm(conn, r.operation_id)
    settle(conn, r.operation_id, Decimal("0.15"), succeeded=True)
    row = conn.execute("SELECT settled_usd, overrun_usd FROM budget WHERE id = %s", (b,)).fetchone()
    assert row == (Decimal("0.10"), Decimal("0.05"))


def test_subscription_operation_reserves_nothing_but_obeys_controls(
    conn: psycopg.Connection,
) -> None:
    setup_env(conn)
    r = reserve(conn, spec([], "0", category="subscription_usage"))
    set_mode(conn, ENV, Mode.PAUSED, actor="stephan", reason="test")
    assert not arm(conn, r.operation_id)


# G-07
def test_uncertain_operation_stays_counted_until_reconciled(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00")
    r = reserve(conn, spec([b], "0.40"))
    arm(conn, r.operation_id)
    mark_uncertain(conn, r.operation_id, "worker died after arming")
    assert budget_totals(conn, b)[1] == Decimal("0.40")
    with pytest.raises(BudgetExceeded):
        reserve(conn, spec([b], "0.61"))
    settle(conn, r.operation_id, Decimal("0.25"), succeeded=True, detail="reconciled")
    assert budget_totals(conn, b)[1:] == (Decimal("0"), Decimal("0.25"))


def test_settle_requires_armed_or_uncertain(conn: psycopg.Connection) -> None:
    setup_env(conn)
    r = reserve(conn, spec([], "0", category="subscription_usage"))
    with pytest.raises(InvalidState):
        settle(conn, r.operation_id, Decimal("0"), succeeded=True)


# G-09
@pytest.mark.parametrize("mode", [Mode.PAUSED, Mode.STOPPED, Mode.EMERGENCY])
def test_non_running_modes_block_reserve_and_arm(conn: psycopg.Connection, mode: Mode) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00")
    pending = reserve(conn, spec([b], "0.10"))
    change = set_mode(conn, ENV, mode, actor="stephan", reason="test")
    assert change.epoch == 1
    assert not arm(conn, pending.operation_id)
    assert budget_totals(conn, b)[1] == 0  # released
    with pytest.raises(ControlsNotRunning):
        reserve(conn, spec([b], "0.10"))
    set_mode(conn, ENV, Mode.RUNNING, actor="stephan", reason="resume")
    assert current_mode(conn, ENV) == (Mode.RUNNING, 1)
    assert arm(conn, reserve(conn, spec([b], "0.10")).operation_id)


def test_reservation_from_before_a_stop_cannot_arm_after_resume(conn: psycopg.Connection) -> None:
    setup_env(conn)
    r = reserve(conn, spec([], "0", category="subscription_usage"))
    set_mode(conn, ENV, Mode.STOPPED, actor="stephan", reason="test")
    set_mode(conn, ENV, Mode.RUNNING, actor="stephan", reason="resume")
    assert not arm(conn, r.operation_id)  # epoch changed


def test_stop_report_lists_operations_already_armed(conn: psycopg.Connection) -> None:
    setup_env(conn)
    r = reserve(conn, spec([], "0", category="subscription_usage"))
    arm(conn, r.operation_id)
    change = emergency_stop(conn, ENV, actor="stephan", reason="test")
    assert change.armed_at_commit == (r.operation_id,)
    logged = conn.execute("SELECT armed_at_commit FROM control_event").fetchone()
    assert logged is not None
    assert logged[0] == [r.operation_id]


# G-04
def test_swept_reservation_can_never_be_armed(conn: psycopg.Connection) -> None:
    setup_env(conn)
    b = make_budget(conn, "1.00")
    r = reserve(conn, spec([b], "0.20"))
    assert sweep_stale_reservations(conn, ENV, timedelta(seconds=-1)) == 1
    assert not arm(conn, r.operation_id)
    assert budget_totals(conn, b)[1] == 0
    assert not release(conn, r.operation_id, "late")


def test_sweeper_racing_late_arms(db_url: str) -> None:
    """Concurrent sweeper and arms: each operation is either armed or swept, never both."""
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "100.00")
        ops = [reserve(c, spec([b], "0.01")).operation_id for _ in range(200)]
    armed: list[UUID] = []
    lock = threading.Lock()

    def arm_all(chunk: list[UUID]) -> None:
        with psycopg.connect(db_url, autocommit=True) as c:
            for op in chunk:
                if arm(c, op):
                    with lock:
                        armed.append(op)

    def sweep() -> None:
        with psycopg.connect(db_url, autocommit=True) as c:
            for _ in range(20):
                sweep_stale_reservations(c, ENV, timedelta(seconds=-1))

    with ThreadPoolExecutor(5) as pool:
        futures = [pool.submit(arm_all, ops[i::4]) for i in range(4)] + [pool.submit(sweep)]
        for f in futures:
            f.result()
    with psycopg.connect(db_url, autocommit=True) as c:
        states = dict(
            c.execute("SELECT id, state FROM external_operation").fetchall()  # type: ignore[arg-type]
        )
        for op in ops:
            assert states[op] == ("armed" if op in armed else "cancelled")
        reserved = budget_totals(c, b)[1]
        assert reserved == Decimal("0.01") * len(armed)


# G-01
def test_concurrent_reservations_never_exceed_limit(db_url: str) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "1.00")
    rng = random.Random(1)  # noqa: S311 (test data)
    amounts = [Decimal(rng.choice(["0.01", "0.02", "0.03", "0.05", "0.07"])) for _ in range(500)]
    accepted: list[Decimal] = []
    lock = threading.Lock()

    def worker(chunk: list[Decimal]) -> None:
        with psycopg.connect(db_url, autocommit=True) as c:
            for amount in chunk:
                try:
                    reserve(c, spec([b], str(amount)))
                except BudgetExceeded:
                    continue
                with lock:
                    accepted.append(amount)

    with ThreadPoolExecutor(50) as pool:
        list(pool.map(worker, [amounts[i::50] for i in range(50)]))
    with psycopg.connect(db_url, autocommit=True) as c:
        limit, reserved, settled = budget_totals(c, b)
        assert reserved + settled <= limit
        assert reserved == sum(accepted)
        assert limit - reserved < Decimal("0.07") or len(accepted) == 500


# G-01 (property-based): random sequences on one budget keep the invariant
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["reserve", "arm", "settle", "uncertain", "release", "sweep"]),
            st.integers(min_value=0, max_value=40),
            st.integers(min_value=0, max_value=50),
        ),
        max_size=40,
    )
)
def test_property_reserved_plus_settled_within_limit(
    conn: psycopg.Connection, actions: list[tuple[str, int, int]]
) -> None:
    conn.execute("DELETE FROM operation_budget; DELETE FROM external_operation; DELETE FROM budget")
    setup_env(conn)
    b = make_budget(conn, "0.50")
    ops: list[UUID] = []
    for action, cents, pick in actions:
        op = ops[pick % len(ops)] if ops else None
        try:
            if action == "reserve":
                ops.append(reserve(conn, spec([b], str(Decimal(cents) / 100))).operation_id)
            elif op and action == "arm":
                arm(conn, op)
            elif op and action == "settle":
                # actual never above the estimate here, so no overrun is expected
                est = conn.execute(
                    "SELECT reservation_usd FROM external_operation WHERE id = %s", (op,)
                ).fetchone()
                assert est is not None
                settle(conn, op, est[0] * Decimal(pick % 3) / 2, succeeded=True)
            elif op and action == "uncertain":
                mark_uncertain(conn, op, "test")
            elif op and action == "release":
                release(conn, op, "test")
            elif action == "sweep":
                sweep_stale_reservations(conn, ENV, timedelta(seconds=-1))
        except (BudgetExceeded, InvalidState):
            pass
        limit, reserved, settled = budget_totals(conn, b)
        assert reserved + settled <= limit
        expected = conn.execute(
            """SELECT COALESCE(sum(reservation_usd), 0) FROM external_operation
               WHERE state IN ('reserved', 'armed', 'uncertain')"""
        ).fetchone()
        assert expected is not None
        assert reserved == expected[0]


# G-02
def test_no_arm_after_emergency_stop_commits(db_url: str) -> None:
    """Stop injected at random points while workers reserve and arm (repeated trials)."""
    trials = int(os.environ.get("FACTORY_STOP_TRIALS", "25"))  # nightly: 1000
    for trial in range(trials):
        _stop_trial(db_url, trial)


def _stop_trial(db_url: str, trial: int) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE control_state SET mode = 'running'")
        setup_env(c)
        b = make_budget(c, "1000.00")
    stop_done = threading.Event()
    stop_info: dict[str, set[UUID]] = {}
    violations: list[UUID] = []

    def worker() -> None:
        with psycopg.connect(db_url, autocommit=True) as c:
            for _ in range(30):
                try:
                    r = reserve(c, spec([b], "0.01"))
                except ControlsNotRunning:
                    return
                stopped_before = stop_done.is_set()
                if arm(c, r.operation_id) and stopped_before:
                    violations.append(r.operation_id)

    def stopper() -> None:
        time.sleep(random.uniform(0, 0.05))  # noqa: S311 (timing jitter, not security)
        with psycopg.connect(db_url, autocommit=True) as c:
            change = emergency_stop(c, ENV, actor="test", reason=f"trial {trial}")
            stop_info["armed"] = set(change.armed_at_commit)
        stop_done.set()

    threads = [threading.Thread(target=worker) for _ in range(12)]
    threads.append(threading.Thread(target=stopper))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert violations == []
    with psycopg.connect(db_url, autocommit=True) as c:
        armed_now = {
            r[0] for r in c.execute("SELECT id FROM external_operation WHERE state = 'armed'")
        }
        # Every armed operation was armed before the stop committed and is in the report.
        assert armed_now <= stop_info["armed"]
        c.execute("UPDATE external_operation SET state = 'cancelled' WHERE state <> 'cancelled'")


# G-08
def test_emergency_stop_commits_quickly_under_load(db_url: str) -> None:
    """p99 of stop latency while 80 workers reserve and arm continuously.

    The register target is 200 workers; the local and CI databases allow 100
    connections, so this runs 80 (see known-limitations.md).
    """
    workers, trials = 80, 20
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "100000.00")
    latencies: list[float] = []
    stop_flag = threading.Event()
    go = threading.Event()

    def worker() -> None:
        with psycopg.connect(db_url, autocommit=True) as c:
            go.wait()
            while not stop_flag.is_set():
                try:
                    r = reserve(c, spec([b], "0.001"))
                    arm(c, r.operation_id)
                except ControlsNotRunning:
                    time.sleep(0.001)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for t in threads:
        t.start()
    go.set()
    try:
        with psycopg.connect(db_url, autocommit=True) as c:
            for _ in range(trials):
                time.sleep(0.1)
                start = time.perf_counter()
                emergency_stop(c, ENV, actor="test", reason="latency")
                latencies.append(time.perf_counter() - start)
                set_mode(c, ENV, Mode.RUNNING, actor="test", reason="resume")
    finally:
        stop_flag.set()
        for t in threads:
            t.join()
    latencies.sort()
    p99 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.99))]
    print(f"emergency stop latency p50={latencies[len(latencies) // 2]:.4f}s p99={p99:.4f}s")
    assert p99 < 1.0
