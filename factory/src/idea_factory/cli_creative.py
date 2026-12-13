"""Command line for Creative Projects and generation runs (ADR 0020).

    create --run RUN_ID            execute a run recorded by the app (or by --config)
    create --config run.json       record and execute a run from a configuration file
    create --preset "Dark fantasy gym apparel"
    analyze --project ID | --artwork ID | --idea ID | --brand ID [--text-only]
    create-project --name NAME --artwork ID ...
    propose-projects               group related work into proposed projects (no model)
    suggest-exclusions             suggestions from repeated low ratings (no model)
    expand-projects                autonomous expansion of projects that have it switched on
    run-due                        run presets and projects whose authorized schedule is due

Runs on the machine with the Claude Code and Codex sign-ins, like every generating command.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

from idea_factory import cli as base
from idea_factory.generation import schedule as sched
from idea_factory.ops.controls import Mode, current_mode
from idea_factory.ops.environment import current_environment
from idea_factory.ops.routing import resolve

RUN_WORKFLOWS = (
    "output_evaluation",
    "creative_profile",
    "name_screening",
    "manufacturing_plan",
    "equipment_research",
)
IMAGE_RUN_WORKFLOWS = ("visual_check", "visual_analysis")


def _needs_images(cfg: Any, action: str | None) -> bool:
    from idea_factory.generation.runs import EXECUTORS, IMAGE_EXECUTORS

    types = cfg.expanded_types()
    if action == "develop_brand":
        return True
    return any(EXECUTORS[t][0] in IMAGE_EXECUTORS for t in types)


def _runtime(
    args: argparse.Namespace,
    conn: Any,
    env: str,
    images: bool,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> Any:
    from idea_factory.generation import (  # noqa: F401 - registers the workflows
        analysis,
        constraints,
        equipment_gen,
        universe,
        visuals,
    )
    from idea_factory.generation.run_engine import Runtime, Target

    for wf in RUN_WORKFLOWS:
        base._ensure_route(conn, env, wf, base.BACKEND, base.DEFAULT_MODEL)
    claude_gate = base._launch_reasoning(args, conn, env, launch=not images, route=base.WORKFLOW)
    codex_gate = None
    if images:
        codex_gate = base._launch_images(args, conn, env, route=base.ART_RENDER)
        for wf in IMAGE_RUN_WORKFLOWS:
            base._ensure_route(conn, env, wf, base.IMAGE_BACKEND, "gpt-image (Codex built-in)")
    else:
        args.assets = str(base._asset_root(conn, getattr(args, "assets", None)))
    business = base._business(conn)
    reasoning = resolve(conn, env, base.WORKFLOW, lambda b: claude_gate.check().allowed)
    if reasoning.target is None:
        print(f"Waiting (reasoning): {reasoning.reason} ({'; '.join(reasoning.skipped)})")
        sys.exit(base.EXIT_INCOMPLETE)
    image_target = None
    if codex_gate is not None:
        d = resolve(conn, env, base.ART_RENDER, lambda b: codex_gate.check().allowed)
        if d.target is None:
            print(f"Waiting (images): {d.reason} ({'; '.join(d.skipped)})")
            sys.exit(base.EXIT_INCOMPLETE)
        image_target = Target(d.target.backend, d.target.model)
    return Runtime(
        conn=conn,
        env=env,
        business=business,
        asset_root=Path(args.assets),
        reasoning=Target(
            reasoning.target.backend,
            model or reasoning.target.model,
            effort or reasoning.target.effort,
        ),
        image=image_target,
        business_profile=str(base._setting(conn, "slice.business_profile")),
        key_prefix=base.job_prefix(),
    )


def _record(conn: Any, business: UUID, args: argparse.Namespace) -> UUID:
    from idea_factory.generation.runs import GenerationConfig, action_config, create_run

    preset_id = None
    preset_cfg = None
    preset_action = None
    data: dict[str, Any] = {}
    if args.preset:
        row = conn.execute(
            """SELECT id, config, action FROM generation_preset
               WHERE business_id = %s AND name = %s""",
            (business, args.preset),
        ).fetchone()
        if row is None:
            sys.exit(f"no preset {args.preset!r}")
        preset_id, data, preset_action = row[0], dict(row[1]), row[2]
        preset_cfg = GenerationConfig.model_validate(data)
    if args.config:
        data |= json.loads(Path(args.config).read_text(encoding="utf-8"))
    cfg = action_config(args.action, data) if args.action else GenerationConfig.model_validate(data)
    prep = create_run(
        conn,
        business,
        cfg,
        requested_by=args.by,
        preset_id=preset_id,
        preset_cfg=preset_cfg,
        action=args.action or preset_action,
        origin=getattr(args, "origin", "manual"),
    )
    for c in prep.conflicts:
        print(f"conflict  {c.get('kind')}: {c.get('message')}")
    if prep.status == "blocked":
        print(f"Run {prep.run_id} blocked: its constraints cannot be satisfied.")
        sys.exit(base.EXIT_INCOMPLETE)
    print(f"Recorded run {prep.run_id}")
    return prep.run_id


def _analyze_dna_results(args: argparse.Namespace, conn: Any, business: UUID, run_id: UUID) -> None:
    """A run made from Artwork DNA (ADR 0035): analyse what it made and compare it with
    the requested DNA, in a child process (its own calls, its own gate checks)."""
    import subprocess

    from idea_factory.knowledge import dna_store as ds

    g = ds.generation_for_run(conn, business, run_id)
    if g is None or not g["analyze_results"] or not ds.run_artworks(conn, business, run_id):
        return
    by = conn.execute("SELECT requested_by FROM generation_run WHERE id = %s", (run_id,)).fetchone()
    extra = ["--log-dir", args.log_dir] if getattr(args, "log_dir", None) else []
    if getattr(args, "assets", None):
        extra += ["--assets", str(args.assets)]
    print("Analysing the DNA of what this run made, to compare it with the requested DNA:")
    out = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "idea_factory.cli", "analyze-dna", "--run", str(run_id),
         "--by", str(by[0] if by else "factory"), *extra],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    sys.stdout.write(out.stdout)
    sys.stderr.write(out.stderr[-2000:])


def cmd_create(args: argparse.Namespace) -> None:
    from dbos import DBOS

    from idea_factory.generation.run_engine import execute
    from idea_factory.generation.runs import GenerationConfig

    env = current_environment()
    conn = base._conn()
    business = base._business(conn)
    if not args.run and not (args.config or args.preset or args.action):
        sys.exit("give --run, --config, --preset or --action")
    run_id = UUID(args.run) if args.run else _record(conn, business, args)
    row = conn.execute(
        "SELECT config, action, status FROM generation_run WHERE id = %s", (run_id,)
    ).fetchone()
    if row is None:
        sys.exit("no such run")
    if row[2] == "blocked":
        print("This run is blocked by conflicting constraints; see its conflicts.")
        sys.exit(base.EXIT_INCOMPLETE)
    cfg = GenerationConfig.model_validate(row[0])
    if job := base.job_prefix():
        conn.execute(
            "UPDATE generation_run SET job_id = %s WHERE id = %s",
            (job.removeprefix("job-").rstrip("-"), run_id),
        )
    try:
        rt = _runtime(
            args,
            conn,
            env,
            _needs_images(cfg, row[1]),
            model=cfg.reasoning_model,
            effort=cfg.reasoning_effort,
        )
    except SystemExit as stop:
        from idea_factory.ops.usage_gate import claude_paused

        # Only a usage pause ends by itself; a backend switched off in Settings does not,
        # and a run waiting on it would be retried forever.
        if stop.code == base.EXIT_INCOMPLETE and claude_paused(conn, env):
            # No backend can take it now (a usage pause): keep it in line so the app
            # starts it by itself when the pause ends, instead of leaving it stuck.
            conn.execute(
                """UPDATE generation_run
                   SET summary = summary || jsonb_build_object('waiting', jsonb_build_object(
                         'reason', 'Waiting for the usage pause to end', 'since', now(),
                         'by', requested_by))
                   WHERE id = %s AND status IN ('queued', 'partial', 'stopped')""",
                (run_id,),
            )
        raise
    try:
        summary = execute(rt, run_id)
        for s in summary.get("slices", []):
            print(
                f"{s['output_type']:<22} asked {s['count']:<3} made {s.get('made', 0):<3} "
                f"excluded {s.get('excluded', 0)}  {s.get('status', '')}"
            )
        for m in summary.get("unsatisfied", []):
            print(f"not satisfied: {m}")
        print(f"Run {run_id}: {summary.get('status')}")
        _analyze_dna_results(args, conn, business, run_id)
        if summary.get("status") != "done":
            sys.exit(base.EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_analyze(args: argparse.Namespace) -> None:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.analysis import analyze_subject

    kinds = [
        (k, getattr(args, k)) for k in ("project", "artwork", "idea", "brand") if getattr(args, k)
    ]
    if len(kinds) != 1:
        sys.exit("name exactly one of --project, --artwork, --idea, --brand")
    kind, sid = kinds[0]
    env = current_environment()
    conn = base._conn()
    rt = _runtime(args, conn, env, not args.text_only)
    try:
        key = base.job_prefix() + uuid.uuid4().hex
        req = {
            "business_id": str(rt.business),
            "environment": env,
            "subject_kind": kind,
            "subject_id": str(UUID(sid)),
            "reasoning_backend": rt.reasoning.backend,
            "reasoning_model": rt.reasoning.model,
            "reasoning_effort": rt.reasoning.effort,
            "idempotency_key": key,
            "asset_root": str(rt.asset_root),
            "by": args.by,
            "image_backend": rt.image.backend if rt.image else None,
            "member_ids": args.member or [],
        }
        with SetWorkflowID(f"{base.job_prefix()}analyze-{key.removeprefix(base.job_prefix())}"):
            result = DBOS.start_workflow(analyze_subject, req).get_result()
        print(json.dumps(result))
        if result.get("status") != "done":
            sys.exit(base.EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_create_project(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.projects import add_members, create_project

    with base._conn() as conn:
        business = base._business(conn)
        pid = create_project(
            conn,
            business,
            name=args.name,
            by=args.by,
            kind=args.kind,
            description=args.description or "",
        )
        items = [("artwork", UUID(a)) for a in args.artwork or []] + [
            ("idea", UUID(i)) for i in args.idea or []
        ]
        res = add_members(conn, business, pid, items, by=args.by)
        print(f"project {pid}: {res['added']} added")


def cmd_propose_projects(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.projects import propose

    with base._conn() as conn:
        print(json.dumps(propose(conn, base._business(conn))))


def cmd_suggest_exclusions(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.projects import suggest_exclusions

    with base._conn() as conn:
        print(f"{suggest_exclusions(conn, base._business(conn))} new suggestion(s)")


def _autonomy_runs(conn: Any, business: UUID, by: str, *, due_only: bool = False) -> list[UUID]:
    """Record one complementary run per project with autonomous generation switched on,
    within its weekly limit. Gaps come from the project's profile. `due_only` (run-due)
    also honours each project's daily/weekly schedule."""
    from idea_factory.generation.runs import action_config, create_run

    out: list[UUID] = []
    for pid, name, autonomy in sched.autonomy_projects(conn, business):
        weekly = int(autonomy.get("weekly_limit", 6))
        per_run = int(autonomy.get("per_run", 2))
        room = sched.project_room(conn, pid, weekly)
        if room <= 0:
            print(f"{name}: weekly limit reached")
            continue
        if due_only and not sched.project_due(conn, pid, autonomy.get("schedule")):
            print(f"{name}: not due yet ({autonomy.get('schedule') or 'weekly'})")
            continue
        outputs = autonomy.get("outputs") or ["artwork"]
        cfg = action_config(
            "complementary",
            {
                "project_id": str(pid),
                "exploration": "project",
                "output_types": outputs,
                "quantity": min(per_run, room),
                "originality": 4,
            },
            keep_outputs=True,
        )
        prep = create_run(
            conn, business, cfg, requested_by=by, action="complementary", origin="autonomous"
        )
        print(f"{name}: run {prep.run_id} {prep.status}")
        if prep.status == "queued":
            out.append(prep.run_id)
    return out


