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
from idea_factory.knowledge.embeddings import get_embedder
from idea_factory.knowledge.ideas import Lane
from idea_factory.knowledge.metrics import compute, render_markdown
from idea_factory.knowledge.search import ensure_vector_index, search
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
IMAGE_BACKEND = "codex_cli"
DEFAULT_STYLE = (
    "premium, clean product photography; brand palette black, charcoal and metallic "
    "gold where it suits the product"
)
DEFAULT_MODEL = "sonnet"
EMBEDDER = "hashing-v1-512"
LANE_SPLIT = {Lane.ESTABLISHED: 35, Lane.ADJACENT: 30, Lane.EXPERIMENTAL: 35}
DEFAULT_PROFILE = (
    "Pledger Customs: a customization, printing, engraving and creative manufacturing "
    "business. Brand colors black, charcoal and metallic gold. Church partnerships are one "
    "entry strategy, not the limit. No equipment ownership is confirmed yet, so ideas may "
    "use any medium; feasibility is checked later."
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
        if profile or _setting(conn, "slice.business_profile") is None:
            _put_setting(conn, "slice.business_profile", profile or DEFAULT_PROFILE, by="setup")
        save_route(
            conn,
            env,
            Route(
                WORKFLOW,
                BACKEND,
                args.model,
                args.effort,
                allow_automatic_fallback=False,
                timeout_s=int(DEFAULT_TIMEOUT_S),
            ),
            updated_by="setup",
        )
        save_route(
            conn,
            env,
            Route(
                CURATION,
                BACKEND,
                args.model,
                args.effort,
                allow_automatic_fallback=False,
                timeout_s=int(DEFAULT_TIMEOUT_S),
            ),
            updated_by="setup",
        )
        save_route(
            conn,
            env,
            Route(
                VISUAL,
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


def cmd_generate(args: argparse.Namespace) -> None:
    from dbos import DBOS, DBOSConfig, SetWorkflowID

    from idea_factory.adapters.claude_cli import ClaudeCliConfig, ClaudeCliRunner
    from idea_factory.adapters.claude_cli.provider import claude_cli_provider
    from idea_factory.generation import curation  # noqa: F401 - registers the workflow
    from idea_factory.generation.workflow import raw_discovery
    from idea_factory.ops import dispatch
    from idea_factory.ops.usage_gate import PgUsageGate

    env = current_environment()
    url = os.environ["DATABASE_URL"]
    conn = _conn()
    assert_database_matches(conn, env)
    if current_mode(conn, env)[0] is not Mode.RUNNING:
        sys.exit("controls are not running; use `resume` first")
    binary = shutil.which("claude")
    if not binary:
        sys.exit("Claude Code CLI not found on PATH")
    gate = PgUsageGate(conn, env, BACKEND)
    runner = ClaudeCliRunner(
        ClaudeCliConfig(
            binary=binary,
            timeout_s=_timeout(conn, env, WORKFLOW, args.timeout),
            max_concurrency=1,
            log_dir=Path(args.log_dir),
        ),
        gate,
    )
    dispatch.register_provider(BACKEND, claude_cli_provider(runner))
    config: DBOSConfig = {
        "name": "idea-factory",
        "application_version": "slice-1",
        "system_database_url": url.replace("postgresql://", "postgresql+psycopg://", 1),
        "log_level": "WARNING",
    }
    DBOS(config=config)
    dispatch.setup_dispatch(url)
    DBOS.launch()
    business = _business(conn)
    profile = str(_setting(conn, "slice.business_profile"))
    batches = -(-args.ideas // args.per_call) if args.ideas > 0 else 0
    stored = 0
    stopped_early = False
    try:
        for n, lane in enumerate(_lanes(batches), start=1):
            decision = resolve(conn, env, WORKFLOW, lambda b: gate.check().allowed)
            if decision.target is None:
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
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
                "count": args.per_call,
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
                "embedder": EMBEDDER,
            }
            key = str(req["idempotency_key"]).removeprefix(job_prefix())
            with SetWorkflowID(f"{job_prefix()}slice-{key}"):
                result = DBOS.start_workflow(raw_discovery, req).get_result()
            last = result["attempts"][-1] if result["attempts"] else {}
            stored += int(last.get("stored", 0))
            print(
                f"[{n}/{batches}] {lane.value}: {result['status']} "
                f"{json.dumps({k: v for k, v in last.items() if k != 'replayed'})}"
            )
            if result["status"] not in ("stored", "unusable_output"):
                print("Stopping this run; the work can be resumed later.")
                stopped_early = True
                break
        print(f"Stored {stored} ideas this run.")
        if stopped_early or (batches and not stored):
            # A non-zero exit lets callers (the command center) show the run did not finish.
            sys.exit(EXIT_INCOMPLETE)
        if not args.no_curate:
            _curate(conn, env, business, gate, args.target_themes)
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


def _launch_images(args: argparse.Namespace, conn: psycopg.Connection, env: str) -> Any:
    from dbos import DBOS, DBOSConfig

    from idea_factory.adapters.codex_cli import CodexConfig, CodexRunner
    from idea_factory.adapters.codex_cli.provider import codex_image_provider
    from idea_factory.generation import visuals  # noqa: F401 - registers the workflow
    from idea_factory.ops import dispatch
    from idea_factory.ops.usage_gate import PgUsageGate

    url = os.environ["DATABASE_URL"]
    assert_database_matches(conn, env)
    if current_mode(conn, env)[0] is not Mode.RUNNING:
        sys.exit("controls are not running; use `resume` first")
    binary = shutil.which("codex")
    if not binary:
        sys.exit("Codex CLI not found on PATH")
    gate = PgUsageGate(conn, env, IMAGE_BACKEND)
    runner = CodexRunner(
        CodexConfig(
            binary=binary,
            timeout_s=_timeout(conn, env, VISUAL, args.timeout),
            log_dir=Path(args.log_dir),
        ),
        gate,
    )
    dispatch.register_provider(IMAGE_BACKEND, codex_image_provider(runner, Path(args.assets)))
    config: DBOSConfig = {
        "name": "idea-factory",
        "application_version": "slice-1",
        "system_database_url": url.replace("postgresql://", "postgresql+psycopg://", 1),
        "log_level": "WARNING",
    }
    DBOS(config=config)
    dispatch.setup_dispatch(url)
    DBOS.launch()
    return gate


def _run_visual(conn: psycopg.Connection, env: str, gate: Any, fields: dict[str, Any]) -> bool:
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.visuals import visual_concept

    decision = resolve(conn, env, VISUAL, lambda b: gate.check().allowed)
    if decision.target is None:
        print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
        return False
    key = uuid.uuid4().hex
    req = {
        "environment": env,
        "backend": decision.target.backend,
        "category": "subscription_usage",
        "idempotency_key": job_prefix() + key,
    } | fields
    with SetWorkflowID(f"{job_prefix()}visual-{key}"):
        result = DBOS.start_workflow(visual_concept, req).get_result()
    print(json.dumps(result))
    return bool(result.get("status") == "stored")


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


def cmd_assets(args: argparse.Namespace) -> None:
    with _conn() as conn:
        for r in conn.execute(
            """SELECT a.id, a.kind, a.width, a.height, a.storage_path, coalesce(v.title, '')
               FROM asset a LEFT JOIN idea i ON i.id = a.idea_id
               LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               WHERE a.business_id = %s ORDER BY a.created_at DESC LIMIT %s""",
            (_business(conn), args.limit),
        ):
            print(f"{r[0]}  {r[1]:<7} {r[2]}x{r[3]}  {Path(args.assets) / r[4]}  {r[5]}")


def cmd_search(args: argparse.Namespace) -> None:
    with _conn() as conn:
        for h in search(conn, _business(conn), args.query, get_embedder(EMBEDDER), k=args.k):
            print(
                f"{h.score:.4f}  {h.title}  (keyword {h.keyword_rank}, semantic {h.semantic_rank})"
            )


def cmd_report(args: argparse.Namespace) -> None:
    end = datetime.now(UTC)
    with _conn() as conn:
        m = compute(
            conn, _business(conn), end - timedelta(hours=args.hours), end, embedding_model=EMBEDDER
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


def main(argv: list[str] | None = None) -> None:
    assert_process_safe()
    p = argparse.ArgumentParser(prog="idea-factory")
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("setup", help="migrate, create the business, route and budget rows")
    s.add_argument("--profile-file")
    s.add_argument("--model", default=DEFAULT_MODEL)
    s.add_argument("--effort", default="medium")
    s.set_defaults(func=cmd_setup)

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
    s.add_argument("--target-themes", type=int, default=15)
    s.set_defaults(func=cmd_generate)

    s = sub.add_parser("authorize-codex", help="record your authorization of Codex for images")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_authorize_codex)

    def image_args(s: argparse.ArgumentParser) -> None:
        s.add_argument("--assets", default="assets", help="folder for the asset store")
        s.add_argument(
            "--timeout", type=float, default=None, help="seconds; default: the route's timeout"
        )
        s.add_argument("--log-dir", default="slice-logs")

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
    s.add_argument("--assets", default="assets")
    s.set_defaults(func=cmd_assets)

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

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
