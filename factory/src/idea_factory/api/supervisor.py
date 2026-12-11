"""The app's background supervisor: settles abandoned runs and dispatches due schedules.

Before this, nothing called `run-due`: a schedule could be authorized and due while the
Command Center showed RUNNING and the worker stayed idle (2026-12-10). The supervisor runs
in the app process (started by `python -m idea_factory.api`, never by tests' create_app)
and, every `scheduler.interval_s` seconds (default 60):

1. settles runs whose worker is gone (jobs.reconcile_abandoned_runs), so no run stays
   "Running" for hours;
2. when the factory is RUNNING, no job is running, `scheduler.enabled` is not false and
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
    reconcile_abandoned_passes,
    reconcile_abandoned_runs,
)
from idea_factory.generation.schedule import anything_due
from idea_factory.ops.controls import Mode, current_mode
from idea_factory.ops.environment import current_environment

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
        self.state.running = True
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.state.running = False

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - keep supervising; show the problem
                self.state.last_result = f"check failed: {exc}"[:300]
            self._stop.wait(max(10, self.state.interval_s))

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
        if not self.state.enabled:
            return "scheduler switched off (setting scheduler.enabled)"
        mode = current_mode(conn, env)[0]
        if mode is not Mode.RUNNING:
            return f"factory is {mode.value}: nothing started"
        if self.jobs.live_ids():
            return "a job is running: checking again later"
        busy = active_operations(conn, env)
        if busy:
            # A run started by hand (or elsewhere) is calling a model: wait for it, as the
            # Start buttons do, so the subscription never gets overlapping calls.
            return f"{busy} AI call(s) in flight elsewhere: checking again later"
        row = conn.execute(
            "SELECT value FROM setting WHERE environment = %s AND key = 'slice.business_id'",
            (env,),
        ).fetchone()
        if row is None:
            return "factory not set up"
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
