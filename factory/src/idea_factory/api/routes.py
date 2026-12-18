"""Command center endpoints (M3). Thin layer over the factory modules; no business rules
that the workers do not also obey live only here."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from psycopg import sql
from psycopg.types.json import Jsonb

from idea_factory.api import models as m
from idea_factory.api import notifications as nf
from idea_factory.api.context import (
    DB,
    DEFAULT_CEILING_USD,
    DEFAULT_REVIEW_CAPACITY,
    Ctx,
)
from idea_factory.api.jobs import (
    ACTIVE_SQL,
    JOBS,
    JobError,
    active_operations,
    command_args,
    effective_count,
    waiting_reason,
)
from idea_factory.api.notifications import Show
from idea_factory.knowledge import semantic as sem
from idea_factory.knowledge.embeddings import (
    DEFAULT_MODEL,
    SEMANTIC_DEFAULT,
    SEMANTIC_MODELS,
    active_embedder,
    active_model,
    combine_lexical,
    get_embedder,
    method,
    thresholds_for,
)
from idea_factory.knowledge.ideas import IdeaError, Layer, move_layer, record_feedback
from idea_factory.knowledge.metrics import compute
from idea_factory.knowledge.search import SearchFilters, search
from idea_factory.knowledge.themes import ThemeError, rename_theme, undo_change
from idea_factory.ops.controls import Mode, current_mode, set_mode
from idea_factory.ops.usage_gate import PgUsageGate, headroom_policy, save_headroom

# Backends whose model is chosen by the tool itself (Codex's built-in image generator).
FIXED_MODEL_BACKENDS = frozenset({"codex_cli"})
LAYERS = [layer.value for layer in Layer]

router = APIRouter(prefix="/api")


def asset_root(ctx: Ctx) -> Path:
    """The one asset folder shared by the app and the command line.

    The `assets.root` setting (an absolute path in the database) wins, so every process
    reading the same database finds the same files; FACTORY_ASSET_ROOT is the fallback.
    """
    import os

    configured = ctx.setting("assets.root")
    if isinstance(configured, str) and configured.strip():
        return Path(configured).resolve()
    return Path(os.environ.get("FACTORY_ASSET_ROOT", "assets")).resolve()


def _review_capacity(ctx: Ctx) -> int:
    value = ctx.setting("review.capacity_per_week", DEFAULT_REVIEW_CAPACITY)
    return int(value)


def _themes_for(ctx: Ctx, ids: list[UUID]) -> dict[UUID, list[m.ThemeRef]]:
    out: dict[UUID, list[m.ThemeRef]] = defaultdict(list)
    if not ids:
        return out
    for idea_id, theme_id, name in ctx.conn.execute(
        """SELECT mb.idea_id, t.id, t.name FROM theme_membership mb
           JOIN theme t ON t.id = mb.theme_id
           WHERE mb.idea_id = ANY(%s) AND mb.removed_at IS NULL ORDER BY t.name""",
        (ids,),
    ):
        out[idea_id].append(m.ThemeRef(id=theme_id, name=name))
    return out


IDEA_COLUMNS = """i.id, v.title, v.summary, i.lane::text, i.layer::text, i.status, i.created_at,
    (SELECT a.id FROM asset a WHERE a.idea_id = i.id
     AND a.status NOT IN ('rejected', 'quarantined')
     ORDER BY (a.status = 'approved') DESC, a.created_at DESC LIMIT 1)"""
IDEA_FROM = """FROM idea i JOIN idea_version v
    ON v.idea_id = i.id AND v.version = i.current_version"""


def _summaries(ctx: Ctx, rows: list[tuple[Any, ...]]) -> list[m.IdeaSummary]:
    themes = _themes_for(ctx, [r[0] for r in rows])
    return [
        m.IdeaSummary(
            id=r[0],
            title=r[1],
            summary=r[2],
            lane=r[3],
            layer=r[4],
            status=r[5],
            created_at=r[6],
            asset_id=r[7],
            themes=themes.get(r[0], []),
        )
        for r in rows
    ]


# ---- status and controls --------------------------------------------------------------


@router.get("/status")
def status(ctx: DB) -> m.Status:
    c = ctx.conn
    mode_row = c.execute(
        "SELECT mode, epoch, changed_by, reason, changed_at FROM control_state "
        "WHERE environment = %s",
        (ctx.env,),
    ).fetchone()
    if mode_row is None:
        raise HTTPException(503, "no control row: run the `setup` command")
    counts: dict[str, int] = dict(
        c.execute(
            "SELECT status, count(*) FROM idea WHERE business_id = %s GROUP BY status",
            (ctx.business_id,),
        ).fetchall()
    )
    by_layer = {layer: 0 for layer in LAYERS}
    by_layer.update(
        c.execute(
            "SELECT layer::text, count(*) FROM idea WHERE business_id = %s AND status = 'active' "
            "GROUP BY layer",
            (ctx.business_id,),
        ).fetchall()
    )
    by_lane: dict[str, int] = dict(
        c.execute(
            "SELECT lane::text, count(*) FROM idea WHERE business_id = %s AND status = 'active' "
            "GROUP BY lane",
            (ctx.business_id,),
        ).fetchall()
    )

    def scalar(q: str, *p: object) -> int:
        row = c.execute(q, p).fetchone()
        return int(row[0]) if row else 0

    controls = [
        m.ControlEvent(
            from_mode=r[0], to_mode=r[1], actor=r[2], reason=r[3], at=r[4], armed=len(r[5])
        )
        for r in c.execute(
            """SELECT from_mode, to_mode, actor, reason, at, armed_at_commit FROM control_event
               WHERE environment = %s ORDER BY id DESC LIMIT 6""",
            (ctx.env,),
        )
    ]
    return m.Status(
        environment=ctx.env,
        business_id=ctx.business_id,
        mode=mode_row[0],
        epoch=mode_row[1],
        mode_changed_by=mode_row[2],
        mode_reason=mode_row[3],
        mode_changed_at=mode_row[4],
        ideas_total=sum(counts.values()),
        ideas_active=counts.get("active", 0),
        ideas_duplicate=counts.get("duplicate", 0),
        ideas_archived=counts.get("archived", 0),
        by_layer=by_layer,
        by_lane=by_lane,
        themes_active=scalar(
            "SELECT count(*) FROM theme WHERE business_id = %s AND status = 'active'",
            ctx.business_id,
        ),
        unsorted=scalar(
            """SELECT count(*) FROM idea i WHERE i.business_id = %s AND i.status = 'active'
               AND NOT EXISTS (SELECT 1 FROM theme_membership mb
                               WHERE mb.idea_id = i.id AND mb.removed_at IS NULL)""",
            ctx.business_id,
        ),
        assets=scalar("SELECT count(*) FROM asset WHERE business_id = %s", ctx.business_id),
        review_waiting=len(_review_rows(ctx, approved=False)),
        review_capacity=_review_capacity(ctx),
        review_added_7d=_added_to_review_7d(ctx),
        gates=_gates(ctx),
        operations_active=active_operations(c, ctx.env),
        recent_controls=controls,
        operators=ctx.operators(),
    )


@router.post("/control")
def control(body: m.ControlRequest, ctx: DB) -> m.Status:
    actor = ctx.actor(body.actor)
    target = {
        "pause": Mode.PAUSED,
        "stop": Mode.STOPPED,
        "emergency": Mode.EMERGENCY,
        "resume": Mode.RUNNING,
    }[body.action]
    set_mode(ctx.conn, ctx.env, target, actor=actor, reason=body.reason)
    # Pause only holds new work; running jobs finish their current step. Stop and
    # emergency end running jobs.
    if target in (Mode.STOPPED, Mode.EMERGENCY):
        JOBS.cancel_all(f"{body.action} by {actor}")
    return status(ctx)


# ---- ideas ----------------------------------------------------------------------------


@router.get("/ideas")
def list_ideas(
    ctx: DB,
    q: str | None = None,
    lane: str | None = None,
    layer: str | None = None,
    theme: UUID | None = None,
    status: str = "active",
    limit: Annotated[int, Query(ge=1, le=200)] = 48,
    offset: Annotated[int, Query(ge=0)] = 0,
    viewer: Annotated[str, Query(description="whose new/read state to use")] = "",
    show: Annotated[Show, Query(description="all, new, recent, updated or viewed")] = "all",
    notification: Annotated[int | None, Query(description="only this batch")] = None,
) -> m.IdeaPage:
    who = nf.viewer(ctx, viewer) if (viewer or ctx.signed_in or show != "all") else ""
    page = _list_ideas(ctx, q, lane, layer, theme, status, limit, offset, who, show, notification)
    fresh = nf.new_ids(ctx, who, "idea", [i.id for i in page.items])
    for item in page.items:
        item.is_new = item.id in fresh
    return page


def _list_ideas(
    ctx: Ctx,
    q: str | None,
    lane: str | None,
    layer: str | None,
    theme: UUID | None,
    status: str,
    limit: int,
    offset: int,
    who: str,
    show: Show,
    notification: int | None,
) -> m.IdeaPage:
    # Batch and show filters apply to search results too.
    extra_where: list[str] = []
    extra_params: list[object] = []
    if notification is not None:
        extra_where.append("i.id = ANY(%s)")
        extra_params.append(nf.notification_member_ids(ctx, notification, "idea"))
    if show != "all":
        clause, extra = nf.item_filter(ctx, who, "idea", "i.id", show)
        extra_where.append(clause.replace("{created}", "i.created_at"))
        extra_params += extra
    if q and q.strip():
        # With a filter, look at more candidates so matches inside it are not cut off.
        wide = max(limit, 500) if extra_where else limit
        hits = search(
            ctx.conn,
            ctx.business_id,
            q.strip(),
            active_embedder(ctx.conn, ctx.env)[0],
            filters=SearchFilters(
                layers=[layer] if layer else (),
                lanes=[lane] if lane else (),
                theme_id=theme,
                statuses=[status],
            ),
            k=wide,
            candidates=max(50, wide),
        )
        scores = {h.idea_id: h.score for h in hits}
        cond = " AND ".join(["i.id = ANY(%s)", *extra_where])
        rows = ctx.conn.execute(
            f"SELECT {IDEA_COLUMNS} {IDEA_FROM} WHERE {cond}",
            [list(scores), *extra_params],
        ).fetchall()
        items = _summaries(ctx, rows)
        for item in items:
            item.score = scores[item.id]
        items.sort(key=lambda it: -(it.score or 0))
        items = items[:limit]
        return m.IdeaPage(items=items, total=len(items), query=q)

    where = ["i.business_id = %s", "i.status = %s"]
    params: list[object] = [ctx.business_id, status]
    if lane:
        where.append("i.lane::text = %s")
        params.append(lane)
    if layer:
        where.append("i.layer::text = %s")
        params.append(layer)
    if theme:
        where.append(
            "EXISTS (SELECT 1 FROM theme_membership mb WHERE mb.idea_id = i.id "
            "AND mb.theme_id = %s AND mb.removed_at IS NULL)"
        )
        params.append(theme)
    where += extra_where
    params += extra_params
    cond = " AND ".join(where)
    total_row = ctx.conn.execute(f"SELECT count(*) {IDEA_FROM} WHERE {cond}", params).fetchone()
    rows = ctx.conn.execute(
        f"SELECT {IDEA_COLUMNS} {IDEA_FROM} WHERE {cond} "
        "ORDER BY i.created_at DESC, i.id LIMIT %s OFFSET %s",
        [*params, limit, offset],
    ).fetchall()
    return m.IdeaPage(
        items=_summaries(ctx, rows), total=int(total_row[0]) if total_row else 0, query=None
    )


def _asset_summaries(ctx: Ctx, where: str, params: list[object]) -> list[m.AssetSummary]:
    return [
        m.AssetSummary(
            id=r[0],
            idea_id=r[1],
            idea_title=r[2],
            parent_id=r[3],
            kind=r[4],
            status=r[5],
            width=r[6],
            height=r[7],
            brief=r[8],
            provider=r[9],
            model=r[10],
            created_at=r[11],
        )
        for r in ctx.conn.execute(
            f"""SELECT a.id, a.idea_id, v.title, a.parent_id, a.kind, a.status, a.width,
                      a.height, a.brief, a.provider, a.model, a.created_at
               FROM asset a LEFT JOIN idea i ON i.id = a.idea_id
               LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               WHERE a.business_id = %s AND a.status <> 'quarantined' AND {where}
               ORDER BY a.created_at DESC""",  # noqa: S608
            [ctx.business_id, *params],
        )
    ]


@router.get("/ideas/{idea_id}")
def get_idea(idea_id: UUID, ctx: DB) -> m.IdeaDetail:
    c = ctx.conn
    row = c.execute(
        """SELECT i.id, v.title, v.summary, v.body, i.lane::text, i.layer::text, i.status,
                  i.duplicate_of, v.version, v.model, v.prompt_version, i.created_at
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE i.id = %s""",
        (idea_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such idea")
    body = row[3] if isinstance(row[3], dict) else {}
    facets: dict[str, list[str]] = defaultdict(list)
    for facet, value in c.execute(
        "SELECT facet, value FROM idea_facet WHERE idea_id = %s ORDER BY facet, value", (idea_id,)
    ):
        facets[facet].append(value)
    claims = [
        m.Claim(
            field=r[0],
            statement=r[1],
            provenance=r[2],
            confidence=float(r[3]) if r[3] is not None else None,
            inputs=r[4],
            sources=r[5],
            model=r[6],
        )
        for r in c.execute(
            """SELECT field, statement, provenance::text, confidence, inputs, sources, model
               FROM claim WHERE idea_id = %s AND version = %s ORDER BY id""",
            (idea_id, row[8]),
        )
    ]
    related = [
        m.Related(
            id=r[0], title=r[1], kind=r[2], direction=r[3], score=float(r[4]) if r[4] else None
        )
        for r in c.execute(
            """SELECT e.target_id, v.title, e.kind, 'out', e.score FROM idea_edge e
                 JOIN idea i ON i.id = e.target_id
                 JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
                 WHERE e.source_id = %s
               UNION ALL
               SELECT e.source_id, v.title, e.kind, 'in', e.score FROM idea_edge e
                 JOIN idea i ON i.id = e.source_id
                 JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
                 WHERE e.target_id = %s
               ORDER BY 5 DESC NULLS LAST LIMIT 30""",
            (idea_id, idea_id),
        )
    ]
    feedback = [
        m.Feedback(rating=r[0], note=r[1], actor=r[2], created_at=r[3])
        for r in c.execute(
            "SELECT rating, note, actor, created_at FROM idea_feedback WHERE idea_id = %s "
            "ORDER BY created_at DESC",
            (idea_id,),
        )
    ]
    history = [
        m.LayerEvent(from_layer=r[0], to_layer=r[1], reason=r[2], actor=r[3], created_at=r[4])
        for r in c.execute(
            """SELECT from_layer::text, to_layer::text, reason, actor, created_at
               FROM idea_layer_event WHERE idea_id = %s ORDER BY id DESC""",
            (idea_id,),
        )
    ]
    return m.IdeaDetail(
        id=row[0],
        title=row[1],
        summary=row[2],
        description=body.get("description"),
        offer=_offer(body.get("offer")),
        lane=row[4],
        layer=row[5],
        status=row[6],
        duplicate_of=row[7],
        version=row[8],
        model=row[9],
        prompt_version=row[10],
        created_at=row[11],
        themes=_themes_for(ctx, [idea_id]).get(idea_id, []),
        facets=dict(facets),
        claims=claims,
        related=related,
        assets=_asset_summaries(ctx, "a.idea_id = %s", [idea_id]),
        feedback=feedback,
        history=history,
        decisions=_decisions(ctx, idea_id=idea_id),
    )


def _offer(raw: Any) -> m.OfferOut | None:
    try:
        return m.OfferOut.model_validate(raw) if isinstance(raw, dict) else None
    except ValueError:
        return None


@router.post("/ideas/{idea_id}/feedback")
def add_feedback(idea_id: UUID, body: m.FeedbackRequest, ctx: DB) -> m.IdeaDetail:
    actor = ctx.actor(body.actor)
    note = (body.note or "").strip() or None
    if body.rating is None and note is None:
        raise HTTPException(422, "give a rating, a note, or both")
    record_feedback(ctx.conn, idea_id, actor=actor, rating=body.rating, note=note)
    return get_idea(idea_id, ctx)


def _set_status(ctx: Ctx, idea_id: UUID, new: str, actor: str, reason: str) -> None:
    row = ctx.conn.execute(
        "SELECT status FROM idea WHERE id = %s FOR UPDATE", (idea_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such idea")
    if row[0] == "duplicate":
        raise HTTPException(409, "duplicates keep their status; open the original instead")
    ctx.conn.execute(
        "UPDATE idea SET status = %s, updated_at = now() WHERE id = %s", (new, idea_id)
    )
    record_feedback(ctx.conn, idea_id, actor=actor, note=f"{new.capitalize()}: {reason}")
    ctx.audit(actor, f"idea.{new}", str(idea_id), {"reason": reason, "from": row[0]})


@router.post("/ideas/{idea_id}/archive")
def archive_idea(idea_id: UUID, body: m.Reasoned, ctx: DB) -> m.IdeaDetail:
    _set_status(ctx, idea_id, "archived", ctx.actor(body.actor), body.reason)
    return get_idea(idea_id, ctx)


@router.post("/ideas/{idea_id}/restore")
def restore_idea(idea_id: UUID, body: m.Reasoned, ctx: DB) -> m.IdeaDetail:
    _set_status(ctx, idea_id, "active", ctx.actor(body.actor), body.reason)
    return get_idea(idea_id, ctx)


# ---- review ---------------------------------------------------------------------------


def _decisions(ctx: Ctx, *, idea_id: UUID | None = None, limit: int = 30) -> list[m.Decision]:
    where, params = ("idea_id = %s", [idea_id]) if idea_id else ("true", [])
    return [
        m.Decision(decision=r[0], note=r[1], actor=r[2], created_at=r[3])
        for r in ctx.conn.execute(
            f"""SELECT decision, note, actor, created_at FROM review_decision
                WHERE business_id = %s AND {where} ORDER BY id DESC LIMIT %s""",  # noqa: S608
            [ctx.business_id, *params, limit],
        )
    ]


def _added_to_review_7d(ctx: Ctx) -> int:
    row = ctx.conn.execute(
        """SELECT count(*) FROM idea_layer_event WHERE business_id = %s
           AND to_layer = 'human_review' AND created_at > now() - interval '7 days'""",
        (ctx.business_id,),
    ).fetchone()
    return int(row[0]) if row else 0


def _review_rows(ctx: Ctx, *, approved: bool) -> list[tuple[Any, ...]]:
    """Ideas in the review layer: without a decision since they arrived, or approved."""
    latest = """(SELECT d.decision FROM review_decision d WHERE d.idea_id = i.id
                 AND d.created_at >= coalesce(ev.created_at, i.created_at)
                 ORDER BY d.id DESC LIMIT 1)"""
    cond = f"{latest} = 'approve'" if approved else f"{latest} IS NULL"
    return ctx.conn.execute(
        f"""SELECT {IDEA_COLUMNS}, ev.actor, ev.created_at, ev.reason {IDEA_FROM}
            LEFT JOIN LATERAL (SELECT actor, created_at, reason FROM idea_layer_event e
                               WHERE e.idea_id = i.id AND e.to_layer = 'human_review'
                               ORDER BY e.id DESC LIMIT 1) ev ON true
            WHERE i.business_id = %s AND i.status = 'active' AND i.layer = 'human_review'
              AND {cond}
            ORDER BY ev.created_at NULLS FIRST""",  # noqa: S608
        (ctx.business_id,),
    ).fetchall()


def _developments(ctx: Ctx, ids: list[UUID]) -> dict[UUID, m.DevelopmentSummary]:
    """Latest development packet per idea. A packet that no longer matches the schema is
    left off the card rather than shown half-read."""
    from pydantic import ValidationError

    from idea_factory.generation.development import Packet

    out: dict[UUID, m.DevelopmentSummary] = {}
    if not ids:
        return out
    for idea_id, version, raw in ctx.conn.execute(
        """SELECT DISTINCT ON (idea_id) idea_id, version, packet FROM idea_development
           WHERE idea_id = ANY(%s) ORDER BY idea_id, version DESC""",
        (ids,),
    ):
        raw = dict(raw or {})
        labels = raw.pop("provenance", None) or {}
        try:
            p = Packet.model_validate(raw)
        except ValidationError:
            continue
        low, high = sorted(p.price_hypothesis_usd)
        out[idea_id] = m.DevelopmentSummary(
            version=version,
            next_validation_step=p.next_validation_step,
            price_low_usd=low,
            price_high_usd=high,
            price_label=str(labels.get("price_hypothesis_usd", "speculation")),
            unit_cost_total_usd=round(sum(c.estimate_usd for c in p.unit_cost_estimate), 2),
            unit_cost_label=str(labels.get("unit_cost_estimate", "estimate")),
            unit_cost_lines=[m.CostLine(**c.model_dump()) for c in p.unit_cost_estimate],
            capabilities=[m.CapabilityNeed(**c.model_dump()) for c in p.capabilities],
            capabilities_label=str(labels.get("capabilities", "no equipment assumed owned")),
            product_spec=p.product_spec,
            risks=p.risks,
            open_questions=p.open_questions,
        )
    return out


def _review_items(ctx: Ctx, rows: list[tuple[Any, ...]]) -> list[m.ReviewItem]:
    base = _summaries(ctx, [r[:8] for r in rows])
    dev = _developments(ctx, [s.id for s in base])
    return [
        m.ReviewItem(
            **s.model_dump(),
            sent_by=r[8],
            sent_at=r[9],
            sent_reason=r[10],
            development=dev.get(s.id),
        )
        for s, r in zip(base, rows, strict=True)
    ]


@router.get("/review")
def review_queue(ctx: DB) -> m.ReviewQueue:
    return m.ReviewQueue(
        waiting=_review_items(ctx, _review_rows(ctx, approved=False)),
        approved=_review_items(ctx, _review_rows(ctx, approved=True)),
        capacity_per_week=_review_capacity(ctx),
        added_7d=_added_to_review_7d(ctx),
        recent=_decisions(ctx),
    )


@router.post("/ideas/{idea_id}/send-to-review")
def send_to_review(idea_id: UUID, body: m.SendToReview, ctx: DB) -> m.IdeaDetail:
    actor = ctx.actor(body.actor)
    # Serialize capacity checks so two people cannot both take the last slot.
    ctx.conn.execute("SELECT pg_advisory_xact_lock(hashtext('review_capacity'))")
    capacity, added = _review_capacity(ctx), _added_to_review_7d(ctx)
    if added >= capacity and not body.override_capacity:
        raise HTTPException(
            409,
            f"this week's review capacity is used ({added} of {capacity}); "
            "raise it in Settings or override for this idea",
        )
    row = ctx.conn.execute("SELECT status FROM idea WHERE id = %s", (idea_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "no such idea")
    if row[0] != "active":
        raise HTTPException(409, f"only active ideas can be reviewed (this one is {row[0]})")
    move_layer(ctx.conn, idea_id, Layer.HUMAN_REVIEW, reason=body.reason, actor=actor)
    if added >= capacity:
        ctx.audit(actor, "review.capacity_override", str(idea_id), {"added_7d": added})
    return get_idea(idea_id, ctx)


def _layer_before_review(ctx: Ctx, idea_id: UUID) -> Layer:
    prev = ctx.conn.execute(
        """SELECT from_layer::text FROM idea_layer_event WHERE idea_id = %s
           AND to_layer = 'human_review' ORDER BY id DESC LIMIT 1""",
        (idea_id,),
    ).fetchone()
    return Layer(prev[0]) if prev and prev[0] else Layer.RAW


@router.post("/ideas/{idea_id}/decision")
def decide(idea_id: UUID, body: m.DecisionRequest, ctx: DB) -> m.ReviewQueue:
    actor = ctx.actor(body.actor)
    note = body.note.strip()
    if body.decision != "approve" and not note:
        raise HTTPException(422, "say why, so the factory can learn from it")
    row = ctx.conn.execute(
        "SELECT business_id, layer::text, status FROM idea WHERE id = %s FOR UPDATE", (idea_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such idea")
    if row[1] != "human_review" or row[2] != "active":
        raise HTTPException(409, "this idea is not waiting for review")
    # Approval leaves layer and status unchanged, so also refuse a second decision on
    # the same arrival in review (e.g. a stale tab declining an idea just approved).
    decided = ctx.conn.execute(
        """SELECT d.decision FROM review_decision d WHERE d.idea_id = %s
           AND d.created_at >= coalesce(
             (SELECT e.created_at FROM idea_layer_event e WHERE e.idea_id = %s
              AND e.to_layer = 'human_review' ORDER BY e.id DESC LIMIT 1),
             (SELECT i.created_at FROM idea i WHERE i.id = %s))
           ORDER BY d.id DESC LIMIT 1""",
        (idea_id, idea_id, idea_id),
    ).fetchone()
    if decided is not None:
        done = {"approve": "approved", "decline": "declined", "return": "sent back"}[decided[0]]
        raise HTTPException(409, f"this idea was already {done}; refresh the queue")
    ctx.conn.execute(
        """INSERT INTO review_decision (idea_id, business_id, decision, note, actor)
           VALUES (%s, %s, %s, %s, %s)""",
        (idea_id, row[0], body.decision, note, actor),
    )
    if body.decision == "decline":
        # Leave the review layer before archiving, so a later restore puts the idea back
        # where it came from and it can be sent to review again (history is kept).
        move_layer(
            ctx.conn,
            idea_id,
            _layer_before_review(ctx, idea_id),
            reason=f"declined in review: {note}",
            actor=actor,
        )
        _set_status(ctx, idea_id, "archived", actor, f"declined in review: {note}")
    elif body.decision == "return":
        back = _layer_before_review(ctx, idea_id)
        move_layer(ctx.conn, idea_id, back, reason=f"returned from review: {note}", actor=actor)
    ctx.audit(actor, f"review.{body.decision}", str(idea_id), {"note": note})
    return review_queue(ctx)


# ---- themes ---------------------------------------------------------------------------


@router.get("/themes")
def themes(ctx: DB) -> m.Themes:
    c = ctx.conn
    rows = [
        m.Theme(
            id=r[0], name=r[1], description=r[2], ideas=r[3], aliases=r[4] or [], created_at=r[5]
        )
        for r in c.execute(
            """SELECT t.id, t.name, t.description,
                      (SELECT count(*) FROM theme_membership mb JOIN idea i ON i.id = mb.idea_id
                       WHERE mb.theme_id = t.id AND mb.removed_at IS NULL
                         AND i.status = 'active'),
                      (SELECT array_agg(alias ORDER BY alias) FROM theme_alias a
                       WHERE a.theme_id = t.id),
                      t.created_at
               FROM theme t WHERE t.business_id = %s AND t.status = 'active'
               ORDER BY 4 DESC, t.name""",
            (ctx.business_id,),
        )
    ]
    unsorted = c.execute(
        """SELECT count(*) FROM idea i WHERE i.business_id = %s AND i.status = 'active'
           AND NOT EXISTS (SELECT 1 FROM theme_membership mb
                           WHERE mb.idea_id = i.id AND mb.removed_at IS NULL)""",
        (ctx.business_id,),
    ).fetchone()
    changes = [
        m.ThemeChange(
            id=r[0],
            theme_id=r[1],
            kind=r[2],
            name_before=r[3],
            name_after=r[4],
            actor=r[5],
            reason=r[6],
            created_at=r[7],
            undone=r[8],
            undoable=r[2] in ("rename", "merge") and not r[8],
        )
        for r in c.execute(
            """SELECT ch.id, ch.theme_id, ch.kind, ch.before->>'name', ch.after->>'name',
                      ch.actor, ch.reason, ch.created_at,
                      EXISTS (SELECT 1 FROM theme_change u WHERE u.undoes = ch.id)
               FROM theme_change ch WHERE ch.business_id = %s ORDER BY ch.id DESC LIMIT 60""",
            (ctx.business_id,),
        )
    ]
    return m.Themes(themes=rows, unsorted=int(unsorted[0]) if unsorted else 0, changes=changes)


@router.post("/themes/{theme_id}/rename")
def rename(theme_id: UUID, body: m.RenameRequest, ctx: DB) -> m.Themes:
    actor = ctx.actor(body.actor)
    try:
        rename_theme(ctx.conn, theme_id, body.name, actor=actor, reason=body.reason)
    except ThemeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return themes(ctx)


@router.post("/themes/changes/{change_id}/undo")
def undo(change_id: int, body: m.Reasoned, ctx: DB) -> m.Themes:
    actor = ctx.actor(body.actor)
    try:
        undo_change(ctx.conn, change_id, actor=actor, reason=body.reason)
    except ThemeError as exc:
        raise HTTPException(409, str(exc)) from exc
    return themes(ctx)


# ---- studio ---------------------------------------------------------------------------


@router.get("/assets")
def list_assets(ctx: DB, status: str | None = None) -> list[m.AssetSummary]:
    if status:
        return _asset_summaries(ctx, "a.status = %s", [status])
    return _asset_summaries(ctx, "true", [])


def _asset_detail(ctx: Ctx, asset_id: UUID) -> m.AssetDetail:
    found = _asset_summaries(ctx, "a.id = %s", [asset_id])
    if not found:
        raise HTTPException(404, "no such asset")
    row = ctx.conn.execute(
        "SELECT prompt, prompt_version, license_terms, mime, bytes FROM asset WHERE id = %s",
        (asset_id,),
    ).fetchone()
    assert row is not None  # noqa: S101 (found above)
    notes = [
        m.AssetNote(actor=r[0], note=r[1], created_at=r[2])
        for r in ctx.conn.execute(
            "SELECT actor, note, created_at FROM asset_note WHERE asset_id = %s ORDER BY id DESC",
            (asset_id,),
        )
    ]
    children = [
        r[0]
        for r in ctx.conn.execute(
            "SELECT id FROM asset WHERE parent_id = %s ORDER BY created_at", (asset_id,)
        )
    ]
    return m.AssetDetail(
        **found[0].model_dump(),
        prompt=row[0],
        prompt_version=row[1],
        license_terms=row[2],
        mime=row[3],
        bytes=row[4],
        notes=notes,
        children=children,
    )


@router.get("/assets/{asset_id}")
def get_asset(asset_id: UUID, ctx: DB) -> m.AssetDetail:
    return _asset_detail(ctx, asset_id)


@router.get("/assets/{asset_id}/file", response_class=FileResponse)
def asset_file(asset_id: UUID, ctx: DB) -> FileResponse:
    row = ctx.conn.execute(
        "SELECT storage_path, mime FROM asset WHERE id = %s", (asset_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such asset")
    root = asset_root(ctx)
    path = (root / str(row[0])).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(400, "asset path is outside the asset store")
    if not path.is_file():
        raise HTTPException(404, f"the file is missing from the asset store ({root})")
    return FileResponse(path, media_type=str(row[1]), headers={"Cache-Control": "max-age=3600"})


@router.post("/assets/{asset_id}/status")
def set_asset_status(asset_id: UUID, body: m.AssetStatusRequest, ctx: DB) -> m.AssetDetail:
    actor = ctx.actor(body.actor)
    held = ctx.conn.execute(
        "SELECT status = 'quarantined' FROM asset WHERE id = %s", (asset_id,)
    ).fetchone()
    if held and held[0]:
        raise HTTPException(409, "quarantined: release it on the Exclusions page first")
    row = ctx.conn.execute(
        "UPDATE asset SET status = %s WHERE id = %s RETURNING id", (body.status, asset_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such asset")
    note = body.note.strip()
    ctx.conn.execute(
        "INSERT INTO asset_note (asset_id, actor, note) VALUES (%s, %s, %s)",
        (asset_id, actor, f"Marked {body.status}" + (f": {note}" if note else "")),
    )
    ctx.audit(actor, "asset.status", str(asset_id), {"status": body.status, "note": note})
    return _asset_detail(ctx, asset_id)


# ---- AI execution and providers -------------------------------------------------------


def _gates(ctx: Ctx) -> list[m.Gate]:
    return [
        m.Gate(backend=r[0], state=r[1], until=r[2], reason=r[3], updated_at=r[4])
        for r in ctx.conn.execute(
            "SELECT backend, state, until, reason, updated_at FROM usage_gate "
            "WHERE environment = %s ORDER BY backend",
            (ctx.env,),
        )
    ]


@router.get("/execution")
def execution(ctx: DB) -> m.Execution:
    c = ctx.conn
    return m.Execution(
        backends=[
            m.Backend(
                backend=r[0],
                billing_class=r[1],
                authorized=r[2],
                enabled=r[3],
                authorized_by=r[4],
                authorized_at=r[5],
                note=r[6],
            )
            for r in c.execute(
                """SELECT backend, billing_class, authorized, enabled, authorized_by,
                          authorized_at, note FROM backend_authorization
                   WHERE environment = %s ORDER BY backend""",
                (ctx.env,),
            )
        ],
        routes=[
            m.RouteRow(
                workflow=r[0],
                primary_backend=r[1],
                model=r[2],
                effort=r[3],
                allow_automatic_fallback=r[4],
                max_concurrency=r[5],
                timeout_s=r[6],
                updated_by=r[7],
                updated_at=r[8],
            )
            for r in c.execute(
                """SELECT workflow, primary_backend, model, effort, allow_automatic_fallback,
                          max_concurrency, timeout_s, updated_by, updated_at
                   FROM execution_route WHERE environment = %s ORDER BY workflow""",
                (ctx.env,),
            )
        ],
        gates=_gates(ctx),
        headroom=m.Headroom(**headroom_policy(c, ctx.env).max_utilization),
        gate_events=[
            m.GateEvent(
                backend=r[0],
                state=r[1],
                until=r[2],
                reason=r[3],
                window_utilization=r[4],
                at=r[5],
            )
            for r in c.execute(
                """SELECT backend, state, until, reason, window_utilization, at
                   FROM usage_gate_event WHERE environment = %s ORDER BY id DESC LIMIT 20""",
                (ctx.env,),
            )
        ],
        counts_7d=[
            m.OperationCount(backend=r[0], state=r[1], count=r[2])
            for r in c.execute(
                """SELECT backend, state, count(*) FROM external_operation
                   WHERE environment = %s AND created_at > now() - interval '7 days'
                   GROUP BY 1, 2 ORDER BY 1, 2""",
                (ctx.env,),
            )
        ],
        recent=[
            m.Operation(
                id=r[0],
                backend=r[1],
                workflow=r[2],
                state=r[3],
                category=r[4],
                reservation_usd=r[5],
                actual_usd=r[6],
                attempt=r[7],
                detail=r[8],
                created_at=r[9],
                finished_at=r[10],
            )
            for r in c.execute(
                """SELECT id, backend, workflow, state, category, reservation_usd, actual_usd,
                          attempt, detail, created_at, finished_at FROM external_operation
                   WHERE environment = %s ORDER BY created_at DESC LIMIT 25""",
                (ctx.env,),
            )
        ],
    )


@router.put("/execution/routes/{workflow}")
def update_route(workflow: str, body: m.RouteUpdate, ctx: DB) -> m.Execution:
    """Change model, effort, timeout and concurrency. The backend and the fallback policy
    are not editable here: moving work to a paid backend needs Stephan's authorization."""
    actor = ctx.actor(body.actor)
    current = ctx.conn.execute(
        """SELECT primary_backend, model, effort, max_concurrency FROM execution_route
           WHERE environment = %s AND workflow = %s FOR UPDATE""",
        (ctx.env, workflow),
    ).fetchone()
    if current is None:
        raise HTTPException(404, "no such workflow route")
    # Only accept settings the runners actually use, so the screen never shows a
    # configuration that is not what runs.
    if body.max_concurrency != current[3]:
        raise HTTPException(
            422, "parallel calls are not supported yet; runs make one call at a time"
        )
    if current[0] in FIXED_MODEL_BACKENDS and (
        body.model.strip() != current[1] or body.effort != current[2]
    ):
        raise HTTPException(
            422, "this backend uses its built-in image model; model and effort can't be changed"
        )
    row = ctx.conn.execute(
        """UPDATE execution_route SET model = %s, effort = %s, max_concurrency = %s,
                  timeout_s = %s, updated_by = %s, updated_at = now()
           WHERE environment = %s AND workflow = %s RETURNING workflow""",
        (
            body.model.strip(),
            body.effort,
            body.max_concurrency,
            body.timeout_s,
            actor,
            ctx.env,
            workflow,
        ),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such workflow route")
    ctx.audit(actor, "route.update", workflow, body.model_dump(exclude={"actor"}))
    return execution(ctx)


@router.post("/execution/gates/{backend}")
def gate_action(backend: str, body: m.GateRequest, ctx: DB) -> m.Execution:
    actor = ctx.actor(body.actor)
    gate = PgUsageGate(ctx.conn, ctx.env, backend)
    if body.action == "suspend":
        gate.suspend_manual(f"{actor}: {body.reason}")
    else:
        gate.resume_manual(f"{actor}: {body.reason}")
    ctx.audit(actor, f"gate.{body.action}", backend, {"reason": body.reason})
    return execution(ctx)


@router.put("/execution/headroom")
def update_headroom(body: m.HeadroomUpdate, ctx: DB) -> m.Execution:
    """How much of each Claude limit window the factory may use (10% to 95%)."""
    actor = ctx.actor(body.actor)
    limits = {"five_hour": body.five_hour, "seven_day": body.seven_day}
    save_headroom(ctx.conn, ctx.env, limits, actor)
    ctx.audit(actor, "headroom.update", "claude_cli", limits)
    return execution(ctx)


@router.post("/execution/backends/{backend}/enabled")
def set_backend_enabled(backend: str, body: m.BackendEnabled, ctx: DB) -> m.Execution:
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT authorized FROM backend_authorization WHERE environment = %s AND backend = %s",
        (ctx.env, backend),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such backend")
    if body.enabled and not row[0]:
        raise HTTPException(
            409, "this backend is not authorized; authorization is a separate, named decision"
        )
    ctx.conn.execute(
        "UPDATE backend_authorization SET enabled = %s WHERE environment = %s AND backend = %s",
        (body.enabled, ctx.env, backend),
    )
    ctx.audit(actor, "backend.enabled", backend, {"enabled": body.enabled})
    return execution(ctx)


# ---- budgets --------------------------------------------------------------------------


@router.get("/budgets")
def budgets(ctx: DB) -> m.Budgets:
    c = ctx.conn
    settled = {
        r[0]: r[1]
        for r in c.execute(
            """SELECT category, coalesce(sum(actual_usd), 0) FROM external_operation
               WHERE environment = %s AND created_at > now() - interval '30 days'
               GROUP BY category""",
            (ctx.env,),
        )
    }
    uncertain = c.execute(
        "SELECT count(*) FROM external_operation WHERE environment = %s AND state = 'uncertain'",
        (ctx.env,),
    ).fetchone()
    return m.Budgets(
        ceiling_usd=Decimal(str(ctx.setting("budget.monthly_ceiling_usd", DEFAULT_CEILING_USD))),
        categories=[
            m.SpendingCategory(name=r[0], counts_toward_ceiling=r[1], description=r[2])
            for r in c.execute(
                "SELECT name, counts_toward_ceiling, description FROM spending_category "
                "ORDER BY counts_toward_ceiling, name"
            )
        ],
        budgets=[
            m.Budget(
                id=r[0],
                scope_kind=r[1],
                scope_key=r[2],
                category=r[3],
                period_start=r[4],
                period_end=r[5],
                limit_usd=r[6],
                reserved_usd=r[7],
                settled_usd=r[8],
                overrun_usd=r[9],
            )
            for r in c.execute(
                """SELECT id, scope_kind, scope_key, category, period_start, period_end,
                          limit_usd, reserved_usd, settled_usd, overrun_usd
                   FROM budget WHERE environment = %s
                   ORDER BY period_start DESC NULLS LAST, scope_kind, scope_key""",
                (ctx.env,),
            )
        ],
        settled_30d_by_category=settled,
        uncertain_operations=int(uncertain[0]) if uncertain else 0,
    )


@router.put("/budgets/{budget_id}")
def update_budget(budget_id: int, body: m.BudgetUpdate, ctx: DB) -> m.Budgets:
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT limit_usd FROM budget WHERE id = %s AND environment = %s FOR UPDATE",
        (budget_id, ctx.env),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such budget")
    ctx.conn.execute("UPDATE budget SET limit_usd = %s WHERE id = %s", (body.limit_usd, budget_id))
    ctx.audit(
        actor,
        "budget.limit",
        str(budget_id),
        {"from": str(row[0]), "to": str(body.limit_usd), "reason": body.reason},
    )
    return budgets(ctx)


# ---- settings, logs, metrics ----------------------------------------------------------


def _put(ctx: Ctx, key: str, value: Any, actor: str) -> None:
    ctx.conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (ctx.env, key, Jsonb(value), actor),
    )


