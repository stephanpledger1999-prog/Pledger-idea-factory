"""Idea relationship graph: ideas as points, their recorded relationships as links.

Links come from `idea_edge` (duplicates, variants, similar ideas and any other kind the
factory records). Optionally, ideas that share the same structure signature are linked too,
which shows where the factory keeps producing the same kind of idea in different words.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from idea_factory.api import models as m
from idea_factory.api.context import Ctx, open_ctx

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api")

Layer = Literal["raw", "qualified", "developed", "human_review", "production"]

# Complete literal queries: every request value is a bound parameter.
_PICK_SQL = """
SELECT i.id FROM idea i
WHERE i.business_id = %s AND i.status = 'active'
  AND (%s::text IS NULL OR i.layer::text = %s::text)
  AND (%s::uuid IS NULL OR EXISTS (
        SELECT 1 FROM theme_membership mb
        WHERE mb.idea_id = i.id AND mb.theme_id = %s::uuid AND mb.removed_at IS NULL))
ORDER BY (SELECT count(*) FROM idea_edge e
          WHERE e.business_id = i.business_id
            AND (e.source_id = i.id OR e.target_id = i.id)) DESC,
         i.created_at DESC, i.id
LIMIT %s
"""

_NEIGHBOURS_SQL = """
SELECT e.target_id FROM idea_edge e JOIN idea i ON i.id = e.target_id
WHERE e.business_id = %s AND e.source_id = ANY(%s) AND i.status = 'active'
UNION
SELECT e.source_id FROM idea_edge e JOIN idea i ON i.id = e.source_id
WHERE e.business_id = %s AND e.target_id = ANY(%s) AND i.status = 'active'
"""

_SAME_STRUCTURE_SQL = """
SELECT s2.idea_id FROM idea_structure s1
JOIN idea_structure s2 ON s2.signature = s1.signature AND s2.business_id = s1.business_id
JOIN idea i ON i.id = s2.idea_id AND i.business_id = s2.business_id
WHERE s1.business_id = %s AND s1.idea_id = ANY(%s) AND i.status = 'active'
ORDER BY s2.labelled_at DESC
"""

_NODES_SQL = """
SELECT i.id, v.title, i.lane::text, i.layer::text, t.id, t.name, s.signature, s.archetype
FROM idea i
JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
LEFT JOIN LATERAL (
    SELECT th.id, th.name FROM theme_membership mb
    JOIN theme th ON th.id = mb.theme_id AND th.business_id = mb.business_id
    WHERE mb.idea_id = i.id AND mb.business_id = i.business_id AND mb.removed_at IS NULL
    ORDER BY mb.score DESC NULLS LAST, mb.assigned_at LIMIT 1) t ON true
LEFT JOIN idea_structure s ON s.idea_id = i.id AND s.business_id = i.business_id
WHERE i.business_id = %s AND i.id = ANY(%s)
"""

_EDGES_SQL = """
SELECT e.source_id, e.target_id, e.kind, e.score FROM idea_edge e
WHERE e.business_id = %s AND e.source_id = ANY(%s) AND e.target_id = ANY(%s)
ORDER BY e.score DESC NULLS LAST
"""

_TOTAL_SQL = """
SELECT count(*), (SELECT count(*) FROM idea_edge e WHERE e.business_id = %s)
FROM idea i WHERE i.business_id = %s AND i.status = 'active'
"""


def _neighbourhood(ctx: Ctx, focus: UUID, limit: int, structure: bool) -> list[UUID]:
    """The focus idea and the ideas up to two links away, nearest first.

    With `structure`, ideas sharing a structure signature count as linked too, so the
    neighbourhood keeps the same-structure links the full graph showed."""
    c = ctx.conn
    found = c.execute(
        "SELECT 1 FROM idea WHERE id = %s AND business_id = %s", (focus, ctx.business_id)
    ).fetchone()
    if found is None:
        raise HTTPException(404, "no such idea")
    picked: list[UUID] = [focus]
    frontier = [focus]
    for _ in range(2):
        if not frontier or len(picked) >= limit:
            break
        rows = c.execute(
            _NEIGHBOURS_SQL, (ctx.business_id, frontier, ctx.business_id, frontier)
        ).fetchall()
        if structure:
            rows += c.execute(_SAME_STRUCTURE_SQL, (ctx.business_id, frontier)).fetchall()
        fresh = list(dict.fromkeys(r[0] for r in rows if r[0] not in picked))
        picked.extend(fresh[: limit - len(picked)])
        frontier = fresh
    return picked


def _structure_links(nodes: list[m.GraphNode]) -> list[m.GraphEdge]:
    """Link ideas that share a structure signature, as a star around the first one."""
    groups: dict[str, list[UUID]] = defaultdict(list)
    for n in nodes:
        if n.signature:
            groups[n.signature].append(n.id)
    links: list[m.GraphEdge] = []
    for ids in groups.values():
        links.extend(
            m.GraphEdge(source=ids[0], target=other, kind="same_structure", score=None)
            for other in ids[1:]
        )
    return links


@router.get("/graph")
def idea_graph(
    ctx: DB,
    theme: UUID | None = None,
    layer: Layer | None = None,
    focus: UUID | None = None,
    structure: bool = False,
    limit: Annotated[int, Query(ge=10, le=600)] = 250,
) -> m.IdeaGraph:
    c = ctx.conn
    if focus is not None:
        ids = _neighbourhood(ctx, focus, limit, structure)
    else:
        ids = [
            r[0] for r in c.execute(_PICK_SQL, (ctx.business_id, layer, layer, theme, theme, limit))
        ]
    rows: list[tuple[Any, ...]] = c.execute(_NODES_SQL, (ctx.business_id, ids)).fetchall()
    order = {idea_id: n for n, idea_id in enumerate(ids)}
    rows.sort(key=lambda r: order[r[0]])
    nodes = [
        m.GraphNode(
            id=r[0],
            title=r[1],
            lane=r[2],
            layer=r[3],
            theme_id=r[4],
            theme=r[5],
            signature=r[6],
            archetype=r[7],
            degree=0,
        )
        for r in rows
    ]
    edges = [
        m.GraphEdge(source=r[0], target=r[1], kind=r[2], score=float(r[3]) if r[3] else None)
        for r in c.execute(_EDGES_SQL, (ctx.business_id, ids, ids))
    ]
    if structure:
        edges.extend(_structure_links(nodes))
    degree: dict[UUID, int] = defaultdict(int)
    for e in edges:
        degree[e.source] += 1
        degree[e.target] += 1
    for n in nodes:
        n.degree = degree[n.id]
    total = c.execute(_TOTAL_SQL, (ctx.business_id, ctx.business_id)).fetchone()
    return m.IdeaGraph(
        nodes=nodes,
        edges=edges,
        ideas_total=int(total[0]) if total else 0,
        links_total=int(total[1]) if total else 0,
        focus=focus,
    )
