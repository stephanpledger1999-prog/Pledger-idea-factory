"""What is due for scheduled generation (presets with an authorized schedule, and project
autonomy). Shared by the `run-due` command and the app's scheduler (api/supervisor.py), so
both agree on what "due" means."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg

_INTERVAL = """CASE schedule WHEN 'hourly' THEN interval '1 hour'
                             WHEN 'daily' THEN interval '1 day' ELSE interval '7 days' END"""

DUE_PRESETS = f"""SELECT id, name, config, action FROM generation_preset
    WHERE business_id = %s AND schedule_enabled AND schedule_authorized_by IS NOT NULL
      AND (last_scheduled_run_at IS NULL OR last_scheduled_run_at <= now() - {_INTERVAL})"""  # noqa: S608 - fixed fragment


def due_presets(conn: psycopg.Connection, business: UUID) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in conn.execute(DUE_PRESETS, (business,)).fetchall()]


def claim_preset(conn: psycopg.Connection, preset_id: UUID) -> bool:
    """Mark a due preset as run now. Only one caller wins, so two schedulers (or the app
    and a Task Scheduler entry) never start the same scheduled run twice."""
    row = conn.execute(
        f"""UPDATE generation_preset SET last_scheduled_run_at = now()
            WHERE id = %s AND schedule_enabled AND schedule_authorized_by IS NOT NULL
              AND (last_scheduled_run_at IS NULL
                   OR last_scheduled_run_at <= now() - {_INTERVAL})
            RETURNING id""",  # noqa: S608 - fixed fragment
        (preset_id,),
    ).fetchone()
    return row is not None


def project_due(conn: psycopg.Connection, project_id: UUID, schedule: str | None) -> bool:
    """A project's own schedule (daily, or weekly when unset): due once that long has passed
    since its last autonomous run, however often the scheduler checks."""
    every = "1 day" if schedule == "daily" else "7 days"
    row = conn.execute(
        """SELECT 1 FROM generation_run WHERE project_id = %s AND origin = 'autonomous'
             AND created_at > now() - %s::interval LIMIT 1""",
        (project_id, every),
    ).fetchone()
    return row is None


def project_room(conn: psycopg.Connection, project_id: UUID, weekly: int) -> int:
    made = conn.execute(
        """SELECT count(*) FROM generation_output o JOIN generation_run r ON r.id = o.run_id
           WHERE r.project_id = %s AND r.origin = 'autonomous'
             AND o.created_at > now() - interval '7 days'""",
        (project_id,),
    ).fetchone()
    return max(0, weekly - int(made[0] if made else 0))


def autonomy_projects(conn: psycopg.Connection, business: UUID) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in conn.execute(
            """SELECT id, name, autonomy FROM collection WHERE business_id = %s
               AND status = 'active' AND (autonomy->>'enabled')::boolean""",
            (business,),
        ).fetchall()
    ]


def anything_due(conn: psycopg.Connection, business: UUID) -> list[str]:
    """Names of what is due now (empty when nothing is)."""
    out = [f"preset {r[1]}" for r in due_presets(conn, business)]
    for pid, name, autonomy in autonomy_projects(conn, business):
        if project_room(conn, pid, int(autonomy.get("weekly_limit", 6))) > 0 and project_due(
            conn, pid, autonomy.get("schedule")
        ):
            out.append(f"project {name}")
    return out
