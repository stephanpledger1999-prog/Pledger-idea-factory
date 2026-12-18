"""Command line for the M2 slice: set up, generate, search, report, stop and resume.

    uv run python -m idea_factory.cli setup --profile-file profile.txt
    uv run python -m idea_factory.cli authorize-subscription --by "Stephan"
    uv run python -m idea_factory.cli generate --ideas 30
    uv run python -m idea_factory.cli search "anniversary gifts for churches"
    uv run python -m idea_factory.cli report --hours 24
    uv run python -m idea_factory.cli stop --reason "checking output"
    uv run python -m idea_factory.cli resume --by "Stephan"

Generation uses the Claude Code CLI on the signed-in subscription and must run on the
machine where that sign-in lives (Stephan's PC), never in a cloud container. It never
uses a paid API: the only route created here is the subscription backend, with automatic
fallback disabled. Needs DATABASE_URL (development database) and FACTORY_ENV=development.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.db.migrations import apply_all
from idea_factory.knowledge.assets import store_file
from idea_factory.knowledge.embeddings import (
    active_embedder,
    active_model,
    combine_lexical,
    get_embedder,
)
from idea_factory.knowledge.ideas import Lane
from idea_factory.knowledge.metrics import compute, render_markdown
from idea_factory.knowledge.search import ensure_vector_index, search
from idea_factory.knowledge.structure import overused, unlabelled
from idea_factory.knowledge.themes import active_theme_names, consolidate_themes
from idea_factory.ops.controls import (
    Mode,
    current_mode,
    emergency_stop,
    ensure_control_row,
    set_mode,
)
from idea_factory.ops.environment import (
    assert_database_matches,
    assert_process_safe,
    current_environment,
    mark_database,
)
from idea_factory.ops.routing import Route, authorize_backend, resolve, save_route

BACKEND = "claude_cli"
WORKFLOW = "raw_discovery"
CURATION = "theme_curation"
VISUAL = "visual_concept"
LABELING = "structure_labeling"
ART_BRIEFS = "art_briefs"
ART_RENDER = "art_render"
BRAND_CONCEPT = "brand_concept"
BRAND_RENDER = "brand_render"
QUALIFY = "qualification"
UNIVERSE_CONCEPT = "universe_concept"
CHARACTER_RENDER = "character_render"
DEVELOP = "development"
SLOGANS = "slogan_writing"
# Workflows that run on the reasoning backend (Claude Code on the subscription).
REASONING_WORKFLOWS = (
    WORKFLOW,
    CURATION,
    LABELING,
    ART_BRIEFS,
    BRAND_CONCEPT,
    QUALIFY,
    UNIVERSE_CONCEPT,
    DEVELOP,
    "topic_discovery",
    SLOGANS,
    "brand_writing",
)
# Workflows that run on the image backend (Codex on the ChatGPT plan).
IMAGE_WORKFLOWS = (
    VISUAL,
    ART_RENDER,
    BRAND_RENDER,
    CHARACTER_RENDER,
    "colorway_render",
    "studio_render",
)
IMAGE_BACKEND = "codex_cli"
DEFAULT_STYLE = (
    "premium, clean product photography; brand palette black, charcoal and metallic "
    "gold where it suits the product"
)
DEFAULT_MODEL = "sonnet"
EMBEDDER = "hashing-v1-512"
LANE_SPLIT = {Lane.ESTABLISHED: 35, Lane.ADJACENT: 30, Lane.EXPERIMENTAL: 35}
DEFAULT_PROFILE = (
    "Pledger Customs: a creative manufacturing and design studio. Customization, printing, "
    "engraving and apparel are where it starts, but it also creates original artwork, "
    "apparel and headwear designs, premium products, collections and whole new brands. "
    "Brand colors black, charcoal and metallic gold apply to Pledger Customs itself, not to "
    "every product or brand it creates. Church partnerships are one entry strategy, not the "
    "limit. No equipment ownership is confirmed yet, so ideas may use any medium, including "
    "outsourced manufacturing; feasibility is checked later."
)


JOB_ID_ENV = "FACTORY_JOB_ID"


def job_prefix() -> str:
    """Prefix for workflow IDs and idempotency keys of a run started by the command center.

    The app sets FACTORY_JOB_ID for the runs it starts, so it can cancel exactly that
    run's durable workflows and settle exactly its operations, and never another run's.
    """
    job = os.environ.get(JOB_ID_ENV, "")
    if not job:
        return ""
    if not re.fullmatch(r"[0-9a-f]{12}", job):
        sys.exit(f"{JOB_ID_ENV} must be 12 lowercase hex characters")
    return f"job-{job}-"


def _conn() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    return psycopg.connect(url, autocommit=True)


DEFAULT_TIMEOUT_S = 600.0
EXIT_INCOMPLETE = 2  # the run stopped early or produced nothing; see its output


def _timeout(conn: psycopg.Connection, env: str, workflow: str, given: float | None) -> float:
    """--timeout wins; otherwise the route's saved timeout (editable in the app)."""
    if given is not None:
        return given
    row = conn.execute(
        "SELECT timeout_s FROM execution_route WHERE environment = %s AND workflow = %s",
        (env, workflow),
    ).fetchone()
    return float(row[0]) if row else DEFAULT_TIMEOUT_S


def _ensure_route(
    conn: psycopg.Connection, env: str, workflow: str, backend: str, model: str
) -> None:
    """Give a workflow its default route if it has none (a database upgraded by the app,
    without `setup`). An existing route, perhaps edited in the app, is never changed."""
    if conn.execute(
        "SELECT 1 FROM execution_route WHERE environment = %s AND workflow = %s",
        (env, workflow),
    ).fetchone():
        return
    save_route(
        conn,
        env,
        Route(
            workflow,
            backend,
            model,
            None,
            allow_automatic_fallback=False,
            timeout_s=int(DEFAULT_TIMEOUT_S),
        ),
        updated_by="default route",
    )


def _setting(conn: psycopg.Connection, key: str) -> Any:
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s",
        (current_environment(), key),
    ).fetchone()
    return None if row is None else row[0]


def _put_setting(conn: psycopg.Connection, key: str, value: Any, *, by: str) -> None:
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (current_environment(), key, Jsonb(value), by),
    )


def _asset_root(conn: psycopg.Connection, explicit: str | None) -> Path:
    """--assets, else the shared `assets.root` setting, else FACTORY_ASSET_ROOT, else ./assets.

    The dashboard reads the same setting, so the CLI and the app use one asset store.
    """
    if explicit:
        return Path(explicit).resolve()
    value = _setting(conn, "assets.root") or os.environ.get("FACTORY_ASSET_ROOT")
    return Path(value or "assets").resolve()


def _guard(
    conn: psycopg.Connection, business: UUID, output_type: str, count: int, mode: str
) -> Any:
    """The person's exclusions (global, mode) apply to the direct commands too (ADR 0020,
    ADR 0023): see `generation.guard`. Exits (incomplete) when they block the command."""
    from idea_factory.generation.guard import Blocked, CommandGuard

    try:
        return CommandGuard.start(
            conn,
            business,
            output_type,
            count,
            mode,
            job_id=job_prefix().removeprefix("job-").rstrip("-") or None,
        )
    except Blocked as e:
        print(f"Not running: {e}.")
        sys.exit(EXIT_INCOMPLETE)


def _check_source(
    conn: psycopg.Connection, kind: str, item_id: UUID, action: str, mode: str | None = None
) -> None:
    """Refuse a held source, or one that matches a strict exclusion now (ADR 0023)."""
    from idea_factory.generation.guard import Blocked, check_source

    try:
        check_source(conn, kind, item_id, action=action, mode=mode)
    except Blocked as e:
        print(f"Not running: {e}.")
        sys.exit(EXIT_INCOMPLETE)


def _source_ok(
    conn: psycopg.Connection, kind: str, item_id: UUID, action: str, mode: str | None = None
) -> bool:
    """Like _check_source, for batch commands: report and skip instead of exiting."""
    from idea_factory.generation.guard import Blocked, check_source

    try:
        check_source(conn, kind, item_id, action=action, mode=mode)
    except Blocked as e:
        print(f"skipped: {e}")
        return False
    return True


def _finish_guard(
    guard: Any,
    result: dict[str, Any],
    kind: str,
    items: list[Any],
    extra: dict[str, list[Any]] | None = None,
) -> None:
    """Close the command's run, or check its outputs if exclusions appeared meanwhile."""
    held = guard.finish(result, kind, items, extra)
    for h in held:
        print(f"held (exclusion added while this ran): {h}")


