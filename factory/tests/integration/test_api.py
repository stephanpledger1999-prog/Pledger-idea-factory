"""Command center API against a real database (M3 app)."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from idea_factory import cli
from idea_factory.api import jobs as jobs_module
from idea_factory.api.app import create_app
from idea_factory.generation.ingest import ingest_batch
from idea_factory.generation.schema import parse_batch
from idea_factory.knowledge.ideas import Lane, Origin
from tests.unit.test_generation_schema import GOOD, _item

pytestmark = pytest.mark.integration
H = {"X-Factory-Client": "command-center"}
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


@pytest.fixture
def setup_db(db_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> UUID:
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("FACTORY_ENV", "development")
    monkeypatch.setenv("FACTORY_ASSET_ROOT", str(tmp_path / "assets"))
    cli.main(["setup"])
    with psycopg.connect(db_url, autocommit=True) as conn:
        row = conn.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert row is not None
        biz = UUID(row[0])
        ideas = [
            GOOD,
            _item(
                title="Acrylic church welcome sign",
                summary="Lobby sign with service times and a verse for the entrance.",
                suggested_themes=["Church hospitality"],
            ),
            _item(
                title="Slate memorial ornament",
                summary="Hanging slate disc with a name and dates for remembrance.",
                suggested_themes=["Remembrance keepsakes"],
            ),
        ]
        ingest_batch(
            conn,
            parse_batch({"ideas": ideas}),
            business_id=biz,
            environment="development",
            lane=Lane.ESTABLISHED,
            origin=Origin(created_by="test", model="sonnet", prompt_version="t1"),
            workflow="raw_discovery",
            attempt=1,
        )
    return biz


@pytest.fixture
def client(setup_db: UUID, tmp_path: Path) -> Iterator[TestClient]:
    from idea_factory.api import auth

    auth.CONFIG.clear()  # each test has its own database
    with TestClient(create_app(ui_dir=tmp_path / "no-ui"), base_url="http://127.0.0.1") as c:
        yield c


def _ids(client: TestClient) -> dict[str, str]:
    page = client.get("/api/ideas").json()
    return {i["title"]: i["id"] for i in page["items"]}


def test_status_counts_and_operators(client: TestClient) -> None:
    s = client.get("/api/status").json()
    assert s["environment"] == "development"
    assert s["mode"] == "running"
    assert s["ideas_active"] == 3
    assert s["by_layer"]["raw"] == 3
    assert s["review_capacity"] == 10
    assert s["operators"] == ["Stephan", "Dani"]


def test_requests_must_come_from_this_computer(client: TestClient) -> None:
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 403
    body = {"actor": "Stephan", "action": "pause", "reason": "x"}
    assert client.post("/api/control", json=body).status_code == 403  # no client header
    cross = H | {"Origin": "https://evil.example"}
    assert client.post("/api/control", json=body, headers=cross).status_code == 403
    assert client.get("/api/status").json()["mode"] == "running"


def test_only_configured_operators_can_act(client: TestClient) -> None:
    r = client.post(
        "/api/control", json={"actor": "Mallory", "action": "stop", "reason": "x"}, headers=H
    )
    assert r.status_code == 403
    assert client.get("/api/status").json()["mode"] == "running"


def test_stop_and_resume_are_logged(client: TestClient, db_url: str) -> None:
    r = client.post(
        "/api/control",
        json={"actor": "Dani", "action": "emergency", "reason": "testing the button"},
        headers=H,
    )
    assert r.status_code == 200
    assert r.json()["mode"] == "emergency"
    assert r.json()["recent_controls"][0]["actor"] == "Dani"
    r = client.post(
        "/api/control",
        json={"actor": "Stephan", "action": "resume", "reason": "done"},
        headers=H,
    )
    assert r.json()["mode"] == "running"
    logs = client.get("/api/logs").json()
    assert [e["action"] for e in logs[:2]] == ["control.set_mode", "control.set_mode"]


def test_jobs_refuse_while_stopped(client: TestClient) -> None:
    client.post(
        "/api/control", json={"actor": "Stephan", "action": "stop", "reason": "x"}, headers=H
    )
    r = client.post(
        "/api/jobs", json={"actor": "Stephan", "kind": "generate", "count": 5}, headers=H
    )
    assert r.status_code == 409
    assert "resume" in r.json()["detail"]


def test_list_search_and_detail(client: TestClient) -> None:
    page = client.get("/api/ideas").json()
    assert page["total"] == 3
    assert all(i["themes"] for i in page["items"])
    hits = client.get("/api/ideas", params={"q": "church sign"}).json()["items"]
    assert hits[0]["title"] == "Acrylic church welcome sign"
    assert hits[0]["score"] > 0
    detail = client.get(f"/api/ideas/{hits[0]['id']}").json()
    assert detail["description"]
    assert detail["claims"]
    assert all(c["provenance"] for c in detail["claims"])
    assert "product_type" in detail["facets"]
    assert detail["history"][0]["to_layer"] == "raw"
    assert client.get("/api/ideas/00000000-0000-0000-0000-000000000000").status_code == 404


def test_feedback_and_archive(client: TestClient) -> None:
    idea = _ids(client)["Slate memorial ornament"]
    r = client.post(
        f"/api/ideas/{idea}/feedback",
        json={"actor": "Dani", "rating": 4, "note": "lovely"},
        headers=H,
    )
    assert r.json()["feedback"][0]["rating"] == 4
    r = client.post(
        f"/api/ideas/{idea}/archive", json={"actor": "Dani", "reason": "not now"}, headers=H
    )
    assert r.json()["status"] == "archived"
    assert client.get("/api/ideas").json()["total"] == 2
    archived = client.get("/api/ideas", params={"status": "archived"}).json()
    assert archived["total"] == 1
    r = client.post(
        f"/api/ideas/{idea}/restore", json={"actor": "Dani", "reason": "changed mind"}, headers=H
    )
    assert r.json()["status"] == "active"


def test_review_capacity_and_decisions(client: TestClient, db_url: str) -> None:
    ids = _ids(client)
    r = client.put(
        "/api/settings", json={"actor": "Stephan", "review_capacity_per_week": 2}, headers=H
    )
    assert r.json()["review_capacity_per_week"] == 2
    titles = list(ids)
    for t in titles[:2]:
        r = client.post(
            f"/api/ideas/{ids[t]}/send-to-review",
            json={"actor": "Stephan", "reason": "promising"},
            headers=H,
        )
        assert r.status_code == 200, r.text
        assert r.json()["layer"] == "human_review"
    third = {"actor": "Stephan", "reason": "also promising"}
    r = client.post(f"/api/ideas/{ids[titles[2]]}/send-to-review", json=third, headers=H)
    assert r.status_code == 409
    assert "capacity" in r.json()["detail"]
    r = client.post(
        f"/api/ideas/{ids[titles[2]]}/send-to-review",
        json=third | {"override_capacity": True},
        headers=H,
    )
    assert r.status_code == 200

    q = client.get("/api/review").json()
    assert len(q["waiting"]) == 3
    assert q["added_7d"] == 3

    a, b, c = (ids[t] for t in titles)
    r = client.post(
        f"/api/ideas/{a}/decision", json={"actor": "Dani", "decision": "approve"}, headers=H
    )
    assert [i["id"] for i in r.json()["approved"]] == [a]
    stale = client.post(
        f"/api/ideas/{a}/decision",
        json={"actor": "Stephan", "decision": "decline", "note": "stale tab"},
        headers=H,
    )
    assert stale.status_code == 409
    assert "already approved" in stale.json()["detail"]
    r = client.post(
        f"/api/ideas/{b}/decision", json={"actor": "Dani", "decision": "decline"}, headers=H
    )
    assert r.status_code == 422  # a reason is required to decline
    r = client.post(
        f"/api/ideas/{b}/decision",
        json={"actor": "Dani", "decision": "decline", "note": "too close to competitors"},
        headers=H,
    )
    assert r.status_code == 200
    r = client.post(
        f"/api/ideas/{c}/decision",
        json={"actor": "Dani", "decision": "return", "note": "needs pricing"},
        headers=H,
    )
    q = r.json()
    assert q["waiting"] == []
    assert len(q["recent"]) == 3
    declined = client.get(f"/api/ideas/{b}").json()
    assert declined["status"] == "archived"
    assert declined["layer"] == "raw"  # left review, so a restore can re-enter it
    r = client.post(
        f"/api/ideas/{b}/restore",
        json={"actor": "Dani", "reason": "worth a second look"},
        headers=H,
    )
    assert r.json()["status"] == "active"
    r = client.post(
        f"/api/ideas/{b}/send-to-review",
        json={"actor": "Dani", "reason": "again", "override_capacity": True},
        headers=H,
    )
    assert r.json()["layer"] == "human_review"
    assert b in [i["id"] for i in client.get("/api/review").json()["waiting"]]
    assert client.get(f"/api/ideas/{c}").json()["layer"] == "raw"
    # Approval is not production: the idea stays in review, approved.
    assert client.get(f"/api/ideas/{a}").json()["layer"] == "human_review"
    with psycopg.connect(db_url) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("DELETE FROM review_decision")


def test_themes_rename_and_undo(client: TestClient) -> None:
    t = client.get("/api/themes").json()
    assert t["themes"]
    assert t["unsorted"] == 0
    theme = t["themes"][0]
    r = client.post(
        f"/api/themes/{theme['id']}/rename",
        json={"actor": "Stephan", "name": "Renamed theme", "reason": "clearer"},
        headers=H,
    )
    change = r.json()["changes"][0]
    assert change["kind"] == "rename"
    assert change["undoable"]
    r = client.post(
        f"/api/themes/changes/{change['id']}/undo",
        json={"actor": "Stephan", "reason": "back"},
        headers=H,
    )
    names = {x["name"] for x in r.json()["themes"]}
    assert theme["name"] in names


def test_assets_status_and_file(
    client: TestClient, db_url: str, setup_db: UUID, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    (root / "ab").mkdir(parents=True)
    (root / "ab" / "abc.png").write_bytes(PNG)
    idea = _ids(client)["Slate memorial ornament"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        row = conn.execute(
            """INSERT INTO asset (business_id, idea_id, kind, sha256, storage_path, mime, bytes,
                   brief, prompt, prompt_version, provider, license_terms, created_by)
               VALUES (%s, %s, 'mockup', 'abc', 'ab/abc.png', 'image/png', %s, 'b', 'p',
                       'v1', 'codex_cli', 'plan terms', 'test') RETURNING id""",
            (setup_db, idea, len(PNG)),
        ).fetchone()
        assert row is not None
        evil = conn.execute(
            """INSERT INTO asset (business_id, kind, sha256, storage_path, mime, bytes,
                   brief, prompt, prompt_version, provider, license_terms, created_by)
               VALUES (%s, 'other', 'x', '../../etc/passwd', 'text/plain', 1, 'b', 'p',
                       'v1', 'x', 'x', 'test') RETURNING id""",
            (setup_db,),
        ).fetchone()
        assert evil is not None
    asset = str(row[0])
    assert client.get(f"/api/assets/{asset}/file").content == PNG
    assert client.get(f"/api/assets/{evil[0]}/file").status_code == 400
    r = client.post(
        f"/api/assets/{asset}/status",
        json={"actor": "Dani", "status": "shortlisted", "note": "good light"},
        headers=H,
    )
    assert r.json()["status"] == "shortlisted"
    assert r.json()["notes"][0]["note"] == "Marked shortlisted: good light"
    assert client.get(f"/api/ideas/{idea}").json()["assets"][0]["id"] == asset
    assert client.get("/api/ideas").json()["items"][0]["asset_id"] in (asset, None)


def test_execution_routes_gates_and_backends(client: TestClient) -> None:
    e = client.get("/api/execution").json()
    assert {r["workflow"] for r in e["routes"]} >= {"raw_discovery", "visual_concept"}
    assert all(not r["allow_automatic_fallback"] for r in e["routes"])
    r = client.put(
        "/api/execution/routes/raw_discovery",
        json={
            "actor": "Stephan",
            "model": "opus",
            "effort": "high",
            "max_concurrency": 1,
            "timeout_s": 900,
        },
        headers=H,
    )
    assert r.status_code == 200
    # Settings the runners don't use are refused rather than shown as effective.
    parallel = client.put(
        "/api/execution/routes/raw_discovery",
        json={
            "actor": "Stephan",
            "model": "opus",
            "effort": "high",
            "max_concurrency": 2,
            "timeout_s": 900,
        },
        headers=H,
    )
    assert parallel.status_code == 422
    visual = next(
        x
        for x in client.get("/api/execution").json()["routes"]
        if x["workflow"] == "visual_concept"
    )
    image_model = client.put(
        "/api/execution/routes/visual_concept",
        json={
            "actor": "Stephan",
            "model": "other-image-model",
            "effort": visual["effort"],
            "max_concurrency": 1,
            "timeout_s": 900,
        },
        headers=H,
    )
    assert image_model.status_code == 422
    image_timeout = client.put(
        "/api/execution/routes/visual_concept",
        json={
            "actor": "Stephan",
            "model": visual["model"],
            "effort": visual["effort"],
            "max_concurrency": 1,
            "timeout_s": 900,
        },
        headers=H,
    )
    assert image_timeout.status_code == 200
    route = next(x for x in r.json()["routes"] if x["workflow"] == "raw_discovery")
    assert (route["model"], route["effort"], route["primary_backend"]) == (
        "opus",
        "high",
        "claude_cli",
    )
    r = client.post(
        "/api/execution/gates/claude_cli",
        json={"actor": "Stephan", "action": "suspend", "reason": "saving my limits"},
        headers=H,
    )
    gate = next(g for g in r.json()["gates"] if g["backend"] == "claude_cli")
    assert gate["state"] == "suspended_manual"
    r = client.post(
        "/api/execution/gates/claude_cli",
        json={"actor": "Stephan", "action": "open", "reason": "go"},
        headers=H,
    )
    assert next(g for g in r.json()["gates"] if g["backend"] == "claude_cli")["state"] == "open"
    # The share of Claude the factory may use is adjustable here, within 10% to 95%.
    assert r.json()["headroom"] == {"five_hour": 0.6, "seven_day": 0.5}
    r = client.put(
        "/api/execution/headroom",
        json={"actor": "Stephan", "five_hour": 0.85, "seven_day": 0.6},
        headers=H,
    )
    assert r.status_code == 200
    assert r.json()["headroom"] == {"five_hour": 0.85, "seven_day": 0.6}
    too_much = client.put(
        "/api/execution/headroom",
        json={"actor": "Stephan", "five_hour": 1.0, "seven_day": 0.6},
        headers=H,
    )
    assert too_much.status_code == 422
    # Not authorized yet (setup does not authorize): enabling is refused.
    r = client.post(
        "/api/execution/backends/claude_cli/enabled",
        json={"actor": "Stephan", "enabled": True},
        headers=H,
    )
    assert r.status_code in (404, 409)


def test_budgets_and_settings(client: TestClient, db_url: str) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO budget (environment, scope_kind, scope_key, category, limit_usd)
               VALUES ('development', 'global_month', 'dev', 'metered_api', 5)"""
        )
    b = client.get("/api/budgets").json()
    assert b["ceiling_usd"] == "200"
    budget = b["budgets"][0]
    r = client.put(
        f"/api/budgets/{budget['id']}",
        json={"actor": "Stephan", "limit_usd": "7.50", "reason": "more room"},
        headers=H,
    )
    assert r.json()["budgets"][0]["limit_usd"] == "7.500000"
    s = client.put("/api/settings", json={"actor": "Dani", "operators": ["Stephan"]}, headers=H)
    assert s.status_code == 409  # cannot remove yourself
    assert client.get("/api/settings").json()["operators"] == ["Stephan", "Dani"]


