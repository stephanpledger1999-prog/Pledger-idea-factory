"""Runs started from the command center.

A job is the existing command line (`generate` or `visualize`) started as a child process
on the machine running the app, so it uses the same sign-ins, gates, budgets and stop
controls as a run started by hand. Only one job runs at a time. Job records live in
memory: restarting the app forgets finished jobs (their ideas and assets stay in the
database).
"""

from __future__ import annotations

import contextlib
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

import psutil
import psycopg
from psycopg import sql

from idea_factory.api.models import Job, JobRequest
from idea_factory.ops.ledger import InvalidState, mark_uncertain, release
from idea_factory.ops.parent_watch import parent_env

FACTORY_DIR = Path(__file__).resolve().parents[3]
MAX_LOG_LINES = 200


class JobError(RuntimeError):
    pass


# Operations reserved or in flight (see active_operations); `o` is external_operation.
ACTIVE_SQL = sql.SQL("""(
     (o.state = 'reserved' AND o.created_at > now() - interval '30 minutes')
     OR (o.state = 'armed' AND coalesce(o.armed_at, o.created_at) > now() - GREATEST(
           interval '30 minutes',
           interval '10 minutes' + make_interval(secs => coalesce(
             -- The longest route: one runner can serve several workflows (cmd_generate
             -- labels and curates with the discovery runner's timeout).
             (SELECT max(r.timeout_s) FROM execution_route r
              WHERE r.environment = o.environment), 0)))))""")


def active_operations(conn: psycopg.Connection, environment: str) -> int:
    """External calls reserved or in flight, from any process.

    A reservation not armed within 30 minutes is stale (the ledger sweeps it). An armed
    call counts for as long as any route may run (longest route timeout plus 10 minutes,
    never less than 30 minutes): age alone doesn't prove a long call has ended. Calls of
    jobs this app interrupts are reconciled at once; a crashed command line started by
    hand with a longer --timeout than any route is the remaining blind spot.
    """
    row = conn.execute(
        sql.SQL("SELECT count(*) FROM external_operation o WHERE o.environment = %s AND {}").format(
            ACTIVE_SQL
        ),
        (environment,),
    ).fetchone()
    return int(row[0]) if row else 0


# What each kind of job is, in the words the app uses for it ("Waiting for the current
# artwork run to finish"). Generation runs say what they make (see run_what).
JOB_WHAT: dict[str, str] = {
    "generate": "idea run",
    "visualize": "idea picture run",
    "make_art": "artwork run",
    "qualify": "idea scoring run",
    "develop": "idea development run",
    "send_to_review": "send-to-review step",
    "incubate_brand": "brand run",
    "create_universe": "universe run",
    "edit_asset": "image edit",
    "adapt": "product file run",
    "versions": "colour version run",
    "discover_topics": "art topic search",
    "create_run": "generation run",
    "analyze": "project analysis",
    "expand_projects": "project expansion run",
    "research_equipment": "equipment research",
    "plan_ideas": "manufacturing plan run",
    "studio_pass": "Studio edit",
    "studio_mockup": "product mockup",
    "run_due": "scheduled run",
    "review_art": "quality review",
    "write_slogans": "slogan writing",
    "study_references": "reference study",
    "extract_styles": "style extraction",
    "style_thumbnails": "style sample images",
    "analyze_dna": "Artwork DNA analysis",
    "brand_section": "brand identity writing",
    "board_action": "concept board",
}

IMAGE_OUTPUTS = frozenset(
    {
        "artwork",
        "product_mockups",
        "apparel",
        "headwear",
        "fan_art",
        "anime",
        "characters",
        "universes",
        "brand_identities",
        "collections",
        "mixed",
    }
)


def run_what(output_types: list[str], action: str | None = None) -> str:
    """A generation run in plain words, by what it makes."""
    kinds = set(output_types)
    if action == "develop_brand" or kinds & {"brands", "brand_identities"}:
        return "brand run"
    if "artwork" in kinds or kinds & {"fan_art", "anime"}:
        return "artwork run"
    if "collections" in kinds:
        return "collection run"
    if kinds & {"apparel", "headwear", "product_mockups", "product_concepts"}:
        return "product design run"
    if "business_opportunities" in kinds:
        return "business idea run"
    if kinds & IMAGE_OUTPUTS:
        return "image run"
    return "idea run"


