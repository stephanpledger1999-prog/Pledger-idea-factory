"""Generation Control Center: creative areas, inclusion/exclusion rules, presets, runs,
quarantine and concept development paths (ADR 0020).

A run is recorded here with its exact configuration and resolved constraints, then
executed by the `create --run` command as an app job, so it goes through the same
sign-ins, usage gates, creative-mode caps and emergency stop as every other step.

Exclusion rules a person makes are written with `app.person` set in this request's
transaction (after the operator is checked); the database refuses the factory's own code
when it tries to create, lift or change them.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

from idea_factory.api import models_creative as mc
from idea_factory.api.context import DB, Ctx, database_url
from idea_factory.api.jobs import JOBS, JobError, command_args, run_what, waiting_reason
from idea_factory.api.models import JobRequest
from idea_factory.api.projects import profile_view, run_summaries
from idea_factory.api.routes import asset_root
from idea_factory.generation import runs as gr
from idea_factory.knowledge import projects as pj
from idea_factory.knowledge import taxonomy as taxo
from idea_factory.ops.controls import Mode, current_mode
from idea_factory.ops.usage_gate import claude_paused

router = APIRouter(prefix="/api")


def _as_person(ctx: Ctx, actor: str) -> None:
    ctx.conn.execute("SELECT set_config('app.person', %s, true)", (actor,))


# ---- taxonomy ------------------------------------------------------------------------------


@router.get("/taxonomy")
def taxonomy(ctx: DB, include_retired: bool = False) -> mc.TaxonomyView:
    taxo.ensure_seed(ctx.conn, ctx.business_id)
    rows = ctx.conn.execute(
        """SELECT a.id, a.parent_id, a.slug, a.name, a.kind, a.synonyms, a.origin, a.status,
                  a.description,
                  (SELECT count(*) FROM area_assignment s WHERE s.area_id = a.id)
           FROM creative_area a WHERE a.business_id = %s AND (%s OR a.status = 'active')
           ORDER BY a.name""",
        (ctx.business_id, include_retired),
    ).fetchall()
    return mc.TaxonomyView(
        areas=[
            mc.AreaView(
                id=r[0],
                parent_id=r[1],
                slug=r[2],
                name=r[3],
                kind=r[4],
                synonyms=list(r[5] or []),
                origin=r[6],
                status=r[7],
                description=r[8],
                assigned=int(r[9]),
            )
            for r in rows
        ]
    )


@router.post("/taxonomy/areas")
def add_area(body: mc.NewArea, ctx: DB) -> mc.TaxonomyView:
    actor = ctx.actor(body.actor)
    try:
        area = taxo.add_area(
            ctx.conn,
            ctx.business_id,
            name=body.name,
            parent=body.parent,
            kind=body.kind,
            origin="custom",
            by=actor,
            synonyms=body.synonyms,
            description=body.description,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    ctx.audit(actor, "area.add", str(area), {"name": body.name, "parent": body.parent})
    return taxonomy(ctx)


@router.post("/taxonomy/areas/{area_id}/status")
def set_area_status(area_id: UUID, body: mc.AreaStatus, ctx: DB) -> mc.TaxonomyView:
    """Retiring an area hides it from selection; rules and history that name it stay."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "UPDATE creative_area SET status = %s WHERE id = %s AND business_id = %s RETURNING id",
        (body.status, area_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such area")
    ctx.audit(actor, "area.status", str(area_id), {"status": body.status})
    return taxonomy(ctx)


# ---- rules -----------------------------------------------------------------------------------


def _scope_label(ctx: Ctx, scope: str, ref: str) -> str:
    if scope == "global":
        return "Global"
    if scope == "mode":
        return f"Mode: {ref}"
    table = {"project": "collection", "brand": "brand"}[scope]
    row = ctx.conn.execute(
        f"SELECT name FROM {table} WHERE id::text = %s",  # noqa: S608 - fixed names
        (ref,),
    ).fetchone()
    return f"{scope.title()}: {row[0] if row else ref}"


def rule_views(
    ctx: Ctx, scope: str | None = None, scope_ref: str | None = None
) -> list[mc.RuleView]:
    rows = ctx.conn.execute(
        """SELECT r.id, r.scope, r.scope_ref, r.effect, a.slug, a.name, r.keyword, r.strength,
                  r.exception, r.weight, r.state, r.suspended_until, r.note, r.created_by,
                  r.created_by_kind, r.updated_at
           FROM area_rule r LEFT JOIN creative_area a ON a.id = r.area_id
           WHERE r.business_id = %s AND (%s::text IS NULL OR r.scope = %s)
             AND (%s::text IS NULL OR r.scope_ref = %s)
           ORDER BY r.scope, r.effect DESC, coalesce(a.name, r.keyword)""",
        (ctx.business_id, scope, scope, scope_ref, scope_ref),
    ).fetchall()
    labels: dict[tuple[str, str], str] = {}
    out = []
    for r in rows:
        key = (r[1], r[2])
        if key not in labels:
            labels[key] = _scope_label(ctx, r[1], r[2])
        out.append(
            mc.RuleView(
                id=r[0],
                scope=r[1],
                scope_ref=r[2],
                scope_label=labels[key],
                effect=r[3],
                area=r[4],
                area_name=r[5],
                keyword=r[6],
                strength=r[7],
                exception=r[8],
                weight=float(r[9]),
                state=r[10],
                suspended_until=r[11],
                note=r[12],
                created_by=r[13],
                created_by_kind=r[14],
                updated_at=r[15],
            )
        )
    return out


@router.get("/rules")
def list_rules(
    ctx: DB, scope: str | None = None, scope_ref: str | None = None
) -> list[mc.RuleView]:
    return rule_views(ctx, scope, scope_ref)


def _check_scope(ctx: Ctx, scope: str, ref: str) -> None:
    if scope == "global":
        if ref:
            raise HTTPException(422, "a global rule has no scope reference")
        return
    if not ref:
        raise HTTPException(422, f"a {scope} rule needs the {scope} it applies to")
    if scope == "mode":
        found = ctx.conn.execute(
            "SELECT 1 FROM creative_mode WHERE environment = %s AND name = %s", (ctx.env, ref)
        ).fetchone()
    else:
        table = {"project": "collection", "brand": "brand"}[scope]
        try:
            UUID(ref)
        except ValueError as exc:
            raise HTTPException(422, f"bad {scope} id") from exc
        found = ctx.conn.execute(
            f"SELECT 1 FROM {table} WHERE id = %s AND business_id = %s",  # noqa: S608
            (ref, ctx.business_id),
        ).fetchone()
    if found is None:
        raise HTTPException(404, f"no such {scope}")


@router.post("/rules")
def add_rule(body: mc.NewRule, ctx: DB) -> list[mc.RuleView]:
    actor = ctx.actor(body.actor)
    if (body.area is None) == (body.keyword is None):
        raise HTTPException(422, "name either an area or a keyword")
    if body.exception and body.effect != "include":
        raise HTTPException(422, "only an inclusion can be an exception")
    _check_scope(ctx, body.scope, body.scope_ref)
    area_id = None
    if body.area:
        taxo.ensure_seed(ctx.conn, ctx.business_id)
        row = ctx.conn.execute(
            "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s",
            (ctx.business_id, body.area),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "no such area")
        area_id = row[0]
    _as_person(ctx, actor)
    ctx.conn.execute(
        """INSERT INTO area_rule (business_id, scope, scope_ref, effect, area_id, keyword,
               strength, exception, weight, note, created_by, created_by_kind, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'person', %s)
           ON CONFLICT (business_id, scope, scope_ref, coalesce(area_id::text, lower(keyword)))
           DO UPDATE SET effect = EXCLUDED.effect, strength = EXCLUDED.strength,
               exception = EXCLUDED.exception, weight = EXCLUDED.weight,
               note = EXCLUDED.note, state = 'active', suspended_until = NULL,
               updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (
            ctx.business_id,
            body.scope,
            body.scope_ref,
            body.effect,
            area_id,
            body.keyword.strip() if body.keyword else None,
            body.strength,
            body.exception,
            body.weight,
            body.note,
            actor,
            actor,
        ),
    )
    ctx.audit(
        actor, "rule.add", body.area or body.keyword or "", body.model_dump(exclude={"actor"})
    )
    return rule_views(ctx)


def _rule(ctx: Ctx, rule_id: UUID) -> None:
    if not ctx.conn.execute(
        "SELECT 1 FROM area_rule WHERE id = %s AND business_id = %s", (rule_id, ctx.business_id)
    ).fetchone():
        raise HTTPException(404, "no such rule")


@router.put("/rules/{rule_id}")
def update_rule(rule_id: UUID, body: mc.UpdateRule, ctx: DB) -> list[mc.RuleView]:
    actor = ctx.actor(body.actor)
    _rule(ctx, rule_id)
    sets = ["updated_by = %s", "updated_at = now()"]
    params: list[object] = [actor]
    if body.strength is not None:
        sets.append("strength = %s")
        params.append(body.strength)
    if body.state is not None:
        sets += ["state = %s", "suspended_until = %s"]
        params += [body.state, body.suspended_until if body.state == "suspended" else None]
    if body.weight is not None:
        sets.append("weight = %s")
        params.append(body.weight)
    if body.note is not None:
        sets.append("note = %s")
        params.append(body.note)
    _as_person(ctx, actor)
    ctx.conn.execute(
        f"UPDATE area_rule SET {', '.join(sets)} WHERE id = %s",  # noqa: S608 - fixed columns
        [*params, rule_id],
    )
    ctx.audit(actor, "rule.update", str(rule_id), body.model_dump(mode="json", exclude={"actor"}))
    return rule_views(ctx)


@router.post("/rules/{rule_id}/remove")
def remove_rule(rule_id: UUID, body: mc.Acting, ctx: DB) -> list[mc.RuleView]:
    """Removing a rule never deletes or restores content; it changes future runs only."""
    actor = ctx.actor(body.actor)
    _rule(ctx, rule_id)
    _as_person(ctx, actor)
    ctx.conn.execute("DELETE FROM area_rule WHERE id = %s", (rule_id,))
    ctx.audit(actor, "rule.remove", str(rule_id), {})
    return rule_views(ctx)


@router.get("/exclusion-suggestions")
def list_suggestions(ctx: DB) -> list[mc.Suggestion]:
    rows = ctx.conn.execute(
        """SELECT s.id, a.slug, a.name, s.keyword, s.reason, s.evidence, s.created_at
           FROM exclusion_suggestion s LEFT JOIN creative_area a ON a.id = s.area_id
           WHERE s.business_id = %s AND s.status = 'pending' ORDER BY s.created_at DESC""",
        (ctx.business_id,),
    ).fetchall()
    return [
        mc.Suggestion(
            id=r[0],
            area=r[1],
            area_name=r[2],
            keyword=r[3],
            reason=r[4],
            evidence=r[5],
            created_at=r[6],
        )
        for r in rows
    ]


@router.post("/exclusion-suggestions/refresh")
def refresh_suggestions(body: mc.Acting, ctx: DB) -> list[mc.Suggestion]:
    actor = ctx.actor(body.actor)
    made = pj.suggest_exclusions(ctx.conn, ctx.business_id)
    ctx.audit(actor, "suggestions.refresh", "exclusions", {"made": made})
    return list_suggestions(ctx)


@router.post("/exclusion-suggestions/{suggestion_id}/{decision}")
def decide_suggestion(
    suggestion_id: UUID, decision: str, body: mc.Acting, ctx: DB
) -> list[mc.Suggestion]:
    """Accepting makes a global soft exclusion in the person's name; the factory never
    applies a suggestion itself."""
    actor = ctx.actor(body.actor)
    if decision not in ("accept", "dismiss"):
        raise HTTPException(404, "accept or dismiss")
    row = ctx.conn.execute(
        """SELECT area_id, keyword FROM exclusion_suggestion
           WHERE id = %s AND business_id = %s AND status = 'pending'""",
        (suggestion_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such open suggestion")
    if decision == "accept":
        _as_person(ctx, actor)
        ctx.conn.execute(
            """INSERT INTO area_rule (business_id, scope, effect, area_id, keyword, strength,
                   note, created_by, created_by_kind, updated_by)
               VALUES (%s, 'global', 'exclude', %s, %s, 'soft', 'accepted suggestion', %s,
                       'person', %s) ON CONFLICT DO NOTHING""",
            (ctx.business_id, row[0], row[1], actor, actor),
        )
    ctx.conn.execute(
        """UPDATE exclusion_suggestion SET status = %s, decided_by = %s, decided_at = now()
           WHERE id = %s""",
        ("accepted" if decision == "accept" else "dismissed", actor, suggestion_id),
    )
    ctx.audit(actor, f"suggestion.{decision}", str(suggestion_id), {})
    return list_suggestions(ctx)


# ---- presets ---------------------------------------------------------------------------------


def _presets(ctx: Ctx) -> list[mc.Preset]:
    rows = ctx.conn.execute(
        """SELECT id, name, description, config, schedule, schedule_enabled,
                  schedule_authorized_by, last_scheduled_run_at, updated_by, updated_at, action
           FROM generation_preset WHERE business_id = %s ORDER BY name""",
        (ctx.business_id,),
    ).fetchall()
    return [
        mc.Preset(
            id=r[0],
            name=r[1],
            description=r[2],
            config=r[3],
            schedule=r[4],
            schedule_enabled=r[5],
            schedule_authorized_by=r[6],
            last_scheduled_run_at=r[7],
            updated_by=r[8],
            updated_at=r[9],
            action=r[10],
        )
        for r in rows
    ]


@router.get("/presets")
def list_presets(ctx: DB) -> list[mc.Preset]:
    return _presets(ctx)


@router.post("/presets")
def save_preset(body: mc.SavePreset, ctx: DB) -> list[mc.Preset]:
    actor = ctx.actor(body.actor)
    cfg = _apply_action(body.config, body.action).model_dump(mode="json")
    ctx.conn.execute(
        """INSERT INTO generation_preset (business_id, name, description, config, action,
               created_by, updated_by) VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (business_id, name) DO UPDATE SET description = EXCLUDED.description,
               config = EXCLUDED.config, action = EXCLUDED.action,
               updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (
            ctx.business_id,
            body.name.strip(),
            body.description,
            Jsonb(cfg),
            body.action,
            actor,
            actor,
        ),
    )
    ctx.audit(actor, "preset.save", body.name, {})
    return _presets(ctx)


@router.put("/presets/{preset_id}")
def update_preset(preset_id: UUID, body: mc.UpdatePreset, ctx: DB) -> list[mc.Preset]:
    """Turning a schedule on is the person's authorization for unattended runs of this
    preset; it is recorded under their name. Runs still need a scheduler to call
    `run-due`, and every run still goes through the usage gates and stop controls."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT schedule FROM generation_preset WHERE id = %s AND business_id = %s",
        (preset_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such preset")
    sets = ["updated_by = %s", "updated_at = now()"]
    params: list[object] = [actor]
    if body.name is not None:
        sets.append("name = %s")
        params.append(body.name.strip())
    if body.description is not None:
        sets.append("description = %s")
        params.append(body.description)
    if body.config is not None:
        sets.append("config = %s")
        params.append(Jsonb(body.config.model_dump(mode="json")))
    schedule = row[0]
    if body.clear_schedule:
        sets += ["schedule = NULL", "schedule_enabled = false", "schedule_authorized_by = NULL"]
        schedule = None
    elif body.schedule is not None:
        sets.append("schedule = %s")
        params.append(body.schedule)
        schedule = body.schedule
    if body.schedule_enabled is not None and not body.clear_schedule:
        if body.schedule_enabled and schedule is None:
            raise HTTPException(422, "choose how often before switching the schedule on")
        sets += ["schedule_enabled = %s", "schedule_authorized_by = %s"]
        params += [body.schedule_enabled, actor if body.schedule_enabled else None]
    ctx.conn.execute(
        f"UPDATE generation_preset SET {', '.join(sets)} WHERE id = %s",  # noqa: S608
        [*params, preset_id],
    )
    ctx.audit(
        actor,
        "preset.update",
        str(preset_id),
        body.model_dump(mode="json", exclude={"actor", "config"}),
    )
    return _presets(ctx)


@router.post("/presets/{preset_id}/remove")
def remove_preset(preset_id: UUID, body: mc.Acting, ctx: DB) -> list[mc.Preset]:
    actor = ctx.actor(body.actor)
    used = ctx.conn.execute(
        "SELECT 1 FROM generation_run WHERE preset_id = %s LIMIT 1", (preset_id,)
    ).fetchone()
    if used:
        # Runs keep a link to their preset; keep it, but switch its schedule off.
        ctx.conn.execute(
            """UPDATE generation_preset SET schedule_enabled = false, schedule = NULL,
                   schedule_authorized_by = NULL, name = left(name, 53) || ' (retired '
                   || to_char(now(), 'YYYY-MM-DD HH24:MI') || ')', updated_by = %s
               WHERE id = %s AND business_id = %s""",
            (actor, preset_id, ctx.business_id),
        )
    else:
        ctx.conn.execute(
            "DELETE FROM generation_preset WHERE id = %s AND business_id = %s",
            (preset_id, ctx.business_id),
        )
    ctx.audit(actor, "preset.remove", str(preset_id), {})
    return _presets(ctx)


# ---- runs ----------------------------------------------------------------------------------


def _preset_cfg(ctx: Ctx, preset_id: UUID | None) -> gr.GenerationConfig | None:
    if preset_id is None:
        return None
    row = ctx.conn.execute(
        "SELECT config FROM generation_preset WHERE id = %s AND business_id = %s",
        (preset_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such preset")
    return gr.GenerationConfig.model_validate(row[0])


def _preset_action(ctx: Ctx, preset_id: UUID | None) -> str | None:
    if preset_id is None:
        return None
    row = ctx.conn.execute(
        "SELECT action FROM generation_preset WHERE id = %s AND business_id = %s",
        (preset_id, ctx.business_id),
    ).fetchone()
    return str(row[0]) if row and row[0] else None


def _apply_action(cfg: gr.GenerationConfig, action: str | None) -> gr.GenerationConfig:
    if not action:
        return cfg
    try:
        return gr.action_config(action, cfg.model_dump(mode="json", exclude_defaults=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _check_config(ctx: Ctx, cfg: gr.GenerationConfig) -> None:
    if (
        cfg.project_id is not None
        and not ctx.conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
            (cfg.project_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such project")
    if (
        cfg.brand_id is not None
        and not ctx.conn.execute(
            "SELECT 1 FROM brand WHERE id = %s AND business_id = %s",
            (cfg.brand_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such brand")
    if (
        cfg.direction_id is not None
        and not ctx.conn.execute(
            "SELECT 1 FROM creative_direction WHERE id = %s AND business_id = %s",
            (cfg.direction_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such creative direction")
    for ref in [*cfg.similar_to, *([cfg.source] if cfg.source else [])]:
        if not ctx.conn.execute(
            f"SELECT 1 FROM {ref.kind} WHERE id = %s AND business_id = %s",  # noqa: S608
            (ref.id, ctx.business_id),
        ).fetchone():
            raise HTTPException(404, f"no such {ref.kind}")


def estimate_calls(plan: list[dict[str, Any]], cfg: gr.GenerationConfig) -> int:
    """A rough upper estimate of AI calls (for the person, not a promise)."""
    total = 0
    for s in plan:
        executor = gr.EXECUTORS.get(s["output_type"], ("ideas",))[0]
        n = int(s["count"])
        if executor == "ideas":
            total += 2 * max(1, -(-n // 10))  # batch + exclusion check
            if s.get("equipment") and (cfg.equipment is None or cfg.equipment.plan_manufacturing):
                total += -(-n // 6)  # manufacturing plans
        elif executor in ("art", "collection"):
            from idea_factory.generation.run_engine import art_calls

            total += art_calls(n, cfg.art_quality(), cfg.visual_check != "off")
            total += cfg.max_regenerations
        else:
            total += 3 + n
    return total


@router.post("/generation/preview")
def preview(body: mc.PreviewRequest, ctx: DB) -> mc.Preview:
    cfg = _apply_action(body.config, body.action)
    _check_config(ctx, cfg)
    pv = gr.preview(ctx.conn, ctx.business_id, cfg, _preset_cfg(ctx, body.preset_id), body.action)
    return mc.Preview(
        effective=pv["effective"],
        conflicts=pv["conflicts"],
        blocked=pv["blocked"],
        plan=pv["plan"],
        direction_preview=pv["direction_preview"],
        config=cfg.model_dump(mode="json"),
        estimated_calls=estimate_calls(pv["plan"], cfg),
        equipment=pv.get("equipment") or {},
    )


_OUTPUTS = """
SELECT o.output_type, o.novelty, o.state, o.area_slugs, o.source_ids,
       CASE WHEN o.artwork_id IS NOT NULL THEN 'artwork' WHEN o.idea_id IS NOT NULL THEN 'idea'
            WHEN o.brand_id IS NOT NULL THEN 'brand' WHEN o.universe_id IS NOT NULL
            THEN 'universe' ELSE 'asset' END,
       coalesce(o.artwork_id, o.idea_id, o.brand_id, o.universe_id, o.asset_id),
       coalesce(w.title, v.title, b.name, u.name, a.kind || ' image'),
       coalesce(w.thumbnail_asset_id, w.master_asset_id, a.id)
FROM generation_output o
LEFT JOIN artwork w ON w.id = o.artwork_id
LEFT JOIN idea i ON i.id = o.idea_id
LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
LEFT JOIN brand b ON b.id = o.brand_id
LEFT JOIN universe u ON u.id = o.universe_id
LEFT JOIN asset a ON a.id = o.asset_id
WHERE o.run_id = %s ORDER BY o.id
"""


def _violations(ctx: Ctx, where: str, params: list[object]) -> list[mc.Violation]:
    rows = ctx.conn.execute(
        f"""SELECT id, subject, rule, stage, severity, detail, action, artwork_id, idea_id,
                   created_at FROM exclusion_violation
            WHERE business_id = %s AND {where} ORDER BY id DESC LIMIT 200""",  # noqa: S608
        [ctx.business_id, *params],
    ).fetchall()
    return [
        mc.Violation(
            id=r[0],
            subject=r[1],
            rule=r[2],
            stage=r[3],
            severity=r[4],
            detail=r[5],
            action=r[6],
            artwork_id=r[7],
            idea_id=r[8],
            created_at=r[9],
        )
        for r in rows
    ]


def run_detail(ctx: Ctx, run_id: UUID) -> mc.RunDetail:
    summary = run_summaries(ctx, "r.id = %s", [run_id])
    if not summary:
        raise HTTPException(404, "no such run")
    row = ctx.conn.execute(
        "SELECT config, resolved, conflicts, summary, started_at FROM generation_run WHERE id = %s",
        (run_id,),
    ).fetchone()
    assert row is not None  # noqa: S101
    outputs = [
        mc.RunOutput(
            output_type=r[0],
            novelty=r[1],
            state=r[2],
            area_slugs=list(r[3] or []),
            source_ids=[str(x) for x in (r[4] or [])],
            kind=r[5],
            id=r[6],
            title=r[7] or "",
            thumbnail_asset_id=r[8],
        )
        for r in ctx.conn.execute(_OUTPUTS, (run_id,)).fetchall()
    ]
    return mc.RunDetail(
        **summary[0].model_dump(),
        config=row[0],
        resolved=row[1],
        conflict_list=list(row[2] or []),
        summary=row[3],
        outputs=outputs,
        violations=_violations(ctx, "run_id = %s", [run_id]),
        started_at=row[4],
    )


@router.get("/generation/runs")
def list_runs(
    ctx: DB, project: UUID | None = None, brand: UUID | None = None
) -> list[mc.RunSummary]:
    if project is not None:
        return run_summaries(ctx, "r.project_id = %s", [project])
    if brand is not None:
        return run_summaries(ctx, "r.config->>'brand_id' = %s", [str(brand)])
    return run_summaries(ctx, "true", [])


@router.get("/generation/runs/{run_id}")
def get_run(run_id: UUID, ctx: DB) -> mc.RunDetail:
    return run_detail(ctx, run_id)


def _start_job(ctx: Ctx, run_id: UUID, quantity: int, actor: str) -> tuple[Any, str]:
    mode, _ = current_mode(ctx.conn, ctx.env)
    if mode is not Mode.RUNNING:
        return (
            None,
            f"Saved, not started: the factory is {mode.value}. Resume it, then start the run.",
        )
    cfg = ctx.conn.execute(
        "SELECT config, action FROM generation_run WHERE id = %s", (run_id,)
    ).fetchone()
    what = run_what(list((cfg[0] if cfg else {}).get("output_types", [])), cfg[1] if cfg else None)
    # Every run starts with Claude: during a usage pause it waits in line instead of failing.
    busy = waiting_reason(ctx.conn, ctx.env) or claude_paused(ctx.conn, ctx.env)
    if busy is None:
        req = JobRequest(actor=actor, kind="create_run", run_id=run_id, count=quantity)
        try:
            job = JOBS.start(
                "create_run", quantity, actor, command_args(req, actor, asset_root(ctx)), what
            )
        except JobError as exc:
            busy = str(exc)
        else:
            ctx.conn.execute(
                "UPDATE generation_run SET summary = summary - 'waiting' WHERE id = %s", (run_id,)
            )
            return job, "Started."
    # In line: the app's scheduler starts it as soon as nothing else is running.
    ctx.conn.execute(
        """UPDATE generation_run
           SET summary = summary || jsonb_build_object('waiting', jsonb_build_object(
                 'reason', %s::text, 'since', now(), 'by', %s::text))
           WHERE id = %s AND status IN ('queued', 'partial', 'stopped')""",
        (busy, actor, run_id),
    )
    return None, f"{busy}. Your {what} is saved and starts by itself when that ends."


@router.post("/generation/runs")
def start_run(body: mc.StartRun, ctx: DB) -> mc.StartedRun:
    actor = ctx.actor(body.actor)
    cfg = _apply_action(body.config, body.action)
    _check_config(ctx, cfg)
    preset_cfg = _preset_cfg(ctx, body.preset_id)
    # A preset saved from a contextual action already holds that action's configuration;
    # the run keeps the action so it does the same work (e.g. developing a brand).
    action = body.action or _preset_action(ctx, body.preset_id)
    # The run is committed on its own connection (same role and business) before the job
    # starts, because the job's process reads it.
    with (
        psycopg.connect(database_url(), autocommit=True, connect_timeout=5) as own,
        own.transaction(),
    ):
        own.execute("SET LOCAL ROLE factory_app")
        own.execute("SELECT set_config('app.business_id', %s, true)", (str(ctx.business_id),))
        prep = gr.create_run(
            own,
            ctx.business_id,
            cfg,
            requested_by=actor,
            preset_id=body.preset_id,
            preset_cfg=preset_cfg,
            action=action,
        )
    ctx.audit(actor, "run.create", str(prep.run_id), {"status": prep.status, "action": action})
    if cfg.direction_id is not None and cfg.project_id is not None:
        # The project works in the direction it was last generated from (ADR 0031).
        ctx.conn.execute(
            "UPDATE collection SET creative_direction_id = %s WHERE id = %s AND business_id = %s",
            (cfg.direction_id, cfg.project_id, ctx.business_id),
        )
    if cfg.art_direction is not None and cfg.art_direction.styles.picks:
        # The styles persist: the person's last used, and the project's (ADR 0034).
        from idea_factory.knowledge import style_library as sl

        blend = cfg.art_direction.styles.model_dump(mode="json")
        sl.remember(ctx.conn, ctx.business_id, "person", actor, blend, actor)
        if cfg.project_id is not None:
            sl.remember(ctx.conn, ctx.business_id, "project", str(cfg.project_id), blend, actor)
    job, message = None, "Recorded."
    if prep.status == "blocked":
        message = "Blocked: these constraints cannot be satisfied. Nothing was generated."
    elif body.start:
        job, message = _start_job(ctx, prep.run_id, cfg.quantity, actor)
    return mc.StartedRun(run=run_detail(ctx, prep.run_id), job=job, message=message)


# Partial and stopped runs resume: they make only what is still missing.
RESUMABLE = ("queued", "partial", "stopped")


@router.post("/generation/runs/{run_id}/start")
def start_recorded_run(run_id: UUID, body: mc.Acting, ctx: DB) -> mc.StartedRun:
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT status, config FROM generation_run WHERE id = %s AND business_id = %s",
        (run_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such run")
    if row[0] not in RESUMABLE:
        raise HTTPException(
            409, f"the run is {row[0]}; only a queued, partial or stopped run can be started"
        )
    job, message = _start_job(ctx, run_id, int(row[1].get("quantity", 1)), actor)
    ctx.audit(actor, "run.start", str(run_id), {"started": job is not None})
    return mc.StartedRun(run=run_detail(ctx, run_id), job=job, message=message)


# ---- quarantine ----------------------------------------------------------------------------


@router.get("/quarantine")
def quarantine(ctx: DB) -> list[mc.Quarantined]:
    out: list[mc.Quarantined] = []
    for kind, sql in (
        (
            "artwork",
            """SELECT w.id, w.title, coalesce(w.thumbnail_asset_id, w.master_asset_id),
                      (SELECT o.run_id FROM generation_output o WHERE o.artwork_id = w.id
                       LIMIT 1), w.created_at
               FROM artwork w WHERE w.business_id = %s AND w.status = 'quarantined'
               ORDER BY w.created_at DESC LIMIT 200""",
        ),
        (
            "idea",
            """SELECT i.id, v.title, NULL::uuid,
                      (SELECT o.run_id FROM generation_output o WHERE o.idea_id = i.id
                       LIMIT 1), i.created_at
               FROM idea i JOIN idea_version v ON v.idea_id = i.id
                    AND v.version = i.current_version
               WHERE i.business_id = %s AND i.status = 'quarantined'
               ORDER BY i.created_at DESC LIMIT 200""",
        ),
        (
            "asset",
            """SELECT a.id, coalesce(a.brief, a.kind), a.id,
                      (SELECT o.run_id FROM generation_output o WHERE o.asset_id = a.id
                       LIMIT 1), a.created_at
               FROM asset a WHERE a.business_id = %s AND a.status = 'quarantined'
               ORDER BY a.created_at DESC LIMIT 200""",
        ),
        (
            "brand",
            """SELECT b.id, b.name, NULL::uuid,
                      (SELECT o.run_id FROM generation_output o WHERE o.brand_id = b.id
                       LIMIT 1), b.created_at
               FROM brand b WHERE b.business_id = %s AND b.lifecycle_stage = 'quarantined'
               ORDER BY b.created_at DESC LIMIT 200""",
        ),
        (
            "universe",
            """SELECT u.id, u.name, NULL::uuid,
                      (SELECT o.run_id FROM generation_output o WHERE o.universe_id = u.id
                       LIMIT 1), u.created_at
               FROM universe u WHERE u.business_id = %s AND u.status = 'quarantined'
               ORDER BY u.created_at DESC LIMIT 200""",
        ),
        (
            "character",
            """SELECT k.id, k.name, k.reference_asset_id,
                      (SELECT o.run_id FROM generation_output o
                       WHERE o.universe_id = k.universe_id LIMIT 1), k.created_at
               FROM character k WHERE k.business_id = %s AND k.status = 'quarantined'
               ORDER BY k.created_at DESC LIMIT 200""",
        ),
    ):
        for r in ctx.conn.execute(sql, (ctx.business_id,)).fetchall():
            if kind in ("brand", "character", "universe"):
                # Concepts and characters are screened by name within their run.
                violations = _violations(ctx, "run_id = %s AND subject = %s", [r[3], r[1]])
            else:
                col = {"artwork": "artwork_id", "idea": "idea_id", "asset": "asset_id"}[kind]
                violations = _violations(ctx, f"{col} = %s", [r[0]])
            out.append(
                mc.Quarantined(
                    kind=kind,  # type: ignore[arg-type]
                    id=r[0],
                    title=r[1] or "",
                    thumbnail_asset_id=r[2],
                    run_id=r[3],
                    violations=violations,
                    created_at=r[4],
                )
            )
    return out


@router.post("/quarantine/release")
def release(body: mc.Release, ctx: DB) -> list[mc.Quarantined]:
    """A person decides a quarantined item may join the library after all. It returns as
    a draft (artwork) or active (idea); its violations stay on record."""
    actor = ctx.actor(body.actor)
    if body.kind == "artwork":
        row = ctx.conn.execute(
            "UPDATE artwork SET status = 'draft' WHERE id = %s AND business_id = %s "
            "AND status = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    elif body.kind == "asset":
        row = ctx.conn.execute(
            "UPDATE asset SET status = 'draft' WHERE id = %s AND business_id = %s "
            "AND status = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    elif body.kind == "brand":
        row = ctx.conn.execute(
            "UPDATE brand SET lifecycle_stage = 'concept' WHERE id = %s AND business_id = %s "
            "AND lifecycle_stage = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    elif body.kind == "universe":
        row = ctx.conn.execute(
            "UPDATE universe SET status = 'exploring' WHERE id = %s AND business_id = %s "
            "AND status = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    elif body.kind == "character":
        row = ctx.conn.execute(
            "UPDATE character SET status = 'active' WHERE id = %s AND business_id = %s "
            "AND status = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    else:
        row = ctx.conn.execute(
            "UPDATE idea SET status = 'active' WHERE id = %s AND business_id = %s "
            "AND status = 'quarantined' RETURNING id",
            (body.id, ctx.business_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "nothing quarantined with that id")
    col = {
        "artwork": "artwork_id",
        "idea": "idea_id",
        "asset": "asset_id",
        "brand": "brand_id",
        "universe": "universe_id",
    }.get(body.kind)
    if col:
        ctx.conn.execute(
            f"UPDATE generation_output SET state = 'accepted' WHERE {col} = %s",  # noqa: S608
            (body.id,),
        )
    ctx.audit(actor, "quarantine.release", f"{body.kind}:{body.id}", {"reason": body.reason})
    return quarantine(ctx)


# ---- capabilities (honest provider parameters) ---------------------------------------------


@router.get("/generation/capabilities")
def capabilities() -> mc.Capabilities:
    c = mc.Capability
    return mc.Capabilities(
        reasoning_backend="Claude Code CLI on the subscription",
        image_backend="Codex CLI built-in image generation on the ChatGPT subscription",
        parameters=[
            c(
                parameter="quantity",
                supported="yes",
                how="Exact number asked for; fewer may "
                "come back when outputs are excluded or duplicates are dropped.",
            ),
            c(
                parameter="output types, areas, distribution, weights",
                supported="yes",
                how="Planned by the factory before any call.",
            ),
            c(
                parameter="reasoning model and effort",
                supported="yes",
                how="Passed to Claude Code as --model / --effort.",
            ),
            c(
                parameter="image model",
                supported="no",
                how="Codex picks its built-in image model; it cannot be chosen.",
            ),
            c(
                parameter="resolution",
                supported="no",
                how="The image tool does not expose a size setting.",
            ),
            c(
                parameter="aspect ratio",
                supported="partial",
                how="Asked for in words (square, portrait, landscape); the image tool usually "
                "follows but it is not guaranteed.",
            ),
            c(
                parameter="style, subject, mood, palette",
                supported="partial",
                how="Written into the creative direction, not a provider parameter.",
            ),
            c(
                parameter="reference images",
                supported="yes",
                how="Attached to Codex as input images (up to 4, strongest roles first).",
            ),
            c(
                parameter="reference strength and roles",
                supported="partial",
                how="Expressed in words to the image model; it decides how closely to follow.",
            ),
            c(
                parameter="exclusions",
                supported="partial",
                how="In every prompt, then checked after generation by meaning and by looking at "
                "the image; strict violations are quarantined. Checks can miss things.",
            ),
            c(
                parameter="seed / exact repeatability",
                supported="no",
                how="Neither CLI exposes a seed.",
            ),
            c(
                parameter="visual analysis of artwork",
                supported="yes",
                how="Codex looks at the images and answers in text; recorded as visual. If it "
                "can't run, the profile is built from text and marked text-only.",
            ),
            c(
                parameter="schedules",
                supported="partial",
                how="Stored and authorized here; something must call `run-due` (e.g. Windows "
                "Task Scheduler). Nothing runs on a timer by itself.",
            ),
            c(
                parameter="budget / subscription limits",
                supported="yes",
                how="Usage gates pause runs at plan limits; max external calls caps each run; "
                "no paid API fallback.",
            ),
        ],
        notes=[
            "Every run uses the same emergency stop, mode caps and usage gates as other steps.",
            "Generated artwork, names and slogans are never cleared for commercial use "
            "automatically; name screening is preliminary and not legal clearance.",
        ],
        actions={k: v[0] for k, v in gr.ACTIONS.items()},
        output_types=dict(gr.OUTPUT_LABELS),
    )


# ---- concept development paths and brand sources ------------------------------------------


def _paths_for(ctx: Ctx, kind: str, item: UUID) -> mc.DevelopmentPaths:
    import hashlib

    c = ctx.conn
    if kind == "artwork":
        row = c.execute(
            """SELECT w.title, a.sha256, a.storage_path FROM artwork w
               JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s AND w.business_id = %s""",
            (item, ctx.business_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "no such artwork")
        title = row[0]
        path = asset_root(ctx) / row[2]
        unchanged = path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == row[1]
    else:
        row = c.execute(
            """SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id
                 AND v.version = i.current_version WHERE i.id = %s AND i.business_id = %s""",
            (item, ctx.business_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "no such idea")
        title, unchanged = row[0], True
    col = f"{kind}_id"
    brands = [
        mc.PathItem(
            kind="brand",
            id=r[0],
            title=r[1],
            relation=r[2],
            created_at=r[3],
            thumbnail_asset_id=r[4],
            detail=r[5] or "",
        )
        for r in c.execute(
            f"""SELECT b.id, b.name, s.relation, s.created_at,
                       (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
                        WHERE w.brand_id = b.id ORDER BY (w.mode = 'logo') DESC, w.created_at
                        LIMIT 1),
                       (SELECT bc.concept->>'tagline' FROM brand_concept bc
                        WHERE bc.brand_id = b.id ORDER BY bc.version DESC LIMIT 1)
                FROM brand_source s JOIN brand b ON b.id = s.brand_id
                WHERE s.{col} = %s ORDER BY s.created_at""",  # noqa: S608 - fixed column
            (item,),
        ).fetchall()
    ]
    projects = [
        mc.PathItem(kind="project", id=r[0], title=r[1], relation=r[2], created_at=r[3])
        for r in c.execute(
            f"""SELECT c.id, c.name, m.reference_role || ' (' || m.state || ')', m.added_at
                FROM collection_member m JOIN collection c ON c.id = m.collection_id
                WHERE m.{col} = %s ORDER BY m.added_at""",  # noqa: S608 - fixed column
            (item,),
        ).fetchall()
    ]
    runs = [
        mc.PathItem(
            kind="run",
            id=r[0],
            title=r[1] or "generation run",
            relation=r[2],
            created_at=r[3],
            detail=f"{r[4]} made",
        )
        for r in c.execute(
            """SELECT r.id, r.action, r.status, r.created_at,
                      (SELECT count(*) FROM generation_output o WHERE o.run_id = r.id)
               FROM generation_run r WHERE r.business_id = %s AND (
                   r.config->'source'->>'id' = %s
                   OR r.config->'similar_to' @> %s::jsonb
                   OR EXISTS (SELECT 1 FROM generation_output o WHERE o.run_id = r.id
                              AND o.source_ids ? %s))
               ORDER BY r.created_at DESC LIMIT 50""",
            (ctx.business_id, str(item), Jsonb([{"id": str(item)}]), str(item)),
        ).fetchall()
    ]
    derived: list[mc.PathItem] = []
    if kind == "artwork":
        derived = [
            mc.PathItem(
                kind="artwork",
                id=r[0],
                title=r[1],
                relation=r[2] or "derived",
                created_at=r[3],
                thumbnail_asset_id=r[4],
            )
            for r in c.execute(
                """SELECT w.id, w.title, w.relation_to_parent, w.created_at,
                          coalesce(w.thumbnail_asset_id, w.master_asset_id)
                   FROM artwork w WHERE w.parent_artwork_id = %s
                   UNION ALL
                   SELECT w.id, w.title, 'made in a run from it', w.created_at,
                          coalesce(w.thumbnail_asset_id, w.master_asset_id)
                   FROM generation_output o JOIN artwork w ON w.id = o.artwork_id
                   WHERE o.source_ids ? %s AND w.parent_artwork_id IS DISTINCT FROM %s
                   ORDER BY 4 DESC LIMIT 60""",
                (item, str(item), item),
            ).fetchall()
        ]
        derived += [
            mc.PathItem(
                kind="adaptation",
                id=r[0],
                title=f"{r[1]} {r[2]}",
                relation="product",
                created_at=r[3],
                thumbnail_asset_id=r[4],
            )
            for r in c.execute(
                """SELECT id, product_kind, placement, created_at, asset_id
                   FROM product_adaptation WHERE artwork_id = %s ORDER BY created_at""",
                (item,),
            ).fetchall()
        ]
    profile, _ = profile_view(ctx, pj.subject_key(kind, item))
    return mc.DevelopmentPaths(
        kind=kind,
        id=item,
        title=title,
        unchanged=unchanged,
        brands=brands,
        projects=projects,
        runs=runs,
        derived=derived,
        profile=profile,
    )


@router.get("/development/{kind}/{item_id}")
def development_paths(kind: str, item_id: UUID, ctx: DB) -> mc.DevelopmentPaths:
    if kind not in ("artwork", "idea"):
        raise HTTPException(404, "artwork or idea")
    return _paths_for(ctx, kind, item_id)


@router.get("/brands/{brand_id}/development")
def brand_development(brand_id: UUID, ctx: DB) -> mc.BrandDevelopment:
    c = ctx.conn
    if not c.execute(
        "SELECT 1 FROM brand WHERE id = %s AND business_id = %s", (brand_id, ctx.business_id)
    ).fetchone():
        raise HTTPException(404, "no such brand")
    sources = [
        mc.PathItem(
            kind=r[0],
            id=r[1],
            title=r[2] or "",
            relation=r[3],
            created_at=r[4],
            thumbnail_asset_id=r[5],
        )
        for r in c.execute(
            """SELECT CASE WHEN s.artwork_id IS NOT NULL THEN 'artwork'
                           WHEN s.idea_id IS NOT NULL THEN 'idea' ELSE 'project' END,
                      coalesce(s.artwork_id, s.idea_id, s.collection_id),
                      coalesce(w.title, v.title, k.name), s.relation, s.created_at,
                      coalesce(w.thumbnail_asset_id, w.master_asset_id)
               FROM brand_source s
               LEFT JOIN artwork w ON w.id = s.artwork_id
               LEFT JOIN idea i ON i.id = s.idea_id
               LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               LEFT JOIN collection k ON k.id = s.collection_id
               WHERE s.brand_id = %s ORDER BY s.created_at""",
            (brand_id,),
        ).fetchall()
    ]
    ws = c.execute(
        """SELECT id FROM collection WHERE brand_id = %s AND kind = 'project'
           AND parent_collection_id IS NULL ORDER BY created_at LIMIT 1""",
        (brand_id,),
    ).fetchone()
    screening = [
        mc.Screening(
            subject=r[0],
            kind=r[1],
            risk=r[2],
            findings=list(r[3] or []),
            method=r[4],
            still_needed=r[5],
            created_at=r[6],
        )
        for r in c.execute(
            """SELECT subject, kind, risk, findings, method, still_needed, created_at
               FROM name_screening WHERE brand_id = %s ORDER BY created_at DESC, id""",
            (brand_id,),
        ).fetchall()
    ]
    counts: dict[str, int] = dict(
        c.execute(
            """SELECT mode, count(*) FROM artwork WHERE brand_id = %s
               AND status <> ALL('{archived,rejected,quarantined}') GROUP BY mode""",
            (brand_id,),
        ).fetchall()
    )
    collections = c.execute(
        "SELECT count(*) FROM collection WHERE brand_id = %s AND kind = 'collection'", (brand_id,)
    ).fetchone()
    gaps = []
    if not counts.get("logo"):
        gaps.append("No logo or symbol artwork yet.")
    if sum(v for k, v in counts.items() if k != "logo") < 4:
        gaps.append("Fewer than 4 pieces of brand artwork: the portfolio is thin.")
    if not collections or not collections[0]:
        gaps.append("No clothing or product collection yet.")
    if not any(s.kind == "brand_name" for s in screening):
        gaps.append("The brand name has not been screened yet.")
    elif any(s.risk in ("medium", "high") for s in screening if s.kind == "brand_name"):
        gaps.append("The name screening found a possible conflict: review before any launch.")
    return mc.BrandDevelopment(
        brand_id=brand_id,
        sources=sources,
        workspace_project_id=ws[0] if ws else None,
        screening=screening,
        runs=run_summaries(ctx, "r.config->>'brand_id' = %s", [str(brand_id)]),
        gaps=gaps,
    )


@router.post("/brands/{brand_id}/sources")
def add_brand_source(brand_id: UUID, body: mc.BrandSourceIn, ctx: DB) -> mc.BrandDevelopment:
    """Add an artwork, idea or project to an existing brand. The source itself is unchanged;
    artwork is also placed in the brand's workspace project as a reference."""
    actor = ctx.actor(body.actor)
    table = {"project": "collection"}.get(body.kind, body.kind)
    if (
        not ctx.conn.execute(
            "SELECT 1 FROM brand WHERE id = %s AND business_id = %s", (brand_id, ctx.business_id)
        ).fetchone()
        or not ctx.conn.execute(
            f"SELECT 1 FROM {table} WHERE id = %s AND business_id = %s",  # noqa: S608
            (body.id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such brand or source")
    col = {"artwork": "artwork_id", "idea": "idea_id", "project": "collection_id"}[body.kind]
    ctx.conn.execute(
        f"""INSERT INTO brand_source (brand_id, business_id, {col}, relation, created_by)
            VALUES (%s, %s, %s, 'added', %s) ON CONFLICT DO NOTHING""",  # noqa: S608
        (brand_id, ctx.business_id, body.id, actor),
    )
    if body.kind in ("artwork", "idea"):
        ws = ctx.conn.execute(
            """SELECT id FROM collection WHERE brand_id = %s AND kind = 'project'
               AND parent_collection_id IS NULL ORDER BY created_at LIMIT 1""",
            (brand_id,),
        ).fetchone()
        if ws is None:
            name = ctx.conn.execute("SELECT name FROM brand WHERE id = %s", (brand_id,)).fetchone()
            wid = pj.create_project(
                ctx.conn,
                ctx.business_id,
                name=f"{name[0] if name else 'Brand'} workspace",
                by=actor,
                folder="Brands",
                brand_id=brand_id,
                intake="auto",
            )
            pj.add_members(ctx.conn, ctx.business_id, wid, [("brand", brand_id)], by=actor)
        else:
            wid = ws[0]
        pj.add_members(
            ctx.conn,
            ctx.business_id,
            wid,
            [(body.kind, body.id)],
            by=actor,
            role="style",
            strength=0.6,
        )
    ctx.audit(actor, "brand.source", str(brand_id), {"kind": body.kind, "id": str(body.id)})
    return brand_development(brand_id, ctx)


@router.post("/analyze")
def analyze(body: mc.AnalyzeRequest, ctx: DB) -> Any:
    """Start the analysis job that builds a creative (concept) profile."""
    from idea_factory.api.routes import start_job

    req = JobRequest(
        actor=body.actor,
        kind="analyze",
        subject_kind=body.kind,
        subject_id=body.id,
        member_ids=body.member_ids,
        text_only=body.text_only,
    )
    return start_job(req, ctx)