def test_metrics(client: TestClient) -> None:
    mt = client.get("/api/metrics", params={"hours": 24}).json()
    assert mt["generated"] == 3
    assert mt["distinct"] >= 1


def test_job_runner_runs_and_cancels(tmp_path: Path) -> None:
    script = tmp_path / "fake.py"
    script.write_text(
        "import sys, time\nprint('started', sys.argv[1:], flush=True)\n"
        "time.sleep(0.2 if sys.argv[1] == 'generate' else 30)\n"
    )
    runner = jobs_module.JobRunner([sys.executable, str(script)])
    job: Any = runner.start("generate", 3, "Stephan", ["generate"])
    with pytest.raises(jobs_module.JobError):
        runner.start("generate", 3, "Stephan", ["generate"])
    done = runner.wait(job.id, timeout=20)
    assert done.state == "finished"
    assert "generate" in done.log_tail[0]
    slow = runner.start("visualize", 1, "Dani", ["visualize"])
    runner.cancel_all("stop pressed")
    assert runner.wait(slow.id, timeout=20).state == "cancelled"


def test_pause_keeps_running_jobs_but_stop_cancels(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from idea_factory.api import routes

    cancelled: list[str] = []

    class FakeJobs:
        def cancel_all(self, reason: str) -> None:
            cancelled.append(reason)

    monkeypatch.setattr(routes, "JOBS", FakeJobs())
    for action in ("pause", "resume"):
        r = client.post(
            "/api/control", json={"actor": "Stephan", "action": action, "reason": "x"}, headers=H
        )
        assert r.status_code == 200
    assert cancelled == []
    for action in ("stop", "resume", "emergency"):
        client.post(
            "/api/control", json={"actor": "Stephan", "action": action, "reason": "x"}, headers=H
        )
    assert [c.split(" ")[0] for c in cancelled] == ["stop", "emergency"]


def test_search_respects_status_filter(client: TestClient) -> None:
    idea = _ids(client)["Acrylic church welcome sign"]
    client.post(f"/api/ideas/{idea}/archive", json={"actor": "Dani", "reason": "later"}, headers=H)
    active = client.get("/api/ideas", params={"q": "church sign"}).json()["items"]
    assert idea not in [i["id"] for i in active]
    archived = client.get("/api/ideas", params={"q": "church sign", "status": "archived"}).json()[
        "items"
    ]
    assert [i["id"] for i in archived] == [idea]
    assert all(i["status"] == "archived" for i in archived)


def test_generate_uses_route_timeout_unless_given(db_url: str, setup_db: UUID) -> None:
    from idea_factory.ops.environment import current_environment

    env = current_environment()
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE execution_route SET timeout_s = 123 WHERE environment = %s AND workflow = %s",
            (env, cli.WORKFLOW),
        )
        assert cli._timeout(conn, env, cli.WORKFLOW, None) == 123
        assert cli._timeout(conn, env, cli.WORKFLOW, 45.0) == 45.0
        assert cli._timeout(conn, env, "no-such-workflow", None) == cli.DEFAULT_TIMEOUT_S


