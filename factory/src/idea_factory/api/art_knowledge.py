"""Artistic intelligence endpoints (ADR 0032): the art knowledge library (people read,
add, edit, accept, retire, review, relate and cite entries), "Why it works" for one
artwork (its study, concept, art-direction decisions, critique and the knowledge behind
them), and the creative pipeline settings (engine, critic, vision check)."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from idea_factory.api.context import DB
from idea_factory.generation.creative import critic as cr
from idea_factory.generation.creative import settings as cset
from idea_factory.generation.creative import study as st
from idea_factory.knowledge import art_knowledge as ak

router = APIRouter(prefix="/api")

Kind = Literal[
    "principle", "composition", "color", "typography", "illustration", "drawing",
    "symbolism", "storytelling", "movement", "discipline", "aesthetic", "production",
    "pitfall",
]  # fmt: skip
LinkKind = Literal[
    "influenced_by", "reacts_against", "pairs_with", "contrasts_with", "part_of", "uses",
    "evokes", "risks", "alternative_to", "related",
]  # fmt: skip


assert set(Kind.__args__) == set(ak.KINDS)  # type: ignore[attr-defined]  # noqa: S101
assert set(LinkKind.__args__) == set(ak.LINK_KINDS)  # type: ignore[attr-defined]  # noqa: S101


class KnowledgeItem(BaseModel):
    key: str
    kind: str
    kind_label: str
    name: str
    summary: str
    status: str
    origin: str
    reviewed: bool
    sources: int
    uses: int
    provenance: str


class KnowledgeList(BaseModel):
    items: list[KnowledgeItem]
    kinds: dict[str, str]
    link_kinds: dict[str, str]
    counts: dict[str, int]
    proposed: int
    note: str


@router.get("/art-knowledge")
def knowledge_list(
    ctx: DB, kind: Kind | None = None, status: str | None = None, q: str = ""
) -> KnowledgeList:
    ak.ensure_seed(ctx.conn, ctx.business_id)
    if status not in (None, "active", "proposed", "retired"):
        raise HTTPException(400, "status is active, proposed or retired")
    items = ak.listing(ctx.conn, ctx.business_id, kind=kind, status=status, q=q[:80])
    counts: dict[str, int] = dict(
        ctx.conn.execute(
            """SELECT kind, count(*) FROM art_knowledge
               WHERE business_id = %s AND status = 'active' GROUP BY kind""",
            (ctx.business_id,),
        ).fetchall()
    )
    proposed = ctx.conn.execute(
        "SELECT count(*) FROM art_knowledge WHERE business_id = %s AND status = 'proposed'",
        (ctx.business_id,),
    ).fetchone()
    return KnowledgeList(
        items=[KnowledgeItem(**i) for i in items],
        kinds=ak.KIND_LABELS,
        link_kinds=ak.LINK_LABELS,
        counts={k: int(v) for k, v in counts.items()},
        proposed=int(proposed[0]) if proposed else 0,
        note="The principles the creative pipeline reasons with. Each entry says why it "
        "works, how to use it, when breaking it works and how it fails. Starting entries "
        "were curated by Claude from the cited books and museum pages and are labelled "
        "that way until a person marks them reviewed.",
    )


@router.get("/art-knowledge/{key}")
def knowledge_detail(key: str, ctx: DB) -> dict[str, Any]:
    d = ak.detail(ctx.conn, ctx.business_id, key)
    if d is None:
        raise HTTPException(404, "no such entry")
    return d


class EntryIn(BaseModel):
    actor: str
    kind: Kind | None = None
    name: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=600)
    why_it_works: str | None = Field(default=None, max_length=1200)
    how_to_use: str | None = Field(default=None, max_length=1200)
    when_to_break: str | None = Field(default=None, max_length=800)
    failure_modes: str | None = Field(default=None, max_length=800)
    visual_signals: list[str] | None = Field(default=None, max_length=12)
    vocabulary: list[str] | None = Field(default=None, max_length=12)
    suits: list[str] | None = Field(default=None, max_length=12)


@router.post("/art-knowledge")
def knowledge_create(body: EntryIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        key = ak.save(ctx.conn, ctx.business_id, body.model_dump(exclude={"actor"}), actor)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "art_knowledge.create", key, {"name": body.name})
    return knowledge_detail(key, ctx)


@router.put("/art-knowledge/{key}")
def knowledge_edit(key: str, body: EntryIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        ak.save(ctx.conn, ctx.business_id, body.model_dump(exclude={"actor"}), actor, key=key)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "art_knowledge.edit", key, {})
    return knowledge_detail(key, ctx)


class StatusIn(BaseModel):
    actor: str
    status: Literal["active", "retired"]


@router.post("/art-knowledge/{key}/status")
def knowledge_status(key: str, body: StatusIn, ctx: DB) -> dict[str, Any]:
    """Accept a proposal (active), retire an entry, or bring it back."""
    actor = ctx.actor(body.actor)
    try:
        ak.set_status(ctx.conn, ctx.business_id, key, body.status, actor)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    ctx.audit(actor, "art_knowledge.status", key, {"status": body.status})
    return knowledge_detail(key, ctx)


class ActorIn(BaseModel):
    actor: str


@router.post("/art-knowledge/{key}/review")
def knowledge_review(key: str, body: ActorIn, ctx: DB) -> dict[str, Any]:
    """A person has checked the entry against its sources."""
    actor = ctx.actor(body.actor)
    try:
        ak.mark_reviewed(ctx.conn, ctx.business_id, key, actor)
    except LookupError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "art_knowledge.review", key, {})
    return knowledge_detail(key, ctx)


class LinkIn(BaseModel):
    actor: str
    to: str = Field(max_length=61)
    kind: LinkKind
    note: str = Field(default="", max_length=300)
    remove: bool = False


@router.post("/art-knowledge/{key}/links")
def knowledge_link(key: str, body: LinkIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        if body.remove:
            ak.remove_link(ctx.conn, ctx.business_id, key, body.to, body.kind)
        else:
            ak.add_link(ctx.conn, ctx.business_id, key, body.to, body.kind, body.note)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "art_knowledge.link", key, body.model_dump(exclude={"actor"}))
    return knowledge_detail(key, ctx)


class SourceIn(BaseModel):
    actor: str
    kind: Literal["book", "article", "museum", "reference", "person", "observation"] = "book"
    title: str = Field(min_length=2, max_length=300)
    author: str = Field(default="", max_length=200)
    year: int | None = Field(default=None, ge=1000, le=2100)
    publisher: str = Field(default="", max_length=200)
    url: str = Field(default="", max_length=500)
    locator: str = Field(default="", max_length=200)


@router.post("/art-knowledge/{key}/sources")
def knowledge_source(key: str, body: SourceIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        ak.add_source(ctx.conn, ctx.business_id, key, body.model_dump(exclude={"actor"}), actor)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "art_knowledge.source", key, {"title": body.title})
    return knowledge_detail(key, ctx)


# Why it works ------------------------------------------------------------------------------


class WhyItWorks(BaseModel):
    engine: str  # "v2", "v1" or "" (made before the creative engine)
    study: dict[str, Any] | None
    concept: dict[str, Any] | None
    decisions: list[dict[str, Any]]
    critique: dict[str, Any] | None
    refinement: dict[str, Any] | None
    knowledge: dict[str, dict[str, Any]]
    labels: dict[str, str]
    note: str


@router.get("/artwork/{artwork_id}/why")
def why_it_works(artwork_id: UUID, ctx: DB) -> WhyItWorks:
    """The reasoning behind one piece, in the order it happened: what the person wanted
    (the study), the idea (concept), each art-direction decision and its purpose, what the
    critic saw in the finished image, and the knowledge each step built on."""
    from idea_factory.knowledge import creative_store as store

    row = ctx.conn.execute("SELECT brief FROM artwork WHERE id = %s", (artwork_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "no such artwork")
    brief = row[0] or {}
    actx = ak.artwork_context(ctx.conn, artwork_id)
    keys: list[str] = []
    study: dict[str, Any] | None = None
    if actx["study"]:
        s = actx["study"]
        study = {
            "understanding": s.get("understanding") or {},
            "influences": s.get("influences") or [],
            "directions": s.get("directions") or [],
            "pitfalls": s.get("pitfalls") or [],
            "text": st.as_text(s),
        }
        keys += [i["key"] for i in study["influences"]] + [p["key"] for p in study["pitfalls"]]
    concept: dict[str, Any] | None = None
    if actx["concept"]:
        c = actx["concept"]
        concept = {
            "core_idea": c.get("core_idea", ""),
            "message": c.get("message", ""),
            "audience": c.get("audience", ""),
            "direction": c.get("direction", ""),
            "influences": c.get("influences") or [],
            "rule_breaks": c.get("rule_breaks") or [],
            "originality": c.get("originality", ""),
            # ADR 0033: how it was interpreted, how it links back to the audience and
            # slogan, and what the art director sent back before any image was made.
            "interpretation": c.get("interpretation", ""),
            "bridge": c.get("bridge", ""),
            "revision": c.get("revision"),
        }
        keys += concept["influences"] + [r.get("key", "") for r in concept["rule_breaks"]]
    # A revision's brief is a copy of its original's, decisions included.
    decisions = list(brief.get("decisions") or [])
    for d in decisions:
        keys += d.get("knowledge") or []
    ev = store.latest_evaluation(ctx.conn, artwork_id, "visual_quality")
    critique = None
    if ev and str(ev.get("evaluator", "")).startswith(cr.CRITIC_VERSIONS):
        scores: dict[str, Any] = ev["scores"]
        critique = {**scores, "evaluator": ev["evaluator"], "at": ev.get("created_at")}
        keys += cr.knowledge_keys(scores)
    entries = {e.key: e for e in ak.load(ctx.conn, ctx.business_id, ("active", "proposed"))}
    knowledge = {
        k: {"name": entries[k].name, "kind": entries[k].kind,
            "kind_label": ak.KIND_LABELS.get(entries[k].kind, entries[k].kind),
            "summary": entries[k].summary, "why_it_works": entries[k].why_it_works,
            "provenance": entries[k].provenance()}
        for k in dict.fromkeys(keys) if k in entries
    }  # fmt: skip
    return WhyItWorks(
        engine=str(brief.get("engine") or ("v1" if brief.get("concept_id") else "")),
        study=study,
        concept=concept,
        decisions=decisions,
        critique=critique,
        refinement=brief.get("refinement"),
        knowledge=knowledge,
        labels=cr.LABELS,
        note="This is how the piece was reasoned, not a verdict on it: the critique "
        "describes what it saw and gives no score. Your and Dani's judgement decides.",
    )


# Settings ---------------------------------------------------------------------------------


class PipelineSettings(BaseModel):
    engine: str
    critic: str
    critic_model: str | None
    vision: dict[str, Any]
    engines: dict[str, str]
    critics: dict[str, str]


def _settings(ctx: Any) -> PipelineSettings:
    critic, model = cset.critic(ctx.conn, ctx.env)
    return PipelineSettings(
        engine=cset.engine_version(ctx.conn, ctx.env),
        critic=critic,
        critic_model=model,
        vision=cset.vision_status(ctx.conn, ctx.env),
        engines={
            "v2": "Artistic pipeline: study, knowledge, specialist panel, art direction with "
            "reasons, critique of the finished image",
            "v1": "Creative engine (ADR 0030): concepts, critique, art direction, scored review",
        },
        critics={
            "codex_cli": "Codex (the model that draws) looks at the finished art",
            "claude_cli": "Claude looks at the finished art: a separate eye (needs the "
            "vision check on this computer first)",
        },
    )


@router.get("/creative/pipeline")
def pipeline_settings(ctx: DB) -> PipelineSettings:
    return _settings(ctx)


class PipelineIn(BaseModel):
    actor: str
    engine: Literal["v1", "v2"] | None = None
    critic: Literal["codex_cli", "claude_cli"] | None = None


@router.put("/creative/pipeline")
def set_pipeline(body: PipelineIn, ctx: DB) -> PipelineSettings:
    actor = ctx.actor(body.actor)
    try:
        if body.engine:
            cset.set_engine(ctx.conn, body.engine, actor, ctx.env)
        if body.critic:
            cset.set_critic(ctx.conn, body.critic, actor, env=ctx.env)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ctx.audit(actor, "creative.pipeline", "", body.model_dump(exclude={"actor"}))
    return _settings(ctx)
