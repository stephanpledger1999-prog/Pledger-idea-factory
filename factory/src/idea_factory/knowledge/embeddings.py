"""Embeddings, near-duplicate detection and relationship edges (V-04, V-05).

Embedders are pluggable and every vector records the model that made it; vectors from
different models are never compared. Two kinds exist:

- `HashingEmbedder` (`hashing-v1-512`): deterministic, dependency-free feature hashing of
  words and character trigrams. Lexical, not semantic: it sees shared words, not shared
  meaning. Used in tests and as the fallback.
- `LocalSemanticEmbedder` (`local-bge-small-en-v1.5`): BAAI/bge-small-en-v1.5 (MIT, 384
  dimensions) run locally on the CPU through ONNX Runtime (fastembed). No API, no cost;
  the model files (~67 MB) are downloaded once from Hugging Face into the model cache.

Which model the factory uses is the setting `embeddings.active_model` (ADR 0024). A model
becomes active only after it has been calibrated on the benchmark (`embeddings
calibrate`), which stores its thresholds in `embeddings.thresholds`; the defaults below
apply to the hashing model only and are starting points, not validated values.

Both checks can run together (`embeddings.combine_lexical`, the app's "Both" choice): the
active semantic model links each new idea by meaning, and the hashing model then runs its
own pass, so word-level copies are still marked near-duplicates (a calibrated semantic
model that misses 90% duplicate precision never marks any) and the pairs it finds are
linked. A pair gets one similarity edge, from whichever check found it first.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol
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
    active_only: bool = False,
) -> list[Neighbour]:
    """Closest current-version embeddings of the same model, most similar first.
    `active_only` filters before the limit, so hidden ideas can't crowd out active ones."""
    # Same cast as the per-model HNSW index (search.ensure_vector_index), so it can be used.
    dims = sql.Literal(len(vec))
    query = sql.SQL(
        """SELECT e.idea_id, 1 - ((e.vec::vector({d})) <=> %s::vector({d})) AS sim, i.status
           FROM embedding e
           JOIN idea i ON i.id = e.idea_id AND e.version = i.current_version
           WHERE e.business_id = %s AND e.model = %s AND e.idea_id IS DISTINCT FROM %s
             AND (NOT %s OR i.status = 'active')
           ORDER BY (e.vec::vector({d})) <=> %s::vector({d}), e.idea_id
           LIMIT %s"""
    ).format(d=dims)
    rows = conn.execute(
        query,
        (to_pgvector(vec), business_id, model, exclude, active_only, to_pgvector(vec), k),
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
    # A pair another check already linked keeps that edge (one similarity edge per pair).
    linked = {
        r[0]
        for r in conn.execute(
            """SELECT CASE WHEN source_id = %s THEN target_id ELSE source_id END
               FROM idea_edge WHERE (source_id = %s OR target_id = %s)
                 AND kind IN ('similar_to', 'variant_of')""",
            (idea_id, idea_id, idea_id),
        )
    }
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
        if n.idea_id == duplicate_of or n.idea_id in linked:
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


class EmbedderUnavailable(RuntimeError):
    """The model can't run here (library or model files missing, download refused)."""


# name -> (fastembed model id, dimensions)
SEMANTIC_MODELS: dict[str, tuple[str, int]] = {
    "local-bge-small-en-v1.5": ("BAAI/bge-small-en-v1.5", 384),
    "local-minilm-l6-v2": ("sentence-transformers/all-MiniLM-L6-v2", 384),
}
DEFAULT_MODEL = "hashing-v1-512"
SEMANTIC_DEFAULT = "local-bge-small-en-v1.5"


def model_cache_dir() -> str | None:
    """Where local model files live: FACTORY_MODEL_CACHE, else the library's default."""
    import os

    return os.environ.get("FACTORY_MODEL_CACHE") or None


class LocalSemanticEmbedder:
    """A small open sentence-embedding model, run locally (ONNX on the CPU)."""

    def __init__(self, name: str = SEMANTIC_DEFAULT) -> None:
        if name not in SEMANTIC_MODELS:
            raise ValueError(f"unknown semantic model {name!r}")
        self._name = name
        self._model_id, self._dims = SEMANTIC_MODELS[name]
        self._model: object | None = None

    @property
    def name(self) -> str:
        return self._name

    @property
    def dims(self) -> int:
        return self._dims

    def _load(self) -> object:
        if self._model is None:
            try:
                from fastembed import TextEmbedding
            except ImportError as exc:  # pragma: no cover - a dependency of the package
                raise EmbedderUnavailable("fastembed is not installed") from exc
            try:
                self._model = TextEmbedding(self._model_id, cache_dir=model_cache_dir())
            except Exception as exc:  # any download or load failure
                raise EmbedderUnavailable(
                    f"{self._model_id} could not be loaded (first use downloads it): {exc}"
                ) from exc
        return self._model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        model = self._load()
        vecs = model.embed(list(texts))  # type: ignore[attr-defined]
        out: list[list[float]] = []
        for v in vecs:
            row = [float(x) for x in v]
            norm = math.sqrt(sum(x * x for x in row)) or 1.0
            out.append([x / norm for x in row])
        return out


_EMBEDDERS: dict[str, Embedder] = {}


def register_embedder(embedder: Embedder) -> None:
    _EMBEDDERS[embedder.name] = embedder


def get_embedder(name: str) -> Embedder:
    if name not in _EMBEDDERS and name.startswith("hashing-v1-"):
        register_embedder(HashingEmbedder(int(name.rsplit("-", 1)[1])))
    if name not in _EMBEDDERS and name in SEMANTIC_MODELS:
        register_embedder(LocalSemanticEmbedder(name))
    try:
        return _EMBEDDERS[name]
    except KeyError:
        raise ValueError(f"embedder {name!r} is not registered") from None


# Settings: which model is active, and each model's calibrated thresholds -----------------

ACTIVE_KEY = "embeddings.active_model"
COMBINE_KEY = "embeddings.combine_lexical"
THRESHOLDS_KEY = "embeddings.thresholds"


def _setting(conn: psycopg.Connection, env: str, key: str) -> object:
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s", (env, key)
    ).fetchone()
    return None if row is None else row[0]