def test_interrupted_job_operations_are_reconciled(conn: psycopg.Connection) -> None:
    import dataclasses
    from datetime import UTC, datetime, timedelta

    from idea_factory.ops.ledger import arm, reserve
    from tests.integration.helpers import ENV, budget_totals, make_budget, setup_env, spec

    setup_env(conn)
    b = make_budget(conn, "1.00")
    job = "abc123def456"

    def job_spec(estimate: str) -> Any:
        s = spec([b], estimate)
        return dataclasses.replace(s, idempotency_key=f"job-{job}-{s.idempotency_key}#1")

    started = datetime.now(UTC) - timedelta(seconds=1)
    reserved = reserve(conn, job_spec("0.10"))
    armed = reserve(conn, job_spec("0.20"))
    assert arm(conn, armed.operation_id)
    # A run started by hand at the same time is not the job's to settle.
    other = reserve(conn, spec([b], "0.05"))
    assert arm(conn, other.operation_id)
    assert jobs_module.active_operations(conn, ENV) == 3
    assert jobs_module.reconcile_interrupted(conn, ENV, job, started, "job killed") == (1, 1)
    assert jobs_module.active_operations(conn, ENV) == 1
    states = dict(
        conn.execute(
            "SELECT id, state FROM external_operation WHERE id = ANY(%s)",
            ([reserved.operation_id, armed.operation_id, other.operation_id],),
        ).fetchall()
    )
    assert states == {
        reserved.operation_id: "cancelled",
        armed.operation_id: "uncertain",
        other.operation_id: "armed",
    }
    # The uncertain call stays counted against the budget until a person reconciles it.
    assert budget_totals(conn, b)[1] == Decimal("0.25")