def _run_many(args: argparse.Namespace, run_ids: list[UUID]) -> None:
    from dbos import DBOS

    from idea_factory.generation.run_engine import Target, execute
    from idea_factory.generation.runs import GenerationConfig

    if not run_ids:
        print("Nothing to run.")
        return
    env = current_environment()
    conn = base._conn()
    rows = {
        r[0]: r
        for r in conn.execute(
            "SELECT id, config, action FROM generation_run WHERE id = ANY(%s)", (run_ids,)
        )
    }
    images = any(_needs_images(GenerationConfig.model_validate(r[1]), r[2]) for r in rows.values())
    rt = _runtime(args, conn, env, images)
    incomplete = False
    try:
        default = rt.reasoning
        if job := base.job_prefix():
            conn.execute(
                "UPDATE generation_run SET job_id = %s WHERE id = ANY(%s)",
                (job.removeprefix("job-").rstrip("-"), run_ids),
            )
        for rid in run_ids:
            cfg = GenerationConfig.model_validate(rows[rid][1])
            # Each run uses the model and effort its configuration recorded.
            rt.reasoning = Target(
                default.backend,
                cfg.reasoning_model or default.model,
                cfg.reasoning_effort or default.effort,
            )
            summary = execute(rt, rid)
            print(f"run {rid}: {summary.get('status')}")
            incomplete = incomplete or summary.get("status") != "done"
            if summary.get("status") == "stopped":
                break
    finally:
        DBOS.destroy()
        conn.close()
    if incomplete:
        sys.exit(base.EXIT_INCOMPLETE)


