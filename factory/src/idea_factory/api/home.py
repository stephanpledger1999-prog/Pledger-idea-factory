"""Home: what someone was working on, so they can pick up where they left off.

One list across the places work lives (Studio designs, saved product layouts, projects,
artwork, generation runs), newest first, each with the link that reopens it. Read-only.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from idea_factory.api import jobs as jobs_mod
from idea_factory.api.context import DB
from idea_factory.api.jobs import run_what
from idea_factory.api.models_creative import ProjectLayout

router = APIRouter(prefix="/api")

RecentKind = Literal["design", "layout", "project", "artwork", "run"]


class RecentItem(BaseModel):
    kind: RecentKind
    id: UUID
    title: str
    detail: str
    thumbnail_asset_id: UUID | None
    href: str
    at: datetime


class NowRunning(BaseModel):
    what: str  # "artwork run"
    started_at: datetime
    actor: str


class Recent(BaseModel):
    items: list[RecentItem]
    running: NowRunning | None


PRODUCT_NAME = {"tee_back": "tee", "hat_front": "hat", "tumbler_wrap": "tumbler"}

_ARTWORK_HIDDEN = "('archived', 'rejected', 'quarantined')"


@router.get("/recent")
def recent(ctx: DB, limit: int = Query(default=12, ge=1, le=40)) -> Recent:
    c, biz = ctx.conn, ctx.business_id
    items: list[RecentItem] = []

    for r in c.execute(
        """SELECT d.id, d.title, d.updated_at,
                  (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
                     FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
                    WHERE v.id = coalesce(d.lead_version_id,
                          (SELECT v2.id FROM studio_version v2 WHERE v2.design_id = d.id
                            ORDER BY v2.number DESC LIMIT 1))),
                  (SELECT count(*) FROM studio_version v WHERE v.design_id = d.id
                     AND v.state = 'accepted')
             FROM studio_design d
            WHERE d.business_id = %s AND d.status = 'active'
            ORDER BY d.updated_at DESC LIMIT %s""",
        (biz, limit),
    ).fetchall():
        items.append(
            RecentItem(
                kind="design",
                id=r[0],
                title=r[1],
                detail=f"Artwork you are editing · {r[4]} version{'s' if r[4] != 1 else ''}",
                thumbnail_asset_id=r[3],
                href=f"/studio?design={r[0]}",
                at=r[2],
            )
        )

    for r in c.execute(
        """SELECT a.id, a.name, a.product, a.updated_at, a.mockup_asset_id, d.id, d.title
             FROM studio_arrangement a JOIN studio_design d ON d.id = a.design_id
            WHERE a.business_id = %s AND d.status = 'active'
            ORDER BY a.updated_at DESC LIMIT %s""",
        (biz, limit),
    ).fetchall():
        product = PRODUCT_NAME.get(r[2], r[2])
        items.append(
            RecentItem(
                kind="layout",
                id=r[0],
                title=r[1],
                detail=f"Saved {product} layout · {r[6]}",
                thumbnail_asset_id=r[4],
                href=f"/studio?design={r[5]}&layout={r[0]}",
                at=r[3],
            )
        )

    for r in c.execute(
        """SELECT c.id, c.name, c.kind, c.updated_at,
                  (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
                     FROM collection_member m JOIN artwork w ON w.id = m.artwork_id
                    WHERE m.collection_id = c.id AND m.state = 'member'
                    ORDER BY (w.id = c.cover_artwork_id) DESC, m.position LIMIT 1),
                  (SELECT count(*) FROM collection_member m WHERE m.collection_id = c.id
                     AND m.state = 'member')
             FROM collection c
            WHERE c.business_id = %s AND c.status = 'active'
            ORDER BY c.updated_at DESC LIMIT %s""",
        (biz, limit),
    ).fetchall():
        kind = "Collection" if r[2] == "collection" else "Project"
        items.append(
            RecentItem(
                kind="project",
                id=r[0],
                title=r[1],
                detail=f"{kind} · {r[5]} item{'s' if r[5] != 1 else ''}",
                thumbnail_asset_id=r[4],
                href=f"/projects?id={r[0]}",
                at=r[3],
            )
        )

    for r in c.execute(
        f"""SELECT w.id, w.title, w.created_at, coalesce(w.thumbnail_asset_id, w.master_asset_id)
              FROM artwork w
             WHERE w.business_id = %s AND w.status NOT IN {_ARTWORK_HIDDEN}
             ORDER BY w.created_at DESC LIMIT %s""",  # noqa: S608 - fixed text
        (biz, limit),
    ).fetchall():
        items.append(
            RecentItem(
                kind="artwork",
                id=r[0],
                title=r[1],
                detail="New artwork",
                thumbnail_asset_id=r[3],
                href=f"/artwork?id={r[0]}",
                at=r[2],
            )
        )

    for r in c.execute(
        """SELECT r.id, r.status, r.config, r.action, r.created_at,
                  (SELECT count(*) FROM generation_output o WHERE o.run_id = r.id
                     AND o.state <> 'quarantined'),
                  r.summary ? 'waiting'
             FROM generation_run r
            WHERE r.business_id = %s
            ORDER BY r.created_at DESC LIMIT %s""",
        (biz, min(limit, 8)),
    ).fetchall():
        cfg: dict[str, Any] = dict(r[2] or {})
        what = run_what(list(cfg.get("output_types", [])), r[3])
        items.append(
            RecentItem(
                kind="run",
                id=r[0],
                title=what[:1].upper() + what[1:],
                detail=_run_detail(str(r[1]), int(r[5]), bool(r[6])),
                thumbnail_asset_id=None,
                href=f"/generate?run={r[0]}",
                at=r[4],
            )
        )

    items.sort(key=lambda i: i.at, reverse=True)
    live = [j for j in jobs_mod.JOBS.list() if j.state == "running"]
    running = (
        NowRunning(what=live[0].what, started_at=live[0].started_at, actor=live[0].actor)
        if live
        else None
    )
    return Recent(items=items[:limit], running=running)


def _run_detail(status: str, made: int, waiting: bool) -> str:
    if status in ("queued", "partial", "stopped") and waiting:
        busy = jobs_mod.JOBS.busy_reason()
        return busy or "Starting shortly"
    words = {
        "queued": "Saved, not started",
        "running": "Running now",
        "done": f"Finished · {made} made",
        "partial": f"Stopped part way · {made} made",
        "stopped": f"Stopped · {made} made",
        "failed": "Failed",
        "blocked": "Blocked by its settings",
    }
    return words.get(status, status)


def project_layouts(ctx: Any, project_id: UUID) -> list[ProjectLayout]:
    """Saved product layouts of designs made from (or versioned into) the project's artwork."""
    rows = ctx.conn.execute(
        """SELECT a.id, d.id, d.title, a.name, a.product, a.mockup_asset_id, a.updated_at
             FROM studio_arrangement a JOIN studio_design d ON d.id = a.design_id
            WHERE a.business_id = %s
              AND EXISTS (
                SELECT 1 FROM collection_member m
                 WHERE m.collection_id = %s AND m.state = 'member' AND m.artwork_id IS NOT NULL
                   AND (m.artwork_id = d.source_artwork_id
                        OR EXISTS (SELECT 1 FROM studio_version v
                                    WHERE v.design_id = d.id AND v.artwork_id = m.artwork_id)))
            ORDER BY a.updated_at DESC LIMIT 60""",
        (ctx.business_id, project_id),
    ).fetchall()
    return [
        ProjectLayout(
            id=r[0],
            design_id=r[1],
            design_title=r[2],
            name=r[3],
            product=r[4],
            mockup_asset_id=r[5],
            updated_at=r[6],
        )
        for r in rows
    ]


__all__ = ["ProjectLayout", "project_layouts", "router"]
