"""DBOS spike: crash recovery and controls for dispatch (G-05, G-06, G-09).

Each scenario runs a worker process that is killed at a named point, then a second
process that launches DBOS, which recovers the workflow, and checks the database.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from idea_factory.ops.controls import Mode, set_mode
from tests.integration.helpers import ENV, budget_totals, make_budget, setup_env

pytestmark = pytest.mark.integration
WORKER = Path(__file__).parent.parent / "fixtures" / "dbos_worker.py"


def run_worker(  # type: ignore[no-untyped-def]
    db_url: str, mode: str, wid: str, fault: str, request: dict[str, object], **env: str
):
    return subprocess.run(  # noqa: S603
        [sys.executable, str(WORKER), mode, wid, fault, json.dumps(request)],
        env=os.environ | {"DATABASE_URL": db_url} | env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def request(budget: int) -> dict[str, object]:
    return {
        "environment": ENV,
        "backend": "mock",
        "category": "metered_api",
        "workflow": "spike",
        "estimate_usd": "0.05",
        "budget_ids": [budget],
        "idempotency_key": uuid.uuid4().hex,
        "payload": {"prompt": "hello"},
    }


def state(db_url: str) -> tuple[list[str], int]:
    with psycopg.connect(db_url, autocommit=True) as c:
        ops = [r[0] for r in c.execute("SELECT state FROM external_operation ORDER BY attempt")]
        calls = c.execute("SELECT count(*) FROM mock_provider_call").fetchone()
        return ops, int(calls[0]) if calls else 0


@pytest.mark.parametrize(
    ("fault", "expected_ops", "expected_calls"),
    [
        ("-", ["succeeded"], 1),
        # G-06: reserve transaction is exactly once across crashes
        ("after_reserve_before_commit", ["succeeded"], 1),
        ("after_reserve_committed", ["succeeded"], 1),
        # G-05: armed but maybe not sent -> uncertain, retried with a new reservation
        ("after_arm_before_send", ["uncertain", "succeeded"], 1),
        # G-05: sent but not settled -> uncertain; the duplicate is bounded and visible
        ("after_send_before_settle", ["uncertain", "succeeded"], 2),
        # G-05: settled -> never resent
        ("after_settle", ["succeeded"], 1),
    ],
)
def test_crash_recovery(
    db_url: str, fault: str, expected_ops: list[str], expected_calls: int
) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "1.00")
    wid = f"wf-{uuid.uuid4().hex}"
    first = run_worker(db_url, "start", wid, fault, request(b))
    if fault == "-":
        assert first.returncode == 0, first.stderr
        result = json.loads(first.stdout.strip().splitlines()[-1])
    else:
        assert first.returncode == 137, first.stderr
        second = run_worker(db_url, "recover", wid, "-", {})
        assert second.returncode == 0, second.stderr
        result = json.loads(second.stdout.strip().splitlines()[-1])
    assert result["status"] == "succeeded"
    ops, calls = state(db_url)
    assert ops == expected_ops
    assert calls == expected_calls
    with psycopg.connect(db_url, autocommit=True) as c:
        _, reserved, settled = budget_totals(c, b)
        # Uncertain operations stay counted at their full reservation (G-07).
        assert reserved == Decimal("0.05") * ops.count("uncertain")
        assert settled == Decimal("0.01")


# G-09
@pytest.mark.parametrize("mode", [Mode.PAUSED, Mode.STOPPED, Mode.EMERGENCY])
def test_controls_stop_workflow_before_any_call(db_url: str, mode: Mode) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "1.00")
        set_mode(c, ENV, mode, actor="stephan", reason="test")
    out = run_worker(db_url, "start", f"wf-{uuid.uuid4().hex}", "-", request(b))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1])["status"] == "stopped_by_controls"
    assert state(db_url) == ([], 0)


# G-11: the retry cap holds across recovery, and every attempt is a ledger row
def test_retry_cap_of_one_leaves_uncertain_without_retry(db_url: str) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "1.00")
    wid = f"wf-{uuid.uuid4().hex}"
    req = request(b) | {"max_attempts": 1}
    assert run_worker(db_url, "start", wid, "after_send_before_settle", req).returncode == 137
    second = run_worker(db_url, "recover", wid, "-", {})
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout.strip().splitlines()[-1])["status"] == "uncertain"
    assert state(db_url) == (["uncertain"], 1)


def test_deferred_provider_releases_nothing_charged(db_url: str) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        b = make_budget(c, "1.00")
    out = run_worker(db_url, "start", f"wf-{uuid.uuid4().hex}", "-", request(b), MOCK_MODE="defer")
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["status"] == "deferred"
    assert result["retry_after"] == "2026-12-09T18:00:00Z"
    with psycopg.connect(db_url, autocommit=True) as c:
        assert budget_totals(c, b)[1:] == (Decimal("0"), Decimal("0"))
        assert c.execute("SELECT state FROM external_operation").fetchall() == [("failed",)]
