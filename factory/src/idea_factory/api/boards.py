"""Concept boards, remembered preferences and brand creative worlds (ADR 0039)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field, field_validator

from idea_factory.api.context import DB
from idea_factory.api.models import Acting, JobRequest
from idea_factory.generation import runs as gr
from idea_factory.generation.creative import interpretation as ip
from idea_factory.generation.creative import psychology as psy
from idea_factory.knowledge import interpretation_store as ist

router = APIRouter(prefix="/api")


MAX_DRAW = 6  # pieces one draw makes at most


def _board(ctx: Any, board_id: UUID) -> dict[str, Any]:
    b = ist.board(ctx.conn, ctx.business_id, board_id)
    if b is None:
        raise HTTPException(404, "no such board")
    return b


@router.get("/concept-boards")
def list_boards(ctx: DB) -> dict[str, Any]:
    return {"boards": ist.list_boards(ctx.conn, ctx.business_id)}


@router.get("/concept-boards/lenses")
def lenses() -> dict[str, Any]:
    """The interpretation lenses and the quality gate, for the screens."""
    return {
        "lenses": [{"key": k, "label": v[0], "how": v[1]} for k, v in ip.LENSES.items()],
        "gate": [{"key": k, "question": q} for k, q in ip.GATE.items()],
    }


@router.get("/concept-boards/{board_id}")
def get_board(board_id: UUID, ctx: DB) -> dict[str, Any]:
    b = _board(ctx, board_id)
    concepts = ist.board_concepts(ctx.conn, board_id)
    prefs = ist.preferences(
        ctx.conn,
        ctx.business_id,
        brand_id=b["brand_id"],
        project_id=b["project_id"],
        direction_id=b["direction_id"],
        audience=(b["study"] or {}).get("audience") or None,
    )
    brand = None
    if b["brand_id"]:
        row = ctx.conn.execute("SELECT name FROM brand WHERE id = %s", (b["brand_id"],)).fetchone()
        brand = row[0] if row else None
    runs = [
        {"id": str(r[0]), "status": r[1], "created_at": r[2]}
        for r in ctx.conn.execute(
            """SELECT id, status, created_at FROM generation_run
               WHERE business_id = %s AND config->'chosen_concepts' ?| %s
               ORDER BY created_at DESC LIMIT 10""",
            (ctx.business_id, [c["id"] for c in concepts] or [""]),
        )
    ]
    return {
        "board": {
            "id": str(b["id"]),
            "title": b["title"],
            "status": b["status"],
            "run_id": str(b["run_id"]) if b["run_id"] else None,
            "brand_id": str(b["brand_id"]) if b["brand_id"] else None,
            "brand": brand,
            "study": b["study"] or {},
            "created_by": b["created_by"],
            "created_at": b["created_at"],
        },
        "concepts": concepts,
        "remembered": prefs,
        "draw_runs": runs,
    }


class StateIn(Acting):
    state: Literal["shown", "chosen", "rejected"]


@router.post("/concept-boards/{board_id}/concepts/{concept_id}/state")
def set_state(board_id: UUID, concept_id: UUID, body: StateIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _board(ctx, board_id)
    if body.state == "chosen":
        n = ctx.conn.execute(
            """SELECT count(*) FROM creative_concept WHERE board_id = %s AND id <> %s
               AND board_state = 'chosen' AND artwork_id IS NULL""",
            (board_id, concept_id),
        ).fetchone()
        if n and n[0] >= MAX_DRAW:
            raise HTTPException(409, "six are chosen: draw them, or unchoose one first")
    try:
        ist.set_state(ctx.conn, board_id, concept_id, body.state)
    except ist.BoardError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, f"board.{body.state}", str(concept_id), {"board_id": str(board_id)})
    return {"ok": True}


class ActIn(Acting):
    action: Literal["explore", "combine", "refine"]
    concept_ids: list[UUID] = Field(min_length=1, max_length=4)
    note: str = Field(default="", max_length=800)

    @field_validator("concept_ids")
    @classmethod
    def _once(cls, v: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(v))


@router.post("/concept-boards/{board_id}/act")
def act(board_id: UUID, body: ActIn, ctx: DB) -> dict[str, Any]:
    """Explore one concept further, combine two to four, or refine one with the person's
    own words. Runs as a job (two reasoning calls)."""
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    _board(ctx, board_id)
    n = len(body.concept_ids)
    if body.action in ("explore", "refine") and n != 1:
        raise HTTPException(422, f"{body.action} works on one concept")
    if body.action == "combine" and n < 2:
        raise HTTPException(422, "choose two to four concepts to combine")
    note = body.note.strip()
    if body.action == "refine" and len(note) < 3:
        raise HTTPException(422, "say what to change")
    on_board = ctx.conn.execute(
        "SELECT count(*) FROM creative_concept WHERE board_id = %s AND id = ANY(%s)",
        (board_id, body.concept_ids),
    ).fetchone()
    if not on_board or on_board[0] != n:
        raise HTTPException(404, "a concept is not on this board")
    job = start_job(
        JobRequest(
            kind="board_action",
            actor=actor,
            board_id=board_id,
            board_action=body.action,
            concept_ids=body.concept_ids,
            instruction=note if len(note) >= 3 else None,
        ),
        ctx,
    )
    return {"job": job.model_dump(mode="json")}


class DrawIn(Acting):
    concept_ids: list[UUID] = Field(min_length=1, max_length=MAX_DRAW)


@router.post("/concept-boards/{board_id}/draw")
def draw(board_id: UUID, body: DrawIn, ctx: DB) -> dict[str, Any]:
    """Draw the chosen concepts: a run with the board's settings that writes no new
    concepts (ADR 0039)."""
    from idea_factory.api import models_creative as mc
    from idea_factory.api.generation import start_run

    actor = ctx.actor(body.actor)
    b = _board(ctx, board_id)
    ids = list(dict.fromkeys(body.concept_ids))
    rows = ctx.conn.execute(
        """SELECT id, artwork_id, board_state FROM creative_concept
           WHERE board_id = %s AND id = ANY(%s)""",
        (board_id, ids),
    ).fetchall()
    if len(rows) != len(ids):
        raise HTTPException(404, "a concept is not on this board")
    if any(r[1] for r in rows):
        raise HTTPException(409, "a chosen concept is already drawn")
    pending = ctx.conn.execute(
        """SELECT 1 FROM generation_run
           WHERE business_id = %s AND config->'chosen_concepts' ?| %s
             AND status IN ('queued', 'running', 'partial', 'stopped')""",
        (ctx.business_id, [str(i) for i in ids]),
    ).fetchone()
    if pending:
        raise HTTPException(409, "a chosen concept is already being drawn")
    cfg_raw = dict(b["config"] or {})
    if not cfg_raw:
        raise HTTPException(409, "this board has no run settings to draw with")
    out_type = (b["request"] or {}).get("output_type")
    cfg_raw.update(
        concept_board=False,
        chosen_concepts=[str(i) for i in ids],
        quantity=len(ids),
        **({"output_types": [out_type]} if out_type else {}),
    )
    try:
        cfg = gr.GenerationConfig.model_validate(cfg_raw)
    except ValueError as exc:
        raise HTTPException(422, f"the board's settings no longer apply: {exc}") from exc
    for i in ids:
        ist.set_state(ctx.conn, board_id, i, "chosen")
    started = start_run(mc.StartRun(actor=actor, config=cfg), ctx)
    return started.model_dump(mode="json")


@router.post("/concept-boards/{board_id}/archive")
def archive(board_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if not ist.archive_board(ctx.conn, ctx.business_id, board_id):
        raise HTTPException(404, "no such board")
    ctx.audit(actor, "board.archive", str(board_id), {})
    return {"ok": True}


# Remembered preferences --------------------------------------------------------------------


@router.get("/creative/remembered")
def remembered(ctx: DB) -> dict[str, Any]:
    return {"preferences": ist.all_preferences(ctx.conn, ctx.business_id)}


class RememberIn(Acting):
    statement: str = Field(min_length=3, max_length=300)
    scope: Literal["brand", "project", "audience", "everything"] = "everything"
    brand_id: UUID | None = None
    project_id: UUID | None = None
    audience: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")


@router.post("/creative/remembered")
def remember(body: RememberIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    where: dict[str, Any] = {}
    if body.scope == "brand":
        if body.brand_id is None:
            raise HTTPException(422, "choose the brand")
        where["brand_id"] = body.brand_id
    elif body.scope == "project":
        if body.project_id is None:
            raise HTTPException(422, "choose the project")
        where["project_id"] = body.project_id
    elif body.scope == "audience":
        if not body.audience:
            raise HTTPException(422, "choose the audience")
        where["audience"] = body.audience
    pid = ist.add_preference(
        ctx.conn, ctx.business_id, scope=body.scope, statement=body.statement, actor=actor,
        **where,
    )  # fmt: skip
    ctx.audit(actor, "creative.remember", pid or "", {"scope": body.scope})
    return {"id": pid}


@router.post("/creative/remembered/{pref_id}/forget")
def forget(pref_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if not ist.retire_preference(ctx.conn, ctx.business_id, pref_id, actor):
        raise HTTPException(404, "no such remembered preference")
    ctx.audit(actor, "creative.forget", str(pref_id), {})
    return {"ok": True}


# A brand's creative world --------------------------------------------------------------------


@router.get("/brand-studio/{brand_id}/creative-world")
def creative_world(brand_id: UUID, ctx: DB) -> dict[str, Any]:
    if not ctx.conn.execute(
        "SELECT 1 FROM brand WHERE id = %s AND business_id = %s", (brand_id, ctx.business_id)
    ).fetchone():
        raise HTTPException(404, "no such brand")
    p = ist.brand_profile(ctx.conn, ctx.business_id, brand_id)
    return {"profile": p.model_dump() if p else None}


class WorldIn(Acting):
    profile: psy.CreativeProfile


@router.put("/brand-studio/{brand_id}/creative-world")
def save_world(brand_id: UUID, body: WorldIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if not ctx.conn.execute(
        "SELECT 1 FROM brand WHERE id = %s AND business_id = %s", (brand_id, ctx.business_id)
    ).fetchone():
        raise HTTPException(404, "no such brand")
    ist.save_brand_profile(ctx.conn, ctx.business_id, brand_id, body.profile, actor)
    ctx.audit(actor, "brand.creative_profile", str(brand_id), {"brand_id": str(brand_id)})
    return {"ok": True}
