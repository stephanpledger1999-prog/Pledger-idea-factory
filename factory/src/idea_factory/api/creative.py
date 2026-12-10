"""Brand Incubator, universes and creative-mode endpoints.

Brands and universes are read here and their stage or status can be set by a person.
New brands and universes are made by app jobs (`incubate_brand`, `create_universe`),
which run the same command-line steps as a person would.

Creative modes are switched through the command line's `set-mode` and `mode-preset`,
run at once as the owner role: the application role may only read `creative_mode`, so
the switch keeps the one audited path the command line already has.
"""

from __future__ import annotations

import subprocess
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from idea_factory.api import models as m
from idea_factory.api.artwork import _SUMMARY_SELECT, _summary
from idea_factory.api.context import Ctx, open_ctx
from idea_factory.api.jobs import cli_prefix

DB = Annotated[Ctx, Depends(open_ctx)]
router = APIRouter(prefix="/api")

_BRAND_SELECT = """
SELECT b.id, b.name, b.lifecycle_stage, c.concept, c.version, c.created_at,
       (SELECT count(*) FROM artwork w WHERE w.brand_id = b.id),
       (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
          WHERE w.brand_id = b.id
          ORDER BY (w.mode = 'logo') DESC, w.created_at LIMIT 1),
       b.created_at
FROM brand b
LEFT JOIN LATERAL (SELECT concept, version, created_at FROM brand_concept
                   WHERE brand_id = b.id ORDER BY version DESC LIMIT 1) c ON true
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
        f"{_BRAND_SELECT} WHERE b.business_id = %s ORDER BY b.created_at DESC",
        (ctx.business_id,),
    ).fetchall()
    return [_brand(r) for r in rows]


@router.get("/brands/{brand_id}")
def get_brand(brand_id: UUID, ctx: DB) -> m.BrandDetail:
    c = ctx.conn
    row = c.execute(
        f"{_BRAND_SELECT} WHERE b.id = %s AND b.business_id = %s", (brand_id, ctx.business_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such brand")
    images = [
        _summary(r)
        for r in c.execute(
            f"{_SUMMARY_SELECT} WHERE a.brand_id = %s ORDER BY a.created_at, a.id", (brand_id,)
        ).fetchall()
    ]
    collections = [
        m.BrandCollection(id=r[0], name=r[1], concept=r[2], artwork_ids=list(r[3] or []))
        for r in c.execute(
            """SELECT k.id, k.name, k.concept,
                      array_remove(array_agg(cm.artwork_id ORDER BY cm.position), NULL)
               FROM collection k LEFT JOIN collection_member cm ON cm.collection_id = k.id
               WHERE k.brand_id = %s GROUP BY k.id ORDER BY k.created_at""",
            (brand_id,),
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
        "SELECT lifecycle_stage FROM brand WHERE id = %s AND business_id = %s",
        (brand_id, ctx.business_id),
    ).fetchone()
    if old is None:
        raise HTTPException(404, "no such brand")
    if old[0] != body.stage:
        ctx.conn.execute(
            "UPDATE brand SET lifecycle_stage = %s WHERE id = %s", (body.stage, brand_id)
        )
        ctx.audit(actor, "brand.stage", str(brand_id), {"from": old[0], "to": body.stage})
    return get_brand(brand_id, ctx)


_UNIVERSE_SELECT = """
SELECT u.id, u.name, u.logline, u.status,
       (SELECT count(*) FROM character k WHERE k.universe_id = u.id),
       (SELECT count(*) FROM artwork w WHERE w.universe_id = u.id),
       coalesce((SELECT k.reference_asset_id FROM character k
                  WHERE k.universe_id = u.id AND k.reference_asset_id IS NOT NULL
                  ORDER BY k.created_at, k.name LIMIT 1),
                (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
                  WHERE w.universe_id = u.id ORDER BY w.created_at LIMIT 1)),
       u.created_at, u.spec
FROM universe u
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
        f"{_UNIVERSE_SELECT} WHERE u.business_id = %s ORDER BY u.created_at DESC",
        (ctx.business_id,),
    ).fetchall()
    return [_universe(r) for r in rows]


@router.get("/universes/{universe_id}")
def get_universe(universe_id: UUID, ctx: DB) -> m.UniverseDetail:
    c = ctx.conn
    row = c.execute(
        f"{_UNIVERSE_SELECT} WHERE u.id = %s AND u.business_id = %s",
        (universe_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such universe")
    characters = [
        m.Character(id=r[0], name=r[1], spec=r[2] or {}, reference_asset_id=r[3])
        for r in c.execute(
            """SELECT id, name, spec, reference_asset_id FROM character
               WHERE universe_id = %s ORDER BY created_at, name""",
            (universe_id,),
        ).fetchall()
    ]
    artworks = [
        _summary(r)
        for r in c.execute(
            f"{_SUMMARY_SELECT} WHERE a.universe_id = %s ORDER BY a.created_at DESC, a.id",
            (universe_id,),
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
        "SELECT status FROM universe WHERE id = %s AND business_id = %s",
        (universe_id, ctx.business_id),
    ).fetchone()
    if old is None:
        raise HTTPException(404, "no such universe")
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


def _run_cli(argv: list[str]) -> None:
    """Run one short command-line step now (no shell) and raise its message on failure."""
    try:
        done = subprocess.run(  # noqa: S603
            [*cli_prefix(), *argv], capture_output=True, text=True, timeout=60, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "the command took too long") from exc
    if done.returncode != 0:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise HTTPException(422, lines[-1] if lines else "the command failed")


@router.post("/modes/{name}")
def update_mode(name: str, body: m.ModeUpdate, ctx: DB) -> list[m.CreativeMode]:
    actor = ctx.actor(body.actor)
    if not ctx.conn.execute(
        "SELECT 1 FROM creative_mode WHERE environment = %s AND name = %s", (ctx.env, name)
    ).fetchone():
        raise HTTPException(404, "no such mode")
    argv = ["set-mode", f"--by={actor}"]
    if body.enabled is not None:
        argv.append("--on" if body.enabled else "--off")
    if body.daily_limit is not None:
        argv.append(f"--daily-limit={body.daily_limit}")
    if body.weekly_limit is not None:
        argv.append(f"--weekly-limit={body.weekly_limit}")
    _run_cli([*argv, "--", name])
    ctx.audit(actor, "mode.update", name, body.model_dump(exclude={"actor"}, exclude_none=True))
    return list_modes(ctx)


@router.post("/modes-preset")
def apply_mode_preset(body: m.ModePreset, ctx: DB) -> list[m.CreativeMode]:
    actor = ctx.actor(body.actor)
    _run_cli(["mode-preset", body.preset, f"--by={actor}"])
    ctx.audit(actor, "mode.preset", body.preset, {})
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
