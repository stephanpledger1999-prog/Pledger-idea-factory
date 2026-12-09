"""Hybrid search: keyword (Postgres full text) and semantic (pgvector), fused by rank (V-06).

Reciprocal rank fusion needs no score calibration between the two signals, and an idea
found by both rises to the top. Only current versions are searched; duplicates are
hidden unless asked for. Filters narrow by layer, lane, facet value and theme.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

import psycopg
from psycopg import sql

from idea_factory.knowledge.embeddings import Embedder, to_pgvector

RRF_K = 60  # standard reciprocal-rank-fusion constant


@dataclass(frozen=True)
class SearchFilters:
    layers: Sequence[str] = ()
    lanes: Sequence[str] = ()
    facets: Sequence[tuple[str, str]] = ()  # every (facet, value) must match
    theme_id: UUID | None = None
    include_duplicates: bool = False
    # When set, only ideas whose status is listed match (overrides include_duplicates).
    statuses: Sequence[str] = ()


@dataclass(frozen=True)
class Hit:
    idea_id: UUID
    title: str
    score: float
    keyword_rank: int | None
    semantic_rank: int | None


@dataclass
class _Acc:
    title: str = ""
    score: float = 0.0
    ranks: dict[str, int] = field(default_factory=dict)


def _index_name(model: str) -> str:
    return "embedding_hnsw_" + hashlib.sha1(model.encode()).hexdigest()[:12]  # noqa: S324


def ensure_vector_index(conn: psycopg.Connection, model: str, dims: int) -> None:
    """Approximate-nearest-neighbour index for one embedding model (partial, per model)."""
    conn.execute(
        sql.SQL(
            "CREATE INDEX IF NOT EXISTS {} ON embedding USING hnsw "
            "((vec::vector({})) vector_cosine_ops) WHERE model = {}"
        ).format(sql.Identifier(_index_name(model)), sql.Literal(int(dims)), sql.Literal(model))
    )


def _filters_sql(f: SearchFilters) -> tuple[sql.Composable, list[object]]:
    parts: list[sql.Composable] = []
    params: list[object] = []
    if f.statuses:
        parts.append(sql.SQL("i.status = ANY(%s)"))
        params.append(list(f.statuses))
    elif not f.include_duplicates:
        parts.append(sql.SQL("i.status = 'active'"))
    if f.layers:
        parts.append(sql.SQL("i.layer::text = ANY(%s)"))
        params.append(list(f.layers))
    if f.lanes:
        parts.append(sql.SQL("i.lane::text = ANY(%s)"))
        params.append(list(f.lanes))
    for facet, value in f.facets:
        parts.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM idea_facet x WHERE x.idea_id = i.id "
                "AND x.facet = %s AND x.value = %s)"
            )
        )
        params += [facet, value]
    if f.theme_id is not None:
        parts.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM theme_membership m WHERE m.idea_id = i.id "
                "AND m.theme_id = %s AND m.removed_at IS NULL)"
            )
        )
        params.append(f.theme_id)
    if not parts:
        return sql.SQL("TRUE"), params
    return sql.SQL(" AND ").join(parts), params


def keyword_search(
    conn: psycopg.Connection, business_id: UUID, query: str, f: SearchFilters, limit: int
) -> list[tuple[UUID, str]]:
    where, params = _filters_sql(f)
    q = sql.SQL(
        """SELECT i.id, v.title
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version,
                -- Any word may match (OR); ranking rewards ideas that match more of them.
                CAST(replace(plainto_tsquery('english', %s)::text, ' & ', ' | ') AS tsquery) q
           WHERE i.business_id = %s AND v.search_document @@ q AND {where}
           ORDER BY ts_rank_cd(v.search_document, q) DESC, i.id
           LIMIT %s"""
    ).format(where=where)
    return [(r[0], r[1]) for r in conn.execute(q, [query, business_id, *params, limit])]


def semantic_search(
    conn: psycopg.Connection,
    business_id: UUID,
    query: str,
    embedder: Embedder,
    f: SearchFilters,
    limit: int,
) -> list[tuple[UUID, str]]:
    (vec,) = embedder.embed([query])
    where, params = _filters_sql(f)
    dims = sql.Literal(int(embedder.dims))
    q = sql.SQL(
        """SELECT i.id, v.title
           FROM embedding e
           JOIN idea i ON i.id = e.idea_id AND e.version = i.current_version
           JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE e.model = %s AND e.business_id = %s AND {where}
           ORDER BY (e.vec::vector({dims})) <=> %s::vector({dims}), i.id
           LIMIT %s"""
    ).format(where=where, dims=dims)
    rows = conn.execute(q, [embedder.name, business_id, *params, to_pgvector(vec), limit])
    return [(r[0], r[1]) for r in rows]


def search(
    conn: psycopg.Connection,
    business_id: UUID,
    query: str,
    embedder: Embedder | None,
    *,
    filters: SearchFilters | None = None,
    k: int = 10,
    candidates: int = 50,
) -> list[Hit]:
    f = filters or SearchFilters()
    acc: dict[UUID, _Acc] = {}
    signals: list[tuple[str, list[tuple[UUID, str]]]] = [
        ("keyword", keyword_search(conn, business_id, query, f, candidates))
    ]
    if embedder is not None:
        signals.append(
            ("semantic", semantic_search(conn, business_id, query, embedder, f, candidates))
        )
    for name, rows in signals:
        for rank, (idea_id, title) in enumerate(rows, start=1):
            a = acc.setdefault(idea_id, _Acc(title=title))
            a.score += 1.0 / (RRF_K + rank)
            a.ranks[name] = rank
    ordered = sorted(acc.items(), key=lambda kv: (-kv[1].score, str(kv[0])))[:k]
    return [
        Hit(i, a.title, a.score, a.ranks.get("keyword"), a.ranks.get("semantic"))
        for i, a in ordered
    ]
