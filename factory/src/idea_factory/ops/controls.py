"""Operating controls: pause, stop, emergency stop, resume (ADR 0006).

Changing the mode takes a row lock on control_state that conflicts with the FOR SHARE
locks held by reserve and arm, so after a change commits no new operation can be armed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

CONTROL_CHANNEL = "factory_control"


class Mode(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"  # running steps finish; no new external calls
    STOPPED = "stopped"  # also cancels workflows at their next step boundary
    EMERGENCY = "emergency"  # stop plus abort in-flight requests


@dataclass(frozen=True)
class ControlChange:
    environment: str
    from_mode: Mode
    to_mode: Mode
    epoch: int
    armed_at_commit: tuple[UUID, ...]  # operations that may still be sent (stop report)


def ensure_control_row(conn: psycopg.Connection, environment: str) -> None:
    conn.execute(
        "INSERT INTO control_state (environment) VALUES (%s) ON CONFLICT DO NOTHING",
        (environment,),
    )


def current_mode(conn: psycopg.Connection, environment: str) -> tuple[Mode, int]:
    row = conn.execute(
        "SELECT mode, epoch FROM control_state WHERE environment = %s", (environment,)
    ).fetchone()
    if row is None:
        raise RuntimeError(f"no control_state row for {environment}")
    return Mode(row[0]), int(row[1])


def set_mode(
    conn: psycopg.Connection, environment: str, mode: Mode, *, actor: str, reason: str
) -> ControlChange:
    """Change the operating mode. Every change except resume increments the epoch."""
    if not actor or not reason:
        raise ValueError("actor and reason are required")
    with conn.transaction():
        before = conn.execute(
            "SELECT mode FROM control_state WHERE environment = %s FOR UPDATE", (environment,)
        ).fetchone()
        if before is None:
            raise RuntimeError(f"no control_state row for {environment}")
        bump = 0 if mode is Mode.RUNNING else 1
        row = conn.execute(
            """UPDATE control_state
               SET mode = %s, epoch = epoch + %s, changed_by = %s, reason = %s, changed_at = now()
               WHERE environment = %s RETURNING epoch""",
            (mode.value, bump, actor, reason, environment),
        ).fetchone()
        assert row is not None  # noqa: S101
        armed = tuple(
            r[0]
            for r in conn.execute(
                "SELECT id FROM external_operation WHERE environment = %s AND state = 'armed'",
                (environment,),
            )
        )
        conn.execute(
            """INSERT INTO control_event
                 (environment, from_mode, to_mode, epoch, actor, reason, armed_at_commit)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (environment, before[0], mode.value, row[0], actor, reason, list(armed)),
        )
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'control.set_mode', %s, %s)""",
            (
                environment,
                actor,
                mode.value,
                Jsonb({"from": before[0], "reason": reason, "armed": [str(a) for a in armed]}),
            ),
        )
        conn.execute("SELECT pg_notify(%s, %s)", (CONTROL_CHANNEL, f"{environment}:{mode.value}"))
    return ControlChange(environment, Mode(before[0]), mode, int(row[0]), armed)


def emergency_stop(
    conn: psycopg.Connection, environment: str, *, actor: str, reason: str
) -> ControlChange:
    return set_mode(conn, environment, Mode.EMERGENCY, actor=actor, reason=reason)
