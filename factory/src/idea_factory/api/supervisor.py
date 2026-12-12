"""The app's background supervisor: settles abandoned runs and dispatches due schedules.

Before this, nothing called `run-due`: a schedule could be authorized and due while the
Command Center showed RUNNING and the worker stayed idle (2026-12-10). The supervisor runs
in the app process (started by `python -m idea_factory.api`, never by tests' create_app)
and, every `scheduler.interval_s` seconds (default 60):

1. settles runs whose worker is gone (jobs.reconcile_abandoned_runs), so no run stays
   "Running" for hours;
2. when the factory is RUNNING and nothing is running, starts the oldest generation run
   that is waiting in line (a run someone started while another job was busy; see
   generation._start_job). Checks again a few seconds after any job ends, so a waiting
   run follows the one before it without a minute's gap;
3. otherwise, when the factory is RUNNING, no job is running, `scheduler.enabled` is not false and
   something is due (generation.schedule), starts one `run-due` job through the same
   JobRunner as the Start buttons: one job at a time, cancellable, gated by the usage
   gates and stop controls. A paused, stopped or emergency-stopped factory starts nothing;
   the schedule stays due until it is resumed.
"""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from fastapi import APIRouter
from pydantic import BaseModel

from idea_factory.api.jobs import (
    JOBS,
    JobError,
    JobRunner,
    active_operations,
    command_args,
    reconcile_abandoned_passes,
    reconcile_abandoned_runs,
    run_what,
)
from idea_factory.api.models import JobRequest
from idea_factory.generation.schedule import anything_due
from idea_factory.ops.controls import Mode, current_mode
from idea_factory.ops.environment import current_environment
from idea_factory.ops.usage_gate import claude_paused

router = APIRouter(prefix="/api")
DEFAULT_INTERVAL_S = 60


class SchedulerState(BaseModel):
    running: bool
    enabled: bool
    interval_s: int
    last_check_at: datetime | None
    last_result: str
    last_started_job: str | None
    last_started_at: datetime | None
    settled_runs: list[str]


def _setting(conn: psycopg.Connection, env: str, key: str, default: Any) -> Any:
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s", (env, key)
    ).fetchone()
    return default if row is None else row[0]