def test_cancel_job_workflows_cancels_only_that_job(db_url: str) -> None:
    from dbos import DBOSClient

    job, other = "0123456789ab", "ba9876543210"
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    ids = {
        f"job-{job}-slice-1": "PENDING",
        f"job-{job}-slice-1-2": "PENDING",  # a child dispatch workflow
        f"job-{job}-visual-1": "SUCCESS",
        f"job-{other}-slice-1": "PENDING",
        "slice-by-hand": "PENDING",
    }
    client = DBOSClient(system_database_url=url)
    try:
        client._sys_db.run_migrations()  # a run's DBOS.launch() normally creates these
        with psycopg.connect(db_url, autocommit=True) as c:
            for wf_id, status in ids.items():
                c.execute(
                    """INSERT INTO dbos.workflow_status (workflow_uuid, status, name)
                       VALUES (%s, %s, 'test')""",
                    (wf_id, status),
                )
        assert jobs_module.cancel_job_workflows(db_url, job) == 2
        after = {w.workflow_id: w.status for w in client.list_workflows(workflow_ids=list(ids))}
    finally:
        client.destroy()
    assert after == ids | {f"job-{job}-slice-1": "CANCELLED", f"job-{job}-slice-1-2": "CANCELLED"}


def test_job_prefix_scopes_workflow_ids_and_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from idea_factory import cli

    monkeypatch.delenv(cli.JOB_ID_ENV, raising=False)
    assert cli.job_prefix() == ""
    monkeypatch.setenv(cli.JOB_ID_ENV, "0123456789ab")
    assert cli.job_prefix() == "job-0123456789ab-"
    monkeypatch.setenv(cli.JOB_ID_ENV, "x%")
    with pytest.raises(SystemExit):
        cli.job_prefix()


