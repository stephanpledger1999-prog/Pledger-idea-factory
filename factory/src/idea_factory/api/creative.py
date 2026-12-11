"""Brand Incubator, universes and creative-mode endpoints.

Brands and universes are read here and their stage or status can be set by a person.
New brands and universes are made by app jobs (`incubate_brand`, `create_universe`),
which run the same command-line steps as a person would.

Creative modes are switched with the same functions the command line's `set-mode` and
`mode-preset` use, on a separate owner-role connection: the application role may only
read `creative_mode`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from idea_factory.api import models as m
from idea_factory.api.artwork import _summary
from idea_factory.api.context import Ctx, database_url, open_ctx

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api")

# Complete literal queries: every request value is a bound parameter.
_BRANDS_SQL = """
SELECT b.id, b.name, b.lifecycle_stage, c.concept, c.version, c.created_at,
       (SELECT count(*) FROM artwork w WHERE w.brand_id = b.id AND w.business_id = b.business_id
          AND w.status <> 'quarantined'),
       (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
          WHERE w.brand_id = b.id AND w.business_id = b.business_id
            AND w.status <> 'quarantined'
          ORDER BY (w.mode = 'logo') DESC, w.created_at LIMIT 1),
       b.created_at
FROM brand b
LEFT JOIN LATERAL (SELECT concept, version, created_at FROM brand_concept
                   WHERE brand_id = b.id ORDER BY version DESC LIMIT 1) c ON true
WHERE b.business_id = %s AND (%s::uuid IS NULL OR b.id = %s::uuid)
  AND b.lifecycle_stage <> 'quarantined'  -- held by an exclusion: see Quarantine
ORDER BY b.created_at DESC
"""

_OWNED_ART_SQL = """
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
WHERE a.business_id = %s
  AND a.status <> 'quarantined'  -- held by an exclusion: see Quarantine
  AND (%s::uuid IS NULL OR a.brand_id = %s::uuid)
  AND (%s::uuid IS NULL OR a.universe_id = %s::uuid)