@router.get("/settings")
def get_settings(ctx: DB) -> m.Settings:
    return m.Settings(
        operators=ctx.operators(),
        review_capacity_per_week=_review_capacity(ctx),
        monthly_ceiling_usd=Decimal(
            str(ctx.setting("budget.monthly_ceiling_usd", DEFAULT_CEILING_USD))
        ),
        business_profile=str(ctx.setting("slice.business_profile", "")),
        asset_root=str(asset_root(ctx)),
    )


@router.put("/settings")
def put_settings(body: m.SettingsUpdate, ctx: DB) -> m.Settings:
    actor = ctx.actor(body.actor)
    changed: dict[str, Any] = {}
    if body.operators is not None:
        ops = list(dict.fromkeys(o.strip() for o in body.operators if o.strip()))
        if actor not in ops:
            raise HTTPException(409, "you cannot remove yourself from the operators")
        _put(ctx, "app.operators", ops, actor)
        changed["operators"] = ops
    if body.review_capacity_per_week is not None:
        _put(ctx, "review.capacity_per_week", body.review_capacity_per_week, actor)
        changed["review_capacity_per_week"] = body.review_capacity_per_week
    if body.monthly_ceiling_usd is not None:
        _put(ctx, "budget.monthly_ceiling_usd", str(body.monthly_ceiling_usd), actor)
        changed["monthly_ceiling_usd"] = str(body.monthly_ceiling_usd)
    if body.business_profile is not None:
        _put(ctx, "slice.business_profile", body.business_profile.strip(), actor)
        changed["business_profile"] = "updated"
    if changed:
        ctx.audit(actor, "settings.update", "settings", changed)
    return get_settings(ctx)