def test_job_runner_reports_reconciliation_after_cancel(tmp_path: Path) -> None:
    script = tmp_path / "slow.py"
    script.write_text("import time\nprint('working', flush=True)\ntime.sleep(30)\n")
    seen: list[str] = []

    def on_interrupted(job_id: str, started_at: Any) -> str:
        seen.append(job_id)
        return "reconciled interrupted calls: 0 released, 1 marked uncertain"

    def on_cancel(job_id: str) -> str:
        seen.append(f"cancel {job_id}")
        return "cancelled 1 unfinished workflow(s)"

    runner = jobs_module.JobRunner(
        [sys.executable, str(script)], on_interrupted=on_interrupted, on_cancel=on_cancel
    )
    job: Any = runner.start("generate", 1, "Stephan", ["generate"])
    runner.cancel(job.id, "cancel pressed")
    done = runner.wait(job.id, timeout=20)
    assert done.state == "cancelled"
    # Workflows are cancelled before the worker is stopped, and again once it has ended.
    assert seen == [f"cancel {job.id}", f"cancel {job.id}", job.id]
    assert "1 marked uncertain" in done.log_tail[-1]


def test_cancel_stops_detached_provider_processes(tmp_path: Path) -> None:
    import psutil

    pidfile = tmp_path / "child.pid"
    worker = tmp_path / "worker.py"
    # Like the provider runners: the child runs in its own session/process group.
    worker.write_text(
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'],"
        " start_new_session=(sys.platform != 'win32'))\n"
        f"open({str(pidfile)!r}, 'w').write(str(child.pid))\n"
        "print('started', flush=True)\n"
        "time.sleep(120)\n"
    )
    runner = jobs_module.JobRunner([sys.executable, str(worker)])
    job: Any = runner.start("generate", 1, "Stephan", ["generate"])
    for _ in range(100):
        if pidfile.exists() and pidfile.read_text():
            break
        time.sleep(0.1)
    child_pid = int(pidfile.read_text())
    runner.cancel(job.id, "stop pressed")
    assert runner.wait(job.id, timeout=30).state == "cancelled"
    assert not psutil.pid_exists(child_pid) or (
        psutil.Process(child_pid).status() == psutil.STATUS_ZOMBIE
    )


