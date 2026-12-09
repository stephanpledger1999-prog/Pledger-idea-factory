"""Runs started from the command center.

A job is the existing command line (`generate` or `visualize`) started as a child process
on the machine running the app, so it uses the same sign-ins, gates, budgets and stop
controls as a run started by hand. Only one job runs at a time. Job records live in
memory: restarting the app forgets finished jobs (their ideas and assets stay in the
database).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import psycopg

from idea_factory.api.models import Job
from idea_factory.ops.ledger import InvalidState, mark_uncertain, release

FACTORY_DIR = Path(__file__).resolve().parents[3]
MAX_LOG_LINES = 200


class JobError(RuntimeError):
    pass


def active_operations(conn: psycopg.Connection, environment: str) -> int:
    """External calls reserved or in flight in the last 30 minutes, from any process."""
    row = conn.execute(
        """SELECT count(*) FROM external_operation WHERE environment = %s
           AND state IN ('reserved', 'armed') AND created_at > now() - interval '30 minutes'""",
        (environment,),
    ).fetchone()
    return int(row[0]) if row else 0


def reconcile_interrupted(
    conn: psycopg.Connection, environment: str, since: datetime, detail: str
) -> tuple[int, int]:
    """Settle the bookkeeping of a job that was killed or crashed mid-call.

    A reserved operation never reached the provider, so its reservation is released.
    An armed one may have reached it: it becomes uncertain (still counted, never
    retried) for a person to reconcile. Only operations created since the job started
    are touched; the app refuses to start a job while other operations are active.
    Returns (released, uncertain).
    """
    rows = conn.execute(
        """SELECT id, state FROM external_operation WHERE environment = %s
           AND state IN ('reserved', 'armed') AND created_at >= %s ORDER BY created_at""",
        (environment, since),
    ).fetchall()
    released = uncertain = 0
    for op_id, state in rows:
        if state == "reserved":
            released += int(release(conn, op_id, detail))
            continue
        try:
            mark_uncertain(conn, op_id, detail)
            uncertain += 1
        except InvalidState:
            pass  # settled by the worker after all
    return released, uncertain


def _reconcile_with_env(job_id: str, started_at: datetime) -> str:
    from idea_factory.ops.environment import current_environment

    url = os.environ.get("DATABASE_URL")
    if not url:
        return "DATABASE_URL not set; interrupted calls were not reconciled"
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        released, uncertain = reconcile_interrupted(
            conn,
            current_environment(),
            started_at - timedelta(seconds=5),
            f"interrupted: command center job {job_id} ended mid-call",
        )
    return f"reconciled interrupted calls: {released} released, {uncertain} marked uncertain"


@dataclass
class _Run:
    id: str
    kind: str
    count: int
    actor: str
    proc: subprocess.Popen[str]
    started_at: datetime
    log: deque[str] = field(default_factory=lambda: deque(maxlen=MAX_LOG_LINES))
    finished_at: datetime | None = None
    exit_code: int | None = None
    cancelled: bool = False
    done: threading.Event = field(default_factory=threading.Event)

    def view(self) -> Job:
        state: Literal["running", "finished", "failed", "cancelled"]
        if self.exit_code is None:
            state = "running"
        elif self.cancelled:
            state = "cancelled"
        else:
            state = "finished" if self.exit_code == 0 else "failed"
        return Job(
            id=self.id,
            kind=self.kind,
            count=self.count,
            actor=self.actor,
            state=state,
            started_at=self.started_at,
            finished_at=self.finished_at,
            exit_code=self.exit_code,
            log_tail=list(self.log)[-60:],
        )


class JobRunner:
    def __init__(
        self,
        command_prefix: list[str] | None = None,
        on_interrupted: Callable[[str, datetime], str] | None = None,
    ) -> None:
        self._prefix = command_prefix or [sys.executable, "-m", "idea_factory.cli"]
        # Called after a job is cancelled or fails, before it is reported as ended.
        self._on_interrupted = on_interrupted
        self._lock = threading.Lock()
        self._runs: dict[str, _Run] = {}

    def _command(self, kind: str, count: int, assets: Path) -> list[str]:
        if kind == "generate":
            return [*self._prefix, "generate", "--ideas", str(count)]
        if kind == "visualize":
            return [*self._prefix, "visualize", "--ideas", str(count), "--assets", str(assets)]
        raise JobError(f"unknown job kind {kind}")

    def start(self, kind: str, count: int, actor: str, assets: Path) -> Job:
        with self._lock:
            if any(r.exit_code is None for r in self._runs.values()):
                raise JobError("a job is already running; wait for it or cancel it")
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            proc = subprocess.Popen(  # noqa: S603 (fixed argument list, no shell)
                self._command(kind, count, assets),
                cwd=FACTORY_DIR,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            run = _Run(uuid.uuid4().hex[:12], kind, count, actor, proc, datetime.now(UTC))
            self._runs[run.id] = run
        threading.Thread(target=self._pump, args=(run,), daemon=True).start()
        return run.view()

    def _pump(self, run: _Run) -> None:
        assert run.proc.stdout is not None  # noqa: S101
        with run.proc.stdout:
            for line in run.proc.stdout:
                run.log.append(line.rstrip())
        code = run.proc.wait()
        if self._on_interrupted is not None and (run.cancelled or code != 0):
            try:
                run.log.append(f"[command center] {self._on_interrupted(run.id, run.started_at)}")
            except Exception as exc:  # noqa: BLE001 - report, never lose the job's end
                run.log.append(f"[command center] could not reconcile interrupted calls: {exc}")
        with self._lock:
            run.exit_code = code
            run.finished_at = datetime.now(UTC)
        run.done.set()

    def list(self) -> list[Job]:
        with self._lock:
            runs = sorted(self._runs.values(), key=lambda r: r.started_at, reverse=True)
            return [r.view() for r in runs[:20]]

    def cancel(self, job_id: str, reason: str) -> Job:
        with self._lock:
            run = self._runs.get(job_id)
            if run is None:
                raise JobError("no such job")
            if run.exit_code is None:
                run.cancelled = True
                run.log.append(f"[command center] {reason}")
                run.proc.terminate()
            return run.view()

    def cancel_all(self, reason: str) -> None:
        with self._lock:
            ids = [r.id for r in self._runs.values() if r.exit_code is None]
        for job_id in ids:
            self.cancel(job_id, reason)

    def wait(self, job_id: str, timeout: float) -> Job:
        run = self._runs[job_id]
        if not run.done.wait(timeout):
            raise JobError("job still running")
        return run.view()


JOBS = JobRunner(on_interrupted=_reconcile_with_env)