def _artwork_items(conn: psycopg.Connection, made: list[dict[str, Any]]) -> list[Any]:
    ids = [UUID(a["id"]) for a in made if a.get("id")]
    if not ids:
        return []
    rows = conn.execute(
        "SELECT id, title, concat_ws(' ', description, style, subject) FROM artwork "
        "WHERE id = ANY(%s)",
        (ids,),
    ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def _mode_room(conn: psycopg.Connection, env: str, name: str, business: UUID, wanted: int) -> int:
    """Apply the creative mode's switch and caps; exit (incomplete) when nothing is allowed."""
    from idea_factory.knowledge.modes import allowance

    a = allowance(conn, env, name, business, wanted)
    if a.allowed <= 0:
        print(f"Not running: {a.reason}.")
        sys.exit(EXIT_INCOMPLETE)
    if a.allowed < wanted:
        print(f"Mode {name!r} allows {a.allowed} of {wanted} now ({a.reason}).")
    return a.allowed


def _business(conn: psycopg.Connection) -> UUID:
    value = _setting(conn, "slice.business_id")
    if value is None:
        sys.exit("run `setup` first")
    return UUID(value)


def cmd_setup(args: argparse.Namespace) -> None:
    env = current_environment()
    with _conn() as conn:
        apply_all(conn)
        mark_database(conn, env, actor="setup")
        ensure_control_row(conn, env)
        if _setting(conn, "slice.business_id") is None:
            ws = conn.execute(
                "INSERT INTO workspace (name, environment) VALUES ('Pledger', %s) RETURNING id",
                (env,),
            ).fetchone()
            assert ws is not None  # noqa: S101
            biz = conn.execute(
                """INSERT INTO business (workspace_id, name, kind)
                   VALUES (%s, 'Pledger Customs', 'operating') RETURNING id""",
                (ws[0],),
            ).fetchone()
            assert biz is not None  # noqa: S101
            _put_setting(conn, "slice.business_id", str(biz[0]), by="setup")
        profile = Path(args.profile_file).read_text("utf-8") if args.profile_file else None
        if args.refresh_profile:
            profile = DEFAULT_PROFILE
        if profile or _setting(conn, "slice.business_profile") is None:
            _put_setting(conn, "slice.business_profile", profile or DEFAULT_PROFILE, by="setup")
        for workflow in REASONING_WORKFLOWS:
            save_route(
                conn,
                env,
                Route(
                    workflow,
                    BACKEND,
                    args.model,
                    args.effort,
                    allow_automatic_fallback=False,
                    timeout_s=int(DEFAULT_TIMEOUT_S),
                ),
                updated_by="setup",
            )
        from idea_factory.knowledge.modes import seed

        seed(conn, env, by="setup")
        for workflow in IMAGE_WORKFLOWS:
            save_route(
                conn,
                env,
                Route(
                    workflow,
                    IMAGE_BACKEND,
                    "gpt-image (Codex built-in)",
                    None,
                    allow_automatic_fallback=False,
                    timeout_s=int(DEFAULT_TIMEOUT_S),
                ),
                updated_by="setup",
            )
        emb = get_embedder(EMBEDDER)
        ensure_vector_index(conn, emb.name, emb.dims)
    print("Set up. Next: authorize-subscription --by <your name>, then generate.")


def cmd_authorize(args: argparse.Namespace) -> None:
    with _conn() as conn:
        authorize_backend(
            conn,
            current_environment(),
            BACKEND,
            "subscription_usage",
            authorized_by=args.by,
            enabled=True,
            note="Claude Code CLI on the signed-in subscription; paid API not authorized",
        )
    print(f"Subscription backend authorized by {args.by}.")


def _lanes(batches: int) -> list[Lane]:
    """Spread batches over lanes in the configured split, interleaved."""
    total = sum(LANE_SPLIT.values())
    quota = {lane: round(batches * share / total) for lane, share in LANE_SPLIT.items()}
    while sum(quota.values()) < batches:
        quota[Lane.ESTABLISHED] += 1
    out: list[Lane] = []
    while len(out) < batches:
        for lane in LANE_SPLIT:
            if quota[lane] > 0 and len(out) < batches:
                out.append(lane)
                quota[lane] -= 1
    return out


def _launch_reasoning(
    args: argparse.Namespace,
    conn: psycopg.Connection,
    env: str,
    *,
    launch: bool = True,
    route: str = WORKFLOW,
) -> Any:
    """Register the Claude Code subscription backend (and launch DBOS). Returns the gate."""
    from idea_factory.adapters.claude_cli import ClaudeCliConfig, ClaudeCliRunner
    from idea_factory.adapters.claude_cli.provider import claude_cli_provider
    from idea_factory.generation import (  # noqa: F401 - registers the workflows
        art,
        brand,
        brand_writing,
        curation,
        qualification,
        slogans,
        structure_labeling,
        workflow,
    )
    from idea_factory.ops import dispatch
    from idea_factory.ops.usage_gate import PgUsageGate

    url = os.environ["DATABASE_URL"]
    assert_database_matches(conn, env)
    if current_mode(conn, env)[0] is not Mode.RUNNING:
        sys.exit("controls are not running; use `resume` first")
    binary = shutil.which("claude")
    if not binary:
        sys.exit("Claude Code CLI not found on PATH")
    if route in REASONING_WORKFLOWS:
        _ensure_route(conn, env, route, BACKEND, DEFAULT_MODEL)
    gate = PgUsageGate(conn, env, BACKEND)
    runner = ClaudeCliRunner(
        ClaudeCliConfig(
            binary=binary,
            timeout_s=_timeout(conn, env, route, args.timeout),
            max_concurrency=1,
            log_dir=Path(args.log_dir),
        ),
        gate,
    )
    dispatch.register_provider(BACKEND, claude_cli_provider(runner))
    if launch:
        _launch_dbos(url)
    return gate


def cmd_generate(args: argparse.Namespace) -> None:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.workflow import raw_discovery

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env)
    business = _business(conn)
    profile = str(_setting(conn, "slice.business_profile"))
    if args.ideas > 0:
        args.ideas = _mode_room(conn, env, "ideas", business, args.ideas)
    batches = -(-args.ideas // args.per_call) if args.ideas > 0 else 0
    strategies = _strategies(args.strategy)
    # Legacy text ideas get the same exclusion protection as every other entry point
    # (ADR 0023): screened after each batch, exclusions written into the prompt.
    guard = _guard(conn, business, "ideas", args.ideas, "ideas")
    unscreened: list[UUID] = []
    held = 0
    stored = 0
    requested = 0
    stopped_early = False
    last_target: Any = None

    def screen(ids: list[UUID], target: Any) -> bool:
        nonlocal held
        from idea_factory.generation.guard import screen_ideas

        if not ids or guard.run_id is None:
            return True
        out = screen_ideas(
            conn,
            env,
            guard.run_id,
            ids,
            backend=target.backend,
            model=target.model,
            effort=target.effort,
            key_prefix=job_prefix(),
        )
        held += int(out["excluded"])
        if out["excluded"]:
            print(f"Held {out['excluded']} ideas that matched an exclusion.")
        if out.get("status") != "done":
            print(f"Exclusion check did not finish ({out['status']}); those ideas are held.")
            return False
        return True

    try:
        for n, lane in enumerate(_lanes(batches), start=1):
            count = min(args.per_call, args.ideas - requested)  # the last batch may be smaller
            requested += count
            strategy = strategies[(n - 1) % len(strategies)]
            decision = resolve(conn, env, WORKFLOW, lambda b: gate.check().allowed)
            if decision.target is None:
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
                stopped_early = True
                break
            last_target = decision.target
            if guard.refresh():
                # The first exclusion appeared while this command ran: what it already
                # stored is checked now, before anything more is made.
                print("An exclusion was added during this run; checking earlier ideas.")
                checked = screen(unscreened, decision.target)
                unscreened = []  # screened, or held by the check when it could not finish
                if not checked:
                    stopped_early = True
                    break
            recent = [
                r[0]
                for r in conn.execute(
                    """SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id
                   AND v.version = i.current_version WHERE i.business_id = %s AND i.lane = %s
                   ORDER BY i.created_at DESC LIMIT 30""",
                    (business, lane.value),
                )
            ]
            req = {
                "business_id": str(business),
                "environment": env,
                "lane": lane.value,
                "count": count,
                "business_profile": profile,
                "backend": BACKEND,
                "model": decision.target.model,
                "effort": decision.target.effort,
                "category": "subscription_usage",
                "budget_ids": [],  # subscription usage is not money
                "estimate_usd": "0",
                "idempotency_key": job_prefix() + uuid.uuid4().hex,
                "avoid_titles": recent,
                "existing_themes": active_theme_names(conn, business),
                "embedder": active_model(conn, env),
                "strategy": strategy,
                "overused_structures": overused(conn, business),
            }
            direction = guard.direction()
            if direction:
                req["focus"] = direction
            key = str(req["idempotency_key"]).removeprefix(job_prefix())
            with SetWorkflowID(f"{job_prefix()}slice-{key}"):
                result = DBOS.start_workflow(raw_discovery, req).get_result()
            last = result["attempts"][-1] if result["attempts"] else {}
            stored += int(last.get("stored", 0))
            print(
                f"[{n}/{batches}] {lane.value} / {strategy}: {result['status']} "
                f"{json.dumps({k: v for k, v in last.items() if k != 'replayed'})}"
            )
            new_ids = _ideas_from(conn, str(req["idempotency_key"]))
            if guard.run_id is None:
                unscreened += new_ids
            elif not screen(new_ids, decision.target):
                stopped_early = True
                break
            if result["status"] not in ("stored", "unusable_output"):
                print("Stopping this run; the work can be resumed later.")
                stopped_early = True
                break
        # Also when the run stopped early (usage limit, pause, failure): ideas stored before
        # an exclusion appeared are never left active unchecked.
        if unscreened and (guard.run_id is not None or guard.refresh()):
            print("An exclusion was added during this run; checking its ideas.")
            target = last_target or resolve(conn, env, WORKFLOW, lambda b: True).target
            if target is None or not screen(unscreened, target):
                # Unchecked ideas never stay in the library: hold them.
                for idea_id in unscreened:
                    conn.execute(
                        "UPDATE idea SET status = 'quarantined' WHERE id = %s "
                        "AND status = 'active'",
                        (idea_id,),
                    )
                stopped_early = True
        guard.close(
            {"status": "partial" if stopped_early else "done", "stored": stored, "held": held}
        )
        print(f"Stored {stored} ideas this run." + (f" {held} held by exclusions." if held else ""))
        if stopped_early or (batches and not stored):
            # A non-zero exit lets callers (the command center) show the run did not finish.
            sys.exit(EXIT_INCOMPLETE)
        if not args.no_label:
            _label(conn, env, business, gate, limit=10_000, batch=25)
        if not args.no_curate:
            _curate(conn, env, business, gate, args.target_themes)
    finally:
        DBOS.destroy()
        conn.close()


def _ideas_from(conn: psycopg.Connection, idempotency_key: str) -> list[UUID]:
    """Active ideas stored by the workflow with this idempotency key."""
    return [
        r[0]
        for r in conn.execute(
            """SELECT DISTINCT v.idea_id FROM idea_version v
               JOIN external_operation o ON o.id = v.operation_id
               JOIN idea i ON i.id = v.idea_id
               WHERE o.idempotency_key LIKE %s AND i.status = 'active'""",
            (idempotency_key + "/%",),
        )
    ]


def _strategies(choice: str) -> list[str]:
    from idea_factory.generation.strategies import DEFAULT_ROTATION, get

    if choice == "rotate":
        return list(DEFAULT_ROTATION)
    names = [c.strip() for c in choice.split(",") if c.strip()]
    for name in names:
        get(name)
    return names


def _label(
    conn: psycopg.Connection, env: str, business: UUID, gate: Any, *, limit: int, batch: int
) -> int:
    """Label the structure of unlabelled ideas, `batch` per call. Returns how many."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.structure_labeling import structure_labeling

    done = 0
    while done < limit:
        items = unlabelled(conn, business, min(batch, limit - done))
        if not items:
            break
        decision = resolve(conn, env, LABELING, lambda b: gate.check().allowed)
        if decision.target is None:
            print(f"Structure labelling waiting: {decision.reason}")
            break
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business),
            "environment": env,
            "backend": decision.target.backend,
            "model": decision.target.model,
            "effort": decision.target.effort,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "items": [{**it, "idea_id": str(it["idea_id"])} for it in items],
        }
        with SetWorkflowID(f"{job_prefix()}label-{key}"):
            result = DBOS.start_workflow(structure_labeling, req).get_result()
        print(f"Structure labels: {json.dumps(result)}")
        if result.get("status") != "stored" or not result.get("labelled"):
            break
        done += int(result["labelled"])
    return done


def cmd_label(args: argparse.Namespace) -> None:
    from dbos import DBOS

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env, route=LABELING)
    try:
        n = _label(conn, env, _business(conn), gate, limit=args.limit, batch=args.batch)
        print(f"Labelled {n} ideas.")
    finally:
        DBOS.destroy()
        conn.close()


def _curate(conn: psycopg.Connection, env: str, business: UUID, gate: Any, target: int) -> None:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.curation import curate_themes

    decision = resolve(conn, env, CURATION, lambda b: gate.check().allowed)
    if decision.target is None:
        print(f"Theme curation waiting: {decision.reason}")
        return
    key = uuid.uuid4().hex
    req = {
        "business_id": str(business),
        "environment": env,
        "backend": decision.target.backend,
        "model": decision.target.model,
        "effort": decision.target.effort,
        "category": "subscription_usage",
        "idempotency_key": job_prefix() + key,
        "target_themes": target,
    }
    with SetWorkflowID(f"{job_prefix()}curate-{key}"):
        result = DBOS.start_workflow(curate_themes, req).get_result()
    print(f"Theme curation: {json.dumps(result)}")


def cmd_authorize_codex(args: argparse.Namespace) -> None:
    with _conn() as conn:
        authorize_backend(
            conn,
            current_environment(),
            IMAGE_BACKEND,
            "subscription_usage",
            authorized_by=args.by,
            enabled=True,
            note="OpenAI Codex CLI on the signed-in ChatGPT plan; OpenAI API key not authorized",
        )
    print(f"Codex image backend authorized by {args.by}.")


def _launch_images(
    args: argparse.Namespace, conn: psycopg.Connection, env: str, *, route: str = VISUAL
) -> Any:
    from idea_factory.adapters.codex_cli import CodexConfig, CodexRunner
    from idea_factory.adapters.codex_cli.provider import codex_image_provider
    from idea_factory.generation import art, brand, visuals  # noqa: F401 - registers workflows
    from idea_factory.ops import dispatch
    from idea_factory.ops.usage_gate import PgUsageGate

    url = os.environ["DATABASE_URL"]
    assert_database_matches(conn, env)
    if current_mode(conn, env)[0] is not Mode.RUNNING:
        sys.exit("controls are not running; use `resume` first")
    binary = shutil.which("codex")
    if not binary:
        sys.exit("Codex CLI not found on PATH")
    if route in IMAGE_WORKFLOWS:
        _ensure_route(conn, env, route, IMAGE_BACKEND, "gpt-image (Codex built-in)")
    gate = PgUsageGate(conn, env, IMAGE_BACKEND)
    runner = CodexRunner(
        CodexConfig(
            binary=binary,
            timeout_s=_timeout(conn, env, route, args.timeout),
            log_dir=Path(args.log_dir),
        ),
        gate,
    )
    args.assets = str(_asset_root(conn, args.assets))
    dispatch.register_provider(IMAGE_BACKEND, codex_image_provider(runner, Path(args.assets)))
    _launch_dbos(url)
    return gate


def dbos_executor_id() -> str:
    """The DBOS executor a process runs as; DBOS.launch() recovers only that executor's
    unfinished workflows.

    A command center job is its own executor (`job-<id>`). With the shared default every
    job recovered every earlier job's unfinished workflows and ran them in the background
    of unrelated work: an abandoned brand run's calls kept coming back in later runs and
    competed for the backend's call limit (runs 31d6a1dc and 2691e2fd, 2026-12-10). A
    job's leftovers are settled by the app instead (api/jobs.py reconcile_abandoned_runs).
    A run started by hand keeps the default, so running the command again resumes it.
    """
    job = os.environ.get(JOB_ID_ENV, "")
    return f"job-{job}" if job.isalnum() else "local"


def _launch_dbos(url: str) -> None:
    from dbos import DBOS, DBOSConfig

    from idea_factory.ops import dispatch

    config: DBOSConfig = {
        "name": "idea-factory",
        "application_version": "slice-1",
        "system_database_url": url.replace("postgresql://", "postgresql+psycopg://", 1),
        "log_level": "WARNING",
        "executor_id": dbos_executor_id(),
    }
    DBOS(config=config)
    dispatch.setup_dispatch(url)
    DBOS.launch()


def _run_visual(conn: psycopg.Connection, env: str, gate: Any, fields: dict[str, Any]) -> bool:
    result = _run_visual_result(conn, env, gate, fields)
    return bool(result and result.get("status") == "stored")


def _run_visual_result(
    conn: psycopg.Connection, env: str, gate: Any, fields: dict[str, Any]
) -> dict[str, Any] | None:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.visuals import visual_concept

    decision = resolve(conn, env, VISUAL, lambda b: gate.check().allowed)
    if decision.target is None:
        print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
        return None
    key = uuid.uuid4().hex
    req = {
        "environment": env,
        "backend": decision.target.backend,
        "category": "subscription_usage",
        "idempotency_key": job_prefix() + key,
    } | fields
    with SetWorkflowID(f"{job_prefix()}visual-{key}"):
        result: dict[str, Any] = DBOS.start_workflow(visual_concept, req).get_result()
    print(json.dumps(result))
    return result


def cmd_visualize(args: argparse.Namespace) -> None:
    from dbos import DBOS

    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env)
    business = _business(conn)
    try:
        ids = [
            r[0]
            for r in conn.execute(
                """SELECT i.id FROM idea i WHERE i.business_id = %s AND i.status = 'active'
                 AND NOT EXISTS (SELECT 1 FROM asset a WHERE a.idea_id = i.id)
               ORDER BY i.created_at DESC LIMIT %s""",
                (business, args.ideas),
            )
        ]
        made = 0
        for n, idea_id in enumerate(ids, start=1):
            print(f"[{n}/{len(ids)}] idea {idea_id}")
            if not _source_ok(conn, "idea", idea_id, "make a visual for it", "ideas"):
                continue
            ok = _run_visual(
                conn,
                env,
                gate,
                {
                    "business_id": str(business),
                    "asset_root": str(Path(args.assets).resolve()),
                    "idea_id": str(idea_id),
                    "kind": "mockup",
                    "style": args.style,
                },
            )
            if not ok:
                print("Stopping this run; the work can be resumed later.")
                print(f"Made visuals for {made} ideas.")
                sys.exit(EXIT_INCOMPLETE)
            made += 1
        print(f"Made visuals for {made} ideas.")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_edit_asset(args: argparse.Namespace) -> None:
    from dbos import DBOS

    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env)
    try:
        row = conn.execute(
            "SELECT business_id, idea_id FROM asset WHERE id = %s", (UUID(args.asset_id),)
        ).fetchone()
        if row is None:
            sys.exit("no such asset")
        _check_source(conn, "asset", UUID(args.asset_id), "edit it")
        if row[1] is not None:
            _check_source(conn, "idea", row[1], "edit its visual")
        _run_visual(
            conn,
            env,
            gate,
            {
                "business_id": str(row[0]),
                "asset_root": str(Path(args.assets).resolve()),
                "idea_id": None if row[1] is None else str(row[1]),
                "parent_asset_id": args.asset_id,
                "instruction": args.instruction,
            },
        )
    finally:
        DBOS.destroy()
        conn.close()


def cmd_make_art(args: argparse.Namespace) -> None:
    """Standalone artwork: briefs on the Claude plan, renders on the ChatGPT plan."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.art import ART_MODES, art_generation
    from idea_factory.knowledge.artwork import overused_styles

    if args.mode not in ART_MODES:
        sys.exit(f"unknown mode {args.mode!r}; modes: {', '.join(ART_MODES)}")
    env = current_environment()
    conn = _conn()
    claude_gate = _launch_reasoning(args, conn, env, launch=False, route=ART_BRIEFS)
    codex_gate = _launch_images(args, conn, env, route=ART_RENDER)
    business = _business(conn)
    args.count = _mode_room(conn, env, args.mode, business, args.count)
    direction = args.direction or ""
    picked: list[dict[str, Any]] = []
    topic_routes: dict[str, str] = {}
    if args.topics:
        from idea_factory.generation.topics import art_direction as topic_direction
        from idea_factory.generation.topics import reserve, topic_route

        # Reserved (marked used) now, so an overlapping run cannot take the same topics.
        picked = reserve(conn, business, args.topics, args.count, route=args.route)
        topic_routes = {t["name"]: topic_route(t, args.route) for t in picked}
        if not picked:
            print(f"No topics for {args.topics!r} yet; run `discover-topics` first.")
            sys.exit(EXIT_INCOMPLETE)
        args.count = len(picked)
        direction = (topic_direction(picked, args.route) + "\n" + direction).strip()
        for t in picked:
            print(f"topic  {t['name']}  [{t['category']}, {t['ip_basis']}, score {t['score']}]")
    if args.universe:
        from idea_factory.generation.universe import art_direction, universe_bible

        # Only the universe switch applies here: the universe cap counts new universes, and
        # artwork is already capped by its own mode.
        from idea_factory.knowledge.modes import get as get_mode

        umode = get_mode(conn, env, "universe")
        if umode is not None and not umode.enabled:
            print("Not running: mode 'universe' is switched off.")
            sys.exit(EXIT_INCOMPLETE)
        try:
            bible = universe_bible(conn, UUID(args.universe))
        except ValueError as e:
            sys.exit(str(e))
        direction = (art_direction(bible) + "\n" + direction).strip()
    try:
        brief_route = resolve(conn, env, ART_BRIEFS, lambda b: claude_gate.check().allowed)
        render_route = resolve(conn, env, ART_RENDER, lambda b: codex_gate.check().allowed)
        for name, d in (("briefs", brief_route), ("rendering", render_route)):
            if d.target is None:
                print(f"Waiting ({name}): {d.reason} ({'; '.join(d.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
        assert brief_route.target is not None  # noqa: S101
        assert render_route.target is not None  # noqa: S101
        recent = [
            r[0]
            for r in conn.execute(
                "SELECT title FROM artwork WHERE business_id = %s ORDER BY created_at DESC "
                "LIMIT 30",
                (business,),
            )
        ]
        key = uuid.uuid4().hex
        pipeline = _art_pipeline(args, conn, env)
        guard = _guard(conn, business, "artwork", args.count, args.mode)
        run_id, visual = guard.run_id, guard.visual
        req = {
            **pipeline,
            "business_id": str(business),
            "environment": env,
            "mode": args.mode,
            "count": args.count,
            "run_id": run_id,
            "run_ctx": {"output_type": "artwork", "visual_check": visual} if run_id else {},
            "reasoning_backend": brief_route.target.backend,
            "reasoning_model": brief_route.target.model,
            "reasoning_effort": brief_route.target.effort,
            "image_backend": render_route.target.backend,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "asset_root": args.assets,
            "avoid_styles": overused_styles(conn, business),
            "recent_titles": recent,
            "extra_direction": direction,
            "universe_id": args.universe,
            "topic_routes": topic_routes,
            "quality_mode": "quick" if args.legacy else args.quality,
            "legacy": bool(args.legacy),
            "taste_of": {"actor": args.taste_of} if args.taste_of else {},
            "areas": [args.topics] if args.topics else [],
        }
        with SetWorkflowID(f"{job_prefix()}art-{key}"):
            result = DBOS.start_workflow(art_generation, req).get_result()
        _finish_guard(guard, result, "artwork", _artwork_items(conn, result.get("artworks", [])))
        if args.benchmark:
            # What the arm hands over: not quarantined, and not an original the art
            # director replaced with a spare (ADR 0038; it stays in the library).
            made = [
                a
                for a in result.get("artworks", [])
                if a.get("state") != "quarantined" and not a.get("replaced")
            ]
            conn.execute(
                """INSERT INTO creative_benchmark_attempt
                       (benchmark_id, business_id, category, arm, calls, made, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (UUID(args.benchmark), business, args.bench_category, args.bench_arm,
                 int(result.get("calls", 0)), len(made), str(result.get("status", ""))),
            )  # fmt: skip
            share = round(float(result.get("calls", 0)) / max(1, len(made)), 2)
            # The arm is judged on what it would hand over: the best revision, if any.
            for a in made:
                conn.execute(
                    """INSERT INTO creative_benchmark_item
                           (benchmark_id, business_id, category, arm, artwork_id, calls)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (UUID(args.benchmark), business, args.bench_category, args.bench_arm,
                     UUID(a.get("best") or a["id"]), share),
                )  # fmt: skip
        for a in result.get("artworks", []):
            print(f"made  {a['id']}  {a['title']}")
        for a in result.get("not_rendered", []):
            print(f"not rendered: {a['title']} ({a['status']}: {a.get('detail')})")
        for r in result.get("rejected_briefs", []):
            print(f"brief rejected: {r}")
        for c in (result.get("concepts") or {}).get("selected", []):
            print(f"concept  {c['title']}  [{c['strategy']}] quality {c['quality']}")
        for a in result.get("artworks", []):
            if a.get("review"):
                print(f"review  {a['title']}: {_review_line(a['review'])}")
            for r in a.get("refinements", []):
                if r.get("id"):
                    kept = "kept" if r.get("kept") else "not kept"
                    target = (r.get("fix") or r.get("edit") or {}).get("target", "")
                    print(f"  fix  {r['id']}  {target} ({kept})")
        print(f"Artwork run: {result['status']}, {len(result.get('artworks', []))} made.")
        if result["status"] != "done":
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def _art_pipeline(args: argparse.Namespace, conn: psycopg.Connection, env: str) -> dict[str, Any]:
    """Engine, critic and knowledge picks for an art command (ADR 0032): the settings of
    this environment unless the command line says otherwise."""
    from idea_factory.generation.creative import settings as cset

    engine = getattr(args, "engine", None) or cset.engine_version(conn, env)
    critic, critic_model = cset.critic(conn, env)
    want = getattr(args, "critic", None)
    if want and want != critic:
        if want == cset.CLAUDE_CRITIC and not cset.vision_ok(conn, want, env):
            sys.exit(
                "Claude has not passed the vision check on this computer yet; run "
                "`vision-check` first"
            )
        critic, critic_model = want, None
    picks = {
        "pin": list(getattr(args, "pin", None) or []),
        "avoid": list(getattr(args, "avoid", None) or []),
    }
    return {
        "engine": engine,
        "critic_backend": critic,
        "critic_model": critic_model,
        "art_knowledge": picks if picks["pin"] or picks["avoid"] else {},
        "art_direction": _look(args),
    }


def _look(args: argparse.Namespace) -> dict[str, Any]:
    """Art direction settings from the command line (ADR 0033): --look interpretation=
    symbolic maturity=mature ... and --avoid-look "chibi characters" ..."""
    from idea_factory.generation.creative import ambition as amb
    from idea_factory.generation.creative import art_direction as adm

    controls: dict[str, Any] = {}
    dials: dict[str, int] = {}
    for item in getattr(args, "look", None) or []:
        key, _, value = item.partition("=")
        if key == "ambition" and value in amb.AMBITIONS:
            controls["ambition"] = value
            continue
        if key in amb.DIALS and value in {"1", "2", "3", "4", "5"}:
            dials[key] = int(value)
            continue
        if key not in adm.CONTROLS or value not in adm.CONTROLS[key][1]:
            sys.exit(
                f"--look {item}: use SETTING=LEVEL, e.g. interpretation=symbolic; settings: "
                + "; ".join(f"{k} ({'/'.join(v[1])})" for k, v in adm.CONTROLS.items())
                + f"; ambition ({'/'.join(amb.AMBITIONS)}); dials 1-5: {', '.join(amb.DIALS)}"
            )
        controls[key] = value
    if dials:
        controls["dials"] = dials
    avoid = list(getattr(args, "avoid_look", None) or [])
    if not (controls or avoid):
        return {}
    return adm.ArtDirection.model_validate({"controls": controls, "avoid_look": avoid}).model_dump(
        mode="json"
    )


def _review_line(review: dict[str, Any]) -> str:
    """One line for a printed review: v1 has an overall score; v2 says what was found."""
    if review.get("overall") is not None:
        return f"{review['overall']}/10"
    c = review.get("counts") or {}
    if not c:
        return str(review.get("status") or "")
    parts = [f"{c.get('strong', 0)} strong", f"{c.get('weak', 0)} weak"]
    if c.get("major_defects"):
        parts.append(f"{c['major_defects']} major defect(s)")
    if c.get("misspelled"):
        parts.append("misspelled lettering")
    if c.get("ai_habits"):
        parts.append(f"{c['ai_habits']} AI habit(s)")
    return ", ".join(parts)


def cmd_benchmark(args: argparse.Namespace) -> None:
    """Old art prompts (baseline) vs the Creative Intelligence Engine, same directions and
    the same number of images per category (ADR 0030)."""
    import subprocess

    from idea_factory.generation.creative import benchmark as bm
    from idea_factory.knowledge.diversity import comparer_for

    conn = _conn()
    env = current_environment()
    business = _business(conn)
    if args.bench_cmd == "create":
        from idea_factory.generation.creative import critic as cr
        from idea_factory.generation.creative import settings as cset

        known = bm.categories_for(args.baseline)
        cats = args.categories or list(known)
        unknown = [c for c in cats if c not in known]
        if unknown:
            sys.exit(f"unknown categories {unknown}; choose from {', '.join(known)}")
        if not 1 <= args.per_arm <= 8:
            sys.exit("--per-arm must be 1 to 8")
        # Legacy prompts vs the v1 engine (ADR 0030), or the v1 engine vs pipeline v2
        # (ADR 0032), judged by the critic configured now.
        version = "v1" if args.baseline == "legacy" else "v2"
        judge = f"{cr.CRITIC_VERSION_V3}@{cset.critic(conn, env)[0]}" if version == "v2" else ""
        row = conn.execute(
            """INSERT INTO creative_benchmark (business_id, name, categories, per_arm,
                   engine_mode, created_by, baseline, engine_version, judge)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (business, args.name, Jsonb(cats), args.per_arm, args.engine, args.by,
             args.baseline, version, judge),
        ).fetchone()  # fmt: skip
        assert row is not None  # noqa: S101
        n = len(cats) * args.per_arm
        labels = bm.arm_labels(args.baseline, version)
        print(f"benchmark {row[0]}: {len(cats)} categories, {n} images per arm "
              f"({labels['baseline']} vs {labels['engine']}"
              + (f", judged by {judge}" if judge else "") + ")")  # fmt: skip
        print(f"Run it with: benchmark run {row[0]}")
        return
    bid = UUID(args.benchmark_id)
    if args.bench_cmd == "report":
        try:
            rep = bm.report(conn, bid, comparer_for(conn, env).repeats)
        except LookupError as e:
            sys.exit(str(e))
        print(json.dumps(rep, indent=1, default=str))
        return
    head = conn.execute(
        """SELECT categories, per_arm, engine_mode, baseline, engine_version, judge
           FROM creative_benchmark WHERE id = %s""",
        (bid,),
    ).fetchone()
    if head is None:
        sys.exit("no such benchmark")
    baseline, version, judge = str(head[3]), str(head[4]), str(head[5] or "")
    judge_backend = judge.split("@", 1)[1] if "@" in judge else ""
    conn.execute("UPDATE creative_benchmark SET status = 'running' WHERE id = %s", (bid,))
    extra = [f"--log-dir={args.log_dir}"]
    if args.assets:
        extra.append(f"--assets={args.assets}")
    if args.timeout:
        extra.append(f"--timeout={args.timeout}")

    def have(cat: str, arm: str) -> int:
        r = conn.execute(
            """SELECT count(*) FROM creative_benchmark_item
               WHERE benchmark_id = %s AND category = %s AND arm = %s""",
            (bid, cat, arm),
        ).fetchone()
        return int(r[0]) if r else 0

    def child(*cli_args: str) -> int:
        out = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "idea_factory.cli", *cli_args, *extra],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        sys.stdout.write(out.stdout)
        sys.stderr.write(out.stderr[-2000:])
        return out.returncode

    complete = True
    for cat in head[0]:
        c = bm.category(cat, baseline)
        if c is None:
            sys.exit(f"unknown category {cat!r} in this benchmark")
        for arm in ("baseline", "engine"):
            missing = int(head[1]) - have(cat, arm)
            if missing <= 0:
                continue
            print(f"== {c.label}: {arm}, {missing} piece(s)")
            mode = c.baseline_mode if arm == "baseline" else c.engine_mode
            cmd = ["make-art", "--mode", mode, "--count", str(missing)]
            cmd += ["--direction", c.direction] if c.direction else []
            if arm == "baseline":
                cmd += (["--legacy"] if baseline == "legacy"
                        else ["--quality", str(head[2]), "--engine", "v1"])  # fmt: skip
            else:
                cmd += ["--quality", str(head[2]), "--engine", version]
                if judge_backend:
                    # The engine's own critiques then come from the judge and count.
                    cmd += ["--critic", judge_backend]
            cmd += ["--benchmark", str(bid), "--bench-category", cat, "--bench-arm", arm]
            code = child(*cmd)
            if code != 0 or have(cat, arm) < int(head[1]):
                complete = False
                print(f"   stopped early ({cat}, {arm}); run again later for the rest")
    # The same judge for both arms: review every piece that has no review yet (the engine
    # reviews its own pieces while making them; the baseline's reviews are evaluation
    # calls, not part of its generation cost).
    todo = [
        str(r[0])
        for r in conn.execute(
            """SELECT i.artwork_id FROM creative_benchmark_item i
               WHERE i.benchmark_id = %s AND NOT EXISTS (
                   SELECT 1 FROM artwork_evaluation e WHERE e.artwork_id = i.artwork_id
                   AND e.kind = 'visual_quality' AND (%s = '' OR e.evaluator = %s))""",
            (bid, judge, judge),
        )
    ]
    # A legacy benchmark compares scored v1 reviews: pin them to v1 whatever the setting.
    judge_args = (
        ["--engine", "v2", "--critic", judge_backend] if judge_backend else ["--engine", version]
    )
    for art in todo:
        if child("review-art", *judge_args, art) != 0:
            complete = False
    status = "done" if complete else "partial"
    conn.execute(
        "UPDATE creative_benchmark SET status = %s, finished_at = now() WHERE id = %s",
        (status, bid),
    )
    print(f"Benchmark {bid}: {status}. Vote blind in the app (Library > Benchmark), then "
          f"`benchmark report {bid}`.")  # fmt: skip
    if not complete:
        sys.exit(EXIT_INCOMPLETE)


def cmd_review_art(args: argparse.Namespace) -> None:
    """Quality review of one artwork (ADR 0030): measured file checks, then the image
    model looks at the picture and scores it, explains, and suggests specific edits."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative import settings as cset
    from idea_factory.generation.creative.engine import quality_review

    env = current_environment()
    conn = _conn()
    pipeline = _art_pipeline(args, conn, env)
    claude_gate = None
    if pipeline["critic_backend"] == cset.CLAUDE_CRITIC and pipeline["engine"] == "v2":
        claude_gate = _launch_reasoning(args, conn, env, launch=False, route=ART_BRIEFS)
    gate = _launch_images(args, conn, env, route=ART_RENDER)
    try:
        row = conn.execute(
            "SELECT business_id, product_applications, brand_id FROM artwork WHERE id = %s",
            (UUID(args.artwork_id),),
        ).fetchone()
        if row is None:
            sys.exit("no such artwork")
        render_route = resolve(conn, env, ART_RENDER, lambda b: gate.check().allowed)
        if render_route.target is None:
            print(f"Waiting: {render_route.reason} ({'; '.join(render_route.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        reasoning = render_route.target
        if claude_gate is not None:
            cg = claude_gate
            brief_route = resolve(conn, env, ART_BRIEFS, lambda b: cg.check().allowed)
            if brief_route.target is None:
                print(f"Waiting: {brief_route.reason} ({'; '.join(brief_route.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
            reasoning = brief_route.target
        key = uuid.uuid4().hex
        req = {
            **pipeline,
            "business_id": str(row[0]),
            "environment": env,
            "mode": "open_exploration",
            "count": 1,
            "reasoning_backend": reasoning.backend,
            "reasoning_model": reasoning.model,
            "reasoning_effort": reasoning.effort if claude_gate is not None else None,
            "image_backend": render_route.target.backend,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "asset_root": str(_asset_root(conn, args.assets)),
            "brand_id": str(row[2]) if row[2] else None,
            "run_ctx": {"artwork_id": args.artwork_id, "applications": list(row[1] or [])},
        }
        with SetWorkflowID(f"{job_prefix()}review-{key}"):
            result = DBOS.start_workflow(quality_review, req).get_result()
        tech = result["technical"]
        print("technical: " + ("ready" if tech["ready"] else "; ".join(tech["issues"])))
        if result["status"] != "succeeded":
            print(f"Quality review: {result['status']}")
            sys.exit(EXIT_INCOMPLETE)
        if result.get("overall") is not None:
            print(f"Quality review: {result['overall']}/10. {result['summary']}")
        else:
            line = _review_line({"counts": result.get("counts") or {}})
            print(f"Critique ({result.get('critic')}): {line}. {result['summary']}")
            ad = result.get("art_director") or {}
            if result.get("score") is not None and ad:
                print(
                    f"Score: {result['score']}/100 (target {ad.get('target')}). "
                    f"Art director: {str(ad.get('verdict', '')).replace('_', ' ')}"
                    + (f" ({'; '.join(ad['reasons'])})" if ad.get("reasons") else "")
                )
    finally:
        DBOS.destroy()
        conn.close()


def cmd_study_references(args: argparse.Namespace) -> None:
    """Learn from a direction's reference images (ADR 0033): the art critic looks at each
    reference and writes reusable guidance for the traits the person picked on it."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative import settings as cset
    from idea_factory.generation.creative.reference_study import inputs, reference_study

    env = current_environment()
    conn = _conn()
    critic, critic_model = cset.critic(conn, env)
    claude = critic == cset.CLAUDE_CRITIC
    gate = (
        _launch_reasoning(args, conn, env, route=ART_BRIEFS)
        if claude
        else _launch_images(args, conn, env, route=ART_RENDER)
    )
    try:
        business = _business(conn)
        try:
            got = inputs(conn, business, UUID(args.direction_id), _asset_root(conn, args.assets))
        except LookupError as exc:
            sys.exit(str(exc))
        route = resolve(conn, env, ART_BRIEFS if claude else ART_RENDER,
                        lambda b: gate.check().allowed)  # fmt: skip
        if route.target is None:
            print(f"Waiting: {route.reason} ({'; '.join(route.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business),
            "environment": env,
            "backend": critic if claude else route.target.backend,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "direction_id": args.direction_id,
            "prompt": got["prompt"],
            "by": args.by,
            "images": got["images"],
            "ids": got["ids"],
            "snapshot": got["snapshot"],
            "model": (critic_model or route.target.model) if claude else None,
            "effort": route.target.effort if claude else None,
        }
        with SetWorkflowID(f"{job_prefix()}refstudy-{key}"):
            result = DBOS.start_workflow(reference_study, req).get_result()
        if result["status"] != "learned":
            detail = f" ({result['detail']})" if result.get("detail") else ""
            print(f"Reference study: {result['status']}{detail}")
            sys.exit(EXIT_INCOMPLETE)
        print(f"Learned from {result['learned']} reference(s). {result['combined']}")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_extract_styles(args: argparse.Namespace) -> None:
    """Which library styles an uploaded image shows (ADR 0034): one Codex image-reading call;
    stores a suggested blend and new traits as custom styles."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative.style_jobs import extract_inputs, style_extract

    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env, route=ART_RENDER)
    try:
        business = _business(conn)
        try:
            got = extract_inputs(conn, business, UUID(args.asset), _asset_root(conn, args.assets))
        except LookupError as exc:
            sys.exit(str(exc))
        route = resolve(conn, env, ART_RENDER, lambda b: gate.check().allowed)
        if route.target is None:
            print(f"Waiting: {route.reason} ({'; '.join(route.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business), "environment": env, "backend": route.target.backend,
            "category": "subscription_usage", "idempotency_key": job_prefix() + key,
            "asset_id": args.asset, "image": got["image"], "prompt": got["prompt"],
            "by": args.by,
        }  # fmt: skip
        with SetWorkflowID(f"{job_prefix()}styleext-{key}"):
            result = DBOS.start_workflow(style_extract, req).get_result()
        if result["status"] != "extracted":
            detail = f" ({result['detail']})" if result.get("detail") else ""
            print(f"Style extraction: {result['status']}{detail}")
            sys.exit(EXIT_INCOMPLETE)
        print(f"Found {result['styles']} style(s). {result.get('summary', '')}")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_style_thumbnails(args: argparse.Namespace) -> None:
    """Sample images for the style library (ADR 0034): one Codex image per style that has
    none yet (or the styles named with --style)."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative.style_jobs import missing_thumbnails, style_thumbnails

    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env, route=ART_RENDER)
    try:
        business = _business(conn)
        todo = missing_thumbnails(conn, business, args.limit, args.style or None)
        if not todo:
            print("Every style has a sample image.")
            return
        route = resolve(conn, env, ART_RENDER, lambda b: gate.check().allowed)
        if route.target is None:
            print(f"Waiting: {route.reason} ({'; '.join(route.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business), "environment": env, "backend": route.target.backend,
            "category": "subscription_usage", "idempotency_key": job_prefix() + key,
            "asset_root": args.assets, "by": args.by, "styles": todo,
        }  # fmt: skip
        with SetWorkflowID(f"{job_prefix()}stylethumb-{key}"):
            result = DBOS.start_workflow(style_thumbnails, req).get_result()
        print(f"Sample images made: {len(result['made'])}; failed: {len(result['failed'])}.")
        if result["failed"]:
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_vision_check(args: argparse.Namespace) -> None:
    """Does a backend really see attached images here? (ADR 0032.) Draws a test picture,
    asks the backend what is in it, checks the answer and stores the result. With --use
    and a pass, that backend becomes the art critic."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative import settings as cset
    from idea_factory.generation.creative.vision import vision_check

    env = current_environment()
    conn = _conn()
    claude = args.backend == cset.CLAUDE_CRITIC
    if claude:
        gate = _launch_reasoning(args, conn, env, launch=False, route=ART_BRIEFS)
    gate_images = _launch_images(args, conn, env, route=ART_RENDER)
    try:
        if claude:
            route = resolve(conn, env, ART_BRIEFS, lambda b: gate.check().allowed)
        else:
            route = resolve(conn, env, ART_RENDER, lambda b: gate_images.check().allowed)
        if route.target is None:
            print(f"Waiting: {route.reason} ({'; '.join(route.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "environment": env,
            "backend": args.backend,
            "model": args.model or route.target.model,
            "effort": "low",
            "asset_root": args.assets,
            "idempotency_key": job_prefix() + "vision-" + key,
            "by": args.by,
        }
        with SetWorkflowID(f"{job_prefix()}vision-{key}"):
            result = DBOS.start_workflow(vision_check, req).get_result()
        if result.get("status") != "succeeded":
            print(f"Vision check could not run: {result.get('status')} {result.get('detail')}")
            sys.exit(EXIT_INCOMPLETE)
        print(f"Vision check ({args.backend}): {'PASSED' if result['ok'] else 'FAILED'}. "
              f"{result['detail']}. Answer: {json.dumps(result.get('answer'))}")  # fmt: skip
        if not result["ok"]:
            sys.exit(EXIT_INCOMPLETE)
        if args.use:
            cset.set_critic(conn, args.backend, args.by, args.model if claude else None)
            print(f"Art critic is now {args.backend}.")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_art_settings(args: argparse.Namespace) -> None:
    """Show or change the creative pipeline settings (ADR 0032)."""
    from idea_factory.generation.creative import settings as cset

    conn = _conn()
    try:
        if args.engine:
            cset.set_engine(conn, args.engine, args.by)
        if args.critic:
            try:
                cset.set_critic(conn, args.critic, args.by, args.critic_model)
            except ValueError as e:
                sys.exit(str(e))
        critic, model = cset.critic(conn)
        print(f"engine: {cset.engine_version(conn)}")
        print(f"critic: {critic}" + (f" ({model})" if model else ""))
        for backend, v in sorted(cset.vision_status(conn).items()):
            print(f"vision check {backend}: {'passed' if v.get('ok') else 'failed'} "
                  f"at {v.get('at')}: {v.get('detail')}")  # fmt: skip
    finally:
        conn.close()


def cmd_write_slogans(args: argparse.Namespace) -> None:
    """New slogan lines for one artwork in a saved direction's tone (ADR 0031). The
    artwork is not changed; the lines are stored for the person to choose from."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.slogans import build_prompt, slogan_writing
    from idea_factory.knowledge import directions as dr

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env, route=SLOGANS)
    try:
        business = _business(conn)
        art = UUID(args.artwork_id)
        direction = dr.load(conn, business, UUID(args.direction_id)) if args.direction_id else None
        project = UUID(args.project) if args.project else None
        dr.ensure_concept_slogan(conn, business, art, args.by)
        try:
            prompt = build_prompt(
                conn, business, art, count=args.count, by=args.by, direction=direction,
                project_id=project, note=args.note or "",
            )  # fmt: skip
        except LookupError as exc:
            sys.exit(str(exc))
        decision = resolve(conn, env, SLOGANS, lambda b: gate.check().allowed)
        if decision.target is None:
            print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business),
            "environment": env,
            "backend": decision.target.backend,
            "model": decision.target.model,
            "effort": decision.target.effort,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "artwork_id": str(art),
            "prompt": prompt,
            "by": args.by,
            "direction_id": str(direction.id) if direction and direction.id else None,
            "project_id": str(project) if project else None,
        }
        with SetWorkflowID(f"{job_prefix()}slogans-{key}"):
            result = DBOS.start_workflow(slogan_writing, req).get_result()
        if result["status"] != "written":
            print(f"Slogans: {result['status']}")
            sys.exit(EXIT_INCOMPLETE)
        print(f"Wrote {result['stored']} new slogans.")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_develop(args: argparse.Namespace) -> None:
    """Write development packets for the best qualified ideas (qualified -> developed)."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.development import candidates, develop_idea

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env, route=DEVELOP)
    business = _business(conn)
    profile = str(_setting(conn, "slice.business_profile"))
    done = 0
    try:
        for idea in candidates(conn, business, args.limit):
            if not _source_ok(conn, "idea", UUID(str(idea["idea_id"])), "develop it", "ideas"):
                continue
            decision = resolve(conn, env, DEVELOP, lambda b: gate.check().allowed)
            if decision.target is None:
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
            key = uuid.uuid4().hex
            req = {
                "business_id": str(business),
                "environment": env,
                "backend": decision.target.backend,
                "model": decision.target.model,
                "effort": decision.target.effort,
                "category": "subscription_usage",
                "idempotency_key": job_prefix() + key,
                "idea": idea,
                "profile": profile,
            }
            with SetWorkflowID(f"{job_prefix()}develop-{key}"):
                result = DBOS.start_workflow(develop_idea, req).get_result()
            print(f"{result['status']:<16} {idea['title']}")
            if result["status"] == "developed":
                done += 1
            elif result["status"] != "unusable_output":
                print(f"Developed {done}; stopping: {result['status']}")
                sys.exit(EXIT_INCOMPLETE)
        print(f"Developed {done} ideas.")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_send_to_review(args: argparse.Namespace) -> None:
    """Move the best developed ideas to human review within the weekly capacity."""
    from idea_factory.generation.development import (
        DEFAULT_REVIEW_CAPACITY,
        review_room,
        send_to_review,
        write_packet,
    )

    with _conn() as conn:
        business = _business(conn)
        setting = _setting(conn, "review.capacity_per_week")
        capacity = DEFAULT_REVIEW_CAPACITY if setting is None else int(setting)
        sent = send_to_review(conn, business, capacity, args.limit, args.by)
        if not sent:
            room = review_room(conn, business, capacity)
            why = "no developed ideas waiting" if room else f"weekly capacity {capacity} used"
            print(f"Nothing sent: {why}.")
            return
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        path = write_packet(sent, Path(args.out), stamp)
    for it in sent:
        print(f"to review  {it['title']}")
    print(f"Sent {len(sent)} (capacity {capacity}/week). Packet: {path.resolve()}")


def cmd_create_universe(args: argparse.Namespace) -> None:
    """An original universe and cast on the Claude plan; character sheets on ChatGPT."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.universe import universe_creation

    env = current_environment()
    conn = _conn()
    claude_gate = _launch_reasoning(args, conn, env, launch=False, route=UNIVERSE_CONCEPT)
    codex_gate = _launch_images(args, conn, env, route=CHARACTER_RENDER)
    business = _business(conn)
    _mode_room(conn, env, "universe", business, 1)
    try:
        concept = resolve(conn, env, UNIVERSE_CONCEPT, lambda b: claude_gate.check().allowed)
        render = resolve(conn, env, CHARACTER_RENDER, lambda b: codex_gate.check().allowed)
        for name, d in (("concept", concept), ("rendering", render)):
            if d.target is None:
                print(f"Waiting ({name}): {d.reason} ({'; '.join(d.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
        assert concept.target is not None  # noqa: S101
        assert render.target is not None  # noqa: S101
        existing = tuple(
            r[0]
            for r in conn.execute("SELECT name FROM universe WHERE business_id = %s", (business,))
        )
        key = uuid.uuid4().hex
        guard = _guard(conn, business, "universes", 1, "universe")
        run_id, visual = guard.run_id, guard.visual
        req = {
            "business_id": str(business),
            "environment": env,
            "run_id": run_id,
            "screen": {"visual": visual},
            "reasoning_backend": concept.target.backend,
            "reasoning_model": concept.target.model,
            "reasoning_effort": concept.target.effort,
            "image_backend": render.target.backend,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "asset_root": args.assets,
            "characters": args.characters,
            "direction": args.direction or "",
            "existing": existing,
            "created_by": args.by,
        }
        with SetWorkflowID(f"{job_prefix()}universe-{key}"):
            result = DBOS.start_workflow(universe_creation, req).get_result()
        if result.get("status") == "excluded" and result.get("universe_id"):
            conn.execute(
                "UPDATE universe SET status = 'dormant' WHERE id = %s",
                (UUID(result["universe_id"]),),
            )
        _finish_guard(
            guard,
            result,
            "universe",
            [(UUID(result["universe_id"]), result.get("name", ""), "")]
            if result.get("universe_id")
            else [],
        )
        print(json.dumps(result, indent=1))
        if result["status"] != "done":
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_universes(args: argparse.Namespace) -> None:
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        if not args.universe_id:
            for r in conn.execute(
                """SELECT u.id, u.name, u.status, u.logline,
                          (SELECT count(*) FROM character c WHERE c.universe_id = u.id
                             AND c.status = 'active'),
                          (SELECT count(*) FROM artwork w WHERE w.universe_id = u.id)
                   FROM universe u WHERE u.business_id = %s AND u.status <> 'quarantined'
                   ORDER BY u.created_at""",
                (_business(conn),),
            ):
                print(f"{r[0]}  {r[1]} [{r[2]}] {r[4]} characters, {r[5]} artworks\n    {r[3]}")
            return
        from idea_factory.generation.universe import universe_bible
        from idea_factory.knowledge.assets import asset_path

        bible = universe_bible(conn, UUID(args.universe_id))
        spec = bible["spec"]
        print(f"{bible['name']}: {bible['logline']}\nTone: {spec.get('tone')}")
        print("Visual rules: " + "; ".join(spec.get("visual_rules", [])))
        for c in bible["characters"]:
            sheet = ""
            if c["reference_asset_id"]:
                sheet = str(asset_path(conn, root, c["reference_asset_id"]))
            print(f"  {c['name']} ({c['spec'].get('role')}): {sheet or 'no sheet yet'}")
        for r in conn.execute(
            """SELECT w.title, a.storage_path FROM artwork w
               JOIN asset a ON a.id = w.master_asset_id
               WHERE w.universe_id = %s ORDER BY w.created_at""",
            (UUID(args.universe_id),),
        ):
            print(f"  art: {r[0]}  {root / r[1]}")


def cmd_discover_topics(args: argparse.Namespace) -> None:
    """Find new topics for a niche (e.g. gym_apparel) on the Claude plan."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.topics import discover_topics

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env, route="topic_discovery")
    business = _business(conn)
    try:
        decision = resolve(conn, env, "topic_discovery", lambda b: gate.check().allowed)
        if decision.target is None:
            print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
            sys.exit(EXIT_INCOMPLETE)
        known = tuple(
            r[0]
            for r in conn.execute(
                "SELECT name FROM art_topic WHERE business_id = %s AND niche = %s",
                (business, args.niche),
            )
        )
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business),
            "environment": env,
            "niche": args.niche,
            "count": args.count,
            "backend": decision.target.backend,
            "model": decision.target.model,
            "effort": decision.target.effort,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "known": known,
            "direction": args.direction or "",
        }
        with SetWorkflowID(f"{job_prefix()}topics-{key}"):
            result = DBOS.start_workflow(discover_topics, req).get_result()
        print(json.dumps(result))
        if result["status"] != "stored":
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_topics(args: argparse.Namespace) -> None:
    from idea_factory.generation.topics import pick

    with _conn() as conn:
        for t in pick(conn, _business(conn), args.niche, args.limit):
            s = t["spec"]
            src = f" ({s['franchise']}, {s['owner']})" if s.get("franchise") else ""
            print(
                f"{t['score']:>5}  {t['name']}{src}  [{t['category']}, {t['ip_basis']}]\n"
                f"       original route: {s['original_route']}"
            )