def test_long_armed_call_still_counts_as_active(conn: psycopg.Connection) -> None:
    from idea_factory.ops.ledger import arm, reserve
    from tests.integration.helpers import ENV, make_budget, setup_env, spec

    setup_env(conn)
    b = make_budget(conn, "1.00")
    op = reserve(conn, spec([b], "0.10"))
    assert arm(conn, op.operation_id)
    conn.execute(
        "UPDATE external_operation SET created_at = now() - interval '45 minutes', "
        "armed_at = now() - interval '45 minutes' WHERE id = %s",
        (op.operation_id,),
    )
    conn.execute(
        """INSERT INTO execution_route (environment, workflow, primary_backend, model,
             timeout_s, updated_by) VALUES (%s, 'long', 'claude_cli', 'm', 3600, 'test')""",
        (ENV,),
    )
    assert jobs_module.active_operations(conn, ENV) == 1
    conn.execute(
        "UPDATE external_operation SET created_at = now() - interval '2 hours', "
        "armed_at = now() - interval '2 hours' WHERE id = %s",
        (op.operation_id,),
    )
    assert jobs_module.active_operations(conn, ENV) == 0
    # A call that waited long in "reserved" but was armed just now is still in flight.
    conn.execute("UPDATE external_operation SET armed_at = now() WHERE id = %s", (op.operation_id,))
    assert jobs_module.active_operations(conn, ENV) == 1