class Supervisor:
    def __init__(self, jobs: JobRunner, database_url: str) -> None:
        self.jobs = jobs
        self.url = database_url
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.state = SchedulerState(
            running=False,
            enabled=True,
            interval_s=DEFAULT_INTERVAL_S,
            last_check_at=None,
            last_result="not checked yet",
            last_started_job=None,
            last_started_at=None,
            settled_runs=[],
        )

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="supervisor", daemon=True)
        self.jobs.on_end(self.wake)
        self.state.running = True
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self.state.running = False

    def wake(self) -> None:
        """Check soon (a job ended: a waiting run may start)."""
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - keep supervising; show the problem
                self.state.last_result = f"check failed: {exc}"[:300]
            self._wake.wait(max(10, self.state.interval_s))
            if self._wake.is_set() and not self._stop.is_set():
                self._wake.clear()
                self._stop.wait(3)  # let the ended job's process settle its calls

    def tick(self) -> str:
        """One check. Returns (and records) what it did."""
        env = current_environment()
        with psycopg.connect(self.url, autocommit=True, connect_timeout=10) as conn:
            self.state.interval_s = int(
                _setting(conn, env, "scheduler.interval_s", DEFAULT_INTERVAL_S)
            )
            self.state.enabled = _setting(conn, env, "scheduler.enabled", True) is not False
            settled = reconcile_abandoned_runs(conn, env, self.jobs.live_ids(), self.url)
            reconcile_abandoned_passes(conn, self.jobs.live_ids())
            if settled:
                self.state.settled_runs = (settled + self.state.settled_runs)[:20]
            result = self._dispatch(conn, env)
        self.state.last_check_at = datetime.now(UTC)
        if settled:
            result = f"settled {len(settled)} abandoned run(s); {result}"
        self.state.last_result = result
        return result

    def _dispatch(self, conn: psycopg.Connection, env: str) -> str:
        # Runs someone started by hand while another job ran are dispatched even with the
        # scheduler switched off: the person asked for them, the scheduler only times them.
        mode = current_mode(conn, env)[0]
        if mode is not Mode.RUNNING:
            return f"factory is {mode.value}: nothing started"
        busy = self.jobs.busy_reason()
        if busy:
            return f"{busy}: checking again later"
        in_flight = active_operations(conn, env)
        if in_flight:
            # A run started by hand (or elsewhere) is calling a model: wait for it, as the
            # Start buttons do, so the subscription never gets overlapping calls.
            return f"{in_flight} AI call(s) in flight elsewhere: checking again later"
        paused = claude_paused(conn, env)
        if paused:
            # Every run starts with Claude: starting one now would only fail.
            return f"{paused}: checking again later"
        row = conn.execute(
            "SELECT value FROM setting WHERE environment = %s AND key = 'slice.business_id'",
            (env,),
        ).fetchone()
        if row is None:
            return "factory not set up"
        waiting = self._start_waiting_run(conn, UUID(str(row[0])))
        if waiting:
            return waiting
        if not self.state.enabled:
            return "scheduler switched off (setting scheduler.enabled)"
        due = anything_due(conn, UUID(str(row[0])))
        if not due:
            return "nothing due"
        assets = _asset_root(conn, env)
        try:
            job = self.jobs.start(
                "run_due", len(due), "scheduler", ["run-due", "--by=scheduler", "--assets", assets]
            )
        except JobError as exc:
            return f"due ({', '.join(due)}) but not started: {exc}"
        self.state.last_started_job = job.id
        self.state.last_started_at = job.started_at
        return f"started job {job.id} for {', '.join(due)}"

    def _start_waiting_run(self, conn: psycopg.Connection, business: UUID) -> str | None:
        """Start the oldest run waiting in line, if any. Returns what happened."""
        row = conn.execute(
            """SELECT id, config, action,
                      coalesce(summary -> 'waiting' ->> 'by', requested_by) FROM generation_run
               WHERE business_id = %s AND status IN ('queued', 'partial', 'stopped')
                 AND summary ? 'waiting'
               ORDER BY summary -> 'waiting' ->> 'since', created_at LIMIT 1""",
            (business,),
        ).fetchone()
        if row is None:
            return None
        run_id, cfg, action, actor = UUID(str(row[0])), dict(row[1]), row[2], str(row[3])
        quantity = int(cfg.get("quantity", 1))
        req = JobRequest(actor=actor, kind="create_run", run_id=run_id, count=quantity)
        env = current_environment()
        what = run_what(list(cfg.get("output_types", [])), action)
        try:
            job = self.jobs.start(
                "create_run",
                quantity,
                actor,
                command_args(req, actor, Path(_asset_root(conn, env))),
                what,
            )
        except JobError as exc:
            return f"waiting run {run_id} not started: {exc}"
        conn.execute(
            "UPDATE generation_run SET summary = summary - 'waiting' WHERE id = %s", (run_id,)
        )
        self.state.last_started_job = job.id
        self.state.last_started_at = job.started_at
        return f"started the waiting {what} {run_id} (job {job.id})"


def _asset_root(conn: psycopg.Connection, env: str) -> str:
    configured = _setting(conn, env, "assets.root", None)
    if isinstance(configured, str) and configured.strip():
        return str(Path(configured).resolve())
    return str(Path(os.environ.get("FACTORY_ASSET_ROOT", "assets")).resolve())


SUPERVISOR: Supervisor | None = None


def start_supervisor(database_url: str) -> Supervisor:
    global SUPERVISOR
    SUPERVISOR = Supervisor(JOBS, database_url)
    SUPERVISOR.start()
    return SUPERVISOR


@router.get("/scheduler")
def scheduler_state() -> SchedulerState:
    if SUPERVISOR is None:
        return SchedulerState(
            running=False,
            enabled=False,
            interval_s=0,
            last_check_at=None,
            last_result="the scheduler runs only in the app (python -m idea_factory.api)",
            last_started_job=None,
            last_started_at=None,
            settled_runs=[],
        )
    return SUPERVISOR.state