def cmd_expand_projects(args: argparse.Namespace) -> None:
    conn = base._conn()
    ids = _autonomy_runs(conn, base._business(conn), args.by)
    conn.close()
    _run_many(args, ids)


def cmd_run_due(args: argparse.Namespace) -> None:
    """Presets whose authorized schedule is due, plus project autonomy. The app's scheduler
    (api/supervisor.py) calls this as a job when something is due; Task Scheduler can too.
    Nothing is recorded while the factory is paused or stopped: the schedule stays due and
    runs once the factory is resumed."""
    from idea_factory.generation.runs import GenerationConfig, create_run

    env = current_environment()
    conn = base._conn()
    mode = current_mode(conn, env)[0]
    if mode is not Mode.RUNNING:
        print(f"Nothing started: the factory is {mode.value}.")
        conn.close()
        return
    business = base._business(conn)
    ids: list[UUID] = []
    for pid, name, config, action in sched.due_presets(conn, business):
        if not sched.claim_preset(conn, pid):
            print(f"preset {name}: already started by another scheduler")
            continue
        cfg = GenerationConfig.model_validate(config)
        prep = create_run(
            conn,
            business,
            cfg,
            requested_by=f"schedule ({name})",
            preset_id=pid,
            preset_cfg=cfg,
            action=action,
            origin="schedule",
        )
        print(f"preset {name}: run {prep.run_id} {prep.status}")
        if prep.status == "queued":
            ids.append(prep.run_id)
    ids += _autonomy_runs(conn, business, args.by, due_only=True)
    conn.close()
    _run_many(args, ids)


