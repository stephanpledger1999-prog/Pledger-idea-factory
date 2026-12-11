"""Notifications and new-content tracking (ADR 0022, migration 0015).

Two things, kept apart from the activity log:

- New content: database triggers record a `content_event` for every committed new or
  changed item. An item is new for a person until they open it (or mark it read); each
  person has their own read state, kept in the database, so it survives restarts and is
  the same on every device. Sidebar counters, New badges, per-project and per-brand counts
  and the library filters all come from here.
- Notifications: the grouped, readable list in the Notification Center (and the bell).

The interface learns about changes through one Server-Sent Events stream per open window
(`/api/notifications/stream`). The stream waits on Postgres LISTEN/NOTIFY, which the
triggers raise only when the writing transaction commits, so nothing is announced that was
not actually stored.
"""

# SQL here is composed only from fixed fragments in this module; every value is a bound
# parameter, so S608 (string-built SQL) is a false positive throughout.
# ruff: noqa: S608

from __future__ import annotations

import contextlib
import time
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from idea_factory.api.context import Ctx, database_url, open_ctx

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api")

PRIORITIES = ["low", "normal", "high", "critical"]
CATEGORIES = [
    "creative",
    "review",
    "workflow",
    "operations",
    "subscription",
    "budget",
    "error",
    "research",
    "recommendation",
]
DEFAULT_PREFS: dict[str, Any] = {
    "categories": {c: True for c in CATEGORIES},
    "min_priority": "low",
    "realtime": True,
    "sound": False,
    "desktop": False,
    "grouping": True,
    "daily_summary": True,
    "weekly_summary": True,
    "critical_alerts": True,
    "retention_days": 90,
}
# Sections whose counter counts unread notifications instead of new items.
NOTIFICATION_SECTIONS = ("execution", "budgets")
STREAM_SECONDS = 600  # a stream ends after this; the browser reconnects at once
WAIT_SECONDS = 20.0

Show = Literal["all", "new", "recent", "updated", "viewed"]


# ---- shapes ---------------------------------------------------------------------------