@router.get("/similarity")
def get_similarity(ctx: DB) -> m.Similarity:
    evidence = ctx.setting(sem.CALIBRATION_KEY, {}) or {}
    models = []
    for name in [DEFAULT_MODEL, *SEMANTIC_MODELS]:
        have, total = sem.coverage(ctx.conn, ctx.business_id, name)
        lexical = name == DEFAULT_MODEL
        t = thresholds_for(ctx.conn, ctx.env, name)
        cal = evidence.get(name) if isinstance(evidence, dict) else None
        models.append(
            m.SimilarityModel(
                name=name,
                kind="lexical" if lexical else "semantic",
                covered=have,
                active_ideas=total,
                calibrated=t is not None and not lexical,
                ranking_accuracy=cal.get("ranking_accuracy") if isinstance(cal, dict) else None,
                marks_duplicates=t is not None and t.duplicate <= 1.0,
            )
        )
    return m.Similarity(
        method=method(ctx.conn, ctx.env),
        active_model=active_model(ctx.conn, ctx.env),
        models=models,
    )


@router.put("/similarity", responses={409: {"description": "The model is not ready"}})
def put_similarity(body: m.SimilarityUpdate, ctx: DB) -> m.Similarity:
    """Choose word overlap, a semantic model, or both for checking new ideas."""
    actor = ctx.actor(body.actor)
    current = active_model(ctx.conn, ctx.env)
    model = body.model or (current if current != DEFAULT_MODEL else SEMANTIC_DEFAULT)
    try:
        get_embedder(model)
    except ValueError as exc:
        raise HTTPException(422, f"unknown model {model}") from exc
    try:
        sem.set_method(ctx.conn, ctx.env, ctx.business_id, body.method, model, actor)
    except sem.NotReady as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "similarity.method", "embeddings", {"method": body.method, "model": model})
    return get_similarity(ctx)