def active_model(conn: psycopg.Connection, env: str) -> str:
    value = _setting(conn, env, ACTIVE_KEY)
    return str(value) if isinstance(value, str) and value else DEFAULT_MODEL


def thresholds_for(conn: psycopg.Connection, env: str, model: str) -> Thresholds | None:
    """The model's calibrated thresholds; the defaults for the hashing model; else None
    (an uncalibrated semantic model never marks duplicates)."""
    stored = _setting(conn, env, THRESHOLDS_KEY)
    if isinstance(stored, dict) and isinstance(stored.get(model), dict):
        t = stored[model]
        return Thresholds(
            duplicate=float(t["duplicate"]),
            variant=float(t["variant"]),
            similar=float(t["similar"]),
            neighbours=int(t.get("neighbours", 10)),
        )
    if model.startswith("hashing-v1-"):
        return Thresholds()
    return None


def active_embedder(conn: psycopg.Connection, env: str) -> tuple[Embedder, Thresholds]:
    """The embedder and thresholds new ideas are linked with. Falls back to the hashing
    model (and says so in its name) when the active model can't run here."""
    name = active_model(conn, env)
    t = thresholds_for(conn, env, name)
    if t is None:
        return get_embedder(DEFAULT_MODEL), Thresholds()
    emb = get_embedder(name)
    try:
        emb.embed(["warm up"])  # model files or runtime may be missing on this computer
    except EmbedderUnavailable:
        return get_embedder(DEFAULT_MODEL), Thresholds()
    return emb, t


def combine_lexical(conn: psycopg.Connection, env: str) -> bool:
    """Whether the word-overlap check runs next to an active semantic model ("Both")."""
    return _setting(conn, env, COMBINE_KEY) is True


Method = Literal["lexical", "semantic", "both"]


def method(conn: psycopg.Connection, env: str) -> Method:
    """ "lexical", "semantic" or "both": the similarity checks new ideas go through."""
    if active_model(conn, env) == DEFAULT_MODEL:
        return "lexical"
    return "both" if combine_lexical(conn, env) else "semantic"


def with_lexical(
    conn: psycopg.Connection, env: str, primary: Embedder
) -> list[tuple[Embedder, Thresholds]]:
    """The extra checks to run after `primary`: the hashing model when "Both" is on and
    the primary is a semantic model."""
    if primary.name == DEFAULT_MODEL or not combine_lexical(conn, env):
        return []
    return [(get_embedder(DEFAULT_MODEL), thresholds_for(conn, env, DEFAULT_MODEL) or Thresholds())]