def _version_kinds(
    args: argparse.Namespace, known: dict[str, str], default: tuple[str, ...]
) -> list[str]:
    """The local versions asked for: a list, `all`, `none` (redraws only) or the default."""
    if args.kinds == ["all"]:
        return list(known)
    if args.kinds == ["none"]:
        if not args.redraw:
            sys.exit("--kinds none makes nothing without --redraw")
        return []
    kinds = list(args.kinds or default)
    unknown = [k for k in kinds if k not in known]
    if unknown:
        sys.exit(f"unknown version {unknown}; choose from: {', '.join(known)}")
    return kinds


def cmd_versions(args: argparse.Namespace) -> None:
    """Colour versions of an artwork (black and white, dark-tee, one-colour inks ...)."""
    from idea_factory.knowledge.colorways import (
        DEFAULT_KINDS,
        KINDS,
        make,
        preview,
        record_version,
        safe_name,
    )

    kinds = _version_kinds(args, KINDS, DEFAULT_KINDS)
    art_id = UUID(args.artwork_id)
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        row = conn.execute(
            """SELECT w.business_id, a.storage_path, w.title, w.commercial_status
               FROM artwork w JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s""",
            (art_id,),
        ).fetchone()
        if row is None:
            sys.exit("no such artwork")
        business, rel, title, status = row
        _check_source(conn, "artwork", art_id, "make versions of it", "adaptation")
        master = root / rel
        if not master.exists():
            sys.exit(f"master file missing: {master}")
        wanted = len(kinds) + len(args.redraw or [])
        allowed = _mode_room(conn, current_environment(), "adaptation", business, wanted)
        if allowed < wanted:
            sys.exit(
                f"Not running: the adaptation mode allows {allowed} of the {wanted} versions "
                "asked for now; ask for fewer kinds or raise the cap."
            )
        preview_dir = Path(args.preview_dir).resolve() if args.preview_dir else None
        for kind in kinds:
            out, op = make(master, kind, root / "_tmp", tuple(args.colors), args.edges)
            child = record_version(conn, root, art_id, out, op, created_by=args.by)
            path = conn.execute(
                """SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id
                   WHERE w.id = %s""",
                (child,),
            ).fetchone()
            assert path is not None  # noqa: S101
            line = f"{kind:<16} {child}  {root / path[0]}"
            if preview_dir is not None:
                target = (preview_dir / f"{safe_name(title)}-{kind}.png").resolve()
                if not target.is_relative_to(preview_dir):
                    sys.exit(f"refusing to write a preview outside {preview_dir}")
                sheet = preview(root / path[0], target)
                line += f"\n                 preview: {sheet.resolve()}"
            out.unlink(missing_ok=True)
            print(line)
        conn.commit()
    print(f"Versions inherit the original's rights status ({status}); none is a clearance.")
    if args.redraw:
        _redraw_versions(args, art_id, business)