def test_asset_root_setting_wins_over_environment(
    client: TestClient, db_url: str, tmp_path: Path
) -> None:
    shared = tmp_path / "shared-assets"
    with psycopg.connect(db_url, autocommit=True) as conn:
        cli._put_setting(conn, "assets.root", str(shared), by="test")
    assert client.get("/api/settings").json()["asset_root"] == str(shared.resolve())


def test_exported_pages_resolve_with_or_without_trailing_slash(tmp_path: Path) -> None:
    ui = tmp_path / "out"
    (ui / "_next").mkdir(parents=True)
    (ui / "ideas").mkdir()
    for name, body in {
        "index.html": "home",
        "ideas.html": "library",
        "ideas/view.html": "detail",
        "404.html": "missing",
    }.items():
        (ui / name).write_text(body)
    with TestClient(create_app(ui_dir=ui), base_url="http://127.0.0.1") as c:
        assert c.get("/").text == "home"
        assert c.get("/ideas").text == "library"
        assert c.get("/ideas/").text == "library"
        assert c.get("/ideas/view/?id=x").text == "detail"
        r = c.get("/no-such-page")
        assert (r.status_code, r.text) == (404, "missing")
        assert c.get("/../secrets").status_code == 404


def test_incomplete_run_is_reported_as_failed(tmp_path: Path) -> None:
    script = tmp_path / "partial.py"
    script.write_text(
        f"print('Waiting: gate closed', flush=True)\nraise SystemExit({cli.EXIT_INCOMPLETE})\n"
    )
    runner = jobs_module.JobRunner([sys.executable, str(script)])
    job: Any = runner.start("generate", 1, "Stephan", ["generate"])
    done = runner.wait(job.id, timeout=20)
    assert (done.state, done.exit_code) == ("failed", cli.EXIT_INCOMPLETE)
    assert "Waiting" in done.log_tail[0]