ORDER BY a.created_at, a.id
"""


def _palette(concept: dict[str, Any] | None) -> list[str]:
    colors = (concept or {}).get("palette") or []
    return [str(p["hex"]) for p in colors if isinstance(p, dict) and p.get("hex")][:8]


def _brand(r: tuple[Any, ...]) -> m.BrandSummary:
    concept = r[3] or None
    return m.BrandSummary(
        id=r[0],
        name=r[1],
        stage=r[2],
        tagline=(concept or {}).get("tagline"),
        category=(concept or {}).get("category"),
        palette=_palette(concept),
        concept_version=r[4],
        image_count=int(r[6] or 0),
        cover_asset_id=r[7],
        created_at=r[8],
    )


@router.get("/brands")
def list_brands(ctx: DB) -> list[m.BrandSummary]:
    rows = ctx.conn.execute(
        _BRANDS_SQL,
        (ctx.business_id, None, None),
    ).fetchall()
    return [_brand(r) for r in rows]


@router.get("/brands/{brand_id}")
def get_brand(brand_id: UUID, ctx: DB) -> m.BrandDetail:
    c = ctx.conn
    row = c.execute(_BRANDS_SQL, (ctx.business_id, brand_id, brand_id)).fetchone()
    if row is None:
        raise HTTPException(404, "no such brand")
    images = [
        _summary(r)
        for r in c.execute(
            _OWNED_ART_SQL, (ctx.business_id, brand_id, brand_id, None, None)
        ).fetchall()
    ]
    collections = [
        m.BrandCollection(id=r[0], name=r[1], concept=r[2], artwork_ids=list(r[3] or []))
        for r in c.execute(
            """SELECT k.id, k.name, k.concept,
                      array_remove(array_agg(cm.artwork_id ORDER BY cm.position), NULL)
               FROM collection k LEFT JOIN collection_member cm ON cm.collection_id = k.id
               WHERE k.brand_id = %s AND k.business_id = %s
                 AND (cm.business_id IS NULL OR cm.business_id = k.business_id)
               GROUP BY k.id ORDER BY k.created_at""",
            (brand_id, ctx.business_id),
        ).fetchall()
    ]
    return m.BrandDetail(
        **_brand(row).model_dump(),
        concept=row[3],
        concept_created_at=row[5],
        images=images,
        collections=collections,
    )


@router.post("/brands/{brand_id}/stage")
def set_brand_stage(brand_id: UUID, body: m.BrandStageRequest, ctx: DB) -> m.BrandDetail:
    """Record where a person puts the brand. Moving a brand starts no work, registers
    nothing and publishes nothing."""
    actor = ctx.actor(body.actor)
    old = ctx.conn.execute(
        "SELECT lifecycle_stage FROM brand WHERE id = %s AND business_id = %s FOR UPDATE",
        (brand_id, ctx.business_id),
    ).fetchone()
    if old is None:
        raise HTTPException(404, "no such brand")
    if old[0] == "quarantined":
        raise HTTPException(409, "this brand is held by an exclusion; release it first")
    if old[0] != body.stage:
        ctx.conn.execute(
            "UPDATE brand SET lifecycle_stage = %s WHERE id = %s", (body.stage, brand_id)
        )
        ctx.audit(actor, "brand.stage", str(brand_id), {"from": old[0], "to": body.stage})
    return get_brand(brand_id, ctx)


_UNIVERSES_SQL = """
SELECT u.id, u.name, u.logline, u.status,
       (SELECT count(*) FROM character k
          WHERE k.universe_id = u.id AND k.business_id = u.business_id
            AND k.status = 'active'),
       (SELECT count(*) FROM artwork w
          WHERE w.universe_id = u.id AND w.business_id = u.business_id),
       coalesce((SELECT k.reference_asset_id FROM character k
                  WHERE k.universe_id = u.id AND k.business_id = u.business_id
                    AND k.reference_asset_id IS NOT NULL AND k.status = 'active'
                  ORDER BY k.created_at, k.name LIMIT 1),
                (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
                  WHERE w.universe_id = u.id AND w.business_id = u.business_id
                  ORDER BY w.created_at LIMIT 1)),
       u.created_at, u.spec
FROM universe u
WHERE u.business_id = %s AND (%s::uuid IS NULL OR u.id = %s::uuid)
  AND u.status <> 'quarantined'  -- held by an exclusion: see Quarantine