def add_commands(sub: Any, image_args: Callable[[argparse.ArgumentParser], None]) -> None:
    s = sub.add_parser("create", help="run the Generation Control Center configuration")
    s.add_argument("--run", help="a run recorded by the app")
    s.add_argument("--config", help="JSON file with a generation configuration")
    s.add_argument("--preset", help="a saved preset's name")
    s.add_argument("--action", help="a contextual action, e.g. develop_brand")
    s.add_argument("--by", default="command line")
    image_args(s)
    s.set_defaults(func=cmd_create)

    s = sub.add_parser("analyze", help="build the creative profile of a project or concept")
    for k in ("project", "artwork", "idea", "brand"):
        s.add_argument(f"--{k}")
    s.add_argument("--member", action="append", help="only these project members (ids)")
    s.add_argument("--text-only", action="store_true", help="do not look at the images")
    s.add_argument("--by", default="command line")
    image_args(s)
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("create-project", help="group existing artwork and ideas")
    s.add_argument("--name", required=True)
    s.add_argument("--kind", default="project", choices=["project", "album", "board", "collection"])
    s.add_argument("--description")
    s.add_argument("--artwork", nargs="*")
    s.add_argument("--idea", nargs="*")
    s.add_argument("--by", default="command line")
    s.set_defaults(func=cmd_create_project)

    s = sub.add_parser("propose-projects", help="propose projects from related work")
    s.set_defaults(func=cmd_propose_projects)
    s = sub.add_parser("suggest-exclusions", help="suggest exclusions from low ratings")
    s.set_defaults(func=cmd_suggest_exclusions)

    for name, fn, text in (
        ("expand-projects", cmd_expand_projects, "autonomous expansion of enabled projects"),
        ("run-due", cmd_run_due, "run due scheduled presets and project autonomy"),
    ):
        s = sub.add_parser(name, help=text)
        s.add_argument("--by", default="autonomous expansion")
        image_args(s)
        s.set_defaults(func=fn)
