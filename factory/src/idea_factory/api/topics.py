"""Art topics: the topic library that themed art (for example gym apparel) is drawn from.

Topics are found by `discover-topics` (an app job) and picked by `make-art --topics`,
best score first and round-robin across categories, so the factory keeps moving to topics
it has not used. People can retire a topic (never picked again) or bring it back.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from idea_factory.api import models as m
from idea_factory.api.context import Ctx, open_ctx
from idea_factory.generation.topics import pick, score

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api")

DEFAULT_NICHE = "gym_apparel"

_TOPICS_SQL = """
SELECT id, niche, name, category, spec, ip_basis, resonance, used_count, last_used_at,
       extract(epoch FROM now() - last_used_at) / 86400, status, created_at
FROM art_topic WHERE business_id = %s AND niche = %s AND status = ANY(%s)
"""


def _text(spec: dict[str, Any], key: str) -> str:
    value = spec.get(key)
    return value if isinstance(value, str) else ""


def _texts(spec: dict[str, Any], key: str) -> list[str]:
    value = spec.get(key)
    return [str(v) for v in value] if isinstance(value, list) else []


def _topic(r: tuple[Any, ...], ranks: dict[str, int]) -> m.ArtTopic:
    spec = dict(r[4] or {})
    days = None if r[9] is None else float(r[9])
    return m.ArtTopic(
        id=r[0],
        niche=r[1],
        name=r[2],
        category=r[3],
        ip_basis=r[5],
        franchise=_text(spec, "franchise"),
        owner=_text(spec, "owner"),
        why_it_resonates=_text(spec, "why_it_resonates"),
        visual_motifs=_texts(spec, "visual_motifs"),
        original_phrases=_texts(spec, "original_phrases"),
        original_route=_text(spec, "original_route"),
        popularity_note=_text(spec, "popularity_note"),
        resonance=int(r[6]),
        used_count=int(r[7]),
        last_used_at=r[8],
        status=r[10],
        score=round(score(int(r[6]), int(r[7]), days), 2),
        next_rank=ranks.get(str(r[0])),
        created_at=r[11],
    )


@router.get("/topics")
def list_topics(
    ctx: DB,
    niche: Annotated[str, Query(pattern=r"^[a-z0-9_]{1,40}$")] = DEFAULT_NICHE,
    status: Literal["active", "retired", "all"] = "active",
    route: Literal["any", "original", "fan_art"] = "any",
) -> m.ArtTopicList:
    """A niche's topics, in the order `make-art --topics` would take them for `route`."""
    statuses = ["active", "retired"] if status == "all" else [status]
    rows = ctx.conn.execute(_TOPICS_SQL, (ctx.business_id, niche, statuses)).fetchall()
    order = pick(ctx.conn, ctx.business_id, niche, max(1, len(rows)), route=route)
    ranks = {t["id"]: i + 1 for i, t in enumerate(order)}
    topics = sorted(
        (_topic(r, ranks) for r in rows),
        key=lambda t: (t.next_rank is None, t.next_rank or 0, -t.score, t.name),
    )
    niches = [
        m.FacetCount(value=r[0], count=int(r[1]))
        for r in ctx.conn.execute(
            # Every niche, so one whose topics are all retired can still be opened; the
            # count is of active topics.
            """SELECT niche, count(*) FILTER (WHERE status = 'active') FROM art_topic
               WHERE business_id = %s GROUP BY 1 ORDER BY 2 DESC, 1""",
            (ctx.business_id,),
        )
    ]
    return m.ArtTopicList(niche=niche, niches=niches, topics=topics)


@router.post("/topics/{topic_id}/status", responses={404: {"description": "No such topic"}})
def set_topic_status(topic_id: UUID, body: m.ArtTopicStatusRequest, ctx: DB) -> m.ArtTopic:
    """Retire a topic (make-art never picks it again) or bring it back."""
    actor = ctx.actor(body.actor)
    old = ctx.conn.execute(
        "SELECT status FROM art_topic WHERE id = %s AND business_id = %s FOR UPDATE",
        (topic_id, ctx.business_id),
    ).fetchone()
    if old is None:
        raise HTTPException(404, "no such topic")
    ctx.conn.execute(
        "UPDATE art_topic SET status = %s WHERE id = %s AND business_id = %s",
        (body.status, topic_id, ctx.business_id),
    )
    ctx.audit(
        actor,
        "art_topic.status",
        str(topic_id),
        {"from": old[0], "to": body.status, "reason": body.reason.strip()},
    )
    row = ctx.conn.execute(
        "SELECT id, niche, name, category, spec, ip_basis, resonance, used_count, last_used_at,"
        " extract(epoch FROM now() - last_used_at) / 86400, status, created_at"
        " FROM art_topic WHERE id = %s",
        (topic_id,),
    ).fetchone()
    assert row is not None  # noqa: S101 (locked above)
    return _topic(row, {})
