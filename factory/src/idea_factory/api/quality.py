"""Creative Intelligence Engine endpoints (ADR 0030): an artwork's quality review, its
concept, the strategy library (people activate proposed strategies) and repetition."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from idea_factory.api.context import DB
from idea_factory.generation.creative import critic as cr
from idea_factory.generation.creative import director as dr
from idea_factory.generation.creative import modes as qm
from idea_factory.generation.creative import strategies as cs
from idea_factory.knowledge import creative_store as store
from idea_factory.knowledge import taste
from idea_factory.knowledge.diversity import comparer_for, library_fingerprints, repetition_report

router = APIRouter(prefix="/api")


class QualityView(BaseModel):
    visual_quality: dict[str, Any] | None
    technical: dict[str, Any] | None
    criteria: dict[str, str]
    critique_labels: dict[str, str]  # the dimensions of the v2 critique (ADR 0032)
    concept: dict[str, Any] | None
    revisions: list[dict[str, Any]]
    parent: dict[str, Any] | None
    note: str


@router.get("/artwork/{artwork_id}/quality")
def artwork_quality(artwork_id: UUID, ctx: DB) -> QualityView:
    row = ctx.conn.execute(
        "SELECT parent_artwork_id, relation_to_parent, brief FROM artwork WHERE id = %s",
        (artwork_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such artwork")
    concept = None
    c = ctx.conn.execute(
        """SELECT title, strategy, niche, angle, concept, review, score, quality_mode
           FROM creative_concept WHERE artwork_id = %s LIMIT 1""",
        (artwork_id,),
    ).fetchone()
    if c is None and isinstance(row[2], dict) and row[2].get("concept_id"):
        c = ctx.conn.execute(
            """SELECT title, strategy, niche, angle, concept, review, score, quality_mode
               FROM creative_concept WHERE id = %s""",
            (UUID(row[2]["concept_id"]),),
        ).fetchone()
    if c is not None:
        s = cs.get(c[1])
        body = c[4] or {}
        concept = {
            "title": c[0],
            "strategy": c[1],
            "strategy_label": s.label if s else c[1].replace("_", " "),
            "niche": c[2],
            "angle": c[3],
            "core_idea": body.get("core_idea", ""),
            "message": body.get("message", ""),
            "audience": body.get("audience", ""),
            "slogan": (body.get("slogan") or {}).get("text", ""),
            "review": c[5],
            "score": float(c[6]) if c[6] is not None else None,
            "quality_mode": qm.get(c[7]).label,
        }
    revisions = [
        {"id": str(r[0]), "title": r[1], "overall": float(r[2]) if r[2] is not None else None,
         "edit": (r[3] or {}).get("refinement")}
        for r in ctx.conn.execute(
            """SELECT w.id, w.title,
                      (SELECT e.overall FROM artwork_evaluation e WHERE e.artwork_id = w.id
                         AND e.kind = 'visual_quality' ORDER BY e.created_at DESC, e.id DESC
                         LIMIT 1), w.brief
               FROM artwork w WHERE w.parent_artwork_id = %s AND w.relation_to_parent = 'revision'
               ORDER BY w.created_at""",
            (artwork_id,),
        )
    ]  # fmt: skip
    return QualityView(
        visual_quality=store.latest_evaluation(ctx.conn, artwork_id, "visual_quality"),
        technical=store.latest_evaluation(ctx.conn, artwork_id, "technical"),
        criteria=dr.LABELS,
        critique_labels=cr.LABELS,
        concept=concept,
        revisions=revisions,
        parent={"id": str(row[0]), "relation": row[1]} if row[0] else None,
        note="Artistic quality and production readiness are judged separately: a good "
        "critique does not mean the file is ready to print, and readiness says nothing "
        "about whether the art is good.",
    )


class StrategyView(BaseModel):
    name: str
    label: str
    method: str
    status: str
    origin: Literal["builtin", "discovered"]
    used_30d: int


@router.get("/creative/strategies")
def strategies(ctx: DB) -> list[StrategyView]:
    usage = store.strategy_usage(ctx.conn, ctx.business_id)
    out = [
        StrategyView(
            name=s.name,
            label=s.label,
            method=s.method,
            status="active",
            origin="builtin",
            used_30d=usage.get(s.name, 0),
        )
        for s in cs.BUILTIN
    ]
    for name, label, method, status in ctx.conn.execute(
        "SELECT name, label, method, status FROM creative_strategy ORDER BY created_at"
    ):
        out.append(
            StrategyView(
                name=name,
                label=label,
                method=method,
                status=status,
                origin="discovered",
                used_30d=usage.get(name, 0),
            )
        )
    return out


class StrategyDecision(BaseModel):
    actor: str
    status: Literal["active", "retired"]


@router.post("/creative/strategies/{name}")
def decide_strategy(name: str, body: StrategyDecision, ctx: DB) -> StrategyView:
    """A person activates (or retires) a strategy the factory proposed."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        """UPDATE creative_strategy SET status = %s, decided_by = %s
           WHERE business_id = %s AND name = %s RETURNING name, label, method, status""",
        (body.status, actor, ctx.business_id, name),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such proposed strategy")
    return StrategyView(
        name=row[0], label=row[1], method=row[2], status=row[3], origin="discovered", used_30d=0
    )


class Repetition(BaseModel):
    pieces: int
    repeat_rate: dict[str, float]
    concept_or_composition_repeats: float
    distinct_concepts: int
    quality_modes: dict[str, str]


@router.get("/creative/repetition")
def repetition(ctx: DB, limit: int = 60) -> Repetition:
    """How often recent artwork repeats earlier artwork, level by level (oldest first)."""
    items = list(reversed(library_fingerprints(ctx.conn, ctx.business_id, min(200, max(2, limit)))))
    cmp = comparer_for(ctx.conn, ctx.env)
    rep = repetition_report(items, cmp.repeats)
    return Repetition(**rep, quality_modes={k: v.label for k, v in qm.MODES.items()})


# Creative DNA --------------------------------------------------------------------------


class TasteFeedback(BaseModel):
    actor: str
    aspect: Literal[
        "style", "subject", "composition", "typography", "slogan", "palette", "meaning",
        "emotional_impact", "product_suitability", "brand_potential",
    ]  # fmt: skip
    verdict: Literal["like", "dislike", "clear"]
    note: str = Field(default="", max_length=300)
    project_id: UUID | None = None


class TasteMark(BaseModel):
    aspect: str
    verdict: str
    value: str


class ArtworkTaste(BaseModel):
    aspects: dict[str, str]
    marks: list[TasteMark]


def _marks(ctx: Any, artwork_id: UUID, actor: str) -> ArtworkTaste:
    rows = ctx.conn.execute(
        """SELECT DISTINCT ON (aspect) aspect, verdict, value FROM creative_feedback
           WHERE artwork_id = %s AND actor = %s AND business_id = %s AND tag IS NULL
           ORDER BY aspect, created_at DESC""",
        (artwork_id, actor, ctx.business_id),
    ).fetchall()
    return ArtworkTaste(
        aspects=taste.ASPECTS,
        marks=[TasteMark(aspect=r[0], verdict=r[1], value=r[2]) for r in rows],
    )


@router.get("/artwork/{artwork_id}/taste")
def artwork_taste(artwork_id: UUID, actor: str, ctx: DB) -> ArtworkTaste:
    """What this person said they like or dislike about this piece, aspect by aspect."""
    return _marks(ctx, artwork_id, actor)


@router.post("/artwork/{artwork_id}/taste")
def give_taste(artwork_id: UUID, body: TasteFeedback, ctx: DB) -> ArtworkTaste:
    """A person likes or dislikes one aspect of a piece (Creative DNA). 'clear' takes it
    back. Personal taste only: it never counts as evidence of demand."""
    actor = ctx.actor(body.actor)
    ctx.conn.execute(
        "DELETE FROM creative_feedback WHERE artwork_id = %s AND actor = %s AND aspect = %s "
        "AND tag IS NULL",
        (artwork_id, actor, body.aspect),
    )
    if body.verdict != "clear":
        try:
            taste.record(
                ctx.conn, ctx.business_id, artwork_id, actor=actor, aspect=body.aspect,
                verdict=body.verdict, note=body.note, project_id=body.project_id,
            )  # fmt: skip
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
    return _marks(ctx, artwork_id, actor)


class TasteProfile(BaseModel):
    signals: int
    enough: bool
    aspects: dict[str, dict[str, list[list[Any]]]]
    labels: dict[str, str]
    notes: list[str]
    note: str


@router.get("/creative/taste")
def taste_profile(
    ctx: DB, actor: str | None = None, brand_id: UUID | None = None, project_id: UUID | None = None
) -> TasteProfile:
    """A Creative DNA profile: a person's, a brand's or a project's."""
    if not (actor or brand_id or project_id):
        raise HTTPException(400, "name a person, a brand or a project")
    p = taste.profile(
        ctx.conn, ctx.business_id, actor=actor, brand_id=brand_id, project_id=project_id
    )
    return TasteProfile(
        signals=p["signals"],
        enough=p["signals"] >= taste.MIN_SIGNALS,
        aspects=p["aspects"],
        labels=taste.ASPECTS,
        notes=p["notes"],
        note="Personal taste, learned from your likes, dislikes and star ratings. It steers "
        "about two thirds of new concepts; the rest explore freely. It is not a measure of "
        "what customers will buy.",
    )