def waiting_reason(conn: psycopg.Connection, environment: str) -> str | None:
    """Why a new run can't start now, in plain words, or None when it can.

    A job of this app names itself ("Waiting for the current artwork run to finish");
    otherwise a call started elsewhere (the command line) is what is in the way."""
    busy = JOBS.busy_reason()
    if busy:
        return busy
    if active_operations(conn, environment):
        return "Waiting for an AI call started outside the app to finish"
    return None


def job_key_pattern(job_id: str) -> str:
    """LIKE pattern for the idempotency keys of one job's operations (see cli.job_prefix)."""
    if not job_id.isalnum():
        raise JobError("bad job id")
    return f"job-{job_id}-%"


def reconcile_interrupted(
    conn: psycopg.Connection, environment: str, job_id: str, since: datetime, detail: str
) -> tuple[int, int]:
    """Settle the bookkeeping of a job that was killed or crashed mid-call.

    A reserved operation never reached the provider, so its reservation is released.
    An armed one may have reached it: it becomes uncertain (still counted, never
    retried) for a person to reconcile. Only this job's operations are touched (their
    idempotency keys carry the job id), never those of a run started by hand.
    Returns (released, uncertain).
    """
    rows = conn.execute(
        """SELECT id, state FROM external_operation WHERE environment = %s
           AND state IN ('reserved', 'armed') AND created_at >= %s
           AND idempotency_key LIKE %s ORDER BY created_at""",
        (environment, since, job_key_pattern(job_id)),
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


def cancel_job_workflows(system_database_url: str, job_id: str) -> int:
    """Cancel the job's durable workflows (and their children) that haven't finished.

    Without this, the next run's DBOS.launch() would recover them and they could call a
    provider again after the job was reported cancelled. Returns how many were cancelled.
    """
    from dbos import DBOSClient

    prefix = job_key_pattern(job_id).removesuffix("%")
    client = DBOSClient(system_database_url=_sqlalchemy_url(system_database_url))
    try:
        pending = client.list_workflows(
            workflow_id_prefix=prefix,
            status=["PENDING", "ENQUEUED"],
            load_input=False,
            load_output=False,
        )
        for wf in pending:
            client.cancel_workflow(wf.workflow_id, cancel_children=True)
        return len(pending)
    finally:
        client.destroy()


def _sqlalchemy_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _cancel_with_env(job_id: str) -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        return "DATABASE_URL not set; durable workflows were not cancelled"
    return f"cancelled {cancel_job_workflows(url, job_id)} unfinished workflow(s)"


def _reconcile_with_env(job_id: str, started_at: datetime) -> str:
    from idea_factory.ops.environment import current_environment

    url = os.environ.get("DATABASE_URL")
    if not url:
        return "DATABASE_URL not set; interrupted calls were not reconciled"
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        released, uncertain = reconcile_interrupted(
            conn,
            current_environment(),
            job_id,
            started_at - timedelta(seconds=5),
            f"interrupted: command center job {job_id} ended mid-call",
        )
        runs = reconcile_runs(conn, job_id)
        reconcile_passes(conn, job_id)
    return (
        f"reconciled interrupted calls: {released} released, {uncertain} marked uncertain; "
        f"{runs} generation run(s) closed"
    )


INTERRUPTED_REASON = (
    "Interrupted: {why} after {made} kept output(s) of {asked} asked. Saved outputs are "
    "kept; starting it again makes only what is missing."
)

# A run that ended early: partial when it kept outputs, stopped otherwise. `%(why)s` etc.
# are filled per call; only runs still marked running are touched.
_SETTLE = """UPDATE generation_run r SET
       status = CASE WHEN k.kept > 0 THEN 'partial' ELSE 'stopped' END,
       finished_at = now(),
       summary = r.summary || jsonb_build_object('interrupted', true, 'made_total', k.kept),
       failure_reason = coalesce(r.failure_reason, format(%s, k.kept,
                                 coalesce((r.config->>'quantity')::int, 0)))
   FROM (SELECT g.id, (SELECT count(*) FROM generation_output o WHERE o.run_id = g.id
                         AND o.state <> 'quarantined') AS kept
         FROM generation_run g WHERE {where}) k
   WHERE r.id = k.id AND r.status = 'running'
   RETURNING r.id"""


def _reason_format(why: str) -> str:
    # format() placeholders for the kept and asked counts.
    return INTERRUPTED_REASON.replace("%", "%%").format(why=why, made="%s", asked="%s")


def reconcile_runs(conn: psycopg.Connection, job_id: str) -> int:
    """A generation run whose job ended before the run did: partial when it kept outputs,
    stopped otherwise, so it can be started again (and then makes only what is missing)."""
    cur = conn.execute(
        _SETTLE.format(where="g.job_id = %s AND g.status = 'running'"),
        (_reason_format(f"its job {job_id} ended before the run finished"), job_id),
    )
    return len(cur.fetchall())


_SETTLE_PASSES = """UPDATE studio_pass p SET
       status = CASE WHEN EXISTS (SELECT 1 FROM studio_version v WHERE v.pass_id = p.id)
                     THEN 'partial' ELSE 'failed' END,
       finished_at = now(),
       result = p.result || jsonb_build_object('interrupted', true, 'reason', %s::text)
   WHERE p.status = 'running' AND {where}
   RETURNING p.id"""


def reconcile_passes(conn: psycopg.Connection, job_id: str) -> int:
    """A Studio pass whose job ended before it did: partial when it saved versions (they
    stay), failed otherwise, so the workspace stops showing it as running."""
    cur = conn.execute(
        _SETTLE_PASSES.format(where="p.job_id = %s"),
        (f"Interrupted: its job {job_id} ended before the pass finished.", job_id),
    )
    return len(cur.fetchall())


def reconcile_abandoned_passes(conn: psycopg.Connection, live_jobs: set[str]) -> int:
    """Passes an app job left running when it is gone (app restart, crash). Passes run from
    the command line carry no job and are left alone."""
    from idea_factory.generation.run_health import STALE_AFTER

    cur = conn.execute(
        _SETTLE_PASSES.format(
            where="p.job_id IS NOT NULL AND NOT (p.job_id = ANY(%s)) "
            "AND coalesce(p.started_at, p.created_at) < now() - %s"
        ),
        (
            "Interrupted: its worker stopped (crash, cancel or app restart).",
            list(live_jobs),
            STALE_AFTER,
        ),
    )
    return len(cur.fetchall())


def reconcile_abandoned_runs(
    conn: psycopg.Connection,
    environment: str,
    live_jobs: set[str],
    system_database_url: str | None = None,
) -> list[str]:
    """Settle runs left "running" by a worker that is gone (crash, kill, app restart).

    A run is abandoned when its heartbeat (migration 0017; started_at for older runs) is
    older than run_health.STALE_AFTER and no job this app is running owns it. Its job's
    calls still reserved are released and calls in flight are marked uncertain, its
    unfinished durable workflows are cancelled (so no later process resumes them), and
    the run becomes partial or stopped with a reason a person can read. Saved outputs
    stay; starting the run again makes only what is missing. Returns the settled run ids.
    """
    from idea_factory.generation.run_health import STALE_AFTER

    rows = conn.execute(
        """SELECT id, job_id, coalesce(started_at, created_at) FROM generation_run
           WHERE status = 'running'
             AND coalesce(heartbeat_at, started_at, created_at) < now() - %s""",
        (STALE_AFTER,),
    ).fetchall()
    settled: list[str] = []
    for run_id, job_id, started in rows:
        if job_id and job_id in live_jobs:
            continue  # its job is still running here; the job's own end settles it
        if job_id and str(job_id).isalnum():
            reconcile_interrupted(
                conn,
                environment,
                str(job_id),
                started - timedelta(seconds=5),
                f"interrupted: job {job_id} stopped without finishing run {run_id}",
            )
            if system_database_url:
                with contextlib.suppress(Exception):
                    cancel_job_workflows(system_database_url, str(job_id))
        cur = conn.execute(
            _SETTLE.format(
                where="g.id = %s AND g.status = 'running' AND "
                "coalesce(g.heartbeat_at, g.started_at, g.created_at) < now() - %s"
            ),
            (
                _reason_format("its worker stopped responding (crash, kill or app restart)"),
                run_id,
                STALE_AFTER,
            ),
        )
        settled += [str(r[0]) for r in cur.fetchall()]
    return settled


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
    killer: threading.Thread | None = None
    what: str = ""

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
            what=self.what or JOB_WHAT.get(self.kind, "job"),
        )


