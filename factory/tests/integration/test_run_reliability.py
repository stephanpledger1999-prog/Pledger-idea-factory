"""Regressions for the reliability findings of 2026-12-10's hands-on inspection.

1. Evaluator: run 2691e2fd ended `evaluation_failed` because the Claude runner's
   asyncio.Semaphore was shared across DBOS worker threads, and a workflow left over by an
   earlier, abandoned job was recovered into the new job and competed for it.
2. Recovery: run 66329edd stayed "running" for hours after its worker was gone; run
   31d6a1dc failed with zero outputs and a collection with no pieces and no explanation.
4. Scheduling: nothing called `run-due`, so due schedules never started by themselves.

All against the simulated Claude Code and Codex CLIs; nothing calls a real provider.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg.types.json import Jsonb

from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_creative_projects import _codex, _fresh_ideas, _ready

pytestmark = pytest.mark.integration

PROMPT = (
    "One original gym accessory concept for organizing barbell collars between sets. "
    "Keep it physically simple."
)
UNRESTRICTED = {
    "output_types": ["ideas"],
    "quantity": 1,
    "exploration": "unrestricted",
    "direction": PROMPT,
}


def _env(db_url: str, bindir: Path, job: str | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_")}
    env |= {
        "DATABASE_URL": db_url,
        "FACTORY_ENV": "development",
        "PATH": f"{bindir}{os.pathsep}{env.get('PATH', '')}",
        "CODEX_HOME": str(bindir.parent / "codex-home"),
        "PYTHONUNBUFFERED": "1",
    }
    if job:
        env["FACTORY_JOB_ID"] = job
        env["PGOPTIONS"] = f"-c app.job_id={job}"
    return env


def _job(
    db_url: str, bindir: Path, job: str | None, *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "idea_factory.cli", *args],
        env=_env(db_url, bindir, job),
        cwd=bindir.parent,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )


def _config(bindir: Path, cfg: dict[str, Any]) -> str:
    path = bindir.parent / f"cfg-{abs(hash(json.dumps(cfg, sort_keys=True)))}.json"
    path.write_text(json.dumps(cfg))
    return str(path)


def _hang_next_calls(bindir: Path, on: bool) -> None:
    """Wrap the simulated `claude` so every call hangs while a flag file exists."""
    claude = bindir / "claude"
    real = bindir / "claude-real"
    if not real.exists():
        claude.rename(real)
        claude.write_text(
            f'#!/bin/sh\nwhile [ -f "{bindir / "hang"}" ]; do sleep 0.2; done\nexec "{real}" "$@"\n'
        )
        claude.chmod(0o755)
    flag = bindir / "hang"
    if on:
        flag.touch()
    else:
        flag.unlink(missing_ok=True)


def _ops(c: psycopg.Connection, job: str) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in c.execute(
            "SELECT idempotency_key, state, workflow FROM external_operation "
            "WHERE idempotency_key LIKE %s ORDER BY created_at",
            (f"job-{job}-%",),
        )
    ]


def _run_of(c: psycopg.Connection, job: str) -> tuple[Any, ...]:
    row = c.execute(
        "SELECT id, status, failure_reason, summary FROM generation_run WHERE job_id = %s",
        (job,),
    ).fetchone()
    assert row is not None
    return tuple(row)


def test_evaluation_completes_and_old_jobs_are_not_resurrected(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """The exact repro (Text ideas, quantity 1, unrestricted, the gym prompt), run while an
    earlier job's workflow was left unfinished, as it was on the PC."""
    from idea_factory.api.jobs import reconcile_abandoned_runs

    _ready(db_url, fake_cli, art=0)
    _fresh_ideas(fake_cli)
    cfg = _config(fake_cli, UNRESTRICTED)

    # Job A: its worker dies in the middle of a call (as job 24791d96d351 did).
    _hang_next_calls(fake_cli, True)
    a = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "idea_factory.cli", "create", "--config", cfg, "--by", "Stephan"],
        env=_env(db_url, fake_cli, "aaaaaaaaaaaa"),
        cwd=fake_cli.parent,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    with psycopg.connect(db_url, autocommit=True) as c:
        for _ in range(300):
            if any(s == "armed" for _, s, _ in _ops(c, "aaaaaaaaaaaa")):
                break
            time.sleep(0.2)
        else:
            pytest.fail("job A never armed a call")
        os.killpg(a.pid, signal.SIGKILL)
        a.wait(10)
        a_ops_before = _ops(c, "aaaaaaaaaaaa")
    _hang_next_calls(fake_cli, False)

    # Job B: the same request. It must evaluate, keep its idea, and leave job A alone.
    _fresh_ideas(fake_cli)
    out = _job(db_url, fake_cli, "bbbbbbbbbbbb", "create", "--config", cfg, "--by", "Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, reason, summary = _run_of(c, "bbbbbbbbbbbb")
        assert status == "done", summary
        assert reason is None
        assert summary["slices"][0]["status"] == "done"
        outputs = c.execute(
            """SELECT o.state, i.status FROM generation_output o JOIN idea i ON i.id = o.idea_id
               WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall()
        assert outputs == [("accepted", "active")]
        evals = [r for r in _ops(c, "bbbbbbbbbbbb") if r[2] == "output_evaluation"]
        assert [s for _, s, _ in evals] == ["succeeded"]
        # Job A's unfinished workflow was not recovered into job B: no new attempt.
        assert _ops(c, "aaaaaaaaaaaa") == a_ops_before
        # ...and DBOS never even tried: job B's launch recovers only its own executor's work.
        a_workflows = c.execute(
            "SELECT executor_id, recovery_attempts FROM dbos.workflow_status "
            "WHERE workflow_uuid LIKE 'job-aaaaaaaaaaaa-%%'"
        ).fetchall()
        assert a_workflows
        assert set(a_workflows) == {("job-aaaaaaaaaaaa", 1)}

        # The app's sweep settles job A's run once its heartbeat is stale.
        c.execute(
            "UPDATE generation_run SET heartbeat_at = now() - interval '10 minutes' "
            "WHERE job_id = 'aaaaaaaaaaaa'"
        )
        assert reconcile_abandoned_runs(c, "development", {"bbbbbbbbbbbb"}, db_url) != []
        a_run, a_status, a_reason, a_summary = _run_of(c, "aaaaaaaaaaaa")
        assert a_status == "stopped"
        assert a_reason.startswith("Interrupted: its worker stopped responding")
        assert "0 kept output(s) of 1 asked" in a_reason
        assert a_summary["interrupted"] is True
        assert {s for _, s, _ in _ops(c, "aaaaaaaaaaaa")} <= {"succeeded", "uncertain"}
        pending = c.execute(
            "SELECT count(*) FROM dbos.workflow_status WHERE workflow_uuid LIKE "
            "'job-aaaaaaaaaaaa-%%' AND status IN ('PENDING', 'ENQUEUED')"
        ).fetchone()
        assert pending == (0,)

    # Starting job A's run again makes only what is missing, once.
    _fresh_ideas(fake_cli)
    out = _job(db_url, fake_cli, "cccccccccccc", "create", "--run", str(a_run), "--by", "Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        status, n = c.execute(
            """SELECT r.status, (SELECT count(*) FROM generation_output o WHERE o.run_id = r.id)
               FROM generation_run r WHERE r.id = %s""",
            (a_run,),
        ).fetchone()  # type: ignore[misc]
        assert (status, n) == ("done", 1)


def test_job_dbos_executor_is_per_job(monkeypatch: pytest.MonkeyPatch) -> None:
    from idea_factory.cli import dbos_executor_id

    monkeypatch.delenv("FACTORY_JOB_ID", raising=False)
    assert dbos_executor_id() == "local"
    monkeypatch.setenv("FACTORY_JOB_ID", "0123456789ab")
    assert dbos_executor_id() == "job-0123456789ab"


def test_live_runs_are_left_alone_and_partial_runs_keep_their_outputs(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """A run with a fresh heartbeat, or owned by a job still running, is not touched; a
    stale run that kept outputs becomes partial and says how much it made."""
    from idea_factory.api.jobs import reconcile_abandoned_runs

    _ready(db_url, fake_cli, art=0)
    _fresh_ideas(fake_cli)
    cfg = _config(fake_cli, {"output_types": ["ideas"], "quantity": 3})
    out = _job(db_url, fake_cli, "dddddddddddd", "create", "--config", cfg, "--by", "Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id = _run_of(c, "dddddddddddd")[0]
        # Pretend the worker died after making its outputs, before finishing.
        c.execute(
            """UPDATE generation_run SET status = 'running', failure_reason = NULL,
                   finished_at = NULL, heartbeat_at = now() WHERE id = %s""",
            (run_id,),
        )
        assert reconcile_abandoned_runs(c, "development", set()) == []  # heartbeat fresh
        c.execute(
            "UPDATE generation_run SET heartbeat_at = now() - interval '1 hour' WHERE id = %s",
            (run_id,),
        )
        assert reconcile_abandoned_runs(c, "development", {"dddddddddddd"}) == []  # job alive
        assert reconcile_abandoned_runs(c, "development", set()) == [str(run_id)]
        status, reason = c.execute(
            "SELECT status, failure_reason FROM generation_run WHERE id = %s", (run_id,)
        ).fetchone()  # type: ignore[misc]
        assert status == "partial"
        assert "3 kept output(s) of 3 asked" in reason
        assert c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchone() == (3,)
        assert reconcile_abandoned_runs(c, "development", set()) == []  # once only


def test_failed_run_and_its_empty_collection_say_why(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """Run 31d6a1dc: every call failed, the run made nothing and its collection stayed empty.
    The run records why, and the empty collection shows that generation failed."""
    from fastapi.testclient import TestClient

    from idea_factory.api.app import create_app
    from idea_factory.generation.run_health import failure_reason

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        business = c.execute("SELECT id FROM business LIMIT 1").fetchone()[0]  # type: ignore[index]
        summary = {
            "slices": [
                {"output_type": "artwork", "status": "evaluation_failed", "made": 0},
                {"output_type": "apparel", "status": "briefs_failed", "made": 0},
            ],
            "made_total": 0,
            "asked_total": 2,
        }
        reason = failure_reason("failed", summary, ["provider error: boom"])
        assert reason is not None
        assert reason.startswith("Made nothing (artwork: the output check")
        assert "apparel: the art brief call failed" in reason
        assert reason.endswith("Provider said: provider error: boom")
        run_id = c.execute(
            """INSERT INTO generation_run (business_id, config, requested_by, status, summary,
                   failure_reason, finished_at)
               VALUES (%s, '{"output_types": ["collections"], "quantity": 1}', 'Stephan',
                       'failed', %s, %s, now()) RETURNING id""",
            (business, Jsonb(summary), reason),
        ).fetchone()[0]  # type: ignore[index]
        col = c.execute(
            """INSERT INTO collection (business_id, name, concept, kind, created_by)
               VALUES (%s, 'OVERLEVEL collection', '', 'collection', %s) RETURNING id""",
            (business, f"run {run_id}"),
        ).fetchone()[0]  # type: ignore[index]
    os.environ["DATABASE_URL"] = db_url
    with TestClient(create_app(ui_dir=fake_cli / "no-ui"), base_url="http://127.0.0.1") as api:
        runs = api.get("/api/generation/runs").json()
        assert runs[0]["failure_reason"] == reason
        projects = api.get("/api/projects", params={"kind": "collection"}).json()
        empty = next(p for p in projects if p["id"] == str(col))
        assert empty["generation_failed"].startswith("Generation failed: no pieces were made.")
        assert reason in empty["generation_failed"]


def _preset(c: psycopg.Connection, name: str, **cols: Any) -> UUID:
    business = c.execute("SELECT id FROM business LIMIT 1").fetchone()[0]  # type: ignore[index]
    row = c.execute(
        """INSERT INTO generation_preset (business_id, name, config, schedule, schedule_enabled,
               schedule_authorized_by, created_by, updated_by)
           VALUES (%s, %s, %s, 'hourly', %s, %s, 'Stephan', 'Stephan') RETURNING id""",
        (
            business,
            name,
            Jsonb({"output_types": ["ideas"], "quantity": 1, "direction": PROMPT}),
            cols.get("enabled", True),
            "Stephan" if cols.get("enabled", True) else None,
        ),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def test_due_schedule_starts_by_itself_once_and_respects_controls(
    db_url: str,
    fake_cli: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from idea_factory.api.jobs import JobRunner
    from idea_factory.api.supervisor import Supervisor
    from idea_factory.ops.controls import Mode, set_mode

    _ready(db_url, fake_cli, art=0)
    _codex(fake_cli, "ok")
    _fresh_ideas(fake_cli)
    for k, v in _env(db_url, fake_cli, None).items():
        monkeypatch.setenv(k, v)
    jobs = JobRunner()
    sup = Supervisor(jobs, db_url)
    with psycopg.connect(db_url, autocommit=True) as c:
        assert sup.tick() == "nothing due"
        off = _preset(c, "Not authorized", enabled=False)
        assert sup.tick() == "nothing due"
        pid = _preset(c, "Hourly gym idea")

        # Paused or stopped: nothing starts and the schedule stays due.
        for mode in (Mode.PAUSED, Mode.STOPPED):
            set_mode(c, "development", mode, actor="test", reason="test")
            assert sup.tick() == f"factory is {mode.value}: nothing started"
        assert jobs.live_ids() == set()
        set_mode(c, "development", Mode.RUNNING, actor="test", reason="test")
        c.execute(
            "INSERT INTO setting (environment, key, value, updated_by) VALUES "
            "('development', 'scheduler.enabled', 'false', 'test')"
        )
        assert sup.tick().startswith("scheduler switched off")
        c.execute("DELETE FROM setting WHERE key = 'scheduler.enabled'")

        # Due and running: one run-due job starts without anyone clicking Start.
        result = sup.tick()
        assert result.startswith("started job "), result
        job_id = sup.state.last_started_job
        assert job_id is not None
        job = jobs.wait(job_id, 240)
        assert job.state == "finished", "\n".join(job.log_tail)
        assert job.actor == "scheduler"
        runs = c.execute(
            """SELECT status, origin, requested_by, job_id, failure_reason FROM generation_run
               WHERE preset_id = %s""",
            (pid,),
        ).fetchall()
        assert runs == [("done", "schedule", "schedule (Hourly gym idea)", job_id, None)]
        assert c.execute(
            "SELECT last_scheduled_run_at IS NOT NULL FROM generation_preset WHERE id = %s",
            (pid,),
        ).fetchone() == (True,)
        assert c.execute(
            "SELECT last_scheduled_run_at FROM generation_preset WHERE id = %s", (off,)
        ).fetchone() == (None,)
        # Runs once: the next check finds nothing due.
        assert sup.tick() == "nothing due"
        assert c.execute(
            "SELECT count(*) FROM generation_run WHERE preset_id = %s", (pid,)
        ).fetchone() == (1,)


def test_run_due_records_nothing_while_paused(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.ops.controls import Mode, set_mode

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        pid = _preset(c, "Hourly gym idea")
        set_mode(c, "development", Mode.PAUSED, actor="test", reason="test")
    out = _job(db_url, fake_cli, None, "run-due", "--by", "scheduler")
    assert out.returncode == 0, out.stderr
    assert "Nothing started: the factory is paused." in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM generation_run").fetchone() == (0,)
        assert c.execute(
            "SELECT last_scheduled_run_at FROM generation_preset WHERE id = %s", (pid,)
        ).fetchone() == (None,)


def test_direct_commands_beat_and_scheduler_waits_for_calls_elsewhere(
    db_url: str,
    fake_cli: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A command run by hand under exclusions is a recorded run: it keeps a heartbeat, so the
    sweep never takes it for abandoned. And while any process has a call in flight, the
    scheduler waits instead of starting overlapping calls."""
    from idea_factory.api.jobs import JobRunner
    from idea_factory.api.supervisor import Supervisor
    from tests.integration.test_creative_projects import _global_exclude

    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, slug="horror")
    _job(db_url, fake_cli, None, "make-art", "--mode", "fine_art", "--count", "1")
    with psycopg.connect(db_url, autocommit=True) as c:
        beat = c.execute(
            "SELECT heartbeat_at IS NOT NULL FROM generation_run ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        assert beat == (True,)

        _preset(c, "Hourly gym idea")
        c.execute(
            """INSERT INTO external_operation (environment, backend, category, workflow, state,
                   reservation_usd, epoch_at_reserve, idempotency_key, armed_at)
               VALUES ('development', 'claude_cli', 'subscription_usage', 'raw_discovery',
                       'armed', 0, (SELECT epoch FROM control_state LIMIT 1), 'by-hand-1',
                       now())"""
        )
    for k, v in _env(db_url, fake_cli, None).items():
        monkeypatch.setenv(k, v)
    sup = Supervisor(JobRunner(), db_url)
    assert sup.tick() == "1 AI call(s) in flight elsewhere: checking again later"
