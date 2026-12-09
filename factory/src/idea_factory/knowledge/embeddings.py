"""Embeddings, near-duplicate detection and relationship edges (V-04, V-05).

Embedders are pluggable and every vector records the model that made it; vectors from
different models are never compared. Two embedders exist:

- `HashingEmbedder`: deterministic, dependency-free feature hashing of words and character
  trigrams. Lexical, not semantic. Used in tests and as a fallback.
- A local semantic model (planned: a small open embedding model run on Stephan's machine
  or in an environment allowed to download it). The cloud container used for development
  cannot download model files, so semantic quality (V-04 recall, V-06) is measured there.

Thresholds are settings, calibrated per model by the V-04 evaluation; the defaults below
are starting points, not validated values.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import psycopg
from psycopg import sql

from idea_factory.knowledge.ideas import mark_duplicate


class Embedder(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def dims(self) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


_WORD = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """Signed feature hashing of words and character trigrams, L2-normalized."""

    def __init__(self, dims: int = 512) -> None:
        if dims < 16:
            raise ValueError("dims must be at least 16")
        self._dims = dims

    @property
    def name(self) -> str:
        return f"hashing-v1-{self._dims}"

    @property
    def dims(self) -> int:
        return self._dims

    def _features(self, text: str) -> list[str]:
        words = _WORD.findall(text.lower())
        joined = " ".join(words)
        grams = [joined[i : i + 3] for i in range(max(0, len(joined) - 2))]
        return [f"w:{w}" for w in words] + [f"c:{g}" for g in grams]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self._dims
            for feat in self._features(text):
                h = int.from_bytes(hashlib.blake2b(feat.encode(), digest_size=8).digest(), "big")
                vec[h % self._dims] += 1.0 if (h >> 63) & 1 else -1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


def to_pgvector(vec: Sequence[float]) -> str:
    return "[" + ",".join(f"{v:.7g}" for v in vec) + "]"


def idea_text(title: str, summary: str, description: str | None) -> str:
    return "\n".join(p for p in (title, summary, description or "") if p)


@dataclass(frozen=True)
class Thresholds:
    """Cosine similarity cut-offs (1.0 means identical direction)."""

    duplicate: float = 0.92
    variant: float = 0.85
    similar: float = 0.75
    neighbours: int = 10


@dataclass(frozen=True)
class Neighbour:
    idea_id: UUID
    similarity: float
    status: str


def embed_idea(conn: psycopg.Connection, idea_id: UUID, embedder: Embedder) -> list[float]:
    row = conn.execute(
        """SELECT i.business_id, v.version, v.title, v.summary, v.body->>'description'
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE i.id = %s""",
        (idea_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"no idea {idea_id}")
    business_id, version, title, summary, description = row
    (vec,) = embedder.embed([idea_text(title, summary, description)])
    conn.execute(
        """INSERT INTO embedding (idea_id, business_id, version, model, dims, vec)
           VALUES (%s, %s, %s, %s, %s, %s::vector)
           ON CONFLICT (idea_id, version, model) DO NOTHING""",
        (idea_id, business_id, version, embedder.name, embedder.dims, to_pgvector(vec)),
    )
    return vec


def nearest(
    conn: psycopg.Connection,
    business_id: UUID,
    model: str,
    vec: Sequence[float],
    *,
    k: int,
    exclude: UUID | None = None,
) -> list[Neighbour]:
    """Closest current-version embeddings of the same model, most similar first."""
    # Same cast as the per-model HNSW index (search.ensure_vector_index), so it can be used.
    dims = sql.Literal(len(vec))
    query = sql.SQL(
        """SELECT e.idea_id, 1 - ((e.vec::vector({d})) <=> %s::vector({d})) AS sim, i.status
           FROM embedding e
           JOIN idea i ON i.id = e.idea_id AND e.version = i.current_version
           WHERE e.business_id = %s AND e.model = %s AND e.idea_id IS DISTINCT FROM %s
           ORDER BY (e.vec::vector({d})) <=> %s::vector({d}), e.idea_id
           LIMIT %s"""
    ).format(d=dims)
    rows = conn.execute(
        query, (to_pgvector(vec), business_id, model, exclude, to_pgvector(vec), k)
    ).fetchall()
    return [Neighbour(r[0], float(r[1]), r[2]) for r in rows]


@dataclass(frozen=True)
class LinkResult:
    duplicate_of: UUID | None
    edges: list[tuple[UUID, str, float]]


def link_idea(
    conn: psycopg.Connection,
    idea_id: UUID,
    embedder: Embedder,
    thresholds: Thresholds = Thresholds(),
    *,
    actor: str = "linker",
) -> LinkResult:
    """Embed an idea, mark it a near-duplicate if one exists, and add relationship edges.

    Duplicates point at the original (an active idea). Edges are stored once per pair, from
    the newer idea to the older one.
    """
    row = conn.execute("SELECT business_id, status FROM idea WHERE id = %s", (idea_id,)).fetchone()
    if row is None:
        raise ValueError(f"no idea {idea_id}")
    business_id, status = row
    vec = embed_idea(conn, idea_id, embedder)
    near = nearest(conn, business_id, embedder.name, vec, k=thresholds.neighbours, exclude=idea_id)
    duplicate_of: UUID | None = None
    if status == "active":
        for n in near:
            if n.similarity >= thresholds.duplicate and n.status == "active":
                duplicate_of = n.idea_id
                mark_duplicate(
                    conn,
                    idea_id,
                    n.idea_id,
                    score=round(n.similarity, 4),
                    actor=f"{actor}:{embedder.name}",
                )
                break
    edges: list[tuple[UUID, str, float]] = []
    for n in near:
        if n.idea_id == duplicate_of:
            continue
        if n.similarity >= thresholds.variant:
            kind = "variant_of"
        elif n.similarity >= thresholds.similar:
            kind = "similar_to"
        else:
            continue
        conn.execute(
            """INSERT INTO idea_edge (source_id, target_id, business_id, kind, score, created_by)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (
                idea_id,
                n.idea_id,
                business_id,
                kind,
                round(n.similarity, 4),
                f"{actor}:{embedder.name}",
            ),
        )
        edges.append((n.idea_id, kind, n.similarity))
    return LinkResult(duplicate_of, edges)


_EMBEDDERS: dict[str, Embedder] = {}


def register_embedder(embedder: Embedder) -> None:
    _EMBEDDERS[embedder.name] = embedder


def get_embedder(name: str) -> Embedder:
    if name not in _EMBEDDERS and name.startswith("hashing-v1-"):
        register_embedder(HashingEmbedder(int(name.rsplit("-", 1)[1])))
    try:
        return _EMBEDDERS[name]
    except KeyError:
        raise ValueError(f"embedder {name!r} is not registered") from None