ORDER BY u.created_at DESC
"""


def _universe(r: tuple[Any, ...]) -> m.UniverseSummary:
    return m.UniverseSummary(
        id=r[0],
        name=r[1],
        logline=r[2],
        status=r[3],
        character_count=int(r[4] or 0),
        artwork_count=int(r[5] or 0),
        cover_asset_id=r[6],
        created_at=r[7],
    )


@router.get("/universes")
def list_universes(ctx: DB) -> list[m.UniverseSummary]:
    rows = ctx.conn.execute(
        _UNIVERSES_SQL,
        (ctx.business_id, None, None),
    ).fetchall()
    return [_universe(r) for r in rows]


@router.get("/universes/{universe_id}")
def get_universe(universe_id: UUID, ctx: DB) -> m.UniverseDetail:
    c = ctx.conn
    row = c.execute(
        _UNIVERSES_SQL,
        (ctx.business_id, universe_id, universe_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such universe")
    characters = [
        m.Character(id=r[0], name=r[1], spec=r[2] or {}, reference_asset_id=r[3])
        for r in c.execute(
            """SELECT id, name, spec, reference_asset_id FROM character
               WHERE universe_id = %s AND business_id = %s AND status = 'active'
               ORDER BY created_at, name""",
            (universe_id, ctx.business_id),
        ).fetchall()
    ]
    artworks = [
        _summary(r)
        for r in c.execute(
            _OWNED_ART_SQL,
            (ctx.business_id, None, None, universe_id, universe_id),
        ).fetchall()
    ]
    return m.UniverseDetail(
        **_universe(row).model_dump(), spec=row[8] or {}, characters=characters, artworks=artworks
    )


@router.post("/universes/{universe_id}/status")
def set_universe_status(
    universe_id: UUID, body: m.UniverseStatusRequest, ctx: DB
) -> m.UniverseDetail:
    actor = ctx.actor(body.actor)
    old = ctx.conn.execute(
        "SELECT status FROM universe WHERE id = %s AND business_id = %s FOR UPDATE",
        (universe_id, ctx.business_id),
    ).fetchone()
    if old is None:
        raise HTTPException(404, "no such universe")
    if old[0] == "quarantined":
        raise HTTPException(409, "this universe is held by an exclusion; release it first")
    if old[0] != body.status:
        ctx.conn.execute(
            "UPDATE universe SET status = %s WHERE id = %s", (body.status, universe_id)
        )
        ctx.audit(actor, "universe.status", str(universe_id), {"from": old[0], "to": body.status})
    return get_universe(universe_id, ctx)


@router.get("/modes")
def list_modes(ctx: DB) -> list[m.CreativeMode]:
    from idea_factory.knowledge.modes import all_modes, allowance

    out = []
    for mode in all_modes(ctx.conn, ctx.env):
        a = allowance(ctx.conn, ctx.env, mode.name, ctx.business_id, 10**6)
        out.append(
            m.CreativeMode(
                name=mode.name,
                kind=mode.kind,
                enabled=mode.enabled,
                priority=mode.priority,
                daily_limit=mode.daily_limit,
                weekly_limit=mode.weekly_limit,
                schedule=mode.schedule,
                allowance=a.reason,
            )
        )
    return out


def _as_owner(change: Callable[[psycopg.Connection], None]) -> None:
    """Make a mode change on a separate connection as the owner role, the same way the
    command line's `set-mode` and `mode-preset` do (the application role may only read
    `creative_mode`). Committed before the request reads the modes back."""
    with psycopg.connect(database_url(), autocommit=True, connect_timeout=5) as conn:
        change(conn)


@router.post("/modes/{name}")
def update_mode(name: str, body: m.ModeUpdate, ctx: DB) -> list[m.CreativeMode]:
    from idea_factory.knowledge.modes import update

    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT name FROM creative_mode WHERE environment = %s AND name = %s", (ctx.env, name)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such mode")
    fields = body.model_dump(exclude={"actor"}, exclude_none=True)
    if not fields:
        raise HTTPException(422, "nothing to change: give enabled, daily_limit or weekly_limit")
    # Audit first: if the change below fails, the request rolls the audit row back.
    ctx.audit(actor, "mode.update", row[0], fields)
    _as_owner(lambda conn: update(conn, ctx.env, row[0], by=actor, **fields))
    return list_modes(ctx)


@router.post("/modes-preset")
def apply_mode_preset(body: m.ModePreset, ctx: DB) -> list[m.CreativeMode]:
    from idea_factory.knowledge.modes import apply_preset

    actor = ctx.actor(body.actor)
    ctx.audit(actor, "mode.preset", body.preset, {})
    _as_owner(lambda conn: apply_preset(conn, ctx.env, body.preset, by=actor))
    return list_modes(ctx)


@router.get("/product-specs")
def product_specs() -> list[m.ProductSpecOut]:
    """The products an artwork can be adapted to (production files are made locally)."""
    from idea_factory.knowledge.adaptation import PRODUCTS

    return [
        m.ProductSpecOut(
            key=k,
            kind=p.kind,
            placement=p.placement,
            method=p.method,
            width_in=p.width_in,
            height_in=p.height_in,
        )
        for k, p in PRODUCTS.items()
    ]
