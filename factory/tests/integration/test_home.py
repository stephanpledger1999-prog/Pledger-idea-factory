"""Home and the simpler navigation: recent work across designs, layouts, projects, artwork and
runs; a project's saved product layouts; and runs that wait in line behind a busy job with
the real reason in plain words, then start by themselves."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from idea_factory.api import jobs as jobs_module
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_projects import _FakeJobs, _project, arts  # noqa: F401

pytestmark = pytest.mark.integration
ME = {"actor": "Stephan"}


def test_run_what_names_runs_by_what_they_make() -> None:
    assert jobs_module.run_what(["artwork"]) == "artwork run"
    assert jobs_module.run_what(["ideas"]) == "idea run"
    assert jobs_module.run_what(["business_opportunities"]) == "business idea run"
    assert jobs_module.run_what(["apparel"]) == "product design run"
    assert jobs_module.run_what(["collections"]) == "collection run"
    assert jobs_module.run_what(["artwork"], "develop_brand") == "brand run"


def test_busy_runner_names_the_running_job(tmp_path: Path) -> None:
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(30)\n")
    runner = jobs_module.JobRunner([sys.executable, str(script)])
    assert runner.busy_reason() is None
    ended: list[bool] = []
    runner.on_end(lambda: ended.append(True))
    job = runner.start("make_art", 2, "Stephan", ["make-art"])
    assert job.what == "artwork run"
    assert runner.busy_reason() == "Waiting for the current artwork run to finish"
    with pytest.raises(jobs_module.JobError, match="Waiting for the current artwork run"):
        runner.start("generate", 1, "Stephan", ["generate"])
    runner.cancel_all("test")
    runner.wait(job.id, timeout=20)
    assert runner.busy_reason() is None
    assert ended == [True]


class _BusyJobs(_FakeJobs):
    """A runner with an artwork run going: nothing else can start."""

    def busy_reason(self) -> str | None:
        return "Waiting for the current artwork run to finish"

    def start(self, *a: Any, **kw: Any) -> Any:
        raise jobs_module.JobError("Waiting for the current artwork run to finish")

    def list(self) -> list[Any]:
        return []


def test_run_started_while_busy_waits_with_the_real_reason_then_starts_itself(
    client: TestClient,  # noqa: F811
    arts: list[UUID],  # noqa: F811
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from idea_factory.api import generation
    from idea_factory.api.supervisor import Supervisor

    busy = _BusyJobs()
    monkeypatch.setattr(jobs_module, "JOBS", busy)
    monkeypatch.setattr(generation, "JOBS", busy)
    r = client.post(
        "/api/generation/runs",
        headers=H,
        json={**ME, "config": {"output_types": ["business_opportunities"], "quantity": 2}},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["job"] is None
    assert body["message"] == (
        "Waiting for the current artwork run to finish. Your business idea run is saved and "
        "starts by itself when that ends."
    )
    run_id = body["run"]["id"]
    listed = {x["id"]: x for x in client.get("/api/generation/runs").json()}
    assert listed[run_id]["status"] == "queued"
    assert listed[run_id]["waiting"] == "Waiting for the current artwork run to finish"
    recent = client.get("/api/recent").json()["items"]
    assert any(
        i["kind"] == "run" and i["detail"] == "Waiting for the current artwork run to finish"
        for i in recent
    )

    # The artwork run ends: the app's supervisor starts the waiting run by itself, even with
    # the scheduler switched off (someone asked for this run), and credits whoever queued it.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE generation_run SET requested_by = 'Stephan', "
            "summary = jsonb_set(summary, '{waiting,by}', '\"Dani\"') WHERE id = %s",
            (run_id,),
        )
        conn.execute(
            "INSERT INTO setting (environment, key, value, updated_by) VALUES "
            "('development', 'scheduler.enabled', 'false', 'test')"
        )
    free = _FakeJobs()
    free.busy_reason = lambda: None  # type: ignore[attr-defined]
    free.live_ids = lambda: set()  # type: ignore[attr-defined]
    free.on_end = lambda _f: None  # type: ignore[attr-defined]
    monkeypatch.setattr(jobs_module, "JOBS", free)
    sup = Supervisor(free, db_url)  # type: ignore[arg-type]
    result = sup.tick()
    assert f"started the waiting business idea run {run_id}" in result
    assert free.argv[:3] == ["create", "--run", run_id]
    assert free.what == "business idea run"  # type: ignore[attr-defined]
    assert free.actor == "Dani"  # type: ignore[attr-defined]
    assert sup.tick() == "scheduler switched off (setting scheduler.enabled)"
    with psycopg.connect(db_url) as conn:
        (waiting,) = conn.execute(  # type: ignore[misc]
            "SELECT summary ? 'waiting' FROM generation_run WHERE id = %s", (run_id,)
        ).fetchone()
    assert waiting is False
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DELETE FROM setting WHERE key = 'scheduler.enabled'")


def test_recent_work_and_project_layouts(
    client: TestClient,  # noqa: F811
    arts: list[UUID],  # noqa: F811
    db_url: str,
    setup_db: UUID,  # noqa: F811
) -> None:
    p = _project(client, "Gym tees", arts[:1])
    with psycopg.connect(db_url, autocommit=True) as conn:
        (design,) = conn.execute(  # type: ignore[misc]
            """INSERT INTO studio_design (business_id, title, mode, source_artwork_id, created_by)
               VALUES (%s, 'PR or Die Trying', 'apparel', %s, 'Stephan') RETURNING id""",
            (setup_db, arts[0]),
        ).fetchone()
        (other,) = conn.execute(  # type: ignore[misc]
            """INSERT INTO studio_design (business_id, title, mode, source_artwork_id, created_by)
               VALUES (%s, 'Not in the project', 'apparel', %s, 'Stephan') RETURNING id""",
            (setup_db, arts[2]),
        ).fetchone()
        layout_ids = []
        for d, name in ((design, "Back print"), (other, "Elsewhere")):
            (lid,) = conn.execute(  # type: ignore[misc]
                """INSERT INTO studio_arrangement (business_id, design_id, product, name,
                       print_area, layers, created_by, updated_by)
                   VALUES (%s, %s, 'tee_back', %s, %s, '[]', 'Stephan', 'Stephan')
                   RETURNING id""",
                (setup_db, d, name, Jsonb({"width_in": 12, "height_in": 16})),
            ).fetchone()
            layout_ids.append(str(lid))

    detail = client.get(f"/api/projects/{p['id']}").json()
    assert [x["name"] for x in detail["layouts"]] == ["Back print"]
    assert detail["layouts"][0]["design_id"] == str(design)

    items = client.get("/api/recent").json()["items"]
    kinds = {i["kind"] for i in items}
    assert {"design", "layout", "project", "artwork"} <= kinds
    layout = next(i for i in items if i["id"] == layout_ids[0])
    assert layout["href"] == f"/studio?design={design}&layout={layout_ids[0]}"
    assert layout["detail"] == "Saved tee layout · PR or Die Trying"
    proj = next(i for i in items if i["id"] == p["id"])
    assert proj["href"] == f"/projects?id={p['id']}"
    times = [i["at"] for i in items]
    assert times == sorted(times, reverse=True)
