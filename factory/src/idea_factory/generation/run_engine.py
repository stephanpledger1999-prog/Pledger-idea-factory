"""Executes a recorded generation run through the existing workflows (ADR 0020).

Every external call still goes through durable dispatch, so the emergency stop, controls,
usage gates and routes apply. On top of that a run respects:
- creative mode switches and caps (`modes.allowance`) for every slice;
- its own `max_external_calls` (an estimate per slice, checked before the slice starts);
- exclusions at every stage (briefs and ideas are screened; images can be looked at);
- bounded regeneration when exclusions removed outputs, then a reported conflict.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS, SetWorkflowID
from psycopg.types.json import Jsonb

from idea_factory.generation import equipment_gen as eg
from idea_factory.generation import screening as sc
from idea_factory.generation.run_health import Heartbeat, call_errors, failure_reason
from idea_factory.generation.runs import (
    AREA_ART_MODE,
    EXECUTORS,
    GenerationConfig,
    Slice,
    expand_for_action,
    plan,
    run_constraints,
    run_equipment,
    slice_direction,
)
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge import projects as pj
from idea_factory.knowledge.embeddings import active_model
from idea_factory.knowledge.modes import allowance
from idea_factory.ops.controls import Mode, current_mode

STOP_STATES = {"deferred", "stopped_by_controls", "not_reserved", "uncertain", "uncertain_no_retry"}


@dataclass
class Target:
    backend: str
    model: str
    effort: str | None = None


@dataclass
class Runtime:
    conn: psycopg.Connection
    env: str
    business: UUID
    asset_root: Path
    reasoning: Target
    image: Target | None
    business_profile: str
    key_prefix: str = ""
    log: Callable[[str], None] = print
    calls_used: int = 0


@dataclass
class RunState:
    run_id: UUID
    cfg: GenerationConfig
    project_id: UUID | None
    action: str | None
    summary: dict[str, Any] = field(default_factory=lambda: {"slices": []})
    stopped: str | None = None
    brand_id: UUID | None = None
    workspace_id: UUID | None = None
    collection_id: UUID | None = None
    origin: str = "manual"
    requested_by: str = ""
    equipment: eq.EquipmentContext = field(default_factory=eq.EquipmentContext)
    registry: eq.Registry | None = None


def _key(rt: Runtime, kind: str) -> tuple[str, str]:
    k = uuid.uuid4().hex
    return rt.key_prefix + k, f"{rt.key_prefix}{kind}-{k}"


def _start(workflow: Any, req: dict[str, Any], wf_id: str) -> dict[str, Any]:
    with SetWorkflowID(wf_id):
        result: dict[str, Any] = DBOS.start_workflow(workflow, req).get_result()
    return result


# References ---------------------------------------------------------------------------


def gather_references(rt: Runtime, st: RunState) -> dict[str, Any]:
    cfg = st.cfg
    refs: list[pj.Reference] = []
    # A brand-only run works from the brand's workspace (its signature art, inspirations).
    project = st.project_id or st.workspace_id
    if project is not None:
        refs = pj.references(rt.conn, project, cfg.reference_member_ids or None)
    items = list(cfg.similar_to) + ([cfg.source] if cfg.source else [])
    for it in items:
        refs += _item_refs(rt.conn, it.kind, it.id)
    profile = None
    if cfg.use_project_profile:
        if project is not None:
            p = pj.latest_profile(rt.conn, pj.subject_key("project", project))
            profile = p["profile"] if p else None
        elif cfg.source is not None:
            p = pj.latest_profile(rt.conn, pj.subject_key(cfg.source.kind, cfg.source.id))
            profile = p["profile"] if p else None
        if profile is None and st.brand_id is not None:
            p = pj.latest_profile(rt.conn, pj.subject_key("brand", st.brand_id))
            profile = p["profile"] if p else None
    images = pj.image_references(refs, rt.asset_root, 4)
    text_refs = [f"[{r.role}] {r.title}: {r.text[:300]}" for r in refs[:12]]
    styles = {
        r.text.split("style: ")[1].split(" |")[0]
        for r in refs
        if r.role in ("style", "primary") and "style: " in r.text
    }
    conflicts = list((profile or {}).get("reference_conflicts", []))
    if len(styles) > 1:
        conflicts.append("style references differ: " + " vs ".join(sorted(styles)))
    return {
        "image_refs": [
            {
                "path": str(rt.asset_root / r.image),
                "role": r.role,
                "strength": r.strength,
                "title": r.title,
                "member_id": str(r.member_id),
            }
            for r in images
            if r.image
        ],
        "text_refs": text_refs,
        "profile": profile,
        "conflicts": conflicts,
        "inherited_ip": pj.inherited_ip(refs),
        "source_ids": [str(r.item_id) for r in refs if r.item_id][:40],
        "source_member_ids": [
            str(r.member_id) for r in refs if r.kind != "note" and project is not None
        ][:40],
        "parent_artwork_id": next((str(r.item_id) for r in refs if r.kind == "artwork"), None),
        "universe_id": next(
            (
                str(r.item_id)
                for r in refs
                if r.kind == "universe" and not _held_universe(rt.conn, r.item_id)
            ),
            None,
        ),
    }


def _held_universe(conn: psycopg.Connection, universe_id: UUID | None) -> bool:
    row = conn.execute("SELECT status FROM universe WHERE id = %s", (universe_id,)).fetchone()
    return bool(row and row[0] == "quarantined")


def _item_refs(conn: psycopg.Connection, kind: str, item: UUID) -> list[pj.Reference]:
    from idea_factory.generation.analysis import _single_refs

    return _single_refs(conn, kind, item)


# Executors ------------------------------------------------------------------------------


def _controls_ok(rt: Runtime) -> bool:
    return current_mode(rt.conn, rt.env)[0] is Mode.RUNNING


def _plans_on(st: RunState, output_type: str) -> bool:
    ctx = st.equipment
    return (
        ctx.active
        and ctx.plan_manufacturing
        and output_type in eg.IDEA_TYPES
        and output_type != "product_mockups"
    )


def _estimate(
    sl: Slice, cfg: GenerationConfig, visual: bool, executor: str, plans: bool = False
) -> int:
    if executor == "ideas":
        # Two parse attempts at most, then the check, then (with equipment) the plans.
        return 3 * -(-sl.count // 10) + (-(-sl.count // PLAN_BATCH) if plans else 0)
    if executor == "mockups":
        return 3 * -(-sl.count // 10) + sl.count * (2 if visual else 1)
    if executor in ("art", "collection"):
        if cfg.concept_board and not cfg.chosen_concepts:
            return board_calls(cfg.art_quality())
        if cfg.chosen_concepts:
            return chosen_calls(sl.count, cfg.art_quality(), visual)
        return art_calls(sl.count, cfg.art_quality(), visual)
    if executor == "brand":
        return sl.count * brand_calls(visual)
    if executor == "universe":
        return sl.count * universe_calls(visual)
    return 2


def art_calls(count: int, quality_mode: str, visual: bool) -> int:
    """Most calls an art slice can make: per batch of up to four, the text calls (briefs,
    or concepts + critique + art direction) and their exclusion check; per piece, the
    render, the quality review, any refinement renders, and an exclusion look at each image."""
    from idea_factory.generation.creative import modes as qm

    q = qm.get(quality_mode)
    batches = -(-count // 4)
    looks = (1 + (q.refine if q.director else 0)) if visual else 0
    # Pipeline v2 (the default, ADR 0032) adds the creative study before the concepts and
    # (ADR 0033) at most one rewrite of concepts the art director sent back; v1 makes
    # neither, so this stays an upper bound for both.
    study = 2 if q.concept_stage else 0
    # ADR 0038: the competing candidates are written and critiqued in chunks (the first
    # chunk is in reasoning_calls), weak ones get one redevelopment round (write + critique)
    # and one rewrite. Each piece gets at most one redo: a recomposition (render + review)
    # or, when it is replaced, its spare rendered and reviewed like any other piece.
    first = min(count, 4)
    planned = first + max(1, -(-first // 2))  # the pieces plus their spares, as planned
    extra = (q.candidate_calls(planned) - 2 + 3) if q.concept_stage else 0
    per_piece = q.calls_per_piece() + looks
    redo = q.redo * max(2 + (1 if visual else 0), per_piece)
    return batches * (q.reasoning_calls() + study + 1 + extra) + count * (per_piece + redo)


def board_calls(quality_mode: str) -> int:
    """Most calls a concept-board slice can make (ADR 0039): the study, the board's
    candidates written and critiqued in chunks, one redevelopment round and one rewrite,
    and their exclusion check. Nothing is rendered."""
    from idea_factory.generation.creative import engine
    from idea_factory.generation.creative import modes as qm

    q = qm.get(quality_mode)
    return q.reasoning_calls() + 2 + 1 + q.candidate_calls(engine.BOARD_CANDIDATES) + 1


def chosen_calls(count: int, quality_mode: str, visual: bool) -> int:
    """Most calls drawing concepts chosen on a board can make (ADR 0039): per batch of up
    to four, one art direction call and its exclusion check (no concepts are written or
    critiqued); per piece, the render, review, refinements, looks and one redo."""
    from idea_factory.generation.creative import modes as qm

    q = qm.get(quality_mode)
    looks = (1 + (q.refine if q.director else 0)) if visual else 0
    per_piece = q.calls_per_piece() + looks
    redo = q.redo * max(2 + (1 if visual else 0), per_piece)
    return -(-count // 4) * 2 + count * (per_piece + redo)


def universe_calls(visual: bool) -> int:
    """Most calls one universe can make: concept, exclusion check, three character sheets
    and (with image checks) a look at each."""
    return 2 + 3 + (3 if visual else 0)


def brand_calls(visual: bool) -> int:
    """Most calls one brand concept can make: concept, name screening, exclusion check,
    six renders and (with image checks) six looks."""
    return 3 + 6 + (6 if visual else 0)


PLAN_BATCH = 6


def _hold_idea(rt: Runtime, st: RunState, idea_id: UUID, title: str, detail: str) -> None:
    """An idea that needs equipment outside the selection (or excluded equipment, or that
    can't be checked in a strict run) is kept, out of the library, for a person to look at."""
    from idea_factory.generation.constraints import quarantine, record_violation

    record_violation(
        rt.conn,
        business=rt.business,
        run_id=st.run_id,
        subject=title,
        rule={"kind": "equipment", "strategy": st.equipment.strategy},
        stage="equipment",
        severity="core",
        detail=detail,
        action="quarantined",
        idea_id=idea_id,
    )
    quarantine(rt.conn, idea_id=idea_id)
    rt.conn.execute(
        "UPDATE generation_output SET state = 'quarantined' WHERE run_id = %s AND idea_id = %s",
        (st.run_id, idea_id),
    )


def plan_ideas(rt: Runtime, st: RunState, ids: list[str], sl: Slice) -> dict[str, Any]:
    """Draft a manufacturing plan for every idea (one call per batch) and check each one
    against the registry. Returns the ideas held because they break the selection."""
    ctx = st.equipment
    reg = st.registry
    assert reg is not None  # noqa: S101
    units = [u for u in ctx.units if u.key in sl.equipment] or ctx.units
    held: list[str] = []
    statuses: dict[str, int] = {}
    status = "done"
    for start in range(0, len(ids), PLAN_BATCH):
        chunk = [UUID(i) for i in ids[start : start + PLAN_BATCH]]
        rows = rt.conn.execute(
            """SELECT i.id, v.title, concat_ws(' ', v.title, v.summary, v.body->>'description'),
                      v.body->'offer'
               FROM idea i JOIN idea_version v ON v.idea_id = i.id
                 AND v.version = i.current_version WHERE i.id = ANY(%s)""",
            (chunk,),
        ).fetchall()
        items = [
            {"ref": n, "idea_id": r[0], "title": r[1], "text": r[2], "offer": r[3]}
            for n, r in enumerate(rows)
        ]
        parsed: dict[int, dict[str, Any]] = {}
        op = None
        if rt.calls_used + 1 > st.cfg.max_external_calls:
            status = "call_limit"
        else:
            key, wf = _key(rt, "run-plan")
            out = _start(
                eg.draft_plans,
                {
                    "environment": rt.env,
                    "backend": rt.reasoning.backend,
                    "model": rt.reasoning.model,
                    "effort": rt.reasoning.effort,
                    "category": "subscription_usage",
                    "idempotency_key": key,
                    "prompt": eg.plan_prompt(reg, ctx, units, items),
                },
                wf,
            )
            rt.calls_used += 1
            if out.get("status") == "succeeded":
                parsed = eg.parse_plans(out.get("structured"))
                op = out.get("operation_id")
            else:
                status = f"plans_{out.get('status')}"
        for it in items:
            p = parsed.get(it["ref"])
            if p is None:
                statuses["no_plan"] = statuses.get("no_plan", 0) + 1
                if ctx.strict:
                    # Fail closed: a strict run can't claim what it couldn't check.
                    _hold_idea(rt, st, it["idea_id"], it["title"],
                               "no manufacturing plan could be drafted, so the strict "
                               "equipment selection could not be checked")  # fmt: skip
                    held.append(str(it["idea_id"]))
                continue
            # Every machine the offer names is checked too, so no product it sells can
            # rely on equipment outside the selection.
            p = eg.with_offer_equipment(reg, p, it.get("offer"))
            check = eq.check_plan(reg, ctx, p)
            eq.store_plan(
                rt.conn, rt.business, reg, idea_id=it["idea_id"], plan=p, check=check,
                strategy=ctx.strategy, run_id=st.run_id, by=f"run {st.run_id}",
                operation_id=UUID(str(op)) if op else None,
            )  # fmt: skip
            statuses[check["status"]] = statuses.get(check["status"], 0) + 1
            kinds = {f["kind"] for f in check["findings"]}
            breaks = bool(kinds & {"excluded_equipment", "outside_restriction"}) or (
                ctx.strict
                and (
                    check["status"] in ("outside_selection", "incompatible", "unsafe")
                    or "unknown_equipment" in kinds
                )
            )
            if breaks:
                why = "; ".join(
                    f["message"]
                    for f in check["findings"]
                    if f["level"] in ("outside_selection", "incompatible", "unsafe")
                    or f["kind"]
                    in ("unknown_equipment", "excluded_equipment", "outside_restriction")
                )
                _hold_idea(rt, st, it["idea_id"], it["title"], why[:600] or check["status"])
                held.append(str(it["idea_id"]))
        if status != "done":
            rest = [UUID(i) for i in ids[start + PLAN_BATCH :]]
            if ctx.strict and rest:
                # Fail closed for the ideas planning never reached as well.
                for r in rt.conn.execute(
                    """SELECT i.id, v.title FROM idea i JOIN idea_version v
                         ON v.idea_id = i.id AND v.version = i.current_version
                       WHERE i.id = ANY(%s)""",
                    (rest,),
                ).fetchall():
                    statuses["no_plan"] = statuses.get("no_plan", 0) + 1
                    _hold_idea(rt, st, r[0], r[1],
                               "manufacturing planning stopped before this idea was "
                               "checked, so the strict equipment selection could not be "
                               "checked")  # fmt: skip
                    held.append(str(r[0]))
            break
    return {"held": held, "statuses": statuses, "status": status}


def equipment_strategy(st: RunState, sl: Slice, how: str) -> str:
    """Business opportunities generated for selected equipment become sellable business
    lines on that equipment (buyers, designs, items and the machine for each), instead of
    open-ended business models. Exploring future or experimental equipment keeps the
    open strategy."""
    ctx = st.equipment
    if (
        sl.output_type == "business_opportunities"
        and ctx.active
        and ctx.units
        and ctx.strategy not in ("future", "unrestricted")
    ):
        return "equipment_business"
    return how


def run_ideas(
    rt: Runtime, st: RunState, sl: Slice, direction: str, strategy: str, lane: str
) -> dict[str, Any]:
    from idea_factory.generation.strategies import DEFAULT_ROTATION
    from idea_factory.generation.workflow import raw_discovery
    from idea_factory.knowledge.structure import overused
    from idea_factory.knowledge.themes import active_theme_names

    made: list[str] = []
    excluded = 0
    remaining = sl.count
    n = 0
    status = "done"
    plan_statuses: dict[str, int] = {}
    plans = _plans_on(st, sl.output_type)
    while remaining > 0:
        count = min(10, remaining)
        room = st.cfg.max_external_calls - rt.calls_used
        # Up to two parse attempts, then the exclusion check: never start a batch that could
        # pass the run's call limit; with room for only one attempt, allow only one.
        if plans:
            room -= -(-count // PLAN_BATCH)  # keep room for the manufacturing plans
        if room < 2:
            status = "call_limit"
            break
        attempts = 2 if room >= 3 else 1
        remaining -= count
        strat = DEFAULT_ROTATION[n % len(DEFAULT_ROTATION)] if strategy == "rotate" else strategy
        n += 1
        key, wf = _key(rt, "run-ideas")
        req = {
            "business_id": str(rt.business),
            "environment": rt.env,
            "lane": lane,
            "count": count,
            "business_profile": rt.business_profile,
            "backend": rt.reasoning.backend,
            "model": rt.reasoning.model,
            "effort": rt.reasoning.effort,
            "category": "subscription_usage",
            "budget_ids": [],
            "estimate_usd": "0",
            "idempotency_key": key,
            "focus": direction,
            "avoid_titles": [],
            "existing_themes": active_theme_names(rt.conn, rt.business),
            "embedder": active_model(rt.conn, rt.env),
            "strategy": strat,
            "overused_structures": overused(rt.conn, rt.business),
            "max_parse_attempts": attempts,
            "offer": strat == "equipment_business",
        }
        result = _start(raw_discovery, req, wf)
        rt.calls_used += len(result.get("attempts", []))
        if result["status"] != "stored":
            status = str(result["status"])
            break
        ids = [
            r[0]
            for r in rt.conn.execute(
                """SELECT DISTINCT v.idea_id FROM idea_version v
               JOIN external_operation o ON o.id = v.operation_id
               JOIN idea i ON i.id = v.idea_id
               WHERE o.idempotency_key LIKE %s AND i.status = 'active'""",
                (key + "/%",),
            )
        ]
        out = screen_ideas(rt, st, ids, sl.output_type)
        if out.get("status") and out["status"] != "done":
            status = out["status"]
            break
        kept = out["kept"]
        if _plans_on(st, sl.output_type) and kept:
            planned = plan_ideas(rt, st, kept, sl)
            for k, v in planned["statuses"].items():
                plan_statuses[k] = plan_statuses.get(k, 0) + v
            kept = [i for i in kept if i not in planned["held"]]
            excluded += len(planned["held"])
            if planned["status"] != "done":
                made += kept
                status = planned["status"]
                break
        made += kept
        excluded += out["excluded"]
    return {"made": made, "excluded": excluded, "status": status, "plans": plan_statuses}


def screen_ideas(rt: Runtime, st: RunState, ids: list[UUID], output_type: str) -> dict[str, Any]:
    from idea_factory.generation.constraints import evaluate_outputs

    rows = rt.conn.execute(
        """SELECT i.id, v.title, concat_ws(' ', v.title, v.summary, v.body::text)
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE i.id = ANY(%s)""",
        (ids,),
    ).fetchall()
    items = [
        {"ref": n, "title": r[1], "text": r[2][:1500], "idea_id": r[0]} for n, r in enumerate(rows)
    ]
    if not items:
        return {"kept": [], "excluded": 0, "status": "done"}
    hits = sc.keyword_screen(rt.conn, st.run_id, items)
    prompt = sc.eval_prompt(rt.conn, st.run_id, items, st.cfg.auto_categorize)
    structured = None
    if prompt:
        key, wf = _key(rt, "run-screen")
        ev = _start(
            evaluate_outputs,
            {
                "environment": rt.env,
                "backend": rt.reasoning.backend,
                "model": rt.reasoning.model,
                "effort": rt.reasoning.effort,
                "category": "subscription_usage",
                "idempotency_key": key,
                "prompt": prompt,
            },
            wf,
        )
        rt.calls_used += 1
        if ev.get("status") != "succeeded":
            # Fail closed: unchecked ideas are held, not released into the library.
            for it in items:
                sc.link_output(
                    rt.conn,
                    st.run_id,
                    kind="idea",
                    item_id=it["idea_id"],
                    output_type=output_type,
                    novelty="new_concept",
                    areas=[],
                    blocked=True,
                    categorize=False,
                )
            return {"kept": [], "excluded": len(items), "status": f"evaluation_{ev.get('status')}"}
        structured = ev.get("structured")
    verdicts = sc.apply_verdicts(rt.conn, st.run_id, items, hits, structured, action="quarantined")
    kept: list[str] = []
    excluded = 0
    for it in items:
        v = verdicts[it["ref"]]
        sc.link_output(
            rt.conn,
            st.run_id,
            kind="idea",
            item_id=it["idea_id"],
            output_type=output_type,
            novelty=_novelty(st.cfg, output_type),
            areas=v["areas"],
            blocked=v["blocked"],
            source_ids=st.summary.get("refs", {}).get("source_ids"),
            source_member_ids=st.summary.get("refs", {}).get("source_member_ids"),
            categorize=st.cfg.auto_categorize,
            extra_project=st.workspace_id,
        )
        if v["blocked"]:
            excluded += 1
        else:
            kept.append(str(it["idea_id"]))
    return {"kept": kept, "excluded": excluded, "status": "done"}


def _novelty(cfg: GenerationConfig, output_type: str) -> str:
    if output_type == "collections":
        return "collection_piece"
    return cfg.novelty


def run_art(
    rt: Runtime,
    st: RunState,
    sl: Slice,
    direction: str,
    mode: str,
    refs: dict[str, Any],
    visual: bool,
    *,
    attempt: int = 0,
) -> dict[str, Any]:
    from idea_factory.generation.art import art_generation
    from idea_factory.knowledge.artwork import overused_styles

    assert rt.image is not None  # noqa: S101
    made: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    status = "done"
    remaining = sl.count
    batch = 0
    # A concept board (ADR 0039) is one batch of candidates whatever the quantity; chosen
    # concepts are drawn in order, a batch at a time.
    board = st.cfg.concept_board and not st.cfg.chosen_concepts
    if board:
        remaining = 1
    chosen = [str(x) for x in st.cfg.chosen_concepts]
    if chosen:
        # On a resume, the concepts already drawn (linked to their artwork) are done.
        done = {
            str(r[0])
            for r in rt.conn.execute(
                "SELECT id FROM creative_concept WHERE id = ANY(%s) AND artwork_id IS NOT NULL",
                ([UUID(x) for x in chosen],),
            )
        }
        chosen = [x for x in chosen if x not in done]
        if not chosen:
            st.summary["chosen_already_drawn"] = True
            return {"made": [], "excluded": [], "status": "done"}
        # Every chosen concept is drawn in this one slice (_collapse_chosen), in the mode
        # its board was written for, never redistributed by area.
        remaining = min(sl.count, len(chosen))
        row = rt.conn.execute(
            """SELECT b.request->>'mode' FROM creative_concept c
               JOIN creative_board b ON b.id = c.board_id WHERE c.id = %s""",
            (UUID(chosen[0]),),
        ).fetchone()
        if row and row[0]:
            mode = str(row[0])
    drawn = 0

    def cost(n: int) -> int:
        if chosen:
            return chosen_calls(n, st.cfg.art_quality(), visual)
        return art_calls(n, st.cfg.art_quality(), visual)

    while remaining > 0:
        # The largest batch (up to four) whose worst case fits the run's call limit; the
        # rest waits for the next resume (ADR 0038 batches can make more calls per piece).
        room = st.cfg.max_external_calls - rt.calls_used
        count = min(4, remaining)
        if board:
            # One batch of candidates, no renders: its own (smaller) worst case.
            if board_calls(st.cfg.art_quality()) > room:
                status = "call_limit"
                break
        elif cost(count) > room:
            # A collection's pieces are planned together, so it is never split.
            count = 0 if sl.output_type == "collections" else count
        while not board and count > 0 and cost(count) > room:
            count -= 1
        if count == 0:
            status = "call_limit"
            break
        remaining -= count
        key, wf = _key(rt, "run-art")
        recent = [
            r[0]
            for r in rt.conn.execute(
                "SELECT title FROM artwork WHERE business_id = %s "
                "ORDER BY created_at DESC LIMIT 30",
                (rt.business,),
            )
        ]
        ctx = {
            "output_type": sl.output_type,
            "novelty": _novelty(st.cfg, sl.output_type),
            "source_member_ids": refs["source_member_ids"],
            "source_ids": refs["source_ids"],
            "categorize": st.cfg.auto_categorize,
            "visual_check": visual,
            "reference_images": refs["image_refs"],
            "inherited_ip": refs["inherited_ip"],
            "aspect": st.cfg.aspect,
            # Only collection slices join the run's collection; other pieces keep their
            # project or brand workspace destination.
            "extra_project": str(
                (st.collection_id if sl.output_type == "collections" else None)
                or st.workspace_id
                or ""
            )
            or None,
            "eval_backend": rt.reasoning.backend,
            "eval_model": rt.reasoning.model,
        }
        if board:
            ctx["board"] = True
        if chosen:
            ctx["chosen_concepts"] = chosen[drawn : drawn + count]
            drawn += count
        if st.cfg.novelty in ("variation", "combination") and refs["parent_artwork_id"]:
            ctx["parent_artwork_id"] = refs["parent_artwork_id"]
            ctx["relation"] = st.cfg.novelty
        elif st.cfg.source is not None and st.cfg.source.kind == "artwork":
            # Developed from one artwork (e.g. into a brand): it is the new piece's parent.
            ctx["parent_artwork_id"] = str(st.cfg.source.id)
            ctx["relation"] = "derived"
        req = {
            "business_id": str(rt.business),
            "environment": rt.env,
            "mode": mode,
            "count": count,
            "reasoning_backend": rt.reasoning.backend,
            "reasoning_model": rt.reasoning.model,
            "reasoning_effort": rt.reasoning.effort,
            "image_backend": rt.image.backend,
            "category": "subscription_usage",
            "idempotency_key": key,
            "asset_root": str(rt.asset_root),
            "avoid_styles": overused_styles(rt.conn, rt.business),
            "recent_titles": recent,
            "extra_direction": direction,
            "run_id": str(st.run_id),
            "run_ctx": ctx,
            "brand_id": str(st.brand_id) if st.brand_id and st.cfg.add_to_brand else None,
            # A board and its draw go through the concept stage, which a universe brief
            # skips: a board run never draws before the person chooses (ADR 0039).
            "universe_id": refs["universe_id"]
            if mode != "fan_art" and not (board or chosen)
            else None,
            "quality_mode": st.cfg.art_quality(),
            "output_type": sl.output_type,
            "areas": sl.areas,
            "taste_of": _taste_of(st),
            **_art_engine(rt, st),
        }
        result = _start(art_generation, req, wf)
        batch += 1
        # The workflow counts every call it made (text, renders, checks, reviews, fixes).
        rt.calls_used += int(
            result.get(
                "calls",  # older results: briefs + check, then one per render attempt
                2 + len(result.get("artworks", [])) + len(result.get("not_rendered", [])),
            )
        )
        if result.get("concepts"):
            st.summary.setdefault("concepts", []).append(result["concepts"])
        if result.get("board_id"):
            st.summary["board_id"] = result["board_id"]
            status = "board_ready"
            break
        for a in result.get("artworks", []):
            if a.get("replaced"):
                continue  # kept in the library, replaced by a spare (ADR 0038)
            (excluded if a.get("state") == "quarantined" else made).append(a)
        excluded += [
            {"title": e["title"], "stage": "brief"} for e in result.get("excluded_briefs", [])
        ]
        if result["status"] != "done":
            status = str(result["status"])
            if result["status"] != "no_artwork":
                break
    return {"made": made, "excluded": excluded, "status": status}


def _art_engine(rt: Runtime, st: RunState) -> dict[str, Any]:
    """Which creative pipeline draws and judges this run's art (ADR 0032): the engine and
    critic settings of this environment, and any knowledge entries the run pins or keeps
    out (Advanced art direction)."""
    from idea_factory.generation.creative import settings as cset

    critic, critic_model = cset.critic(rt.conn, rt.env)
    knowledge = st.cfg.art_knowledge
    return {
        # Concept boards and drawing chosen concepts exist only in pipeline v2 (ADR 0039):
        # "show me concepts first" must never fall back to drawing at once.
        "engine": "v2"
        if st.cfg.concept_board or st.cfg.chosen_concepts
        else cset.engine_version(rt.conn, rt.env),
        "critic_backend": critic,
        "critic_model": critic_model,
        "art_knowledge": {"pin": list(knowledge.pin), "avoid": list(knowledge.avoid)}
        if knowledge
        else {},
        # Art direction settings (ADR 0033); empty = the mode's defaults.
        "art_direction": st.cfg.art_direction.model_dump(mode="json")
        if st.cfg.art_direction
        else {},
    }


def _taste_of(st: RunState) -> dict[str, str]:
    """Whose Creative DNA steers this run's concepts (none when switched off)."""
    if not st.cfg.use_taste:
        return {}
    out: dict[str, str] = {}
    if st.origin != "autonomous" and st.requested_by:
        out["actor"] = st.requested_by
    if st.brand_id:
        out["brand_id"] = str(st.brand_id)
    if st.project_id:
        out["project_id"] = str(st.project_id)
    if st.cfg.direction_id:
        # Feedback given for the saved creative direction steers its runs (ADR 0033).
        out["direction_id"] = str(st.cfg.direction_id)
    return out


def _project_week_room(rt: Runtime, st: RunState) -> int | None:
    """For autonomous project runs: what is left of the project's weekly allowance, counted
    the way `run-due` counts it (every output, quarantined ones too). None otherwise."""
    if st.origin != "autonomous" or st.project_id is None:
        return None
    row = rt.conn.execute(
        """SELECT coalesce((c.autonomy->>'weekly_limit')::int, 6),
                  (SELECT count(*) FROM generation_output o
                     JOIN generation_run r ON r.id = o.run_id
                   WHERE r.project_id = c.id AND r.origin = 'autonomous'
                     AND o.created_at > now() - interval '7 days')
           FROM collection c WHERE c.id = %s""",
        (st.project_id,),
    ).fetchone()
    return max(0, int(row[0]) - int(row[1])) if row else 0


def ensure_collection(rt: Runtime, st: RunState) -> UUID:
    if st.collection_id is None:
        base = st.cfg.collection_name.strip()
        if not base:
            owner = None
            if st.brand_id:
                owner = rt.conn.execute(
                    "SELECT name FROM brand WHERE id = %s", (st.brand_id,)
                ).fetchone()
            elif st.project_id:
                owner = rt.conn.execute(
                    "SELECT name FROM collection WHERE id = %s", (st.project_id,)
                ).fetchone()
            base = f"{owner[0] if owner else 'New'} collection {datetime.now(UTC):%Y-%m-%d}"
        st.collection_id = pj.create_project(
            rt.conn,
            rt.business,
            name=base,
            by=f"run {st.run_id}",
            kind="collection",
            description=f"Coordinated collection made by run {st.run_id}.",
            intake="auto",
            brand_id=st.brand_id,
            parent_id=st.workspace_id or st.project_id,
        )
        st.summary["collection_id"] = str(st.collection_id)
    return st.collection_id


def run_brand(
    rt: Runtime, st: RunState, count: int, direction: str, refs: dict[str, Any], visual: bool
) -> dict[str, Any]:
    from idea_factory.generation.brand import brand_incubation

    assert rt.image is not None  # noqa: S101
    opts = st.cfg.brand_options.model_dump() if st.cfg.brand_options else {}
    source: dict[str, Any] = {}
    src = st.cfg.source
    if src is not None:
        title_row = rt.conn.execute(
            "SELECT title FROM artwork WHERE id = %s"
            if src.kind == "artwork"
            else "SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id "
            "AND v.version = i.current_version WHERE i.id = %s",
            (src.id,),
        ).fetchone()
        source = {
            "kind": src.kind,
            "id": str(src.id),
            "title": title_row[0] if title_row else "",
            "options": opts,
            "profile": json.dumps(refs["profile"] or {})[:3000],
            "inherited_ip": refs["inherited_ip"],
        }
        if src.kind == "artwork" and refs["image_refs"]:
            source["image_path"] = refs["image_refs"][0]["path"]
    elif st.project_id is not None:
        name = rt.conn.execute(
            "SELECT name FROM collection WHERE id = %s", (st.project_id,)
        ).fetchone()
        source = {
            "kind": "project",
            "id": str(st.project_id),
            "title": name[0] if name else "",
            "options": opts,
            "profile": json.dumps(refs["profile"] or {})[:3000],
            "inherited_ip": refs["inherited_ip"],
        }
        if refs["image_refs"]:
            source["image_path"] = refs["image_refs"][0]["path"]
    brands: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    status = "done"
    names: list[str] = []
    for _ in range(count):
        if rt.calls_used + brand_calls(visual) > st.cfg.max_external_calls:
            status = "call_limit"
            break
        key, wf = _key(rt, "run-brand")
        existing = [
            r[0]
            for r in rt.conn.execute(
                "SELECT name FROM brand WHERE business_id = %s", (rt.business,)
            )
        ]
        req = {
            "business_id": str(rt.business),
            "environment": rt.env,
            "reasoning_backend": rt.reasoning.backend,
            "reasoning_model": rt.reasoning.model,
            "reasoning_effort": rt.reasoning.effort,
            "image_backend": rt.image.backend,
            "category": "subscription_usage",
            "idempotency_key": key,
            "asset_root": str(rt.asset_root),
            "direction": direction,
            "existing_brands": tuple(existing),
            "source": {**source, "variant_of": names} if source else {},
            "run_id": str(st.run_id),
            "created_by": f"run {st.run_id}",
            "screen": {
                "visual": visual,
                "eval_backend": rt.reasoning.backend,
                "eval_model": rt.reasoning.model,
            },
            "inherited_ip": refs["inherited_ip"],
        }
        result = _start(brand_incubation, req, wf)
        rt.calls_used += int(result.get("calls", brand_calls(visual)))
        held = str(result.get("status", ""))
        if result.get("brand_id") and (held == "excluded" or held.startswith("evaluation_")):
            # The concept broke an exclusion, or could not be checked: kept (nothing is
            # deleted) but held out of the workspace and the run's results.
            bid = UUID(result["brand_id"])
            sc.link_output(
                rt.conn,
                st.run_id,
                kind="brand",
                item_id=bid,
                output_type="brand_identities",
                novelty="new_concept",
                areas=[],
                blocked=True,
                source_ids=refs["source_ids"],
                categorize=False,
            )
            excluded.append({"brand_id": str(bid), "name": result.get("name"), "why": held})
            if held != "excluded":
                status = held
                break
            continue
        if result.get("brand_id") and result.get("status") not in ("done", "partial"):
            # A concept without usable images is not a finished visual brand: not counted,
            # so a restart tries again. The concept itself stays on record.
            st.summary.setdefault("unfinished_brands", []).append(
                {"brand_id": result["brand_id"], "name": result.get("name"), "why": held}
            )
        elif result.get("brand_id"):
            bid = UUID(result["brand_id"])
            names.append(result.get("name", ""))
            sc.link_output(
                rt.conn,
                st.run_id,
                kind="brand",
                item_id=bid,
                output_type="brand_identities",
                novelty="new_concept",
                areas=[],
                blocked=False,
                source_ids=refs["source_ids"],
                source_member_ids=refs["source_member_ids"],
                categorize=False,
            )
            ws = brand_workspace(rt, st, bid, result)
            brands.append(
                {
                    "brand_id": str(bid),
                    "name": result.get("name"),
                    "workspace_id": str(ws),
                    "status": result["status"],
                }
            )
            if st.brand_id is None:
                st.brand_id, st.workspace_id = bid, ws
        if result["status"] not in ("done", "partial"):
            status = str(result["status"])
            break
    return {"made": brands, "excluded": excluded, "status": status}


def brand_workspace(rt: Runtime, st: RunState, brand_id: UUID, result: dict[str, Any]) -> UUID:
    """The brand's own creative workspace: a project tied to the brand, holding its source
    (as primary reference), logos, products and everything generated for it later."""
    row = rt.conn.execute(
        "SELECT id FROM collection WHERE brand_id = %s AND kind = 'project' LIMIT 1", (brand_id,)
    ).fetchone()
    if row:
        return UUID(str(row[0]))
    ws = pj.create_project(
        rt.conn,
        rt.business,
        name=f"{result.get('name') or 'Brand'} workspace",
        by=f"run {st.run_id}",
        kind="project",
        intake="auto",
        brand_id=brand_id,
        description="Brand creative workspace: everything made for this brand.",
        folder="Brands",
    )
    src = st.cfg.source
    if src is not None:
        pj.add_members(
            rt.conn,
            rt.business,
            ws,
            [(src.kind, src.id)],
            by=f"run {st.run_id}",
            role="primary",
            strength=0.9,
        )
    items = [
        ("artwork", UUID(a["id"])) for a in result.get("logos", []) + result.get("products", [])
    ]
    if items:
        pj.add_members(
            rt.conn, rt.business, ws, items, by=f"run {st.run_id}", role="style", strength=0.6
        )
    pj.add_members(
        rt.conn,
        rt.business,
        ws,
        [("brand", brand_id)],
        by=f"run {st.run_id}",
        role="primary",
        strength=0.8,
    )
    return ws


def run_universe(
    rt: Runtime, st: RunState, count: int, direction: str, refs: dict[str, Any], visual: bool
) -> dict[str, Any]:
    made: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    status = "done"
    for _ in range(count):
        if rt.calls_used + universe_calls(visual) > st.cfg.max_external_calls:
            status = "call_limit"
            break
        res = _one_universe(rt, st, direction, refs, visual)
        made += res["made"]
        excluded += res["excluded"]
        status = res["status"]
        if status == "excluded":
            status = "done"
            continue
        if status not in ("done", "partial"):
            break
    return {"made": made, "excluded": excluded, "status": status}


def _one_universe(
    rt: Runtime, st: RunState, direction: str, refs: dict[str, Any], visual: bool
) -> dict[str, Any]:
    from idea_factory.generation.universe import universe_creation

    assert rt.image is not None  # noqa: S101
    key, wf = _key(rt, "run-universe")
    extra = ""
    if refs["universe_id"]:
        row = rt.conn.execute(
            "SELECT name, logline FROM universe WHERE id = %s", (UUID(refs["universe_id"]),)
        ).fetchone()
        if row:
            extra = (
                f"Expand the existing world {row[0]} ({row[1]}): a neighbouring region, "
                "faction or era of the same world, with new characters who belong to it."
            )
    existing = tuple(
        r[0]
        for r in rt.conn.execute("SELECT name FROM universe WHERE business_id = %s", (rt.business,))
    )
    req = {
        "business_id": str(rt.business),
        "environment": rt.env,
        "reasoning_backend": rt.reasoning.backend,
        "reasoning_model": rt.reasoning.model,
        "reasoning_effort": rt.reasoning.effort,
        "image_backend": rt.image.backend,
        "category": "subscription_usage",
        "idempotency_key": key,
        "asset_root": str(rt.asset_root),
        "characters": 3,
        "direction": (extra + "\n" + direction).strip(),
        "existing": existing,
        "created_by": f"run {st.run_id}",
        "run_id": str(st.run_id),
        "screen": {
            "visual": visual,
            "eval_backend": rt.reasoning.backend,
            "eval_model": rt.reasoning.model,
        },
    }
    result = _start(universe_creation, req, wf)
    rt.calls_used += int(result.get("calls", universe_calls(visual)))
    made = []
    held = str(result.get("status", ""))
    if result.get("universe_id") and (held == "excluded" or held.startswith("evaluation_")):
        # The world broke an exclusion or could not be checked: kept, but held out of the
        # library and of later generation until a person releases it.
        uid = UUID(result["universe_id"])
        rt.conn.execute("UPDATE universe SET status = 'quarantined' WHERE id = %s", (uid,))
        sc.link_output(
            rt.conn,
            st.run_id,
            kind="universe",
            item_id=uid,
            output_type="universes",
            novelty="new_concept",
            areas=[],
            blocked=True,
            source_ids=refs["source_ids"],
            categorize=False,
        )
        return {"made": [], "excluded": [{"universe_id": str(uid), "why": held}], "status": held}
    if result.get("universe_id") and result.get("status") not in ("done", "partial"):
        # A world without any character sheet is not finished: not counted, so a restart
        # tries again. The world itself stays on record.
        st.summary.setdefault("unfinished_universes", []).append(
            {"universe_id": result["universe_id"], "why": result.get("status")}
        )
    elif result.get("universe_id"):
        uid = UUID(result["universe_id"])
        sc.link_output(
            rt.conn,
            st.run_id,
            kind="universe",
            item_id=uid,
            output_type="universes",
            novelty="new_concept",
            areas=[],
            blocked=False,
            source_ids=refs["source_ids"],
            categorize=False,
        )
        made.append({"universe_id": str(uid)})
    return {"made": made, "excluded": [], "status": result.get("status", "failed")}


def run_mockups(
    rt: Runtime, st: RunState, sl: Slice, direction: str, visual: bool
) -> dict[str, Any]:
    from idea_factory.generation.constraints import visual_check
    from idea_factory.generation.visuals import visual_concept

    assert rt.image is not None  # noqa: S101
    # The ideas behind the mockups are recorded as their own output type, so a restarted
    # run counts only rendered mockups and reuses ideas that have no mockup yet.
    pending = [
        str(r[0])
        for r in rt.conn.execute(
            """SELECT o.idea_id FROM generation_output o
               WHERE o.run_id = %s AND o.output_type = 'mockup_ideas'
                 AND o.state <> 'quarantined'
                 -- only this slice's own unfinished ideas (its area and direction)
                 AND o.slice_no IS NOT DISTINCT FROM
                     (SELECT current_slice FROM generation_run WHERE id = o.run_id)
                 AND NOT EXISTS (SELECT 1 FROM generation_output m
                                 WHERE m.run_id = o.run_id
                                   AND m.output_type = 'product_mockups'
                                   AND m.source_ids ? o.idea_id::text)
               ORDER BY o.created_at""",
            (st.run_id,),
        )
    ]
    need = sl.count - len(pending)
    ideas: dict[str, Any] = {"made": [], "excluded": 0, "status": "done"}
    if need > 0:
        ideas = run_ideas(
            rt,
            st,
            Slice("mockup_ideas", need, sl.areas, sl.combine, sl.discovery),
            direction,
            "signature_product",
            "established",
        )
    made = []
    excluded = int(ideas["excluded"])  # ideas held by the checks, then held mockups
    for idea_id in (pending + list(ideas["made"]))[: sl.count]:
        key, wf = _key(rt, "run-mockup")
        result = _start(
            visual_concept,
            {
                "business_id": str(rt.business),
                "environment": rt.env,
                "backend": rt.image.backend,
                "category": "subscription_usage",
                "idempotency_key": key,
                "asset_root": str(rt.asset_root),
                "idea_id": idea_id,
                "kind": "mockup",
                "style": "",
            },
            wf,
        )
        rt.calls_used += 1
        if result.get("status") == "stored" and result.get("assets"):
            asset_id = str(result["assets"][-1])
            held = False
            if visual:
                vin = sc.asset_check_inputs(rt.conn, st.run_id, UUID(asset_id), str(rt.asset_root))
                if not vin["skip"]:
                    ckey, cwf = _key(rt, "run-mockup-look")
                    check = _start(
                        visual_check,
                        {
                            "environment": rt.env,
                            "backend": rt.image.backend,
                            "category": "subscription_usage",
                            "idempotency_key": ckey,
                            "prompt": vin["prompt"],
                            "image_path": vin["path"],
                        },
                        cwf,
                    )
                    rt.calls_used += 1
                    held = sc.apply_asset_check(
                        rt.conn, st.run_id, f"mockup for idea {idea_id}", check, UUID(asset_id)
                    )
            sc.link_output(
                rt.conn,
                st.run_id,
                kind="asset",
                item_id=UUID(asset_id),
                output_type="product_mockups",
                novelty="new_concept",
                areas=[],
                blocked=held,
                source_ids=[idea_id],
                categorize=False,
            )
            if held:
                excluded += 1
            else:
                made.append({"idea_id": idea_id, "asset_id": asset_id})
        elif result.get("status") != "stored":
            return {"made": made, "excluded": excluded, "status": str(result.get("status"))}
    return {"made": made, "excluded": excluded, "status": ideas["status"]}


# The run --------------------------------------------------------------------------------


def _visual(cfg: GenerationConfig, rt: Runtime, strict: bool) -> bool:
    if rt.image is None or cfg.visual_check == "off":
        return False
    return cfg.visual_check == "on" or strict


def execute(rt: Runtime, run_id: UUID) -> dict[str, Any]:
    row = rt.conn.execute(
        """SELECT config, project_id, action, status, business_id, origin, calls_used,
                  requested_by
           FROM generation_run WHERE id = %s""",
        (run_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no run {run_id}")
    if row[3] not in ("queued", "partial", "stopped"):
        return {"status": row[3], "detail": "run is not waiting to start"}
    cfg = GenerationConfig.model_validate(row[0])
    st = RunState(run_id, cfg, row[1], row[2], origin=str(row[5]), requested_by=str(row[7] or ""))
    # Each run has its own call limit, even when one process runs several; a resumed run
    # keeps what it already spent.
    rt.calls_used = int(row[6] or 0)
    if cfg.brand_id is not None:
        st.brand_id = cfg.brand_id
        ws = rt.conn.execute(
            "SELECT id FROM collection WHERE brand_id = %s AND kind = 'project' LIMIT 1",
            (cfg.brand_id,),
        ).fetchone()
        st.workspace_id = UUID(str(ws[0])) if ws else None
    rt.conn.execute(
        """UPDATE generation_run SET status = 'running', started_at = now(),
               heartbeat_at = now(), failure_reason = NULL WHERE id = %s""",
        (run_id,),
    )
    try:
        # The heartbeat tells the app this run's worker is alive (see run_health).
        with Heartbeat(rt.conn, run_id):
            _execute(rt, st)
    except Exception as exc:
        st.summary["error"] = (str(exc) or type(exc).__name__)[:500]
        _finish(rt, st, "failed")
        raise
    return st.summary


def _check_unchecked(rt: Runtime, st: RunState, slices: list[Slice]) -> None:
    """A run stopped while its manufacturing plans were being drafted has kept ideas that
    were never checked. Before a restart counts them as made, check them (a strict run
    holds what fails), so a resumed run never skips the equipment checks."""
    for sl in slices:
        if not _plans_on(st, sl.output_type):
            continue
        ids = [
            str(r[0])
            for r in rt.conn.execute(
                """SELECT o.idea_id FROM generation_output o
                   WHERE o.run_id = %s AND o.output_type = %s AND o.idea_id IS NOT NULL
                     AND o.slice_no IS NOT DISTINCT FROM %s
                     AND o.state IN ('accepted', 'pending_review')
                     AND NOT EXISTS (SELECT 1 FROM manufacturing_plan p
                                     WHERE p.run_id = o.run_id AND p.idea_id = o.idea_id)
                   ORDER BY o.created_at""",
                (st.run_id, sl.output_type, sl.no),
            )
        ]
        if ids:
            out = plan_ideas(rt, st, ids, sl)
            st.summary.setdefault("rechecked_on_resume", 0)
            st.summary["rechecked_on_resume"] += len(ids)
            if out["status"] != "done":
                return


def _review_unreviewed(rt: Runtime, st: RunState) -> None:
    """A run stopped between a render and its quality review has kept the original but
    owes the review. Before a restart counts the piece as made, review it (no re-render)."""
    from idea_factory.generation.art import finish_reviews
    from idea_factory.generation.creative import modes as qm

    if not qm.get(st.cfg.art_quality()).director or rt.image is None:
        return
    ids = [
        str(r[0])
        for r in rt.conn.execute(
            """SELECT o.artwork_id FROM generation_output o JOIN artwork w ON w.id = o.artwork_id
               WHERE o.run_id = %s AND o.state IN ('accepted', 'pending_review')
                 AND w.relation_to_parent IS DISTINCT FROM 'revision'
                 AND NOT EXISTS (SELECT 1 FROM artwork_evaluation e
                                 WHERE e.artwork_id = o.artwork_id AND e.kind = 'visual_quality')
               ORDER BY o.created_at""",
            (st.run_id,),
        )
    ]
    # Within the run's call budget; what does not fit waits for the next resume.
    room = st.cfg.max_external_calls - rt.calls_used
    if room < len(ids):
        st.summary["reviews_owed"] = len(ids) - max(0, room)
        ids = ids[: max(0, room)]
    if not ids:
        return
    key, wf = _key(rt, "run-review")
    req = {
        "business_id": str(rt.business),
        "environment": rt.env,
        "mode": "open_exploration",
        "count": len(ids),
        "reasoning_backend": rt.reasoning.backend,
        "reasoning_model": rt.reasoning.model,
        "image_backend": rt.image.backend,
        "category": "subscription_usage",
        "idempotency_key": key,
        "asset_root": str(rt.asset_root),
        "brand_id": str(st.brand_id) if st.brand_id else None,
        "run_id": str(st.run_id),
        **_art_engine(rt, st),
    }
    with SetWorkflowID(wf):
        out: dict[str, Any] = DBOS.start_workflow(finish_reviews, req, ids).get_result()
    rt.calls_used += int(out.get("calls", 0))
    st.summary["reviewed_on_resume"] = len(out.get("reviewed", []))


def _remaining(rt: Runtime, st: RunState, slices: list[Slice]) -> list[Slice]:
    """A restarted run (partial or stopped) only makes what is still missing: what each
    slice already made and kept counts against that slice, and a brand it made is reused.
    Outputs from before slices were recorded (no slice number) count by output type."""
    rows = rt.conn.execute(
        """SELECT slice_no, output_type, count(*) FROM generation_output WHERE run_id = %s
             AND state IN ('accepted', 'pending_review')
             AND NOT EXISTS (SELECT 1 FROM artwork w WHERE w.id = generation_output.artwork_id
                               AND (w.relation_to_parent = 'revision'
                                    OR w.brief ? 'replaced_by'))
             GROUP BY slice_no, output_type""",
        (st.run_id,),
    ).fetchall()
    if not rows:
        return slices
    by_slice: dict[tuple[int, str], int] = {}
    loose: dict[str, int] = {}
    resumed: dict[str, int] = {}
    for slice_no, output_type, n in rows:
        resumed[str(output_type)] = resumed.get(str(output_type), 0) + int(n)
        if slice_no is None:
            loose[str(output_type)] = loose.get(str(output_type), 0) + int(n)
        else:
            by_slice[(int(slice_no), str(output_type))] = int(n)
    st.summary["resumed"] = resumed
    if st.brand_id is None and resumed.get("brand_identities"):
        row = rt.conn.execute(
            """SELECT o.brand_id, c.id FROM generation_output o
               LEFT JOIN collection c ON c.brand_id = o.brand_id AND c.kind = 'project'
               WHERE o.run_id = %s AND o.brand_id IS NOT NULL
                 AND o.state IN ('accepted', 'pending_review')
               ORDER BY o.created_at LIMIT 1""",
            (st.run_id,),
        ).fetchone()
        if row:
            st.brand_id = UUID(str(row[0]))
            st.workspace_id = UUID(str(row[1])) if row[1] else None
    if st.collection_id is None and resumed.get("collections"):
        # The collection this run started: the rest of its pieces join it.
        col = rt.conn.execute(
            """SELECT id FROM collection WHERE created_by = %s AND kind = 'collection'
               ORDER BY created_at LIMIT 1""",
            (f"run {st.run_id}",),
        ).fetchone()
        if col:
            st.collection_id = UUID(str(col[0]))
            st.summary["collection_id"] = str(st.collection_id)
    left: list[Slice] = []
    for sl in slices:
        take = min(by_slice.get((sl.no, sl.output_type), 0), sl.count)
        extra = min(loose.get(sl.output_type, 0), sl.count - take)
        loose[sl.output_type] = loose.get(sl.output_type, 0) - extra
        take += extra
        if sl.count > take:
            left.append(replace(sl, count=sl.count - take))
    return left


def _collapse_chosen(slices: list[Slice], cfg: GenerationConfig) -> list[Slice]:
    """Chosen board concepts (ADR 0039) are drawn together in one slice sized to the
    choice, so admission, resume accounting and made/asked all count the same pieces;
    any other art slices of the plan are dropped (the board already decided the art)."""
    if not cfg.chosen_concepts:
        return slices
    out: list[Slice] = []
    kept = False
    for sl in slices:
        if EXECUTORS[sl.output_type][0] not in ("art", "collection"):
            out.append(sl)
        elif not kept:
            out.append(replace(sl, count=len(cfg.chosen_concepts), areas=[], combine=False))
            kept = True
    return out


def _execute(rt: Runtime, st: RunState) -> None:
    cfg = st.cfg
    tax, eff = run_constraints(rt.conn, st.run_id)
    st.equipment = run_equipment(rt.conn, st.run_id)
    if st.equipment.active:
        st.registry = eq.load(rt.conn, rt.business, tax)
        st.summary["equipment"] = {
            "strategy": st.equipment.strategy,
            "units": [u.name for u in st.equipment.units],
            "strict": st.equipment.strict,
        }
    strict = any(r["strength"] == "strict" for r in eff.excluded_roots()) or any(
        k["strength"] == "strict" for k in eff.keywords
    )
    visual = _visual(cfg, rt, strict)
    refs = gather_references(rt, st)
    st.summary["refs"] = {
        k: refs[k] for k in ("source_ids", "source_member_ids", "inherited_ip", "conflicts")
    }
    st.summary["refs"]["images"] = [
        {k: r[k] for k in ("title", "role", "strength")} for r in refs["image_refs"]
    ]
    st.summary["visual_check"] = visual
    slices = eg.split_slices(expand_for_action(plan(cfg, eff), cfg, st.action), st.equipment)
    slices = [replace(s, no=i) for i, s in enumerate(slices)]
    slices = _collapse_chosen(slices, cfg)
    _check_unchecked(rt, st, slices)
    _review_unreviewed(rt, st)
    slices = _remaining(rt, st, slices)
    shortfalls: list[str] = []
    for n, sl in enumerate(slices):
        executor, mode, how = EXECUTORS[sl.output_type]
        entry: dict[str, Any] = {
            "output_type": sl.output_type,
            "count": sl.count,
            "areas": sl.areas,
            "combine": sl.combine,
        }
        st.summary["slices"].append(entry)
        if not _controls_ok(rt):
            st.stopped = "stopped_by_controls"
            entry["status"] = "stopped_by_controls"
            break
        if executor in ("art", "collection") and sl.areas and sl.output_type == "artwork":
            mode = AREA_ART_MODE.get(sl.areas[0], mode) if not sl.combine else mode
        if executor in ("art", "collection") and cfg.exploration == "experimental":
            mode = "open_exploration" if sl.output_type == "artwork" else mode
        if executor in IMAGE_NEEDED and rt.image is None:
            entry["status"] = "skipped: no image backend authorized"
            continue
        if (
            executor in ("art", "collection")
            and cfg.concept_board
            and not cfg.chosen_concepts
            and st.summary.get("board_id")
        ):
            # One board per run (ADR 0039): its concepts are drawn with one request.
            entry["status"] = "skipped: this run's concepts are already on its board"
            continue
        wanted = sl.count
        allow = allowance(rt.conn, rt.env, mode, rt.business, wanted)
        if allow.allowed <= 0:
            entry["status"] = f"skipped: {allow.reason}"
            continue
        sl = replace(sl, count=min(sl.count, allow.allowed))
        est = _estimate(sl, cfg, visual, executor, _plans_on(st, sl.output_type))
        if rt.calls_used + est > cfg.max_external_calls:
            entry["status"] = (
                f"skipped: would pass the run's limit of {cfg.max_external_calls} external calls"
            )
            continue
        # Outputs linked while this slice runs record it, so a restart resumes per slice.
        rt.conn.execute(
            "UPDATE generation_run SET current_slice = %s, calls_used = %s WHERE id = %s",
            (sl.no, rt.calls_used, st.run_id),
        )
        if st.brand_id is not None and st.action == "develop_brand":
            cfg = cfg.model_copy(update={"add_to_brand": True})
            st.cfg = cfg
        profile = refs["profile"]
        if st.brand_id is not None and profile is None:
            bp = pj.latest_profile(rt.conn, pj.subject_key("brand", st.brand_id))
            profile = bp["profile"] if bp else None
        direction = slice_direction(
            tax,
            cfg,
            eff,
            sl,
            profile=profile,
            text_refs=refs["text_refs"],
            reference_conflicts=refs["conflicts"],
        )
        if st.brand_id is not None and cfg.add_to_brand and executor != "brand":
            direction = _brand_direction(rt, st.brand_id) + "\n" + direction
        if st.registry is not None:
            extra = eg.direction(st.registry, st.equipment, sl.equipment, sl.output_type)
            if extra:
                direction = direction + "\n" + extra
                entry["equipment"] = [u.name for u in st.equipment.units if u.key in sl.equipment]
        lane = {"experimental": "experimental", "hybrid": "adjacent"}.get(
            cfg.exploration, ["established", "adjacent", "experimental"][n % 3]
        )
        if executor == "ideas":
            how = equipment_strategy(st, sl, how)
            if how == "equipment_business":
                entry["strategy"] = how
            res = run_ideas(rt, st, sl, direction, how, lane)
            entry.update(made=len(res["made"]), excluded=res["excluded"], status=res["status"])
            if res.get("plans"):
                entry["manufacturing_plans"] = res["plans"]
            deficit = sl.count - len(res["made"])
        elif executor == "mockups":
            res = run_mockups(rt, st, sl, direction, visual)
            entry.update(made=len(res["made"]), excluded=res["excluded"], status=res["status"])
            deficit = 0
        elif executor in ("art", "collection"):
            if executor == "collection":
                ensure_collection(rt, st)
            res = run_art(
                rt, st, sl, direction, how if executor == "collection" else mode, refs, visual
            )
            tries = 0
            while (
                res["status"] in ("done", "no_artwork")
                and len(res["made"]) < sl.count
                and res["excluded"]
                and tries < cfg.max_regenerations
                and rt.calls_used < cfg.max_external_calls
            ):
                tries += 1
                # Quarantined pieces still count against the mode's caps: ask again.
                room = allowance(rt.conn, rt.env, mode, rt.business, sl.count - len(res["made"]))
                if room.allowed <= 0:
                    entry["regeneration_stopped"] = room.reason
                    break
                weekly = _project_week_room(rt, st)
                if weekly is not None and weekly <= 0:
                    # Autonomous expansion: quarantined pieces count against the project's
                    # authorized weekly allowance too.
                    entry["regeneration_stopped"] = "the project's weekly allowance is used up"
                    break
                again = Slice(
                    sl.output_type,
                    min(sl.count - len(res["made"]), room.allowed, weekly or room.allowed),
                    sl.areas,
                    sl.combine,
                    sl.discovery,
                )
                stronger = direction + (
                    "\nPrevious attempts broke the exclusions ("
                    + "; ".join(str(e.get("title")) for e in res["excluded"][:5])
                    + "). Stay clearly away from every excluded area."
                )
                more = run_art(
                    rt,
                    st,
                    again,
                    stronger,
                    how if executor == "collection" else mode,
                    refs,
                    visual,
                    attempt=tries,
                )
                res = {
                    "made": res["made"] + more["made"],
                    "excluded": res["excluded"] + more["excluded"],
                    "status": more["status"],
                }
            entry.update(
                made=len(res["made"]),
                excluded=len(res["excluded"]),
                status=res["status"],
                regenerations=tries,
                artworks=[a["id"] for a in res["made"]],
            )
            _link_equipment(rt, st, sl, artworks=[a["id"] for a in res["made"]])
            deficit = sl.count - len(res["made"])
        elif executor == "brand":
            res = run_brand(rt, st, sl.count, direction, refs, visual)
            entry.update(
                made=len(res["made"]),
                excluded=len(res["excluded"]),
                status=res["status"],
                brands=res["made"],
            )
            _link_equipment(rt, st, sl, brands=[str(b["brand_id"]) for b in res["made"]])
            deficit = sl.count - len(res["made"])
        else:
            res = run_universe(rt, st, sl.count, direction, refs, visual)
            entry.update(made=len(res["made"]), excluded=len(res["excluded"]), status=res["status"])
            deficit = sl.count - len(res["made"])
        if deficit > 0 and entry.get("excluded"):
            shortfalls.append(
                f"{sl.output_type}: {deficit} of {sl.count} could not be made without "
                f"breaking an exclusion"
            )
        if any(str(entry.get("status", "")).endswith(s) for s in STOP_STATES):
            st.stopped = str(entry["status"])
            break
    if shortfalls:
        st.summary["unsatisfied"] = shortfalls
        rt.conn.execute(
            "UPDATE generation_run SET conflicts = conflicts || %s WHERE id = %s",
            (Jsonb([{"kind": "unsatisfied", "message": m} for m in shortfalls]), st.run_id),
        )
    if st.brand_id:
        st.summary["brand_id"] = str(st.brand_id)
    if st.workspace_id:
        st.summary["workspace_id"] = str(st.workspace_id)
    resumed = sum(st.summary.get("resumed", {}).values())
    made = resumed + sum(int(s.get("made", 0)) for s in st.summary["slices"])
    asked = resumed + sum(int(s.get("count", 0)) for s in st.summary["slices"])
    st.summary["made_total"] = made
    st.summary["asked_total"] = asked
    if st.stopped:
        st.summary["stopped"] = st.stopped
        status = "stopped" if made == 0 else "partial"
    elif (st.summary.get("board_id") or st.summary.get("chosen_already_drawn")) and made == 0:
        status = "done"  # the concepts wait on their board for the person (ADR 0039)
    elif made == 0:
        status = "failed"
    elif made < asked or shortfalls:
        status = "partial"
    else:
        status = "done"
    _finish(rt, st, status)


IMAGE_NEEDED = {"art", "collection", "brand", "universe", "mockups"}


def _link_equipment(
    rt: Runtime,
    st: RunState,
    sl: Slice,
    *,
    artworks: list[Any] | None = None,
    brands: list[str] | None = None,
) -> None:
    """Artwork made for equipment is an artistic concept for its processes; a brand made
    with equipment selected records it (shown on the brand and the equipment)."""
    if st.registry is None or not sl.equipment:
        return
    units = [u for u in st.equipment.units if u.key in sl.equipment]
    for a in artworks or []:
        eq.link_artwork(rt.conn, rt.business, st.registry, artwork_id=UUID(str(a)), units=units,
                        run_id=st.run_id, by=f"run {st.run_id}")  # fmt: skip
    for b in brands or []:
        for u in units:
            t = u.types[0] if u.types else None
            tid = st.registry.tax.by_slug[t].id if t in st.registry.tax.by_slug else None
            rt.conn.execute(
                """INSERT INTO equipment_link (business_id, model_id, type_area_id, brand_id, role,
                       requirement, process_slug, fit, run_id)
                   VALUES (%s, %s, %s, %s, 'target_process', 'required', %s, 'concept', %s)""",
                (rt.business, u.model_id, tid, UUID(b), u.processes[0] if u.processes else None,
                 st.run_id),
            )  # fmt: skip


def _brand_direction(rt: Runtime, brand_id: UUID) -> str:
    row = rt.conn.execute(
        "SELECT b.name, c.concept FROM brand b LEFT JOIN LATERAL (SELECT concept FROM "
        "brand_concept WHERE brand_id = b.id ORDER BY version DESC LIMIT 1) c ON true "
        "WHERE b.id = %s",
        (brand_id,),
    ).fetchone()
    if row is None or row[1] is None:
        return ""
    c = row[1]
    palette = ", ".join(f"{p['name']} {p['hex']}" for p in c.get("palette", []))
    portfolio = [
        r[0]
        for r in rt.conn.execute(
            "SELECT title FROM artwork WHERE brand_id = %s ORDER BY created_at DESC LIMIT 15",
            (brand_id,),
        )
    ]
    return (
        f"BRAND {row[0]}: {c.get('positioning', '')} Mission: {c.get('mission', '')} "
        f"Voice: {c.get('voice', '')} Palette: {palette}. Typography: "
        f"{c.get('typography', '')}. Visual direction: {c.get('visual_direction', '')}. "
        f"Guidelines: {'; '.join(c.get('visual_guidelines', []))}. Existing portfolio (do "
        f"not repeat): {'; '.join(portfolio)}. Everything must be recognisably this brand."
    )


def _finish(rt: Runtime, st: RunState, status: str) -> None:
    st.summary["status"] = status
    st.summary["external_calls_estimate"] = rt.calls_used
    reason = None
    if status != "done":
        row = rt.conn.execute(
            "SELECT started_at FROM generation_run WHERE id = %s", (st.run_id,)
        ).fetchone()
        errors = call_errors(rt.conn, rt.env, rt.key_prefix, row[0] if row else None)
        reason = failure_reason(status, st.summary, errors)
    rt.conn.execute(
        """UPDATE generation_run SET status = %s, summary = %s, finished_at = now(),
               calls_used = %s, failure_reason = %s WHERE id = %s""",
        (
            status,
            Jsonb(json.loads(json.dumps(st.summary, default=str))),
            rt.calls_used,
            reason,
            st.run_id,
        ),
    )