# Benchmark -----------------------------------------------------------------------------


class BenchmarkSummary(BaseModel):
    id: str
    name: str
    status: str
    categories: list[str]
    per_arm: int
    engine_mode: str
    pieces: int
    votes: int
    created_by: str
    created_at: str
    engine_version: str
    judge: str
    arm_labels: dict[str, str]


@router.get("/benchmarks")
def benchmarks(ctx: DB) -> list[BenchmarkSummary]:
    from idea_factory.generation.creative import benchmark as bm

    rows = ctx.conn.execute(
        """SELECT b.id, b.name, b.status, b.categories, b.per_arm, b.engine_mode,
                  (SELECT count(*) FROM creative_benchmark_item i WHERE i.benchmark_id = b.id),
                  (SELECT count(*) FROM creative_benchmark_vote v WHERE v.benchmark_id = b.id),
                  b.created_by, b.created_at, b.baseline, b.engine_version, b.judge
           FROM creative_benchmark b ORDER BY b.created_at DESC LIMIT 50"""
    ).fetchall()
    return [
        BenchmarkSummary(
            id=str(r[0]), name=r[1], status=r[2], categories=list(r[3]), per_arm=r[4],
            engine_mode=r[5], pieces=int(r[6]), votes=int(r[7]), created_by=r[8],
            created_at=r[9].isoformat(), engine_version=r[11], judge=r[12],
            arm_labels=bm.arm_labels(r[10], r[11]),
        )
        for r in rows
    ]  # fmt: skip