@router.get("/logs")
def logs(
    ctx: DB,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: int | None = None,
) -> list[m.AuditEntry]:
    return [
        m.AuditEntry(id=r[0], at=r[1], actor=r[2], action=r[3], subject=r[4], details=r[5])
        for r in ctx.conn.execute(
            """SELECT id, at, actor, action, subject, details FROM audit_log
               WHERE environment = %s AND (%s::bigint IS NULL OR id < %s)
               ORDER BY id DESC LIMIT %s""",
            (ctx.env, before, before, limit),
        )
    ]


@router.get("/metrics")
def metrics(ctx: DB, hours: Annotated[float, Query(gt=0, le=24 * 90)] = 24) -> m.Metrics:
    end = datetime.now(UTC)
    s = compute(
        ctx.conn,
        ctx.business_id,
        end - timedelta(hours=hours),
        end,
        embedding_model=active_model(ctx.conn, ctx.env),
        with_lexical=combine_lexical(ctx.conn, ctx.env),
        sample=200,
    )
    return m.Metrics(
        hours=hours,
        generated=s.generated,
        distinct=s.distinct,
        exact_duplicates=s.exact_duplicates,
        near_duplicates=s.near_duplicates,
        variants=s.variants,
        distinctness_rate=s.distinctness_rate,
        duplication_rate=s.duplication_rate,
        by_lane=s.by_lane,
        themes_active=s.themes_active,
        unsorted=s.unsorted,
        unsorted_share=s.unsorted_share,
        theme_entropy_bits=s.theme_entropy_bits,
        facet_grid_coverage=s.facet_grid_coverage,
        mean_pairwise_distance=s.mean_pairwise_distance,
        generation_calls=s.generation_calls,
        generation_failures=s.generation_failures,
        calls_by_state=s.calls_by_state,
        metered_usd=s.metered_usd,
        api_equivalent_usd=s.api_equivalent_usd,
        similarity_model=s.similarity_model,
        similarity_basis=s.similarity_basis,
    )