def terminate_tree(pid: int, grace_s: float = 10.0) -> list[int]:
    """Stop a worker and every process it started, then reap them.

    The provider runners start Claude Code and Codex in their own process groups, so
    stopping only the worker would leave them running and using plan limits. The tree is
    listed before anything is stopped (an orphan can't be found afterwards); children go
    first, then the worker; whatever ignores the polite request is killed. Returns the
    pids that were still alive and had to be killed.
    """
    try:
        parent = psutil.Process(pid)
        procs = [*parent.children(recursive=True), parent]
    except psutil.NoSuchProcess:
        return []
    for p in procs:
        with contextlib.suppress(psutil.NoSuchProcess):
            p.terminate()
    _, alive = psutil.wait_procs(procs, timeout=grace_s)
    for p in alive:
        with contextlib.suppress(psutil.NoSuchProcess):
            p.kill()
    psutil.wait_procs(alive, timeout=5)
    return [p.pid for p in alive]


# Per-run caps for image work: each image costs plan limits and minutes of wall time.
IMAGE_CAP = {"visualize": 10, "make_art": 12, "style_thumbnails": 24}
TEXT_CAP = {
    "qualify": 500, "develop": 20, "send_to_review": 20, "discover_topics": 30,
    "plan_ideas": 48, "write_slogans": 12, "analyze_dna": 24,
}  # fmt: skip