def test_review_card_shows_latest_development_packet(
    client: TestClient, db_url: str, setup_db: UUID
) -> None:
    from psycopg.types.json import Jsonb

    ids = _ids(client)
    idea = next(iter(ids.values()))
    packet = {
        "refined_concept": "A refined concept " * 5,
        "audience": "church hospitality teams",
        "product_spec": "A 12 inch acrylic sign with engraved text and standoffs.",
        "materials": ["acrylic"],
        "capabilities": [
            {"capability": "laser engraving", "capability_class": "planned", "note": ""}
        ],
        "variants": [],
        "personalization": "",
        "visual_brief": "A clean lobby sign photographed on a light wall, gold accents.",
        "production_steps": ["design", "engrave"],
        "unit_cost_estimate": [
            {"item": "acrylic blank", "estimate_usd": 6.5, "basis": "supplier list price"},
            {"item": "standoffs", "estimate_usd": 3.25, "basis": "supplier list price"},
        ],
        "price_hypothesis_usd": [39.0, 59.0],
        "risks": ["glare"],
        "open_questions": ["size?"],
        "next_validation_step": "Show two churches a mockup and ask for a price",
        "provenance": {
            "unit_cost_estimate": "estimate",
            "price_hypothesis_usd": "speculation",
            "capabilities": "no equipment assumed owned",
        },
    }
    with psycopg.connect(db_url, autocommit=True) as conn:
        for version, step in ((1, "an older step"), (2, packet["next_validation_step"])):
            conn.execute(
                """INSERT INTO idea_development (idea_id, business_id, version, packet,
                       prompt_version) VALUES (%s, %s, %s, %s, 'd1')""",
                (idea, setup_db, version, Jsonb(packet | {"next_validation_step": step})),
            )
    r = client.post(
        f"/api/ideas/{idea}/send-to-review",
        json={"actor": "Stephan", "reason": "developed"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    items = {i["id"]: i for i in client.get("/api/review").json()["waiting"]}
    dev = items[idea]["development"]
    assert dev["version"] == 2
    assert dev["next_validation_step"] == "Show two churches a mockup and ask for a price"
    assert (dev["price_low_usd"], dev["price_high_usd"]) == (39.0, 59.0)
    assert dev["price_label"] == "speculation"
    assert dev["unit_cost_total_usd"] == 9.75
    assert dev["unit_cost_label"] == "estimate"
    assert dev["capabilities"][0]["capability_class"] == "planned"
    assert dev["capabilities_label"] == "no equipment assumed owned"


def test_activity_reports_calls_from_any_process(client: TestClient, db_url: str) -> None:
    import dataclasses

    from idea_factory.ops.ledger import arm, reserve
    from tests.integration.helpers import make_budget, spec

    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE idea SET created_at = now() - interval '1 hour'")
        a = client.get("/api/activity").json()
        assert a["state"] == "idle"
        assert a["calls"] == []
        assert a["made_last_10m"]["ideas"] == 0

        b = make_budget(conn, "1.00")
        s = dataclasses.replace(spec([b], "0.10"), workflow="art_render")
        by_hand = reserve(conn, s)
        assert arm(conn, by_hand.operation_id)
        job = dataclasses.replace(
            spec([b], "0.10"), idempotency_key="job-abc123def456-k#1", workflow="raw_discovery"
        )
        reserve(conn, job)
        a = client.get("/api/activity").json()
        assert a["state"] == "working"
        assert {(c["workflow"], c["state"], c["source"]) for c in a["calls"]} == {
            ("art_render", "armed", "command line"),
            ("raw_discovery", "reserved", "app job abc123def456"),
        }
        assert "rendering artwork" in a["headline"]
        assert "generating ideas" in a["headline"]

        conn.execute("UPDATE external_operation SET state = 'cancelled', finished_at = now()")
        a = client.get("/api/activity").json()
        assert a["state"] == "between_steps"
        assert a["last_call"]["seconds_ago"] <= 5

        conn.execute("UPDATE external_operation SET finished_at = now() - interval '10 minutes'")
        a = client.get("/api/activity").json()
        assert a["state"] == "idle"
        assert "10 min ago" in a["headline"]

        # A timed suspension counts as a limit only until its deadline passes.
        conn.execute(
            "INSERT INTO usage_gate (environment, backend, state, until, reason) VALUES "
            "('development', 'gate_soon', 'suspended_until', now() + interval '1 hour', 'x'), "
            "('development', 'gate_past', 'suspended_until', now() - interval '1 minute', 'x'), "
            "('development', 'gate_hand', 'suspended_manual', NULL, 'manual')"
        )
        a = client.get("/api/activity").json()
        assert {g["backend"] for g in a["limits"]} == {"gate_soon", "gate_hand"}