class ItemRef(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    id: UUID


class Notification(BaseModel):
    id: int
    kind: str
    category: str
    priority: str
    section: str
    title: str
    description: str
    count: int
    created_at: datetime
    updated_at: datetime
    source_workflow: str | None
    link: str
    read: bool
    following: bool
    project_id: UUID | None
    brand_id: UUID | None


class NotificationPage(BaseModel):
    items: list[Notification]
    unread: int


class Summary(BaseModel):
    operator: str
    counters: dict[str, int]
    unread_notifications: int
    latest_id: int
    # Changes whenever a notification is added or a grouped one grows (for live reloads).
    changed: str
    alerts: list[Notification]
    projects: dict[str, int]
    brands: dict[str, int]
    universes: dict[str, int]
    themes: dict[str, int]


class UnreadItems(BaseModel):
    section: str
    items: list[ItemRef]


class BatchItem(BaseModel):
    type: str
    id: UUID
    title: str
    new: bool
    link: str


class Batch(BaseModel):
    notification: Notification
    items: list[BatchItem]


class SeenRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    items: list[ItemRef] = Field(min_length=1, max_length=2000)
    read: bool = True
    section: str | None = Field(default=None, max_length=40)


class SectionReadRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    section: str = Field(min_length=1, max_length=40)
    project_id: UUID | None = None
    brand_id: UUID | None = None


class ReadRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    ids: list[int] = Field(default_factory=list, max_length=2000)
    all: bool = False
    read: bool = True
    # Also mark every item the notifications stand for as read.
    items: bool = False


class Preferences(BaseModel):
    categories: dict[str, bool]
    min_priority: Literal["low", "normal", "high", "critical"]
    realtime: bool
    sound: bool
    desktop: bool
    grouping: bool
    daily_summary: bool
    weekly_summary: bool
    critical_alerts: bool
    retention_days: int = Field(ge=7, le=365)


class PreferencesUpdate(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    prefs: Preferences


class Follow(BaseModel):
    target_type: Literal["project", "brand", "universe", "theme", "area"]
    target_id: UUID
    mode: Literal["follow", "mute"]
    name: str | None = None


class FollowUpdate(BaseModel):
    actor: str = Field(min_length=1, max_length=60)
    target_type: Literal["project", "brand", "universe", "theme", "area"]
    target_id: UUID
    mode: Literal["follow", "mute", "none"]


class DigestLine(BaseModel):
    kind: str
    category: str
    priority: str
    label: str
    count: int
    link: str


class Digest(BaseModel):
    period: Literal["day", "week"]
    since: datetime
    lines: list[DigestLine]
    total: int


# ---- who is looking -------------------------------------------------------------------


def viewer(ctx: Ctx, name: str) -> str:
    """The person whose read state is used: the signed-in operator, or the named one."""
    if ctx.signed_in is not None:
        return ctx.signed_in
    clean = name.strip()
    if clean not in ctx.operators():
        raise HTTPException(422, "choose who you are first (operator)")
    return clean


def preferences(ctx: Ctx, operator: str) -> dict[str, Any]:
    row = ctx.conn.execute(
        "SELECT prefs FROM notification_preference WHERE environment = %s AND operator = %s",
        (ctx.env, operator),
    ).fetchone()
    stored = dict(row[0]) if row and isinstance(row[0], dict) else {}
    merged = {**DEFAULT_PREFS, **{k: v for k, v in stored.items() if k in DEFAULT_PREFS}}
    merged["categories"] = {**DEFAULT_PREFS["categories"], **(stored.get("categories") or {})}
    return merged


# ---- SQL fragments --------------------------------------------------------------------
# All fragments use named parameters %(b)s (business) and %(op)s (operator).


def mute_clause(
    etype: str, eid: str, project: str, brand: str, universe: str, mode: str = "mute"
) -> str:
    """True when the person muted (or, with mode="follow", follows) the project, brand,
    universe, category or area the item belongs to. Arguments are SQL column expressions
    and fixed words (never user input)."""
    return f"""EXISTS (SELECT 1 FROM notification_follow f
        WHERE f.business_id = %(b)s AND f.operator = %(op)s AND f.mode = '{mode}' AND (
            (f.target_type = 'project' AND f.target_id IN ({project},
                 CASE WHEN {etype} = 'project' THEN {eid} END))
         OR (f.target_type = 'brand' AND f.target_id IN ({brand},
                 CASE WHEN {etype} = 'brand' THEN {eid} END))
         OR (f.target_type = 'universe' AND f.target_id IN ({universe},
                 CASE WHEN {etype} = 'universe' THEN {eid} END))
         OR (f.target_type = 'theme' AND (({etype} = 'theme' AND f.target_id = {eid})
                 OR ({etype} = 'idea' AND EXISTS (SELECT 1 FROM theme_membership mb
                        WHERE mb.idea_id = {eid} AND mb.theme_id = f.target_id
                          AND mb.removed_at IS NULL))))
         OR (f.target_type = 'area' AND (({etype} = 'area' AND f.target_id = {eid})
                 OR EXISTS (SELECT 1 FROM area_assignment aa WHERE aa.area_id = f.target_id
                            AND {eid} IN (aa.artwork_id, aa.idea_id))))))"""


EVENT_MUTED = mute_clause(
    "e.entity_type", "e.entity_id", "e.project_id", "e.brand_id", "e.universe_id"
)

READ_MUTED = mute_clause(
    "r.entity_type", "r.entity_id", "ev.project_id", "ev.brand_id", "ev.universe_id"
)

EVENT_UNREAD = """e.actor IS DISTINCT FROM %(op)s AND NOT EXISTS (
    SELECT 1 FROM content_read r WHERE r.business_id = e.business_id AND r.operator = %(op)s
      AND r.entity_type = e.entity_type AND r.entity_id = e.entity_id
      AND r.read_at >= e.created_at)"""

# Unread items (type, id, section, project, brand, universe, theme of a theme event).
UNREAD_ITEMS = f"""
SELECT e.section, e.entity_type, e.entity_id, e.project_id, e.brand_id, e.universe_id
  FROM content_event e
 WHERE e.business_id = %(b)s AND e.created_at > now() - make_interval(days => %(ret)s)
   AND {EVENT_UNREAD} AND NOT {EVENT_MUTED}
UNION ALL
SELECT r.section, r.entity_type, r.entity_id, ev.project_id, ev.brand_id, ev.universe_id
  FROM content_read r
  LEFT JOIN LATERAL (
      SELECT e.project_id, e.brand_id, e.universe_id FROM content_event e
       WHERE e.business_id = r.business_id AND e.entity_type = r.entity_type
         AND e.entity_id = r.entity_id
       ORDER BY e.created_at DESC LIMIT 1) ev ON TRUE
 WHERE r.business_id = %(b)s AND r.operator = %(op)s AND r.read_at IS NULL
   AND r.section IS NOT NULL
   AND NOT {READ_MUTED}"""


def _params(ctx: Ctx, operator: str, prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    p = prefs if prefs is not None else preferences(ctx, operator)
    return {"b": ctx.business_id, "op": operator, "env": ctx.env, "ret": int(p["retention_days"])}


def item_filter(
    ctx: Ctx, operator: str, entity_type: str, id_column: str, show: Show
) -> tuple[str, list[object]]:
    """A WHERE fragment (positional parameters) for the library filters:
    new = unread for this person, recent = made in the last 24 hours, updated = changed
    in the last 7 days (developed, revised, added somewhere), viewed = opened before."""
    if show == "all":
        return "TRUE", []
    if show == "recent":
        return "{created} > now() - interval '24 hours'", []
    if show == "viewed":
        return (
            f"""EXISTS (SELECT 1 FROM content_read r WHERE r.business_id = %s
                AND r.operator = %s AND r.entity_type = %s AND r.entity_id = {id_column}
                AND r.read_at IS NOT NULL)""",
            [ctx.business_id, operator, entity_type],
        )
    if show == "updated":
        return (
            f"""EXISTS (SELECT 1 FROM content_event e WHERE e.business_id = %s
                AND e.entity_type = %s AND e.entity_id = {id_column}
                AND e.kind NOT IN ('idea_generated', 'artwork_generated', 'artwork_version')
                AND e.created_at > now() - interval '7 days')""",
            [ctx.business_id, entity_type],
        )
    # new: the person's unread items of this type (at most 5000).
    return f"{id_column} = ANY(%s)", [list(unread_ids(ctx, operator, entity_type))]


def unread_ids(ctx: Ctx, operator: str, entity_type: str, section: str | None = None) -> set[UUID]:
    p = _params(ctx, operator) | {"t": entity_type, "s": section}
    rows = ctx.conn.execute(
        f"""SELECT DISTINCT u.entity_id FROM ({UNREAD_ITEMS}) u WHERE u.entity_type = %(t)s
            AND (%(s)s::text IS NULL OR u.section = %(s)s) LIMIT 5000""",
        p,
    ).fetchall()
    return {r[0] for r in rows}


def new_ids(ctx: Ctx, operator: str, entity_type: str, ids: list[UUID]) -> set[UUID]:
    """Which of these items are new (unread) for the person."""
    if not ids or not operator:
        return set()
    p = _params(ctx, operator) | {"t": entity_type, "ids": ids}
    rows = ctx.conn.execute(
        f"SELECT DISTINCT u.entity_id FROM ({UNREAD_ITEMS}) u "
        "WHERE u.entity_type = %(t)s AND u.entity_id = ANY(%(ids)s)",
        p,
    ).fetchall()
    return {r[0] for r in rows}


def notification_member_ids(ctx: Ctx, notification_id: int, entity_type: str) -> list[UUID]:
    return [
        r[0]
        for r in ctx.conn.execute(
            """SELECT i.entity_id FROM notification_item i JOIN notification n
                 ON n.id = i.notification_id
               WHERE i.notification_id = %s AND i.entity_type = %s
                 AND n.environment = %s""",
            (notification_id, entity_type, ctx.env),
        )
    ]


# ---- links ----------------------------------------------------------------------------

ITEM_LINKS = {
    "idea": "/ideas/view?id={id}",
    "artwork": "/artwork?id={id}",
    "brand": "/brands?id={id}",
    "universe": "/universes?id={id}",
    "project": "/projects?id={id}",
    "theme": "/ideas?theme={id}",
    "topic": "/topics",
    "asset": "/studio?asset={id}",
    "area": "/generate",
    "proposal": "/projects",
    "exclusion_suggestion": "/exclusions",
    "generation_run": "/generate?run={id}",
    "operation": "/execution",
    "job": "/execution",
    "equipment": "/equipment?model={id}&tab=library",
}
SECTION_LINKS = {
    "ideas": "/ideas?notification={n}",
    "artwork": "/artwork?notification={n}",
    "artwork_versions": "/artwork?notification={n}&versions=1",
    "review": "/review",
    "studio": "/studio?notification={n}",
    "themes": "/themes",
    "areas": "/generate",
    "topics": "/topics",
    "projects": "/projects?notification={n}",
    "collections": "/projects?notification={n}",
    "brands": "/brands?notification={n}",
    "universes": "/universes?notification={n}",
    "exclusions": "/exclusions",
    "execution": "/execution",
    "equipment": "/equipment?tab=research",
    "budgets": "/budgets",
}


SECTION_GROUPS = {"artwork": ["artwork", "artwork_versions"]}


def item_link(entity_type: str, entity_id: UUID | None, universe: UUID | None = None) -> str:
    if entity_type == "character":
        return f"/universes?id={universe}" if universe else "/universes"
    template = ITEM_LINKS.get(entity_type)
    if template is None or entity_id is None:
        return "/notifications"
    return template.format(id=entity_id)


# ---- notifications --------------------------------------------------------------------

_NOTIFICATION_SELECT = """
SELECT n.id, n.kind, k.category, k.priority, k.section, k.singular, k.plural, n.item_count,
       n.last_title, n.detail, n.entity_type, n.entity_id, n.source_workflow, n.created_at,
       n.updated_at, n.project_id, n.brand_id, n.universe_id,
       (SELECT nr.read_at FROM notification_read nr WHERE nr.environment = %(env)s
          AND nr.operator = %(op)s AND nr.notification_id = n.id) AS read_at,
       (SELECT c.name FROM collection c WHERE c.id = n.project_id) AS project_name,
       (SELECT t.niche FROM notification_item i JOIN art_topic t ON t.id = i.entity_id
         WHERE i.notification_id = n.id AND i.entity_type = 'topic'
         ORDER BY i.added_at DESC LIMIT 1) AS topic_niche,
       {visible} AS visible,
       ({scope_followed} OR EXISTS (SELECT 1 FROM notification_item i
               WHERE i.notification_id = n.id AND {item_followed})) AS following
  FROM notification n JOIN notification_kind k ON k.kind = n.kind
 WHERE n.environment = %(env)s AND (n.business_id IS NULL OR n.business_id = %(b)s)
   AND n.actor IS DISTINCT FROM %(op)s
   -- Past retention only while unread: read state never loses an unread alert.
   AND (n.updated_at > now() - make_interval(days => %(ret)s)
        OR NOT EXISTS (SELECT 1 FROM notification_read nr0 WHERE nr0.environment = %(env)s
                       AND nr0.operator = %(op)s AND nr0.notification_id = n.id
                       AND nr0.read_at >= n.updated_at))
   AND NOT {scope_muted}
   AND ((k.category = ANY(%(cats)s)
         AND array_position(%(prio)s, k.priority) >= array_position(%(prio)s, %(minp)s))
        OR (k.priority = 'critical' AND %(crit)s))
"""

_ITEM_MUTED = mute_clause("i.entity_type", "i.entity_id", "NULL::uuid", "NULL::uuid", "NULL::uuid")
_VISIBLE = f"""CASE WHEN EXISTS (SELECT 1 FROM notification_item i WHERE i.notification_id = n.id)
    THEN (SELECT count(*) FROM notification_item i WHERE i.notification_id = n.id
          AND NOT {_ITEM_MUTED})
    ELSE n.item_count END"""
_SCOPE_MUTED = mute_clause(
    "n.entity_type", "n.entity_id", "n.project_id", "n.brand_id", "n.universe_id"
)


_SCOPE_FOLLOWED = mute_clause(
    "n.entity_type", "n.entity_id", "n.project_id", "n.brand_id", "n.universe_id", "follow"
)
_ITEM_FOLLOWED = mute_clause(
    "i.entity_type", "i.entity_id", "NULL::uuid", "NULL::uuid", "NULL::uuid", "follow"
)


def _notification_sql(where: str = "TRUE", order: str = "x.updated_at DESC, x.id DESC") -> str:
    base = _NOTIFICATION_SELECT.format(
        visible=_VISIBLE,
        scope_muted=_SCOPE_MUTED,
        scope_followed=_SCOPE_FOLLOWED,
        item_followed=_ITEM_FOLLOWED,
    )
    return f"SELECT * FROM ({base}) x WHERE x.visible > 0 AND {where} ORDER BY {order}"


def _np(ctx: Ctx, operator: str, prefs: dict[str, Any]) -> dict[str, Any]:
    cats = [c for c, on in prefs["categories"].items() if on]
    return _params(ctx, operator, prefs) | {
        "cats": cats,
        "prio": PRIORITIES,
        "minp": prefs["min_priority"],
        "crit": bool(prefs["critical_alerts"]),
    }


def _notification(r: dict[str, Any]) -> Notification:
    count = int(r["visible"])
    section = r["section"]
    if count == 1:
        title = r["singular"]
        if r["kind"] in ("project_content", "collection_content") and r["project_name"]:
            title = f"New item in {r['project_name']}"
        description = r["last_title"]
    else:
        title = r["plural"].replace("{n}", str(count))
        if r["project_name"] and r["kind"] in ("project_content", "collection_content"):
            title = f"{title} in {r['project_name']}"
        description = f"Latest: {r['last_title']}" if r["last_title"] else ""
    if r["detail"]:
        description = f"{description}. {r['detail']}" if description else r["detail"]
    if r["kind"] in ("project_content", "collection_content") and r["project_id"]:
        link = f"/projects?id={r['project_id']}"
    elif r["kind"] == "topic_discovered" and r["topic_niche"]:
        link = f"/topics?niche={r['topic_niche']}"
    elif r["kind"] == "character_created" and r["universe_id"]:
        link = f"/universes?id={r['universe_id']}"
    elif count == 1 and r["entity_id"] is not None:
        link = item_link(r["entity_type"], r["entity_id"], r["universe_id"])
    elif count == 1 and r["entity_type"] == "generation_failure":
        link = "/execution"
    else:
        template = SECTION_LINKS.get(section, "/notifications")
        link = template.format(n=r["id"])
    read_at = r["read_at"]
    return Notification(
        id=r["id"],
        kind=r["kind"],
        category=r["category"],
        priority=r["priority"],
        section=section,
        title=title,
        description=description,
        count=count,
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        source_workflow=r["source_workflow"],
        link=link,
        read=read_at is not None and read_at >= r["updated_at"],
        following=bool(r["following"]),
        project_id=r["project_id"],
        brand_id=r["brand_id"],
    )


def _rows(ctx: Ctx, query: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    cur = ctx.conn.execute(query, params)
    cols = [d.name for d in cur.description or []]
    return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


_UNREAD_N = "(x.read_at IS NULL OR x.read_at < x.updated_at)"


def list_notifications(
    ctx: Ctx,
    operator: str,
    *,
    show: str = "all",
    category: str = "",
    priority: str = "",
    limit: int = 50,
    before: int | None = None,
) -> NotificationPage:
    prefs = preferences(ctx, operator)
    p = _np(ctx, operator, prefs)
    where = ["TRUE"]
    if show == "unread":
        where.append(_UNREAD_N)
    elif show == "following":
        where.append("x.following")
    elif show == "operational":
        where.append("x.category IN ('error', 'subscription', 'operations', 'budget')")
    if category:
        where.append("x.category = %(cat)s")
        p["cat"] = category
    if priority:
        where.append("x.priority = %(pr)s")
        p["pr"] = priority
    if before is not None:
        # Cursor in the list's own order (grouped notifications move up as they grow).
        where.append(
            """(x.updated_at, x.id) < (SELECT nb.updated_at, nb.id FROM notification nb
                WHERE nb.id = %(before)s)"""
        )
        p["before"] = before
    rows = _rows(ctx, _notification_sql(" AND ".join(where)) + " LIMIT %(lim)s", p | {"lim": limit})
    unread_row = ctx.conn.execute(
        f"SELECT count(*) FROM ({_notification_sql(_UNREAD_N, 'x.id')}) y",
        p,
    ).fetchone()
    return NotificationPage(
        items=[_notification(r) for r in rows], unread=int(unread_row[0]) if unread_row else 0
    )


def summary(ctx: Ctx, operator: str) -> Summary:
    prefs = preferences(ctx, operator)
    p = _np(ctx, operator, prefs)
    counters: dict[str, int] = {}
    projects: dict[str, int] = defaultdict(int)
    brands: dict[str, int] = defaultdict(int)
    universes: dict[str, int] = defaultdict(int)
    themes: dict[str, int] = defaultdict(int)
    rows = ctx.conn.execute(
        f"""SELECT u.section, count(DISTINCT (u.entity_type, u.entity_id))
            FROM ({UNREAD_ITEMS}) u GROUP BY u.section""",
        p,
    ).fetchall()
    counters.update({r[0]: int(r[1]) for r in rows})
    for column, target in (
        ("project_id", projects),
        ("brand_id", brands),
        ("universe_id", universes),
    ):
        for key, n in ctx.conn.execute(
            f"""SELECT u.{column}, count(DISTINCT (u.entity_type, u.entity_id))
                FROM ({UNREAD_ITEMS}) u WHERE u.{column} IS NOT NULL
                GROUP BY u.{column}""",
            p,
        ):
            target[str(key)] = int(n)
    # Ideas new in each category (theme).
    for key, n in ctx.conn.execute(
        f"""SELECT mb.theme_id, count(DISTINCT u.entity_id) FROM ({UNREAD_ITEMS}) u
            JOIN theme_membership mb ON mb.idea_id = u.entity_id AND mb.removed_at IS NULL
            WHERE u.entity_type = 'idea' GROUP BY mb.theme_id""",
        p,
    ):
        themes[str(key)] = int(n)
    unread = _rows(ctx, _notification_sql(_UNREAD_N), p)
    for section in NOTIFICATION_SECTIONS:
        counters[section] = sum(1 for r in unread if r["section"] == section)
    latest = ctx.conn.execute(
        """SELECT coalesce(max(id), 0), max(updated_at)
           FROM notification WHERE environment = %s""",
        (ctx.env,),
    ).fetchone()
    alerts = [
        _notification(r) for r in unread if r["priority"] in ("high", "critical") or r["following"]
    ][:5]
    return Summary(
        operator=operator,
        counters=counters,
        unread_notifications=len(unread),
        latest_id=int(latest[0]) if latest else 0,
        changed=latest[1].isoformat() if latest and latest[1] else "",
        alerts=alerts,
        projects=dict(projects),
        brands=dict(brands),
        universes=dict(universes),
        themes=dict(themes),
    )


_last_prune = 0.0


def prune(ctx: Ctx) -> None:
    """Retention: at most once an hour, drop what is older than everyone's retention."""
    global _last_prune
    if time.monotonic() - _last_prune < 3600:
        return
    _last_prune = time.monotonic()
    operators = list(ctx.operators())
    days = max(
        [int(preferences(ctx, op)["retention_days"]) for op in operators]
        or [DEFAULT_PREFS["retention_days"]]
    )
    ctx.conn.execute("SELECT notification_prune(%s, %s)", (days, operators))


def _ping(ctx: Ctx) -> None:
    """Tell open streams (other windows, other devices) that read state changed."""
    ctx.conn.execute("SELECT pg_notify('factory_notify', 'read')")


# ---- endpoints ------------------------------------------------------------------------


@router.get("/notifications")
def get_notifications(
    ctx: DB,
    operator: str = "",
    show: Annotated[str, Query(pattern=r"^(all|unread|following|operational)$")] = "all",
    category: str = "",
    priority: str = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: int | None = None,
) -> NotificationPage:
    op = viewer(ctx, operator)
    prune(ctx)
    return list_notifications(
        ctx, op, show=show, category=category, priority=priority, limit=limit, before=before
    )


@router.get("/notifications/summary")
def get_summary(ctx: DB, operator: str = "") -> Summary:
    return summary(ctx, viewer(ctx, operator))


@router.get("/notifications/unread")
def get_unread(
    ctx: DB,
    section: str = "",
    operator: str = "",
    project: UUID | None = None,
    brand: UUID | None = None,
) -> UnreadItems:
    """The items new for this person in a section, or in one project or brand."""
    op = viewer(ctx, operator)
    if not section and project is None and brand is None:
        raise HTTPException(422, "name a section, a project or a brand")
    p = _params(ctx, op) | {"s": section or None, "pr": project, "br": brand}
    rows = ctx.conn.execute(
        f"""SELECT DISTINCT u.entity_type, u.entity_id FROM ({UNREAD_ITEMS}) u
            WHERE (%(s)s::text IS NULL OR u.section = %(s)s)
              AND (%(pr)s::uuid IS NULL OR u.project_id = %(pr)s)
              AND (%(br)s::uuid IS NULL OR u.brand_id = %(br)s)
            LIMIT 5000""",
        p,
    ).fetchall()
    return UnreadItems(section=section, items=[ItemRef(type=r[0], id=r[1]) for r in rows])


@router.get("/notifications/{notification_id}/items")
def get_batch(ctx: DB, notification_id: int, operator: str = "") -> Batch:
    op = viewer(ctx, operator)
    prefs = preferences(ctx, op)
    p = _np(ctx, op, prefs) | {"id": notification_id}
    rows = _rows(ctx, _notification_sql("x.id = %(id)s"), p)
    if not rows:
        raise HTTPException(404, "no such notification (it may be muted or past retention)")
    note = _notification(rows[0])
    note_universe = rows[0]["universe_id"]
    items = ctx.conn.execute(
        f"""SELECT i.entity_type, i.entity_id, notify_entity_title(i.entity_type, i.entity_id),
                   (SELECT e.title FROM content_event e WHERE e.entity_type = i.entity_type
                      AND e.entity_id = i.entity_id ORDER BY e.id DESC LIMIT 1),
                   (SELECT e.universe_id FROM content_event e WHERE e.entity_type = i.entity_type
                      AND e.entity_id = i.entity_id AND e.universe_id IS NOT NULL
                    ORDER BY e.id DESC LIMIT 1)
            FROM notification_item i
            WHERE i.notification_id = %(id)s AND NOT {_ITEM_MUTED}
            ORDER BY i.added_at DESC LIMIT 500""",
        p,
    ).fetchall()
    fresh: dict[str, set[UUID]] = {}
    for kind in {r[0] for r in items}:
        fresh[kind] = new_ids(ctx, op, kind, [r[1] for r in items if r[0] == kind])
    return Batch(
        notification=note,
        items=[
            BatchItem(
                type=r[0],
                id=r[1],
                title=r[2] or r[3] or r[0],
                new=r[1] in fresh.get(r[0], set()),
                link=item_link(r[0], r[1], r[4] or note_universe),
            )
            for r in items
        ],
    )


def mark_items(
    ctx: Ctx, operator: str, items: list[ItemRef], read: bool, section: str | None
) -> int:
    count = 0
    for item in items:
        if read:
            ctx.conn.execute(
                """INSERT INTO content_read (business_id, operator, entity_type, entity_id,
                                             read_at)
                   VALUES (%s, %s, %s, %s, now())
                   ON CONFLICT (business_id, operator, entity_type, entity_id)
                   DO UPDATE SET read_at = now()""",
                (ctx.business_id, operator, item.type, item.id),
            )
        else:
            sec = section
            if sec is None:
                row = ctx.conn.execute(
                    """SELECT section FROM content_event WHERE entity_type = %s
                       AND entity_id = %s ORDER BY id LIMIT 1""",
                    (item.type, item.id),
                ).fetchone()
                sec = row[0] if row else None
            ctx.conn.execute(
                """INSERT INTO content_read (business_id, operator, entity_type, entity_id,
                                             section, read_at)
                   VALUES (%s, %s, %s, %s, %s, NULL)
                   ON CONFLICT (business_id, operator, entity_type, entity_id)
                   DO UPDATE SET read_at = NULL, section = EXCLUDED.section""",
                (ctx.business_id, operator, item.type, item.id, sec),
            )
        count += 1
    if count:
        _ping(ctx)
    return count


@router.post("/notifications/seen")
def post_seen(body: SeenRequest, ctx: DB) -> Summary:
    """Mark items read (opened) or unread for one person. Only that person's state changes."""
    op = ctx.actor(body.actor)
    mark_items(ctx, op, body.items, body.read, body.section)
    return summary(ctx, op)


@router.post("/notifications/section-read")
def post_section_read(body: SectionReadRequest, ctx: DB) -> Summary:
    """Explicitly mark everything new in a section (or one project / brand) as read."""
    op = ctx.actor(body.actor)
    # The Artwork Library shows colour versions too, so "all new here" covers both.
    sections = SECTION_GROUPS.get(body.section, [body.section])
    p = _params(ctx, op) | {"s": sections, "pr": body.project_id, "br": body.brand_id}
    rows = ctx.conn.execute(
        f"""SELECT DISTINCT u.entity_type, u.entity_id FROM ({UNREAD_ITEMS}) u
            WHERE (%(pr)s::uuid IS NOT NULL OR %(br)s::uuid IS NOT NULL OR u.section = ANY(%(s)s))
              AND (%(pr)s::uuid IS NULL OR u.project_id = %(pr)s)
              AND (%(br)s::uuid IS NULL OR u.brand_id = %(br)s)""",
        p,
    ).fetchall()
    mark_items(ctx, op, [ItemRef(type=r[0], id=r[1]) for r in rows], True, None)
    for section in sections:
        if section in NOTIFICATION_SECTIONS:
            _mark_notifications(ctx, op, None, True, section=section)
    return summary(ctx, op)


def _mark_notifications(
    ctx: Ctx, operator: str, ids: list[int] | None, read: bool, *, section: str | None = None
) -> list[int]:
    prefs = preferences(ctx, operator)
    p = _np(ctx, operator, prefs)
    where = "TRUE"
    if ids is not None:
        where = "x.id = ANY(%(ids)s)"
        p["ids"] = ids
    if section is not None:
        where += " AND x.section = %(sec)s"
        p["sec"] = section
    targets = [r["id"] for r in _rows(ctx, _notification_sql(where), p)]
    for nid in targets:
        if read:
            ctx.conn.execute(
                """INSERT INTO notification_read (environment, operator, notification_id)
                   VALUES (%s, %s, %s) ON CONFLICT (environment, operator, notification_id)
                   DO UPDATE SET read_at = now()""",
                (ctx.env, operator, nid),
            )
        else:
            ctx.conn.execute(
                """DELETE FROM notification_read WHERE environment = %s AND operator = %s
                   AND notification_id = %s""",
                (ctx.env, operator, nid),
            )
    if targets:
        _ping(ctx)
    return targets


@router.post("/notifications/read")
def post_read(body: ReadRequest, ctx: DB) -> NotificationPage:
    """Mark notifications read or unread (some, or all that this person can see).
    With `items`, the items they stand for are marked too; otherwise each item keeps
    its own state."""
    op = ctx.actor(body.actor)
    if not body.all and not body.ids:
        raise HTTPException(422, "name the notifications, or ask for all")
    targets = _mark_notifications(ctx, op, None if body.all else body.ids, body.read)
    if body.items and targets:
        refs = [
            ItemRef(type=r[0], id=r[1])
            for r in ctx.conn.execute(
                """SELECT DISTINCT entity_type, entity_id FROM notification_item
                   WHERE notification_id = ANY(%s)""",
                (targets,),
            )
        ]
        if refs:
            mark_items(ctx, op, refs, body.read, None)
    return list_notifications(ctx, op)


@router.get("/notifications/preferences")
def get_preferences(ctx: DB, operator: str = "") -> Preferences:
    return Preferences.model_validate(preferences(ctx, viewer(ctx, operator)))


@router.put("/notifications/preferences")
def put_preferences(body: PreferencesUpdate, ctx: DB) -> Preferences:
    op = ctx.actor(body.actor)
    unknown = set(body.prefs.categories) - set(CATEGORIES)
    if unknown:
        raise HTTPException(422, f"unknown categories: {sorted(unknown)}")
    ctx.conn.execute(
        """INSERT INTO notification_preference (environment, operator, prefs)
           VALUES (%s, %s, %s) ON CONFLICT (environment, operator)
           DO UPDATE SET prefs = EXCLUDED.prefs, updated_at = now()""",
        (ctx.env, op, Jsonb(body.prefs.model_dump())),
    )
    ctx.audit(op, "notification_preferences", op, body.prefs.model_dump())
    _ping(ctx)
    return Preferences.model_validate(preferences(ctx, op))


_FOLLOW_NAMES = """CASE f.target_type
    WHEN 'project' THEN (SELECT name FROM collection WHERE id = f.target_id)
    WHEN 'brand' THEN (SELECT name FROM brand WHERE id = f.target_id)
    WHEN 'universe' THEN (SELECT name FROM universe WHERE id = f.target_id)
    WHEN 'theme' THEN (SELECT name FROM theme WHERE id = f.target_id)
    WHEN 'area' THEN (SELECT name FROM creative_area WHERE id = f.target_id) END"""


@router.get("/notifications/follows")
def get_follows(ctx: DB, operator: str = "") -> list[Follow]:
    op = viewer(ctx, operator)
    return [
        Follow(target_type=r[0], target_id=r[1], mode=r[2], name=r[3])
        for r in ctx.conn.execute(
            f"""SELECT f.target_type, f.target_id, f.mode, {_FOLLOW_NAMES}
                FROM notification_follow f WHERE f.business_id = %s AND f.operator = %s
                ORDER BY f.mode, f.target_type, f.updated_at DESC""",
            (ctx.business_id, op),
        )
    ]


@router.put("/notifications/follows")
def put_follow(body: FollowUpdate, ctx: DB) -> list[Follow]:
    op = ctx.actor(body.actor)
    if body.mode == "none":
        ctx.conn.execute(
            """DELETE FROM notification_follow WHERE business_id = %s AND operator = %s
               AND target_type = %s AND target_id = %s""",
            (ctx.business_id, op, body.target_type, body.target_id),
        )
    else:
        ctx.conn.execute(
            """INSERT INTO notification_follow (business_id, operator, target_type, target_id,
                                                mode)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (business_id, operator, target_type, target_id)
               DO UPDATE SET mode = EXCLUDED.mode, updated_at = now()""",
            (ctx.business_id, op, body.target_type, body.target_id, body.mode),
        )
    _ping(ctx)
    return get_follows(ctx, op)


@router.get("/notifications/digest")
def get_digest(
    ctx: DB,
    operator: str = "",
    period: Annotated[str, Query(pattern=r"^(day|week)$")] = "day",
) -> Digest:
    """What the factory did in the last day or week, counted per kind (for this person:
    without what they muted or made themselves)."""
    op = viewer(ctx, operator)
    prefs = preferences(ctx, op)
    p = _np(ctx, op, prefs) | {"days": 1 if period == "day" else 7}
    since_row = ctx.conn.execute(
        "SELECT now() - make_interval(days => %s)", (p["days"],)
    ).fetchone()
    assert since_row is not None  # noqa: S101
    content = ctx.conn.execute(
        f"""SELECT e.kind, k.category, k.priority, k.singular, k.plural, k.section,
                   count(DISTINCT (e.entity_type, e.entity_id))
            FROM content_event e JOIN notification_kind k ON k.kind = e.kind
            WHERE e.business_id = %(b)s AND e.created_at > now() - make_interval(days => %(days)s)
              AND e.actor IS DISTINCT FROM %(op)s AND NOT {EVENT_MUTED}
            GROUP BY 1, 2, 3, 4, 5, 6""",
        p,
    ).fetchall()
    ops = ctx.conn.execute(
        """SELECT n.kind, k.category, k.priority, k.singular, k.plural, k.section,
                  sum(n.item_count)
           FROM notification n JOIN notification_kind k ON k.kind = n.kind
           WHERE n.environment = %(env)s AND (n.business_id IS NULL OR n.business_id = %(b)s)
             -- Content kinds are counted from content_event above; only run outcomes here.
             AND NOT EXISTS (SELECT 1 FROM content_event e WHERE e.notification_id = n.id)
             AND n.actor IS DISTINCT FROM %(op)s
             AND n.updated_at > now() - make_interval(days => %(days)s)
           GROUP BY 1, 2, 3, 4, 5, 6""",
        p,
    ).fetchall()
    lines = []
    for kind, cat, prio, singular, plural, section, n in [*content, *ops]:
        n = int(n)
        lines.append(
            DigestLine(
                kind=kind,
                category=cat,
                priority=prio,
                label=singular if n == 1 else plural.replace("{n}", str(n)),
                count=n,
                link=SECTION_LINKS.get(section, "/notifications").split("?")[0],
            )
        )
    lines.sort(key=lambda d: (-PRIORITIES.index(d.priority), -d.count))
    return Digest(
        period="day" if period == "day" else "week",
        since=since_row[0],
        lines=lines,
        total=sum(d.count for d in lines),
    )


# ---- live stream ----------------------------------------------------------------------


@contextlib.contextmanager
def _ctx(request: Request) -> Iterator[Ctx]:
    gen = open_ctx(request)
    ctx = next(gen)
    try:
        yield ctx
    finally:
        with contextlib.suppress(StopIteration):
            next(gen)


def _summary_json(request: Request, operator: str) -> str:
    with _ctx(request) as ctx:
        return summary(ctx, viewer(ctx, operator)).model_dump_json()


def _check_viewer(request: Request, operator: str) -> str:
    with _ctx(request) as ctx:
        return viewer(ctx, operator)


def _listen() -> psycopg.Connection:
    conn = psycopg.connect(database_url(), autocommit=True, connect_timeout=5)
    conn.execute("LISTEN factory_notify")
    return conn


def _wait(conn: psycopg.Connection, timeout: float) -> bool:
    """Wait for a factory notification; then collect any that follow within a moment,
    so a burst of 100 new ideas becomes one update."""
    got = False
    for _ in conn.notifies(timeout=timeout, stop_after=1):
        got = True
    if got:
        time.sleep(0.4)
        for _ in conn.notifies(timeout=0.05):
            pass
    return got


@router.get("/notifications/stream", response_class=StreamingResponse)
async def stream(request: Request, operator: str = "") -> StreamingResponse:
    """Server-Sent Events: a `summary` event now and whenever something changes."""
    op = await run_in_threadpool(_check_viewer, request, operator)

    async def events() -> Any:
        listen = await run_in_threadpool(_listen)
        try:
            yield "retry: 3000\n\n"
            last = ""
            ends = time.monotonic() + STREAM_SECONDS
            while True:
                data = await run_in_threadpool(_summary_json, request, op)
                if data != last:
                    last = data
                    yield f"event: summary\ndata: {data}\n\n"
                else:
                    yield ": still here\n\n"
                if time.monotonic() > ends or await request.is_disconnected():
                    break
                await run_in_threadpool(_wait, listen, WAIT_SECONDS)
                if await request.is_disconnected():
                    break
        finally:
            await run_in_threadpool(listen.close)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