def cli_prefix() -> list[str]:
    """How the app starts the command line: this Python, the installed package."""
    return [sys.executable, "-m", "idea_factory.cli"]


def _make_art(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if not req.mode:
        raise JobError("choose a creative mode")
    universe = [f"--universe={req.universe_id}"] if req.universe_id else []
    topics = [f"--topics={req.niche}", f"--route={req.route}"] if req.niche else []
    count = str(min(req.count, IMAGE_CAP["make_art"]))
    return [
        "make-art", f"--mode={req.mode}", "--count", count, f"--quality={req.quality}",
        *direction, *universe, *topics, *img,
    ]  # fmt: skip


def _versions(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.artwork_id is None or not (req.version_kinds or req.redraw):
        raise JobError("choose an artwork and at least one version")
    # Without --kinds the command makes its default set; "none" asks for redraws only.
    kinds = ["--kinds", *(list[str](req.version_kinds) or ["none"])]
    redraw = ["--redraw", *req.redraw] if req.redraw else []
    return [
        "versions", f"--by={actor}", f"--edges={req.edges}", *img, *kinds, *redraw,
        "--", str(req.artwork_id),
    ]  # fmt: skip


def _review_art(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.artwork_id is None:
        raise JobError("choose an artwork to review")
    return ["review-art", *img, "--", str(req.artwork_id)]


def _discover_topics(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    niche = req.niche or "gym_apparel"
    count = str(min(req.count, TEXT_CAP["discover_topics"]))
    return ["discover-topics", f"--niche={niche}", "--count", count, *d]


def _edit_asset(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.asset_id is None or not req.instruction:
        raise JobError("choose an image and say what to change")
    return ["edit-asset", *img, "--", str(req.asset_id), req.instruction]


def _adapt(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.artwork_id is None or not req.products:
        raise JobError("choose an artwork and at least one product")
    mockup = ["--mockup"] if req.mockup else []
    return [
        "adapt", f"--by={actor}", *mockup, *img, "--product", *req.products,
        "--", str(req.artwork_id),
    ]  # fmt: skip


def _create_run(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.run_id is None:
        raise JobError("choose a recorded run")
    return ["create", "--run", str(req.run_id), f"--by={actor}", *img]


def _analyze(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.subject_kind is None or req.subject_id is None:
        raise JobError("choose what to analyze")
    members = [f"--member={m}" for m in req.member_ids] if req.subject_kind == "project" else []
    text_only = ["--text-only"] if req.text_only else []
    return [
        "analyze", f"--{req.subject_kind}={req.subject_id}", f"--by={actor}", *members,
        *text_only, *img,
    ]  # fmt: skip


def _research(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.research_id is None:
        raise JobError("record what to research first")
    return ["research-equipment", f"--id={req.research_id}", f"--by={actor}", *img]


def _plan_ideas(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    ideas = [f"--idea={i}" for i in req.idea_ids]
    sel = [f"--selection={req.equipment_selection}"] if req.equipment_selection else []
    limit = str(min(req.count, TEXT_CAP["plan_ideas"]))
    return ["plan-ideas", "--limit", limit, *ideas, *sel, f"--by={actor}", *img]


def _studio_pass(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.pass_id is None:
        raise JobError("record the Studio pass first")
    return ["studio-pass", f"--pass={req.pass_id}", f"--by={actor}", *img]


def _studio_mockup(req: JobRequest, img: list[str], direction: list[str], actor: str) -> list[str]:
    if req.layout_id is None:
        raise JobError("choose a layout")
    return ["studio-mockup", f"--layout={req.layout_id}", f"--by={actor}", *img]


def _write_slogans(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    if req.artwork_id is None:
        raise JobError("choose an artwork to write slogans for")
    direction = [f"--direction-id={req.direction_id}"] if req.direction_id else []
    project = [f"--project={req.project_id}"] if req.project_id else []
    note = [f"--note={req.instruction}"] if req.instruction else []
    count = str(min(req.count, TEXT_CAP["write_slogans"]))
    return [
        "write-slogans", f"--by={actor}", "--count", count, *direction, *project, *note,
        "--", str(req.artwork_id),
    ]  # fmt: skip


def _brand_section(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    if req.subject_id is None or not req.section:
        raise JobError("choose the brand and the section")
    note = [f"--instruction={req.instruction}"] if req.instruction else []
    return [
        "brand-section", f"--brand-id={req.subject_id}", f"--section={req.section}", *note,
        f"--by={actor}",
    ]  # fmt: skip


def _study_references(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    if req.direction_id is None:
        raise JobError("choose a creative direction")
    return ["study-references", f"--direction-id={req.direction_id}", f"--by={actor}", *img]


def _extract_styles(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    if req.asset_id is None:
        raise JobError("choose an image to read styles from")
    return ["extract-styles", f"--asset={req.asset_id}", f"--by={actor}", *img]


def _style_thumbnails(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    keys = [f"--style={k}" for k in req.style_keys]
    count = str(min(req.count, IMAGE_CAP["style_thumbnails"]))
    return ["style-thumbnails", "--limit", count, *keys, f"--by={actor}", *img]


def _analyze_dna(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    opts = [f"--by={actor}", *img, *(["--again"] if req.again else [])]
    if req.asset_id is not None:
        return ["analyze-dna", *opts, f"--asset={req.asset_id}"]
    if req.member_ids:
        return ["analyze-dna", *opts, "--", *[str(m) for m in req.member_ids]]
    if req.project_id is not None:
        return ["analyze-dna", *opts, f"--project={req.project_id}"]
    return ["analyze-dna", *opts, "--missing", str(min(req.count, TEXT_CAP["analyze_dna"]))]


def _board_action(req: JobRequest, img: list[str], d: list[str], actor: str) -> list[str]:
    if req.board_id is None or req.board_action is None or not req.concept_ids:
        raise JobError("choose the board, the action and the concepts")
    concepts = [f"--concept={c}" for c in req.concept_ids]
    note = [f"--note={req.instruction}"] if req.instruction else []
    return [
        "board-act", f"--board={req.board_id}", f"--action={req.board_action}", *concepts,
        *note, f"--by={actor}",
    ]  # fmt: skip


_Builder = Callable[[JobRequest, list[str], list[str], str], list[str]]
_BUILDERS: dict[str, _Builder] = {
    "generate": lambda r, img, d, a: ["generate", "--ideas", str(r.count)],
    "visualize": lambda r, img, d, a: [
        "visualize",
        "--ideas",
        str(min(r.count, IMAGE_CAP["visualize"])),
        *img,
    ],
    "make_art": _make_art,
    "qualify": lambda r, img, d, a: ["qualify", "--limit", str(min(r.count, TEXT_CAP["qualify"]))],
    "develop": lambda r, img, d, a: ["develop", "--limit", str(min(r.count, TEXT_CAP["develop"]))],
    "send_to_review": lambda r, img, d, a: [
        "send-to-review",
        "--limit",
        str(min(r.count, TEXT_CAP["send_to_review"])),
        f"--by={a}",
    ],
    "incubate_brand": lambda r, img, d, a: ["incubate-brand", *d, *img],
    "create_universe": lambda r, img, d, a: [
        "create-universe",
        "--characters",
        str(r.characters),
        f"--by={a}",
        *d,
        *img,
    ],
    "edit_asset": _edit_asset,
    "adapt": _adapt,
    "versions": _versions,
    "discover_topics": _discover_topics,
    "create_run": _create_run,
    "analyze": _analyze,
    "expand_projects": lambda r, img, d, a: ["expand-projects", *img],
    "research_equipment": _research,
    "plan_ideas": _plan_ideas,
    "studio_pass": _studio_pass,
    "studio_mockup": _studio_mockup,
    "review_art": _review_art,
    "write_slogans": _write_slogans,
    "brand_section": _brand_section,
    "board_action": _board_action,
    "study_references": _study_references,
    "extract_styles": _extract_styles,
    "style_thumbnails": _style_thumbnails,
    "analyze_dna": _analyze_dna,
}


SINGLE_STEP = {
    "incubate_brand", "create_universe", "edit_asset", "adapt", "versions", "analyze",
    "expand_projects", "research_equipment", "studio_pass", "studio_mockup", "review_art",
    "study_references", "extract_styles", "brand_section", "board_action",
}  # fmt: skip


def effective_count(req: JobRequest) -> int:
    """How many items the command will actually be asked for (caps applied)."""
    if req.kind in SINGLE_STEP:
        return 1
    cap = IMAGE_CAP.get(req.kind) or TEXT_CAP.get(req.kind) or req.count
    return min(req.count, cap)


def command_args(req: JobRequest, actor: str, assets: Path) -> list[str]:
    """The CLI argument list for one app job.

    Free text (directions, edit instructions) is passed as `--flag=value` or after `--`,
    so it can never be read as another option; ids are UUIDs and names are validated by
    the request model. There is no shell.
    """
    build = _BUILDERS.get(req.kind)
    if build is None:
        raise JobError(f"unknown job kind {req.kind}")
    direction = [f"--direction={req.direction}"] if req.direction else []
    return build(req, ["--assets", str(assets)], direction, actor)


class JobRunner:
    def __init__(
        self,
        command_prefix: list[str] | None = None,
        on_interrupted: Callable[[str, datetime], str] | None = None,
        on_cancel: Callable[[str], str] | None = None,
        on_finished: Callable[[Job], None] | None = None,
    ) -> None:
        self._prefix = command_prefix or cli_prefix()
        # Called after a job is cancelled or fails, before it is reported as ended.
        self._on_interrupted = on_interrupted
        # Called before the worker is stopped, and again after any interrupted end.
        self._on_cancel = on_cancel
        # Called once a job has ended, with its final state (records a notification).
        self._on_finished = on_finished
        self._lock = threading.Lock()
        self._runs: dict[str, _Run] = {}
        self._end_listeners: list[Callable[[], None]] = []

    def on_end(self, listener: Callable[[], None]) -> None:
        """Call `listener` (without arguments) whenever a job ends."""
        self._end_listeners.append(listener)

    def busy_reason(self) -> str | None:
        """Why nothing else can start right now, in plain words (None when free)."""
        with self._lock:
            live = [r for r in self._runs.values() if r.exit_code is None]
        if not live:
            return None
        return (
            f"Waiting for the current {live[0].what or JOB_WHAT.get(live[0].kind, 'job')} to finish"
        )

    def start(
        self, kind: str, count: int, actor: str, argv: list[str], what: str | None = None
    ) -> Job:
        """Start one worker. `argv` comes from `command_args`, never from free text.
        `what` names the job in plain words (default: by its kind)."""
        with self._lock:
            live = [r for r in self._runs.values() if r.exit_code is None]
            if live:
                busy = live[0].what or JOB_WHAT.get(live[0].kind, "job")
                raise JobError(f"Waiting for the current {busy} to finish")
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            job_id = uuid.uuid4().hex[:12]
            env["FACTORY_JOB_ID"] = job_id
            env.update(parent_env())  # the worker stops itself if this app goes away
            # Every database session of the job carries its id, so notifications about
            # what it makes are grouped per job (migration 0015).
            env["PGOPTIONS"] = f"{env.get('PGOPTIONS', '')} -c app.job_id={job_id}".strip()
            proc = subprocess.Popen(  # noqa: S603 (fixed argument list, no shell)
                [*self._prefix, *argv],
                cwd=FACTORY_DIR,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            run = _Run(job_id, kind, count, actor, proc, datetime.now(UTC))
            run.what = what or JOB_WHAT.get(kind, "job")
            self._runs[run.id] = run
        threading.Thread(target=self._pump, args=(run,), daemon=True).start()
        return run.view()

    def _pump(self, run: _Run) -> None:
        assert run.proc.stdout is not None  # noqa: S101
        with run.proc.stdout:
            for line in run.proc.stdout:
                run.log.append(line.rstrip())
        code = run.proc.wait()
        if run.killer is not None:
            run.killer.join()  # provider processes are gone before the job is ended
        if run.cancelled or code != 0:
            self._cancel_workflows(run)
        if self._on_interrupted is not None and (run.cancelled or code != 0):
            try:
                run.log.append(f"[command center] {self._on_interrupted(run.id, run.started_at)}")
            except Exception as exc:  # noqa: BLE001 - report, never lose the job's end
                run.log.append(f"[command center] could not reconcile interrupted calls: {exc}")
        with self._lock:
            run.exit_code = code
            run.finished_at = datetime.now(UTC)
        if self._on_finished is not None:
            try:
                self._on_finished(run.view())
            except Exception as exc:  # noqa: BLE001 - a notification never loses the job's end
                run.log.append(f"[command center] could not record the notification: {exc}")
        run.done.set()
        for listener in self._end_listeners:
            with contextlib.suppress(Exception):
                listener()

    def _cancel_workflows(self, run: _Run) -> None:
        if self._on_cancel is None:
            return
        try:
            run.log.append(f"[command center] {self._on_cancel(run.id)}")
        except Exception as exc:  # noqa: BLE001 - report, never lose the job's end
            run.log.append(f"[command center] could not cancel workflows: {exc}")

    def _stop(self, run: _Run) -> None:
        # Durable workflows first, so nothing recovers them; then the processes.
        self._cancel_workflows(run)
        terminate_tree(run.proc.pid)

    def live_ids(self) -> set[str]:
        """Jobs whose worker is still running."""
        with self._lock:
            return {r.id for r in self._runs.values() if r.exit_code is None}

    def list(self) -> list[Job]:
        with self._lock:
            runs = sorted(self._runs.values(), key=lambda r: r.started_at, reverse=True)
            return [r.view() for r in runs[:20]]

    def cancel(self, job_id: str, reason: str) -> Job:
        with self._lock:
            run = self._runs.get(job_id)
            if run is None:
                raise JobError("no such job")
            if run.exit_code is None and run.killer is None:
                run.cancelled = True
                run.log.append(f"[command center] {reason}")
                # The job is reported ended only after the whole tree is gone (see _pump).
                run.killer = threading.Thread(target=self._stop, args=(run,), daemon=True)
                run.killer.start()
            return run.view()

    def cancel_all(self, reason: str) -> None:
        with self._lock:
            ids = [r.id for r in self._runs.values() if r.exit_code is None]
        for job_id in ids:
            self.cancel(job_id, reason)

    def shutdown(self, timeout: float = 30.0) -> None:
        """The app is closing: stop every running job and wait (bounded) until its
        processes are gone, so no worker keeps using plan limits after the app."""
        self.cancel_all("the app was closed")
        with self._lock:
            runs = [r for r in self._runs.values() if r.exit_code is None]
        for r in runs:
            r.done.wait(timeout)

    def wait(self, job_id: str, timeout: float) -> Job:
        run = self._runs[job_id]
        if not run.done.wait(timeout):
            raise JobError("job still running")
        return run.view()


def _notify_job_end(job: Job) -> None:
    """A job that ended becomes a notification (finished, failed or cancelled)."""
    from idea_factory.ops.environment import current_environment

    url = os.environ.get("DATABASE_URL")
    if not url or job.state == "running":
        return
    kind = {"finished": "job_done", "failed": "job_failed", "cancelled": "job_cancelled"}[job.state]
    what = job.kind.replace("_", " ")
    title = f"{what.capitalize()} ({job.count}) started by {job.actor}"
    detail = {
        "finished": "Finished. Its results are in the library.",
        "failed": f"Ended with exit code {job.exit_code}. "
        + (job.log_tail[-1] if job.log_tail else ""),
        "cancelled": "Cancelled before it finished.",
    }[job.state]
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        conn.execute(
            "SELECT notify_operation(%s, NULL, %s, %s, %s, %s, 'job', NULL, %s)",
            (current_environment(), kind, title, detail.strip(), f"job:{job.id}", job.kind),
        )


JOBS = JobRunner(
    on_interrupted=_reconcile_with_env, on_cancel=_cancel_with_env, on_finished=_notify_job_end
)