@router.get("/benchmarks/{benchmark_id}")
def benchmark_report(benchmark_id: UUID, ctx: DB) -> dict[str, Any]:
    """Every metric per arm (overall and per category). Shown only after voting."""
    from idea_factory.generation.creative import benchmark as bm

    try:
        return bm.report(ctx.conn, benchmark_id, comparer_for(ctx.conn, ctx.env).repeats)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


class BlindPair(BaseModel):
    """Two pieces of one category, sides shuffled; which system made which is hidden."""

    left_id: str
    right_id: str
    left_asset: str
    right_asset: str
    category: str
    category_label: str
    brief: str  # the brief both pieces were made from, word for word
    remaining: int


@router.get("/benchmarks/{benchmark_id}/pair")
def blind_pair(benchmark_id: UUID, actor: str, ctx: DB) -> BlindPair | None:
    from idea_factory.generation.creative import benchmark as bm

    rows = ctx.conn.execute(
        """SELECT b.category, b.artwork_id, e.artwork_id, wb.master_asset_id, we.master_asset_id
           FROM creative_benchmark_item b
           JOIN creative_benchmark_item e ON e.benchmark_id = b.benchmark_id
                AND e.category = b.category AND e.arm = 'engine'
           JOIN artwork wb ON wb.id = b.artwork_id
           JOIN artwork we ON we.id = e.artwork_id
           WHERE b.benchmark_id = %s AND b.arm = 'baseline'
             AND NOT EXISTS (SELECT 1 FROM creative_benchmark_vote v
                             WHERE v.benchmark_id = b.benchmark_id AND v.actor = %s
                               AND v.baseline_id = b.artwork_id AND v.engine_id = e.artwork_id)
           ORDER BY md5(b.artwork_id::text || e.artwork_id::text || %s)""",
        (benchmark_id, actor, actor),
    ).fetchall()
    if not rows:
        return None
    cat, base, eng, base_asset, eng_asset = rows[0]
    # The side is a fixed hash of the pair, so a reload never flips it.
    flip = int(str(base).replace("-", "")[-1], 16) % 2 == 1
    left, right = (
        ((eng, eng_asset), (base, base_asset)) if flip else ((base, base_asset), (eng, eng_asset))
    )
    head = ctx.conn.execute(
        "SELECT baseline FROM creative_benchmark WHERE id = %s", (benchmark_id,)
    ).fetchone()
    c = bm.category(cat, str(head[0]) if head else "engine_v1")
    return BlindPair(
        left_id=str(left[0]), right_id=str(right[0]), left_asset=str(left[1]),
        right_asset=str(right[1]), category=cat, category_label=c.label if c else cat,
        brief=c.direction if c else "", remaining=len(rows),
    )  # fmt: skip


class BlindVote(BaseModel):
    actor: str
    left_id: UUID
    right_id: UUID
    choice: Literal["left", "right", "tie"]


@router.post("/benchmarks/{benchmark_id}/vote")
def blind_vote(benchmark_id: UUID, body: BlindVote, ctx: DB) -> BlindPair | None:
    """Record a blind preference and return the next pair."""
    actor = ctx.actor(body.actor)
    arms: dict[UUID, str] = dict(
        ctx.conn.execute(
            """SELECT artwork_id, arm FROM creative_benchmark_item
               WHERE benchmark_id = %s AND artwork_id IN (%s, %s)""",
            (benchmark_id, body.left_id, body.right_id),
        ).fetchall()
    )
    if set(arms.values()) != {"baseline", "engine"}:
        raise HTTPException(400, "not a pair from this benchmark")
    base = next(k for k, v in arms.items() if v == "baseline")
    eng = next(k for k, v in arms.items() if v == "engine")
    winner = (
        "tie"
        if body.choice == "tie"
        else arms[body.left_id if body.choice == "left" else body.right_id]
    )
    ctx.conn.execute(
        """INSERT INTO creative_benchmark_vote (benchmark_id, business_id, baseline_id,
                                                engine_id, winner, actor)
           VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (benchmark_id, baseline_id, engine_id, actor)
           DO UPDATE SET winner = EXCLUDED.winner, created_at = now()""",
        (benchmark_id, ctx.business_id, base, eng, winner, actor),
    )
    return blind_pair(benchmark_id, actor, ctx)
