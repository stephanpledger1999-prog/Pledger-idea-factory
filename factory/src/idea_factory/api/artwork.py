"""Artwork Library endpoints: art as its own entity, apart from ideas and products.

Read-mostly. The app can shortlist, favorite, archive or reject artwork and record a
person's rating, but it never changes commercial status: clearing artwork for commercial
use is a person's decision recorded with `clear-artwork` on the command line, as the
owner role (the database refuses it from the application role).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from idea_factory.api import models as m
from idea_factory.api import notifications as nf
from idea_factory.api.context import Ctx, open_ctx

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api")

# Quarantined work (it broke an exclusion) is kept but shown only on the Quarantine page.
HIDDEN_BY_DEFAULT = ("archived", "rejected", "quarantined")

_SUMMARY_SELECT = """
SELECT a.id, a.title, a.mode, a.style, a.subject, a.status, a.ip_basis,
       jsonb_array_length(a.ip_references), a.commercial_status, a.master_asset_id,
       a.thumbnail_asset_id, a.brand_id, b.name,
       (SELECT e.overall FROM artwork_evaluation e WHERE e.artwork_id = a.id
          AND e.kind = 'artistic' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
       (SELECT e.overall FROM artwork_evaluation e WHERE e.artwork_id = a.id
          AND e.kind = 'commercial' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
       (SELECT avg(f.rating) FROM artwork_feedback f WHERE f.artwork_id = a.id),
       a.created_at
FROM artwork a LEFT JOIN brand b ON b.id = a.brand_id
"""


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


def _summary(r: tuple[Any, ...]) -> m.ArtworkSummary:
    return m.ArtworkSummary(
        id=r[0],
        title=r[1],
        mode=r[2],
        style=r[3],
        subject=r[4],
        status=r[5],
        ip_basis=r[6],
        ip_reference_count=int(r[7] or 0),
        commercial_status=r[8],
        master_asset_id=r[9],
        thumbnail_asset_id=r[10],
        brand_id=r[11],
        brand_name=r[12],
        artistic_score=_num(r[13]),
        commercial_score=_num(r[14]),
        rating=_num(r[15]),
        created_at=r[16],
    )


@router.get("/artwork")
def list_artwork(
    ctx: DB,
    q: str = "",
    mode: str = "",
    status: str = "",
    ip_basis: str = "",
    commercial_status: str = "",
    tag: Annotated[str, Query(description="kind:value, e.g. style:linocut")] = "",
    collection: UUID | None = None,
    brand: UUID | None = None,
    versions: Annotated[
        bool, Query(description="include colour versions (shown on their master by default)")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
    viewer: Annotated[str, Query(description="whose new/read state to use")] = "",
    show: Annotated[nf.Show, Query(description="all, new, recent, updated or viewed")] = "all",
    notification: Annotated[int | None, Query(description="only this batch")] = None,
) -> m.ArtworkPage:
    who = nf.viewer(ctx, viewer) if (viewer or ctx.signed_in or show != "all") else ""
    where: list[str] = []
    params: list[object] = []
    if notification is not None:
        where.append("a.id = ANY(%s)")
        params.append(nf.notification_member_ids(ctx, notification, "artwork"))
        # A batch shows everything in it, colour versions included.
        versions = True
    if show != "all":
        clause, extra = nf.item_filter(ctx, who, "artwork", "a.id", show)
        where.append(clause.replace("{created}", "a.created_at"))
        params += extra
    if q.strip():
        like = f"%{q.strip()}%"
        where.append(
            "(a.title ILIKE %s OR a.subject ILIKE %s OR a.style ILIKE %s OR a.description ILIKE %s)"
        )
        params += [like] * 4
    for column, value in (
        ("a.mode", mode),
        ("a.ip_basis", ip_basis),
        ("a.commercial_status", commercial_status),
    ):
        if value:
            where.append(f"{column} = %s")
            params.append(value)
    if status:
        where.append("a.status = %s")
        params.append(status)
    else:
        where.append("a.status <> ALL(%s)")
        params.append(list(HIDDEN_BY_DEFAULT))
    if tag:
        kind, sep, value = tag.partition(":")
        if not sep or not value:
            raise HTTPException(422, "tag must look like kind:value")
        where.append(
            "EXISTS (SELECT 1 FROM artwork_tag t WHERE t.artwork_id = a.id "
            "AND t.kind = %s AND t.value = %s)"
        )
        params += [kind, value]
    if collection is not None:
        where.append(
            "EXISTS (SELECT 1 FROM collection_member c WHERE c.artwork_id = a.id "
            "AND c.collection_id = %s)"
        )
        params.append(collection)
    if brand is not None:
        where.append("a.brand_id = %s")
        params.append(brand)
    if not versions:
        where.append("a.relation_to_parent IS DISTINCT FROM 'colorway'")
    clause = " AND ".join(where)
    # The clause is built from fixed fragments; every value is a parameter.
    count_sql = f"SELECT count(*) FROM artwork a WHERE {clause}"  # noqa: S608
    total_row = ctx.conn.execute(count_sql, params).fetchone()
    rows = ctx.conn.execute(
        f"{_SUMMARY_SELECT} WHERE {clause} ORDER BY a.created_at DESC, a.id LIMIT %s OFFSET %s",
        [*params, limit, offset],
    ).fetchall()
    total = int(total_row[0]) if total_row else 0
    items = [_summary(r) for r in rows]
    fresh = nf.new_ids(ctx, who, "artwork", [i.id for i in items])
    for item in items:
        item.is_new = item.id in fresh
    return m.ArtworkPage(total=total, items=items)


def _counts(ctx: Ctx, column: str) -> list[m.FacetCount]:
    return [
        m.FacetCount(value=r[0], count=int(r[1]))
        for r in ctx.conn.execute(
            f"SELECT {column}, count(*) FROM artwork GROUP BY 1 ORDER BY 2 DESC, 1"  # noqa: S608 - column is one of four constants
        )
    ]


@router.get("/artwork-facets")
def artwork_facets(ctx: DB) -> m.ArtworkFacets:
    total = ctx.conn.execute("SELECT count(*) FROM artwork").fetchone()
    tags: dict[str, list[m.FacetCount]] = defaultdict(list)
    for kind, value, n in ctx.conn.execute(
        """SELECT kind, value, n FROM (
             SELECT kind, value, count(*) AS n,
                    row_number() OVER (PARTITION BY kind ORDER BY count(*) DESC, value) AS rk
             FROM artwork_tag GROUP BY kind, value) t
           WHERE rk <= 15 ORDER BY kind, n DESC, value"""
    ):
        tags[kind].append(m.FacetCount(value=value, count=int(n)))
    collections = [
        m.CollectionFacet(id=r[0], name=r[1], count=int(r[2]))
        for r in ctx.conn.execute(
            """SELECT c.id, c.name, count(cm.artwork_id) FROM collection c
               LEFT JOIN collection_member cm ON cm.collection_id = c.id
               GROUP BY c.id, c.name, c.created_at ORDER BY c.created_at DESC LIMIT 50"""
        )
    ]
    return m.ArtworkFacets(
        total=int(total[0]) if total else 0,
        modes=_counts(ctx, "mode"),
        statuses=_counts(ctx, "status"),
        ip_bases=_counts(ctx, "ip_basis"),
        commercial_statuses=_counts(ctx, "commercial_status"),
        tags=dict(tags),
        collections=collections,
    )


def _detail(ctx: Ctx, artwork_id: UUID) -> m.ArtworkDetail:
    row = ctx.conn.execute(f"{_SUMMARY_SELECT} WHERE a.id = %s", (artwork_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "no such artwork")
    extra = ctx.conn.execute(
        """SELECT a.description, a.mood, a.palette, a.width, a.height, a.aspect_ratio,
                  a.prompt, a.brief, a.provider, a.model, a.product_applications,
                  a.ip_references, a.cleared_by, a.clearance_basis, a.cleared_at,
                  a.created_by, u.name, a.parent_artwork_id, a.relation_to_parent
           FROM artwork a LEFT JOIN universe u ON u.id = a.universe_id WHERE a.id = %s""",
        (artwork_id,),
    ).fetchone()
    assert extra is not None  # noqa: S101 (found above)
    conn = ctx.conn
    related: list[m.ArtworkLink] = []
    if extra[17] is not None:
        parent = conn.execute("SELECT title FROM artwork WHERE id = %s", (extra[17],)).fetchone()
        if parent is not None:
            label = "made from" if extra[18] == "derived" else f"{extra[18]} of"
            related.append(m.ArtworkLink(id=extra[17], title=parent[0], relation=label))
    related += [
        m.ArtworkLink(
            id=r[0],
            title=r[1],
            relation="made in a run from it" if r[2] == "derived" else str(r[2]),
        )
        for r in conn.execute(
            "SELECT id, title, relation_to_parent FROM artwork WHERE parent_artwork_id = %s "
            "AND relation_to_parent IS DISTINCT FROM 'colorway' ORDER BY created_at",
            (artwork_id,),
        )
    ]
    related += [
        m.ArtworkLink(id=r[0], title=r[1], relation=str(r[2]).replace("_", " "))
        for r in conn.execute(
            """SELECT b.id, b.title, e.kind FROM artwork_edge e
               JOIN artwork b ON b.id = CASE WHEN e.from_artwork = %s THEN e.to_artwork
                                             ELSE e.from_artwork END
               WHERE e.from_artwork = %s OR e.to_artwork = %s ORDER BY e.score DESC NULLS LAST
               LIMIT 20""",
            (artwork_id, artwork_id, artwork_id),
        )
    ]
    # A run that develops an artwork (new concepts, collection pieces, brand art) records it in
    # generation_output.source_ids; since 0014 the new piece also names its source as a
    # 'derived' parent. Runs from several sources only have the run record, so show it both
    # ways (without repeating a parent link); the source itself is never edited.
    seen = {r.id for r in related} | {artwork_id}
    for r in conn.execute(
        """SELECT s.id, s.title, 'made from', s.created_at
           FROM generation_output o
           JOIN artwork s ON o.source_ids ? s.id::text
           WHERE o.artwork_id = %s
           UNION
           SELECT w.id, w.title, 'made in a run from it', w.created_at
           FROM generation_output o JOIN artwork w ON w.id = o.artwork_id
           WHERE o.source_ids ? %s
           ORDER BY 3, 4 LIMIT 60""",
        (artwork_id, str(artwork_id)),
    ):
        if r[0] not in seen:
            seen.add(r[0])
            related.append(m.ArtworkLink(id=r[0], title=r[1], relation=r[2]))
    return m.ArtworkDetail(
        **_summary(row).model_dump(),
        description=extra[0],
        mood=extra[1],
        palette=list(extra[2] or []),
        width=extra[3],
        height=extra[4],
        aspect_ratio=extra[5],
        prompt=extra[6],
        brief=dict(extra[7] or {}),
        provider=extra[8],
        model=extra[9],
        product_applications=list(extra[10] or []),
        ip_references=list(extra[11] or []),
        cleared_by=extra[12],
        clearance_basis=extra[13],
        cleared_at=extra[14],
        created_by=extra[15],
        universe_name=extra[16],
        characters=[
            r[0]
            for r in conn.execute(
                """SELECT c.name FROM artwork_character ac JOIN character c
                   ON c.id = ac.character_id WHERE ac.artwork_id = %s ORDER BY c.name""",
                (artwork_id,),
            )
        ],
        tags=[
            m.ArtworkTag(kind=r[0], value=r[1], assigned_by=r[2])
            for r in conn.execute(
                "SELECT kind, value, assigned_by FROM artwork_tag WHERE artwork_id = %s "
                "ORDER BY kind, value",
                (artwork_id,),
            )
        ],
        evaluations=[
            m.ArtworkEvaluation(
                kind=r[0],
                overall=_num(r[1]),
                scores=dict(r[2] or {}),
                evaluator=r[3],
                created_at=r[4],
            )
            for r in conn.execute(
                """SELECT kind, overall, scores, evaluator, created_at FROM artwork_evaluation
                   WHERE artwork_id = %s ORDER BY created_at DESC, id DESC""",
                (artwork_id,),
            )
        ],
        feedback=[
            m.ArtworkFeedback(actor=r[0], rating=r[1], note=r[2], created_at=r[3])
            for r in conn.execute(
                """SELECT actor, rating, note, created_at FROM artwork_feedback
                   WHERE artwork_id = %s ORDER BY created_at DESC, id DESC""",
                (artwork_id,),
            )
        ],
        adaptations=[
            m.ArtworkAdaptation(
                id=r[0],
                asset_id=r[1],
                product_kind=r[2],
                placement=r[3],
                method=r[4],
                purpose=r[5],
                status=r[6],
                created_at=r[7],
                readiness=(r[8] or {}).get("level"),
                readiness_reasons=list((r[8] or {}).get("reasons") or []),
            )
            for r in conn.execute(
                """SELECT id, asset_id, product_kind, placement, method, purpose, status,
                          created_at,
                          (SELECT o FROM jsonb_array_elements(operations) o
                           WHERE o->>'op' = 'readiness' LIMIT 1)
                   FROM product_adaptation WHERE artwork_id = %s
                   ORDER BY created_at""",
                (artwork_id,),
            )
        ],
        related=related,
        versions=[
            m.ArtworkVersion(
                id=r[0],
                title=r[1],
                kind=str(r[2] or "version"),
                label=str(r[3] or r[2] or "version"),
                provider=r[4],
                edges=r[5],
                master_asset_id=r[6],
                status=r[7],
                commercial_status=r[8],
                created_at=r[9],
            )
            for r in conn.execute(
                """SELECT id, title, brief -> 'colorway' ->> 'kind',
                          brief -> 'colorway' ->> 'label', provider,
                          brief -> 'colorway' ->> 'edges', master_asset_id, status,
                          commercial_status, created_at
                   FROM artwork WHERE parent_artwork_id = %s AND relation_to_parent = 'colorway'
                   ORDER BY created_at, id""",
                (artwork_id,),
            )
        ],
        collections=[
            r[0]
            for r in conn.execute(
                """SELECT DISTINCT c.name FROM collection_member cm
                   JOIN collection c ON c.id = cm.collection_id
                   WHERE cm.artwork_id = %s ORDER BY c.name""",
                (artwork_id,),
            )
        ],
    )


@router.get("/artwork/{artwork_id}")
def get_artwork(artwork_id: UUID, ctx: DB) -> m.ArtworkDetail:
    return _detail(ctx, artwork_id)


@router.post("/artwork/{artwork_id}/status")
def set_artwork_status(artwork_id: UUID, body: m.ArtworkStatusRequest, ctx: DB) -> m.ArtworkDetail:
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "UPDATE artwork SET status = %s WHERE id = %s RETURNING id", (body.status, artwork_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such artwork")
    note = body.note.strip()
    text = f"Marked {body.status}: {note}" if note else f"Marked {body.status}"
    ctx.conn.execute(
        """INSERT INTO artwork_feedback (artwork_id, business_id, actor, note)
           VALUES (%s, %s, %s, %s)""",
        (artwork_id, ctx.business_id, actor, text),
    )
    ctx.audit(actor, "artwork.status", str(artwork_id), {"status": body.status, "note": note})
    return _detail(ctx, artwork_id)


@router.post("/artwork/{artwork_id}/feedback")
def add_artwork_feedback(
    artwork_id: UUID, body: m.ArtworkFeedbackRequest, ctx: DB
) -> m.ArtworkDetail:
    actor = ctx.actor(body.actor)
    note = body.note.strip()
    if body.rating is None and not note:
        raise HTTPException(422, "give a rating, a note, or both")
    if ctx.conn.execute("SELECT 1 FROM artwork WHERE id = %s", (artwork_id,)).fetchone() is None:
        raise HTTPException(404, "no such artwork")
    ctx.conn.execute(
        """INSERT INTO artwork_feedback (artwork_id, business_id, actor, rating, note)
           VALUES (%s, %s, %s, %s, %s)""",
        (artwork_id, ctx.business_id, actor, body.rating, note),
    )
    ctx.audit(actor, "artwork.feedback", str(artwork_id), {"rating": body.rating, "note": note})
    return _detail(ctx, artwork_id)


@router.get("/artwork/{artwork_id}/similar")
def similar_artwork(
    artwork_id: UUID, ctx: DB, k: Annotated[int, Query(ge=1, le=50)] = 12
) -> dict[str, Any]:
    """Artwork that looks most alike (local image model; empty until `embeddings artwork`
    has run). Similarity is a cosine of image vectors, not a judgement of originality."""
    from idea_factory.knowledge import visual_similarity as vs

    matches = vs.similar(ctx.conn, artwork_id, k=k)
    return {
        "model": vs.IMAGE_MODEL,
        "same_picture_at": vs.SAME_PICTURE,
        "looks_alike_at": vs.LOOKS_ALIKE,
        "provisional": True,
        "items": [
            {
                "id": str(x.artwork_id),
                "title": x.title,
                "similarity": x.similarity,
                "relation": x.relation,
            }
            for x in matches
        ],
    }