def _redraw_versions(args: argparse.Namespace, art_id: UUID, business: UUID) -> None:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.colorways import TARGETS, colorway_redraw

    bad = [t for t in args.redraw if t not in TARGETS]
    if bad:
        sys.exit(f"unknown redraw target {bad}; choose from: {', '.join(TARGETS)}")
    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env, route="colorway_render")
    try:
        for target in args.redraw:
            done = conn.execute(
                """SELECT id FROM artwork WHERE parent_artwork_id = %s
                     AND relation_to_parent = 'colorway'
                     AND brief->'colorway'->>'kind' = %s ORDER BY created_at DESC LIMIT 1""",
                (art_id, f"redraw_{target}"),
            ).fetchone()
            if done is not None and not args.again:
                # A rerun after an unconfirmed success must not pay for a second redraw.
                print(f"redraw {target:<16} exists  {done[0]}  (use --again for another)")
                continue
            decision = resolve(conn, env, "colorway_render", lambda b: gate.check().allowed)
            if decision.target is None:
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
            key = uuid.uuid4().hex
            req = {
                "business_id": str(business),
                "environment": env,
                "artwork_id": str(art_id),
                "target": target,
                "image_backend": decision.target.backend,
                "category": "subscription_usage",
                "idempotency_key": job_prefix() + key,
                "asset_root": args.assets,
                "created_by": args.by,
            }
            with SetWorkflowID(f"{job_prefix()}redraw-{key}"):
                result = DBOS.start_workflow(colorway_redraw, req).get_result()
            print(f"redraw {target:<16} {result['status']}  {result.get('artwork_id') or ''}")
            if result["status"] != "done":
                sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_qualify(args: argparse.Namespace) -> None:
    """Score raw ideas on the rubric, then promote the best of each lane to qualified."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.qualification import eligible, promote, score_ideas

    env = current_environment()
    conn = _conn()
    gate = _launch_reasoning(args, conn, env, route=QUALIFY)
    business = _business(conn)
    stopped = False
    try:
        done = 0
        while done < args.limit:
            items = eligible(conn, business, min(args.batch, args.limit - done))
            if not items:
                break
            decision = resolve(conn, env, QUALIFY, lambda b: gate.check().allowed)
            if decision.target is None:
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
                stopped = True
                break
            key = uuid.uuid4().hex
            req = {
                "business_id": str(business),
                "environment": env,
                "backend": decision.target.backend,
                "model": decision.target.model,
                "effort": decision.target.effort,
                "category": "subscription_usage",
                "idempotency_key": job_prefix() + key,
                "items": items,
            }
            with SetWorkflowID(f"{job_prefix()}qualify-{key}"):
                result = DBOS.start_workflow(score_ideas, req).get_result()
            print(f"Scores: {json.dumps(result)}")
            if result.get("status") != "stored" or not result.get("scored"):
                stopped = True
                break
            done += int(result["scored"])
        promoted = promote(conn, business, share=args.share, min_overall=args.min_score)
        print(f"Scored {done} ideas; promoted {len(promoted)} to qualified.")
        for idea_id, lane, score in promoted:
            title = conn.execute(
                """SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id
                   AND v.version = i.current_version WHERE i.id = %s""",
                (idea_id,),
            ).fetchone()
            print(f"  {score}  {lane:<12} {title[0] if title else idea_id}")
        if stopped:
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_incubate_brand(args: argparse.Namespace) -> None:
    """One brand end to end: concept on the Claude plan, logos and products on ChatGPT."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.brand import brand_incubation

    env = current_environment()
    conn = _conn()
    claude_gate = _launch_reasoning(args, conn, env, launch=False, route=BRAND_CONCEPT)
    codex_gate = _launch_images(args, conn, env, route=BRAND_RENDER)
    business = _business(conn)
    _mode_room(conn, env, "brand", business, 1)
    try:
        concept_route = resolve(conn, env, BRAND_CONCEPT, lambda b: claude_gate.check().allowed)
        render_route = resolve(conn, env, BRAND_RENDER, lambda b: codex_gate.check().allowed)
        for name, d in (("concept", concept_route), ("rendering", render_route)):
            if d.target is None:
                print(f"Waiting ({name}): {d.reason} ({'; '.join(d.skipped)})")
                sys.exit(EXIT_INCOMPLETE)
        assert concept_route.target is not None  # noqa: S101
        assert render_route.target is not None  # noqa: S101
        existing = [
            r[0] for r in conn.execute("SELECT name FROM brand WHERE business_id = %s", (business,))
        ]
        key = uuid.uuid4().hex
        guard = _guard(conn, business, "brand_identities", 1, "brand")
        run_id, visual = guard.run_id, guard.visual
        req = {
            "business_id": str(business),
            "environment": env,
            "run_id": run_id,
            "screen": {"visual": visual},
            "reasoning_backend": concept_route.target.backend,
            "reasoning_model": concept_route.target.model,
            "reasoning_effort": concept_route.target.effort,
            "image_backend": render_route.target.backend,
            "category": "subscription_usage",
            "idempotency_key": job_prefix() + key,
            "asset_root": args.assets,
            "direction": args.direction or "",
            "existing_brands": tuple(existing),
        }
        with SetWorkflowID(f"{job_prefix()}brand-{key}"):
            result = DBOS.start_workflow(brand_incubation, req).get_result()
        _finish_guard(
            guard,
            result,
            "brand",
            [(UUID(result["brand_id"]), result.get("name", ""), "")]
            if result.get("brand_id")
            else [],
            # Its logos and product art are artwork rows of their own: holding the brand
            # does not hide them, so they are checked too.
            {"artwork": _artwork_items(conn, result.get("logos", []) + result.get("products", []))},
        )
        print(json.dumps(result, indent=1))
        if result["status"] != "done":
            sys.exit(EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_brand(args: argparse.Namespace) -> None:
    """Print a brand's latest concept, its images and its collection."""
    with _conn() as conn:
        root = _asset_root(conn, None)
        row = conn.execute(
            """SELECT b.id, b.name, b.lifecycle_stage, c.concept, c.version
               FROM brand b JOIN brand_concept c ON c.brand_id = b.id
               WHERE b.business_id = %s AND (%s::uuid IS NULL OR b.id = %s::uuid)
                 AND b.lifecycle_stage <> 'quarantined'
               ORDER BY b.created_at DESC, c.version DESC LIMIT 1""",
            (_business(conn), args.brand_id, args.brand_id),
        ).fetchone()
        if row is None:
            sys.exit("no brand concept yet")
        print(f"# {row[1]} (stage {row[2]}, concept v{row[4]}, id {row[0]})")
        print("Working name only: no trademark or domain check has been made.\n")
        print(json.dumps(row[3], indent=1))
        print("\nImages:")
        for r in conn.execute(
            """SELECT w.mode, w.title, a.storage_path FROM artwork w
               JOIN asset a ON a.id = w.master_asset_id WHERE w.brand_id = %s
               ORDER BY w.created_at""",
            (row[0],),
        ):
            print(f"  {r[0]:<14} {r[1]}  {root / r[2]}")
        for r in conn.execute(
            """SELECT c.name, count(m.*) FROM collection c
               LEFT JOIN collection_member m ON m.collection_id = c.id
               WHERE c.brand_id = %s GROUP BY c.name""",
            (row[0],),
        ):
            print(f"Collection: {r[0]} ({r[1]} pieces)")


def cmd_artworks(args: argparse.Namespace) -> None:
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        for r in conn.execute(
            """SELECT w.id, w.mode, w.ip_basis, w.commercial_status, w.width, w.height,
                      a.storage_path, w.title, w.style
               FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE w.business_id = %s ORDER BY w.created_at DESC LIMIT %s""",
            (_business(conn), args.limit),
        ):
            print(
                f"{r[0]}  {r[1]:<16} {r[2]:<18} {r[3]:<20} {r[4]}x{r[5]}  {r[7]}  [{r[8]}]\n"
                f"    {root / r[6]}"
            )


def cmd_clear_artwork(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.artwork import clear_for_commercial_use

    with _conn() as conn:
        row = conn.execute(
            "SELECT title, ip_basis, ip_references FROM artwork WHERE id = %s",
            (UUID(args.artwork_id),),
        ).fetchone()
        if row is None:
            sys.exit("no such artwork")
        clear_for_commercial_use(conn, UUID(args.artwork_id), by=args.by, basis=args.basis)
    print(f"Cleared {row[0]!r} ({row[1]}) for commercial use by {args.by}: {args.basis}")


def cmd_rate_artwork(args: argparse.Namespace) -> None:
    with _conn() as conn:
        conn.execute(
            """INSERT INTO artwork_feedback (artwork_id, business_id, actor, rating, note)
               SELECT id, business_id, %s, %s, %s FROM artwork WHERE id = %s""",
            (args.by, args.rating, args.note, UUID(args.artwork_id)),
        )
    print("Recorded.")


def cmd_adapt(args: argparse.Namespace) -> None:
    """Production files from the untouched master; optional mockups via the image backend."""
    from idea_factory.knowledge.adaptation import PRODUCTS, adapt
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    products = list(PRODUCTS) if args.product == ["all"] else args.product
    unknown = [p for p in products if p not in PRODUCTS]
    if unknown:
        sys.exit(f"unknown product {unknown}; choose from: {', '.join(PRODUCTS)}")
    art_id = UUID(args.artwork_id)
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        row = conn.execute(
            """SELECT w.business_id, w.title, w.master_asset_id, a.storage_path,
                      a.license_terms, w.commercial_status
               FROM artwork w JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s""",
            (art_id,),
        ).fetchone()
        if row is None:
            sys.exit("no such artwork")
        business, title, master_id, rel, terms, status = row
        _check_source(conn, "artwork", art_id, "adapt it", "adaptation")
        # Each product makes a production row, plus a mockup row with --mockup.
        per = 2 if args.mockup else 1
        room = _mode_room(conn, current_environment(), "adaptation", business, len(products) * per)
        if room < per:
            print(f"Not running: the adaptation cap leaves {room} rows; each product needs {per}.")
            sys.exit(EXIT_INCOMPLETE)
        products = products[: room // per]
        master = root / rel
        if not master.exists():
            sys.exit(f"master file missing: {master}")
        for product in products:
            spec = PRODUCTS[product]
            out, ops = adapt(master, product, root / "_tmp", keep_background=args.keep_background)
            stored = store_file(root, out)
            again = conn.execute(
                """SELECT id FROM asset WHERE parent_id = %s AND sha256 = %s
                   AND kind = 'production_file'""",
                (master_id, stored.sha256),
            ).fetchone()
            asset_id = (
                again[0]
                if again
                else record_asset(
                    conn,
                    stored,
                    AssetLineage(
                        business_id=business,
                        kind="production_file",
                        brief=f"{title}: {spec.kind} {spec.placement} ({spec.method})",
                        prompt="derived: " + ", ".join(o["op"] for o in ops),
                        prompt_version="adaptation-v1",
                        provider="local",
                        license_terms=terms,
                        created_by=args.by,
                        parent_id=master_id,
                    ),
                )
            )
            conn.execute(
                """INSERT INTO product_adaptation (business_id, artwork_id, product_kind,
                       placement, method, purpose, asset_id, operations, created_by)
                   SELECT %s, %s, %s, %s, %s, 'production', %s, %s, %s
                   WHERE NOT EXISTS (SELECT 1 FROM product_adaptation
                                     WHERE artwork_id = %s AND product_kind = %s
                                       AND placement = %s AND method = %s
                                       AND purpose = 'production' AND asset_id = %s)""",
                (
                    business,
                    art_id,
                    spec.kind,
                    spec.placement,
                    spec.method,
                    asset_id,
                    Jsonb(ops),
                    args.by,
                    art_id,
                    spec.kind,
                    spec.placement,
                    spec.method,
                    asset_id,
                ),
            )
            out.unlink(missing_ok=True)
            fit = next(o for o in ops if o["op"] in ("fit", "fill_crop"))
            warn = "  (upscaled: check sharpness)" if fit["upscaled"] else ""
            dpi = fit["effective_dpi"]
            verdict = next(o for o in ops if o["op"] == "readiness")
            print(f"production  {product:<24} {dpi} dpi{warn}  {root / stored.relpath}")
            print(f"            {verdict['level'].replace('_', ' ')}: {verdict['reasons'][0]}")
        conn.commit()
    if status != "cleared":
        print(f"Note: this artwork is {status}; production files are not a sales clearance.")
    if args.mockup:
        _adapt_mockups(args, art_id, products)


def _adapt_mockups(args: argparse.Namespace, art_id: UUID, products: list[str]) -> None:
    from dbos import DBOS

    from idea_factory.knowledge.adaptation import PRODUCTS

    env = current_environment()
    conn = _conn()
    gate = _launch_images(args, conn, env)
    try:
        row = conn.execute(
            "SELECT business_id, master_asset_id FROM artwork WHERE id = %s", (art_id,)
        ).fetchone()
        assert row is not None  # noqa: S101
        for product in products:
            spec = PRODUCTS[product]
            result = _run_visual_result(
                conn,
                env,
                gate,
                {
                    "business_id": str(row[0]),
                    "asset_root": str(_asset_root(conn, args.assets)),
                    "idea_id": None,
                    "parent_asset_id": str(row[1]),
                    "instruction": (
                        "Product mockup only: show this exact artwork on a "
                        f"{spec.kind.replace('_', ' ')} ({spec.placement.replace('_', ' ')}),"
                        " photographed realistically on a"
                        " neutral background. Do not redesign the artwork."
                    ),
                },
            )
            if not result or result.get("status") != "stored":
                print(f"mockup      {product:<24} not made; stopping")
                sys.exit(EXIT_INCOMPLETE)
            for asset_id in result["assets"]:
                conn.execute(
                    """INSERT INTO product_adaptation (business_id, artwork_id, product_kind,
                           placement, method, purpose, asset_id, operations, created_by)
                       VALUES (%s, %s, %s, %s, %s, 'mockup', %s, %s, %s)""",
                    (
                        row[0],
                        art_id,
                        spec.kind,
                        spec.placement,
                        spec.method,
                        UUID(asset_id),
                        Jsonb([{"op": "mockup", "provider": "image backend"}]),
                        args.by,
                    ),
                )
                conn.commit()
                print(f"mockup      {product:<24} asset {asset_id}")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_adaptations(args: argparse.Namespace) -> None:
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        for r in conn.execute(
            """SELECT p.purpose, p.product_kind, p.placement, p.method, p.status, a.storage_path
               FROM product_adaptation p JOIN asset a ON a.id = p.asset_id
               WHERE p.artwork_id = %s ORDER BY p.purpose DESC, p.created_at""",
            (UUID(args.artwork_id),),
        ):
            print(f"{r[0]:<11} {r[1]}:{r[2]:<14} {r[3]:<16} {r[4]:<8} {root / r[5]}")


def cmd_modes(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.modes import all_modes, allowance

    env = current_environment()
    with _conn() as conn:
        business = _business(conn)
        print(f"{'mode':<18} {'kind':<11} {'on':<4} {'prio':>4} {'day':>5} {'week':>5}  now")
        for m in all_modes(conn, env):
            a = allowance(conn, env, m.name, business, 10**6)
            print(
                f"{m.name:<18} {m.kind:<11} {'yes' if m.enabled else 'no':<4} {m.priority:>4}"
                f" {m.daily_limit or '-':>5} {m.weekly_limit or '-':>5}  {a.reason}"
                + (f"  schedule: {m.schedule} (not active)" if m.schedule else "")
            )
    print("Scheduled and unattended runs are off; schedules are stored for later.")


def cmd_set_mode(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.modes import update

    fields: dict[str, Any] = {}
    if args.on or args.off:
        fields["enabled"] = bool(args.on)
    for name in ("priority", "daily_limit", "weekly_limit", "quality_min", "schedule"):
        value = getattr(args, name)
        if value is not None:
            fields[name] = value
    with _conn() as conn:
        try:
            update(conn, current_environment(), args.name, by=args.by, **fields)
        except ValueError as e:
            sys.exit(str(e))
    print(f"Updated {args.name}: {fields}")


def cmd_mode_preset(args: argparse.Namespace) -> None:
    from idea_factory.knowledge.modes import apply_preset

    with _conn() as conn:
        apply_preset(conn, current_environment(), args.preset, by=args.by)
    print(f"Preset {args.preset} applied. Run `modes` to see it.")


def cmd_set_asset_root(args: argparse.Namespace) -> None:
    root = Path(args.path).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with _conn() as conn:
        _put_setting(conn, "assets.root", str(root), by=args.by)
    print(f"Asset root set to {root}")


def cmd_gather_assets(args: argparse.Namespace) -> None:
    """Copy files that asset rows point to but the root lacks, checking every hash."""
    source = Path(args.source).resolve()
    copied = missing = 0
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
        for asset_id, rel, sha in conn.execute(
            "SELECT id, storage_path, sha256 FROM asset WHERE business_id = %s",
            (_business(conn),),
        ).fetchall():
            target = root / rel
            if target.exists():
                continue
            candidate = source / rel
            if not candidate.exists():
                print(f"missing: {asset_id} {rel}")
                missing += 1
                continue
            stored = store_file(root, candidate)
            if stored.sha256 != sha:
                sys.exit(f"hash mismatch for {asset_id}: refusing to continue")
            copied += 1
    print(f"Copied {copied} files into {root}; {missing} still missing.")


def cmd_assets(args: argparse.Namespace) -> None:
    with _conn() as conn:
        args.assets = str(_asset_root(conn, args.assets))
        for r in conn.execute(
            """SELECT a.id, a.kind, a.width, a.height, a.storage_path, coalesce(v.title, '')
               FROM asset a LEFT JOIN idea i ON i.id = a.idea_id
               LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               WHERE a.business_id = %s ORDER BY a.created_at DESC LIMIT %s""",
            (_business(conn), args.limit),
        ):
            path = Path(args.assets) / r[4]
            flag = "" if path.exists() else "  [FILE MISSING]"
            print(f"{r[0]}  {r[1]:<7} {r[2]}x{r[3]}  {path}  {r[5]}{flag}")


def cmd_search(args: argparse.Namespace) -> None:
    with _conn() as conn:
        for h in search(
            conn,
            _business(conn),
            args.query,
            active_embedder(conn, current_environment())[0],
            k=args.k,
        ):
            print(
                f"{h.score:.4f}  {h.title}  (keyword {h.keyword_rank}, semantic {h.semantic_rank})"
            )


def cmd_report(args: argparse.Namespace) -> None:
    end = datetime.now(UTC)
    with _conn() as conn:
        m = compute(
            conn,
            _business(conn),
            end - timedelta(hours=args.hours),
            end,
            embedding_model=active_model(conn, current_environment()),
            with_lexical=combine_lexical(conn, current_environment()),
        )
    text = render_markdown(m)
    if args.out:
        Path(args.out).write_text(text, "utf-8")
    print(text)


def cmd_consolidate(args: argparse.Namespace) -> None:
    with _conn() as conn:
        changes = consolidate_themes(
            conn, _business(conn), threshold=args.threshold, actor="consolidate-themes"
        )
        rows = conn.execute(
            "SELECT reason, before->>'name' FROM theme_change WHERE id = ANY(%s) ORDER BY id",
            (changes,),
        ).fetchall()
    for reason, name in rows:
        print(f"merged {name!r}: {reason}")
    print(f"{len(changes)} merges (each can be undone).")


def cmd_stop(args: argparse.Namespace) -> None:
    with _conn() as conn:
        if args.emergency:
            change = emergency_stop(conn, current_environment(), actor=args.by, reason=args.reason)
        else:
            change = set_mode(
                conn, current_environment(), Mode.STOPPED, actor=args.by, reason=args.reason
            )
    print(json.dumps(change.__dict__, default=str, indent=2))


def cmd_resume(args: argparse.Namespace) -> None:
    with _conn() as conn:
        set_mode(conn, current_environment(), Mode.RUNNING, actor=args.by, reason=args.reason)
    print("Running.")


def cmd_headroom(args: argparse.Namespace) -> None:
    from idea_factory.ops.usage_gate import PgUsageGate, headroom_policy, save_headroom

    env = current_environment()
    limits = {
        window: value
        for window, value in (("five_hour", args.five_hour), ("seven_day", args.seven_day))
        if value is not None
    }
    with _conn() as conn:
        if limits:
            try:
                save_headroom(conn, env, limits, args.by)
            except ValueError as e:
                raise SystemExit(str(e)) from e
        current = headroom_policy(conn, env).max_utilization
        print("Factory may use: " + ", ".join(f"{k} {v:.0%}" for k, v in sorted(current.items())))
        if args.resume:
            gate = PgUsageGate(conn, env, BACKEND)
            gate.resume_manual(f"{args.by}: headroom changed, pause lifted")
            print(f"Claude gate: {gate.check().state.value}")


def cmd_signin_reset(args: argparse.Namespace) -> None:
    from idea_factory.api.auth import reset

    if not args.all and not args.operator:
        raise SystemExit("name --operator NAME (repeatable) or --all")
    with _conn() as conn:
        removed = reset(conn, current_environment(), None if args.all else args.operator, args.by)
    if removed:
        print(f"Removed the app passphrase of: {', '.join(removed)}.")
    else:
        print("Nothing to remove.")


def main(argv: list[str] | None = None) -> None:
    assert_process_safe()
    from idea_factory.ops.parent_watch import watch_parent

    watch_parent()  # a job worker stops itself when the app that started it is gone
    args = build_parser().parse_args(argv)
    args.func(args)


def build_parser() -> argparse.ArgumentParser:
    """The CLI's argument parser (also used to check the commands the app builds)."""
    p = argparse.ArgumentParser(prog="idea-factory")
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("setup", help="migrate, create the business, route and budget rows")
    s.add_argument("--profile-file")
    s.add_argument("--model", default=DEFAULT_MODEL)
    s.add_argument("--effort", default="medium")
    s.add_argument(
        "--refresh-profile",
        action="store_true",
        help="replace the business profile with the default",
    )
    s.set_defaults(func=cmd_setup)

    s = sub.add_parser(
        "signin-reset", help="remove app sign-in passphrases (if someone is locked out)"
    )
    s.add_argument("--operator", action="append", help="whose passphrase to remove")
    s.add_argument("--all", action="store_true", help="remove every passphrase (sign-in off)")
    s.add_argument("--by", default="command line")
    s.set_defaults(func=cmd_signin_reset)

    s = sub.add_parser("authorize-subscription", help="record your authorization of the CLI")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_authorize)

    s = sub.add_parser("generate", help="generate raw ideas on the subscription backend")
    s.add_argument("--ideas", type=int, default=30)
    s.add_argument("--per-call", type=int, default=10)
    s.add_argument(
        "--timeout", type=float, default=None, help="seconds; default: the route's timeout"
    )
    s.add_argument("--log-dir", default="slice-logs")
    s.add_argument("--no-curate", action="store_true", help="skip theme curation afterwards")
    s.add_argument("--no-label", action="store_true", help="skip structure labelling afterwards")
    s.add_argument(
        "--strategy",
        default="rotate",
        help="'rotate' through all strategies, or one or more names separated by commas",
    )
    s.add_argument("--target-themes", type=int, default=15)
    s.set_defaults(func=cmd_generate)

    s = sub.add_parser("label-structures", help="label the structure of unlabelled ideas")
    s.add_argument("--limit", type=int, default=1000)
    s.add_argument("--batch", type=int, default=25)
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_label)

    s = sub.add_parser("authorize-codex", help="record your authorization of Codex for images")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_authorize_codex)

    def image_args(s: argparse.ArgumentParser) -> None:
        s.add_argument("--assets", help="asset store folder (default: the assets.root setting)")
        s.add_argument(
            "--timeout", type=float, default=None, help="seconds; default: the route's timeout"
        )
        s.add_argument("--log-dir", default="slice-logs")

    def art_pipeline_args(s: argparse.ArgumentParser) -> None:
        s.add_argument(
            "--engine",
            choices=["v1", "v2"],
            help="creative pipeline (ADR 0032): v2 = study, knowledge and critique of the "
            "image; v1 = the ADR 0030 engine. Default: the creative.engine setting",
        )
        s.add_argument(
            "--critic",
            choices=["codex_cli", "claude_cli"],
            help="who critiques finished art (v2). Default: the creative.critic setting",
        )

    s = sub.add_parser("visualize", help="make a product visual for ideas without one")
    s.add_argument("--ideas", type=int, default=3)
    s.add_argument("--style", default=DEFAULT_STYLE)
    image_args(s)
    s.set_defaults(func=cmd_visualize)

    s = sub.add_parser("edit-asset", help="edit an existing image")
    s.add_argument("asset_id")
    s.add_argument("instruction")
    image_args(s)
    s.set_defaults(func=cmd_edit_asset)

    s = sub.add_parser("assets", help="list recent assets")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--assets")
    s.set_defaults(func=cmd_assets)

    s = sub.add_parser("make-art", help="generate standalone artwork for one creative mode")
    s.add_argument("--mode", default="open_exploration")
    s.add_argument("--count", type=int, default=4)
    s.add_argument("--direction", help="extra creative direction for this run")
    s.add_argument("--universe", help="set the pieces in this original universe (id)")
    s.add_argument(
        "--quality",
        choices=["quick", "balanced", "high_quality", "deep_exploration", "brand_consistent"],
        default="balanced",
        help="how much concept development and image review (ADR 0030); quick = old briefs",
    )
    s.add_argument(
        "--taste-of",
        help="steer concepts with this person's Creative DNA (a third stay exploratory)",
    )
    s.add_argument("--topics", help="draw one piece per topic from this niche, e.g. gym_apparel")
    s.add_argument(
        "--route",
        choices=["original", "fan_art", "any"],
        default="original",
        help="with --topics: original designs (default, sellable after review) or fan art",
    )
    s.add_argument("--legacy", action="store_true", help="the old prompts (benchmark baseline)")
    art_pipeline_args(s)
    s.add_argument(
        "--pin", nargs="+", metavar="KEY", help="art-knowledge entries to build on (keys)"
    )
    s.add_argument(
        "--avoid", nargs="+", metavar="KEY", help="art-knowledge entries to keep out (keys)"
    )
    s.add_argument(
        "--look",
        nargs="+",
        metavar="SETTING=LEVEL",
        help="art direction settings, e.g. interpretation=symbolic maturity=mature (ADR 0033)",
    )
    s.add_argument("--avoid-look", nargs="+", metavar="LOOK", help="looks to avoid")
    s.add_argument("--benchmark", help=argparse.SUPPRESS)
    s.add_argument("--bench-category", help=argparse.SUPPRESS)
    s.add_argument("--bench-arm", choices=["baseline", "engine"], help=argparse.SUPPRESS)
    image_args(s)
    s.set_defaults(func=cmd_make_art)

    s = sub.add_parser("benchmark", help="old art prompts vs the engine on identical briefs")
    bsub = s.add_subparsers(dest="bench_cmd", required=True)
    b = bsub.add_parser("create", help="plan a benchmark")
    b.add_argument("--name", default="Creative pipeline benchmark")
    b.add_argument(
        "--baseline",
        choices=["engine_v1", "legacy"],
        default="engine_v1",
        help="engine_v1: the current engine vs pipeline v2 over twelve categories "
        "(ADR 0032); legacy: the old prompts vs the v1 engine over seven (ADR 0030)",
    )
    b.add_argument("--categories", nargs="+", default=None, help="default: all of them")
    b.add_argument("--per-arm", type=int, default=2, help="pieces per category and arm")
    b.add_argument(
        "--engine",
        choices=["balanced", "high_quality", "deep_exploration", "brand_consistent"],
        default="balanced",
    )
    b.add_argument("--by", required=True)
    b.set_defaults(func=cmd_benchmark)
    b = bsub.add_parser("run", help="make the missing pieces of a benchmark, then review them")
    b.add_argument("benchmark_id")
    image_args(b)
    b.set_defaults(func=cmd_benchmark)
    b = bsub.add_parser("report", help="print a benchmark's metrics")
    b.add_argument("benchmark_id")
    b.set_defaults(func=cmd_benchmark)

    s = sub.add_parser("vision-check", help="check that a backend sees attached images")
    s.add_argument("--backend", choices=["claude_cli", "codex_cli"], default="claude_cli")
    s.add_argument("--model", help="Claude model to check (default: the art briefs route)")
    s.add_argument("--use", action="store_true", help="on a pass, make it the art critic")
    s.add_argument("--by", default="cli")
    image_args(s)
    s.set_defaults(func=cmd_vision_check)

    s = sub.add_parser("art-settings", help="show or change the creative pipeline settings")
    s.add_argument("--engine", choices=["v1", "v2"])
    s.add_argument("--critic", choices=["codex_cli", "claude_cli"])
    s.add_argument("--critic-model")
    s.add_argument("--by", default="cli")
    s.set_defaults(func=cmd_art_settings)

    s = sub.add_parser("review-art", help="quality review of one artwork (vision + checks)")
    s.add_argument("artwork_id")
    image_args(s)
    art_pipeline_args(s)
    s.set_defaults(func=cmd_review_art)

    s = sub.add_parser(
        "study-references", help="learn reusable guidance from a direction's reference images"
    )
    s.add_argument("--direction-id", dest="direction_id", required=True)
    s.add_argument("--by", required=True)
    image_args(s)
    s.set_defaults(func=cmd_study_references)

    s = sub.add_parser("extract-styles", help="which visual styles an uploaded image shows")
    s.add_argument("--asset", required=True)
    s.add_argument("--by", required=True)
    image_args(s)
    s.set_defaults(func=cmd_extract_styles)

    s = sub.add_parser("style-thumbnails", help="sample images for the visual style library")
    s.add_argument("--limit", type=int, default=6)
    s.add_argument("--style", action="append", help="make (or remake) this style's sample")
    s.add_argument("--by", required=True)
    image_args(s)
    s.set_defaults(func=cmd_style_thumbnails)

    s = sub.add_parser("discover-topics", help="find new art topics for a niche")
    s.add_argument("--niche", default="gym_apparel")
    s.add_argument("--count", type=int, default=12)
    s.add_argument("--direction", help="optional focus, e.g. 'anime training arcs'")
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_discover_topics)

    s = sub.add_parser("topics", help="list a niche's topics in the order they'd be picked")
    s.add_argument("--niche", default="gym_apparel")
    s.add_argument("--limit", type=int, default=30)
    s.set_defaults(func=cmd_topics)

    s = sub.add_parser("versions", help="colour versions of an artwork (bw, dark tee ...)")
    s.add_argument("artwork_id")
    s.add_argument(
        "--kinds",
        nargs="+",
        help="bw one_color_white one_color_black dark_tee "
        "inverted duotone, all, or none with --redraw (default: bw, both one-colours, "
        "dark_tee)",
    )
    s.add_argument("--colors", nargs=2, default=["#2b2b2b", "#c9a24b"], help="duotone inks")
    s.add_argument(
        "--edges",
        choices=["dither", "threshold", "soft"],
        default="dither",
        help="partial ink in one-colour and dark-tee versions: fine dots (default), "
        "solid-or-nothing, or soft (screen only)",
    )
    s.add_argument("--preview-dir", help="also write each version on black and white swatches")
    s.add_argument(
        "--again",
        action="store_true",
        help="redraw even if this target was already redrawn for this artwork",
    )
    s.add_argument(
        "--redraw",
        nargs="+",
        help="also have the image model redraw it: dark_tee "
        "one_color_white one_color_black two_color",
    )
    s.add_argument("--by", default="cli")
    image_args(s)
    s.set_defaults(func=cmd_versions)

    s = sub.add_parser("write-slogans", help="new slogans for one artwork (art unchanged)")
    s.add_argument("artwork_id")
    s.add_argument("--count", type=int, default=6, choices=range(1, 13), metavar="1-12")
    s.add_argument("--by", required=True)
    s.add_argument("--direction-id", dest="direction_id")
    s.add_argument("--project")
    s.add_argument("--note", default="")
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_write_slogans)

    s = sub.add_parser("develop", help="write development packets for qualified ideas")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_develop)

    s = sub.add_parser("send-to-review", help="move developed ideas to human review")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--out", default="review-packets")
    s.add_argument("--by", default="send-to-review")
    s.set_defaults(func=cmd_send_to_review)

    s = sub.add_parser("create-universe", help="an original world and cast with reference sheets")
    s.add_argument("--characters", type=int, default=3, choices=range(2, 6))
    s.add_argument("--direction", help="optional creative direction")
    s.add_argument("--by", default="cli")
    image_args(s)
    s.set_defaults(func=cmd_create_universe)

    s = sub.add_parser("universes", help="list universes, or show one with its cast and art")
    s.add_argument("universe_id", nargs="?")
    s.add_argument("--assets")
    s.set_defaults(func=cmd_universes)

    s = sub.add_parser("qualify", help="score raw ideas and promote the best to qualified")
    s.add_argument("--limit", type=int, default=200)
    s.add_argument("--batch", type=int, default=20)
    s.add_argument("--share", type=float, default=0.15, help="top share of each lane to promote")
    s.add_argument("--min-score", type=float, default=3.5)
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_qualify)

    s = sub.add_parser("incubate-brand", help="develop one brand end to end, with images")
    s.add_argument("--direction", help="optional creative direction for the brand")
    image_args(s)
    s.set_defaults(func=cmd_incubate_brand)

    s = sub.add_parser("brand", help="show a brand's concept, images and collection")
    s.add_argument("brand_id", nargs="?")
    s.set_defaults(func=cmd_brand)

    s = sub.add_parser("artworks", help="list artwork in the library")
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--assets")
    s.set_defaults(func=cmd_artworks)

    s = sub.add_parser("clear-artwork", help="record a person's commercial-use clearance")
    s.add_argument("artwork_id")
    s.add_argument("--by", required=True)
    s.add_argument("--basis", required=True, help="the legal basis, e.g. a license reference")
    s.set_defaults(func=cmd_clear_artwork)

    s = sub.add_parser("rate-artwork", help="record feedback on an artwork")
    s.add_argument("artwork_id")
    s.add_argument("rating", type=int, choices=range(1, 6))
    s.add_argument("--note", default="")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_rate_artwork)

    s = sub.add_parser("adapt", help="product files from an artwork's untouched master")
    s.add_argument("artwork_id")
    s.add_argument(
        "--product", nargs="+", required=True, help="kind:placement, e.g. hat:front, or all"
    )
    s.add_argument("--mockup", action="store_true", help="also make mockups (image backend)")
    s.add_argument("--keep-background", action="store_true", help="do not cut out the background")
    s.add_argument("--by", default="cli")
    image_args(s)
    s.set_defaults(func=cmd_adapt)

    s = sub.add_parser("modes", help="list creative modes, their switches and caps")
    s.set_defaults(func=cmd_modes)

    s = sub.add_parser("set-mode", help="switch a creative mode on or off, or set its caps")
    s.add_argument("name")
    on_off = s.add_mutually_exclusive_group()
    on_off.add_argument("--on", action="store_true")
    on_off.add_argument("--off", action="store_true")
    s.add_argument("--priority", type=int)
    s.add_argument("--daily-limit", type=int, help="items per UTC day; 0 = no cap of its own")
    s.add_argument("--weekly-limit", type=int, help="items per ISO week; 0 = no cap")
    s.add_argument("--quality-min", type=float)
    s.add_argument("--schedule", help="stored only; scheduled runs are not enabled yet")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_set_mode)

    s = sub.add_parser("mode-preset", help="switch whole groups: all, art-only, ideas-only ...")
    s.add_argument("preset", choices=["all", "art-only", "ideas-only", "brands-only"])
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_mode_preset)

    s = sub.add_parser("adaptations", help="list an artwork's production files and mockups")
    s.add_argument("artwork_id")
    s.add_argument("--assets")
    s.set_defaults(func=cmd_adaptations)

    s = sub.add_parser("set-asset-root", help="set the one asset folder the CLI and app share")
    s.add_argument("path")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_set_asset_root)

    s = sub.add_parser(
        "gather-assets", help="copy asset files missing from the asset root in from another folder"
    )
    s.add_argument("source")
    s.add_argument("--assets")
    s.set_defaults(func=cmd_gather_assets)

    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=10)
    s.set_defaults(func=cmd_search)

    s = sub.add_parser("report")
    s.add_argument("--hours", type=float, default=24)
    s.add_argument("--out")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("consolidate-themes", help="merge near-identical theme names")
    s.add_argument("--threshold", type=float, default=0.7)
    s.set_defaults(func=cmd_consolidate)

    s = sub.add_parser("stop")
    s.add_argument("--by", required=True)
    s.add_argument("--reason", required=True)
    s.add_argument("--emergency", action="store_true")
    s.set_defaults(func=cmd_stop)

    s = sub.add_parser("resume")
    s.add_argument("--by", required=True)
    s.add_argument("--reason", default="resume")
    s.set_defaults(func=cmd_resume)

    s = sub.add_parser(
        "headroom",
        help="how much of each Claude limit window the factory may use; lifts a usage pause",
    )
    s.add_argument("--by", required=True)
    s.add_argument("--five-hour", type=float, help="share of the 5-hour window, 0.1-0.95")
    s.add_argument("--seven-day", type=float, help="share of the weekly window, 0.1-0.95")
    s.add_argument("--resume", action="store_true", help="also lift the current pause now")
    s.set_defaults(func=cmd_headroom)

    from idea_factory.cli_backup import add_commands as add_backup_commands
    from idea_factory.cli_brand import add_commands as add_brand_commands
    from idea_factory.cli_creative import add_commands
    from idea_factory.cli_dna import add_commands as add_dna_commands
    from idea_factory.cli_equipment import add_commands as add_equipment_commands
    from idea_factory.cli_interpret import add_commands as add_interpret_commands
    from idea_factory.cli_rubric import add_commands as add_rubric_commands
    from idea_factory.cli_semantic import add_commands as add_semantic_commands
    from idea_factory.cli_studio import add_commands as add_studio_commands

    add_commands(sub, image_args)
    add_equipment_commands(sub, image_args)
    add_studio_commands(sub, image_args)
    add_dna_commands(sub, image_args)
    add_brand_commands(sub, image_args)
    add_semantic_commands(sub)
    add_rubric_commands(sub)
    add_interpret_commands(sub)
    add_backup_commands(sub)
    return p


if __name__ == "__main__":
    main()
