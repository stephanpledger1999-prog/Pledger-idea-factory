"""Run liveness and failure reasons (migration 0017).

A run's worker touches `generation_run.heartbeat_at` every HEARTBEAT_S while it works on
the run. A run still marked running whose heartbeat stopped for longer than STALE_AFTER
was abandoned: its worker crashed, was killed, or the app restarted and forgot the job.
`api/jobs.py reconcile_abandoned_runs` settles such runs (partial when they kept outputs,
otherwise stopped), so nothing stays "Running" for hours (run 66329edd, 2026-12-10).

`failure_reason` turns a run's summary into one sentence for a person.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg

HEARTBEAT_S = 30.0
STALE_AFTER = timedelta(minutes=3)

SLICE_REASONS = {
    "evaluation_failed": "the output check (exclusion/quality evaluation) call failed",
    "evaluation_uncertain": "the output check call ended with an unknown outcome",
    "evaluation_deferred": "the output check call was deferred by a usage limit",
    "briefs_failed": "the art brief call failed",
    "briefs_deferred": "the art brief call was deferred by a usage limit",
    "call_limit": "the run's call limit was reached",
    "stopped_by_controls": "the factory was paused or stopped",
    "deferred": "a usage limit deferred the call",
    "uncertain": "a call ended with an unknown outcome",
    "not_reserved": "the call could not be reserved (budget or controls)",
}


class Heartbeat:
    """Touches the run's heartbeat on its own connection until stopped."""

    def __init__(self, conn: psycopg.Connection, run_id: UUID, every_s: float = HEARTBEAT_S):
        info = conn.info
        self._conninfo = info.dsn
        self._password = info.password
        self._run_id = run_id
        self._every = every_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"heartbeat-{run_id}", daemon=True)

    def __enter__(self) -> Heartbeat:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(10)

    def _loop(self) -> None:
        conn: psycopg.Connection | None = None
        while not self._stop.is_set():
            try:
                if conn is None or conn.closed:
                    conn = psycopg.connect(
                        self._conninfo, password=self._password, autocommit=True, connect_timeout=10
                    )
                conn.execute(
                    "UPDATE generation_run SET heartbeat_at = now() "
                    "WHERE id = %s AND status = 'running'",
                    (self._run_id,),
                )
            except psycopg.Error:
                if conn is not None:
                    conn.close()
                conn = None  # try again next beat; a missed beat only ages the heartbeat
            self._stop.wait(self._every)
        if conn is not None:
            conn.close()


def call_errors(
    conn: psycopg.Connection, environment: str, key_prefix: str, since: datetime | None
) -> list[str]:
    """Distinct details of this run's failed calls (same job, since the run started)."""
    if since is None:
        return []
    rows = conn.execute(
        """SELECT detail FROM external_operation
           WHERE environment = %s AND created_at >= %s AND idempotency_key LIKE %s
             AND state IN ('failed', 'uncertain') AND detail IS NOT NULL
           ORDER BY created_at""",
        (environment, since, key_prefix.replace("%", r"\%").replace("_", r"\_") + "%"),
    ).fetchall()
    out: list[str] = []
    for (d,) in rows:
        d = str(d)[:300]
        if d not in out:
            out.append(d)
    return out[:3]


def failure_reason(status: str, summary: dict[str, Any], errors: list[str]) -> str | None:
    """One sentence on why a run did not finish completely; None when it did."""
    if status == "done":
        return None
    parts: list[str] = []
    for s in summary.get("slices", []):
        st = str(s.get("status", ""))
        if st in ("", "done"):
            continue
        what = SLICE_REASONS.get(st, st.replace("_", " "))
        parts.append(f"{s.get('output_type', 'output')}: {what}")
    if summary.get("stopped"):
        parts.append(f"stopped: {summary['stopped']}")
    if summary.get("error"):
        parts.append(f"error: {summary['error']}")
    made = summary.get("made_total")
    asked = summary.get("asked_total")
    head = {
        "failed": "Made nothing",
        "partial": f"Made {made} of {asked}" if made is not None else "Made only part",
        "stopped": "Stopped before making anything",
        "blocked": "Blocked before starting",
    }.get(status, status.capitalize())
    text = head + (" (" + "; ".join(parts) + ")" if parts else "") + "."
    if errors:
        text += " Provider said: " + " | ".join(errors)
    return text[:1500]