# ---- jobs -----------------------------------------------------------------------------


@router.get("/jobs")
def list_jobs() -> list[m.Job]:
    return JOBS.list()


RECENT_CALL_S = 120
JOB_KEY = r"^job-([0-9a-f]{12})-"
WORKFLOW_LABEL = {
    "raw_discovery": "generating ideas",
    "visual_concept": "making visuals",
    "art_briefs": "writing art briefs",
    "art_render": "rendering artwork",
    "brand_concept": "developing a brand",
    "brand_render": "rendering brand images",
    "universe_concept": "building a universe",
    "character_render": "rendering characters",
    "development": "developing ideas",
    "qualification": "qualifying ideas",
    "structure_labeling": "labelling idea structures",
    "theme_curation": "sorting categories",
}


def _label(workflow: str) -> str:
    return WORKFLOW_LABEL.get(workflow, workflow.replace("_", " "))


def _ago(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    return f"{round(seconds / 3600, 1)} h"


@router.get("/activity")
def activity(ctx: DB) -> m.Activity:
    """Live, evidence-based answer to "is the factory working right now?".

    Counts AI calls from every process (app jobs and command lines started elsewhere),
    because each call is recorded in the operation ledger before it is made.
    """
    c = ctx.conn
    mode_row = c.execute(
        "SELECT mode FROM control_state WHERE environment = %s", (ctx.env,)
    ).fetchone()
    if mode_row is None:
        raise HTTPException(503, "no control row: run the `setup` command")
    calls = [
        m.ActivityCall(
            workflow=r[0],
            backend=r[1],
            state=r[2],
            started_at=r[3],
            seconds=int(r[4]),
            source=f"app job {r[5]}" if r[5] else "command line",
        )
        for r in c.execute(
            sql.SQL(
                """SELECT o.workflow, o.backend, o.state, coalesce(o.armed_at, o.created_at),
                       extract(epoch FROM now() - coalesce(o.armed_at, o.created_at))::int,
                       substring(o.idempotency_key FROM %s)
                FROM external_operation o WHERE o.environment = %s AND {}
                ORDER BY o.created_at"""
            ).format(ACTIVE_SQL),
            (JOB_KEY, ctx.env),
        )
    ]
    last = c.execute(
        """SELECT workflow, backend, state, finished_at,
                  extract(epoch FROM now() - finished_at)::int
           FROM external_operation
           WHERE environment = %s AND finished_at IS NOT NULL AND armed_at IS NOT NULL
           ORDER BY finished_at DESC LIMIT 1""",
        (ctx.env,),
    ).fetchone()
    last_call = (
        m.LastCall(
            workflow=last[0],
            backend=last[1],
            state=last[2],
            finished_at=last[3],
            seconds_ago=int(last[4]),
        )
        if last
        else None
    )
    made: dict[str, int] = {}
    last_made: datetime | None = None
    only_images = sql.SQL(" AND mime LIKE 'image/%%'")
    for name, table, extra in (
        ("ideas", "idea", sql.SQL("")),
        ("artworks", "artwork", sql.SQL("")),
        ("images", "asset", only_images),
    ):
        row = c.execute(
            sql.SQL(
                """SELECT count(*) FILTER (WHERE created_at > now() - interval '10 minutes'),
                       max(created_at)
                FROM {} WHERE business_id = %s{}"""
            ).format(sql.Identifier(table), extra),
            (ctx.business_id,),
        ).fetchone()
        made[name] = int(row[0]) if row else 0
        if row and row[1] and (last_made is None or row[1] > last_made):
            last_made = row[1]
    jobs = [j for j in JOBS.list() if j.state == "running"]
    # A timed suspension whose deadline has passed is open again (UsageGate.check treats it
    # so); the stored row only changes when a worker next checks, so judge it by the clock.
    now = ctx.conn.execute("SELECT now()").fetchone()[0]  # type: ignore[index]
    limits = [
        g
        for g in _gates(ctx)
        if g.state != "open"
        and not (g.state == "suspended_until" and g.until is not None and g.until <= now)
    ]

    state: Literal["working", "between_steps", "idle"]
    if calls:
        state = "working"
        first = calls[0]
        longest = max(calls, key=lambda x: x.seconds)
        what = ", ".join(sorted({_label(x.workflow) for x in calls}))
        short = f"Working: {_label(first.workflow)}" + (
            f" +{len(calls) - 1}" if len(calls) > 1 else ""
        )
        headline = (
            f"Working: {what} ({len(calls)} AI call{'s' if len(calls) != 1 else ''} in flight, "
            f"longest {_ago(longest.seconds)}, from {longest.source})"
        )
    elif jobs:
        state = "between_steps"
        short = "Between steps"
        headline = f"Between steps: app job {jobs[0].kind} is running, no AI call this instant"
    elif last_call and last_call.seconds_ago <= RECENT_CALL_S:
        state = "between_steps"
        short = "Between steps"
        headline = (
            f"Between steps: last AI call ({_label(last_call.workflow)}) finished "
            f"{_ago(last_call.seconds_ago)} ago"
        )
    else:
        state = "idle"
        short = "Idle"
        headline = (
            f"Idle: nothing running. Last AI call {_ago(last_call.seconds_ago)} ago "
            f"({_label(last_call.workflow)}, {last_call.state})"
            if last_call
            else "Idle: nothing has run yet"
        )
    if mode_row[0] != "running":
        headline += f". Factory is {mode_row[0]}"
    if limits:
        headline += ". Limit reached: " + ", ".join(g.backend for g in limits)
    return m.Activity(
        state=state,
        short=short + ("" if mode_row[0] == "running" else f" ({mode_row[0]})"),
        headline=headline,
        mode=mode_row[0],
        calls=calls,
        jobs=jobs,
        last_call=last_call,
        made_last_10m=made,
        last_made_at=last_made,
        limits=limits,
        checked_at=datetime.now(UTC),
    )


@router.post(
    "/jobs",
    responses={
        404: {"description": "A target is not this business's"},
        409: {"description": "A job is already running"},
        422: {"description": "Unknown mode, or a mode that does not fit the topic route"},
    },
)
def start_job(body: m.JobRequest, ctx: DB) -> m.Job:
    actor = ctx.actor(body.actor)
    mode, _ = current_mode(ctx.conn, ctx.env)
    if mode is not Mode.RUNNING:
        raise HTTPException(409, f"the factory is {mode.value}; resume it first")
    busy = waiting_reason(ctx.conn, ctx.env)
    if busy:
        raise HTTPException(409, f"{busy}, then try again")
    _check_job_targets(ctx, body)
    try:
        argv = command_args(body, actor, asset_root(ctx))
        job = JOBS.start(body.kind, effective_count(body), actor, argv)
    except JobError as exc:
        raise HTTPException(409, f"{exc}, then try again") from exc
    ctx.audit(
        actor,
        f"job.{body.kind}",
        job.id,
        body.model_dump(mode="json", exclude={"actor"}, exclude_defaults=True),
    )
    return job


# Art modes that accept only one topic route (see generation/art.parse_briefs).
ROUTE_FOR_MODE = {
    "fan_art": "fan_art",
    "original_anime": "original",
    "character_design": "original",
}

_OWNED_TARGET = {
    "universe": "SELECT 1 FROM universe WHERE id = %s AND business_id = %s",
    "image": "SELECT 1 FROM asset WHERE id = %s AND business_id = %s",
    "artwork": "SELECT 1 FROM artwork WHERE id = %s AND business_id = %s",
    "run": "SELECT 1 FROM generation_run WHERE id = %s AND business_id = %s",
    "project": "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
    "idea": "SELECT 1 FROM idea WHERE id = %s AND business_id = %s",
    "studio pass": "SELECT 1 FROM studio_pass WHERE id = %s AND business_id = %s",
    "layout": "SELECT 1 FROM studio_layout WHERE id = %s AND business_id = %s",
    "brand": "SELECT 1 FROM brand WHERE id = %s AND business_id = %s",
    "direction": "SELECT 1 FROM creative_direction WHERE id = %s AND business_id = %s",
    "board": "SELECT 1 FROM creative_board WHERE id = %s AND business_id = %s",
    "concept": "SELECT 1 FROM creative_concept WHERE id = %s AND business_id = %s",
}


def _check_job_targets(ctx: Ctx, body: m.JobRequest) -> None:
    """Refuse a job whose mode, universe, image or artwork isn't this business's."""
    c = ctx.conn
    if (
        body.kind == "make_art"
        and body.mode
        and not c.execute(
            "SELECT 1 FROM creative_mode WHERE environment = %s AND name = %s AND kind = 'artwork'",
            (ctx.env, body.mode),
        ).fetchone()
    ):
        raise HTTPException(422, f"no artwork mode named {body.mode}")
    if body.kind == "make_art" and body.niche and body.mode:
        needed = ROUTE_FOR_MODE.get(body.mode)
        if needed is not None and body.route != needed:
            # generation/art.parse_briefs would reject every brief after topics were used.
            raise HTTPException(
                422, f"the {body.mode} mode only makes {needed.replace('_', ' ')} art from topics"
            )
    targets: list[tuple[UUID | None, str]] = []
    if body.kind == "make_art":
        targets.append((body.universe_id, "universe"))
    if body.kind in ("edit_asset", "extract_styles"):
        if body.kind == "extract_styles" and body.asset_id is None:
            raise HTTPException(422, "choose an image to read styles from")
        targets.append((body.asset_id, "image"))
    if body.kind in ("adapt", "versions", "review_art", "write_slogans"):
        targets.append((body.artwork_id, "artwork"))
    if body.kind == "write_slogans":
        targets.append((body.project_id, "project"))
        targets.append((body.direction_id, "direction"))
    if body.kind == "study_references":
        if body.direction_id is None:
            raise HTTPException(422, "choose a creative direction")
        targets.append((body.direction_id, "direction"))
    if body.kind == "create_run":
        targets.append((body.run_id, "run"))
    if body.kind == "analyze_dna":
        if body.asset_id is not None:
            targets.append((body.asset_id, "image"))
        targets += [(m, "artwork") for m in body.member_ids]
        if body.project_id is not None:
            targets.append((body.project_id, "project"))
    if body.kind == "analyze" and body.subject_kind:
        targets.append((body.subject_id, body.subject_kind))
    if body.kind == "studio_pass":
        targets.append((body.pass_id, "studio pass"))
    if body.kind == "studio_mockup":
        targets.append((body.layout_id, "layout"))
    if body.kind == "brand_section":
        targets.append((body.subject_id, "brand"))
    if body.kind == "board_action":
        targets.append((body.board_id, "board"))
        targets += [(c, "concept") for c in body.concept_ids]
    for value, what in targets:
        if value and not c.execute(_OWNED_TARGET[what], (value, ctx.business_id)).fetchone():
            raise HTTPException(404, f"no such {what}")


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, body: m.Acting, ctx: DB) -> m.Job:
    actor = ctx.actor(body.actor)
    try:
        job = JOBS.cancel(job_id, f"cancelled by {actor}")
    except JobError as exc:
        raise HTTPException(404, str(exc)) from exc
    ctx.audit(actor, "job.cancel", job_id, {})
    return job


__all__ = ["IdeaError", "router"]
