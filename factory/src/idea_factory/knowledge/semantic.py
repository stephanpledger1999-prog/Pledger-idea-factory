"""Semantic similarity: calibration, controlled re-embedding, and model switching (ADR 0024).

- `calibrate` measures a model on a labelled benchmark (duplicate / variant / related /
  unrelated pairs) and picks its thresholds; the result is stored with the numbers that
  justify it. A semantic model is used for duplicates only after this.
- `backfill` embeds existing ideas with a model, in batches, without marking anything:
  vectors only. Re-running it continues where it stopped (one vector per idea version and
  model).
- `use` makes a model active once it is calibrated and covers the active ideas.
- `duplicate_candidates` lists pairs a model judges duplicates, for a person to decide;
  existing ideas are never re-marked automatically.
- `relate` adds `similar_to` / `variant_of` edges with a model (relationship discovery).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib import resources
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.knowledge.embeddings import (
    ACTIVE_KEY,
    COMBINE_KEY,
    DEFAULT_MODEL,
    THRESHOLDS_KEY,
    Embedder,
    Thresholds,
    embed_idea,
    get_embedder,
    nearest,
    thresholds_for,
)
from idea_factory.knowledge.search import ensure_vector_index

CALIBRATION_KEY = "embeddings.calibration"
LEVELS = ("duplicate", "variant", "related", "unrelated")


def load_benchmark(path: str | None = None) -> dict[str, Any]:
    if path:
        with open(path, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data
    text = resources.files("idea_factory.knowledge").joinpath("semantic_benchmark.json")
    loaded: dict[str, Any] = json.loads(text.read_text("utf-8"))
    return loaded


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


@dataclass
class Cut:
    threshold: float
    precision: float
    recall: float
    f1: float


@dataclass
class Calibration:
    model: str
    benchmark: str
    benchmark_sha256: str
    pairs: int
    at: str
    mean_by_label: dict[str, float]
    duplicate: Cut
    variant: Cut
    similar: Cut
    # Fraction of pairs ordered correctly across levels (duplicate > variant > related >
    # unrelated): 1.0 is perfect, 0.5 is chance.
    ranking_accuracy: float
    # Duplicates are marked automatically only when the benchmark shows a threshold with
    # precision >= MIN_DUPLICATE_PRECISION; otherwise same-concept pairs become variant
    # edges and duplicate candidates for a person, and nothing is marked.
    auto_duplicates: bool = False
    sims: list[dict[str, Any]] = field(default_factory=list)

    def thresholds(self) -> Thresholds:
        return Thresholds(
            duplicate=round(self.duplicate.threshold, 4) if self.auto_duplicates else NEVER,
            variant=round(min(self.variant.threshold, self.duplicate.threshold), 4),
            similar=round(min(self.similar.threshold, self.variant.threshold), 4),
        )


MIN_DUPLICATE_PRECISION = 0.9
NEVER = 1.01  # a cosine never reaches it: automatic duplicate marking off


def _precise_cut(scored: list[tuple[float, bool]], min_precision: float) -> Cut | None:
    """The lowest threshold whose precision is at least `min_precision` (best recall)."""
    positives = sum(1 for _, p in scored if p)
    for t in sorted({s for s, _ in scored}):
        tp = sum(1 for s, p in scored if s >= t and p)
        fp = sum(1 for s, p in scored if s >= t and not p)
        if tp and tp / (tp + fp) >= min_precision:
            prec, rec = tp / (tp + fp), tp / positives
            return Cut(t, prec, rec, 2 * prec * rec / (prec + rec))
    return None


def _best_cut(scored: list[tuple[float, bool]]) -> Cut:
    """The threshold with the best F1 (ties: the higher threshold, so precision wins)."""
    best = Cut(1.0, 0.0, 0.0, 0.0)
    positives = sum(1 for _, p in scored if p)
    for t in sorted({s for s, _ in scored}):
        tp = sum(1 for s, p in scored if s >= t and p)
        fp = sum(1 for s, p in scored if s >= t and not p)
        if tp == 0:
            continue
        prec = tp / (tp + fp)
        rec = tp / positives if positives else 0.0
        f1 = 2 * prec * rec / (prec + rec)
        if f1 > best.f1 + 1e-9 or (abs(f1 - best.f1) <= 1e-9 and t > best.threshold):
            best = Cut(t, prec, rec, f1)
    return best


def calibrate(embedder: Embedder, bench: dict[str, Any]) -> Calibration:
    pairs = bench["pairs"]
    texts = sorted({p["a"] for p in pairs} | {p["b"] for p in pairs})
    vecs = dict(zip(texts, embedder.embed(texts), strict=True))
    scored = [(_cos(vecs[p["a"]], vecs[p["b"]]), p["label"]) for p in pairs]
    means = {
        lvl: round(sum(s for s, label in scored if label == lvl) / n, 4)
        for lvl in LEVELS
        if (n := sum(1 for _, label in scored if label == lvl))
    }
    rank = {lvl: i for i, lvl in enumerate(LEVELS)}
    ordered = total = 0
    for i, (si, li) in enumerate(scored):
        for sj, lj in scored[i + 1 :]:
            if rank[li] == rank[lj]:
                continue
            total += 1
            closer_first = (rank[li] < rank[lj]) == (si > sj)
            ordered += 1 if closer_first else 0
    raw = json.dumps(bench, sort_keys=True).encode()
    dup_scored = [(s, label == "duplicate") for s, label in scored]
    precise = _precise_cut(dup_scored, MIN_DUPLICATE_PRECISION)
    return Calibration(
        model=embedder.name,
        benchmark=str(bench.get("name", "custom")),
        benchmark_sha256=hashlib.sha256(raw).hexdigest(),
        pairs=len(pairs),
        at=datetime.now(UTC).isoformat(timespec="seconds"),
        mean_by_label=means,
        duplicate=precise or _best_cut(dup_scored),
        auto_duplicates=precise is not None,
        variant=_best_cut([(s, label in ("duplicate", "variant")) for s, label in scored]),
        similar=_best_cut([(s, label != "unrelated") for s, label in scored]),
        ranking_accuracy=round(ordered / total, 4) if total else 0.0,
        sims=[
            {"a": p["a"][:60], "b": p["b"][:60], "label": label, "sim": round(s, 4)}
            for p, (s, label) in zip(pairs, scored, strict=True)
        ],
    )


def _put(conn: psycopg.Connection, env: str, key: str, value: Any, by: str) -> None:
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (env, key, Jsonb(value), by),
    )


def _get(conn: psycopg.Connection, env: str, key: str) -> Any:
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s", (env, key)
    ).fetchone()
    return None if row is None else row[0]


def save_calibration(conn: psycopg.Connection, env: str, cal: Calibration, by: str) -> None:
    """Store the thresholds and the evidence behind them (one record per model)."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('factory.embeddings'))")
        th = _get(conn, env, THRESHOLDS_KEY) or {}
        th[cal.model] = {**asdict(cal.thresholds()), "calibrated_at": cal.at}
        _put(conn, env, THRESHOLDS_KEY, th, by)
        rec = _get(conn, env, CALIBRATION_KEY) or {}
        rec[cal.model] = {k: v for k, v in asdict(cal).items() if k != "sims"}
        _put(conn, env, CALIBRATION_KEY, rec, by)


def backfill(
    conn: psycopg.Connection,
    business: UUID,
    embedder: Embedder,
    *,
    limit: int = 500,
    batch: int = 64,
) -> int:
    """Embed current versions of active and quarantined ideas that have no vector from
    this model yet. Returns how many were embedded. Marks nothing."""
    ensure_vector_index(conn, embedder.name, embedder.dims)
    done = 0
    while done < limit:
        ids = [
            r[0]
            for r in conn.execute(
                """SELECT i.id FROM idea i
                   WHERE i.business_id = %s AND i.status IN ('active', 'quarantined',
                                                           'duplicate')
                     AND NOT EXISTS (SELECT 1 FROM embedding e WHERE e.idea_id = i.id
                                     AND e.version = i.current_version AND e.model = %s)
                   ORDER BY i.created_at LIMIT %s""",
                (business, embedder.name, min(batch, limit - done)),
            )
        ]
        if not ids:
            break
        for idea_id in ids:
            embed_idea(conn, idea_id, embedder)
        done += len(ids)
    return done


def coverage(conn: psycopg.Connection, business: UUID, model: str) -> tuple[int, int]:
    """(active ideas with a current vector from this model, active ideas)."""
    row = conn.execute(
        """SELECT count(*) FILTER (WHERE EXISTS (SELECT 1 FROM embedding e
                     WHERE e.idea_id = i.id AND e.version = i.current_version
                       AND e.model = %s)),
                  count(*)
           FROM idea i WHERE i.business_id = %s AND i.status = 'active'""",
        (model, business),
    ).fetchone()
    assert row is not None  # noqa: S101
    return int(row[0]), int(row[1])


class NotReady(Exception):
    pass


def use(conn: psycopg.Connection, env: str, business: UUID, model: str, by: str) -> None:
    """Make a model the one new ideas are linked with and searches use."""
    get_embedder(model)  # known model
    if thresholds_for(conn, env, model) is None:
        raise NotReady(f"calibrate {model} first (`embeddings calibrate --model {model}`)")
    have, total = coverage(conn, business, model)
    if total and have < total:
        raise NotReady(
            f"{model} covers {have} of {total} active ideas; run "
            f"`embeddings backfill --model {model}` first"
        )
    _put(conn, env, ACTIVE_KEY, model, by)


METHODS = ("lexical", "semantic", "both")


def set_method(
    conn: psycopg.Connection, env: str, business: UUID, method: str, model: str, by: str
) -> None:
    """Choose the similarity checks new ideas go through: word overlap only ("lexical"),
    a calibrated semantic model ("semantic"), or both together ("both"). Searches use the
    semantic model whenever one is active, next to keyword search."""
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}")
    with conn.transaction():
        if method == "lexical":
            _put(conn, env, ACTIVE_KEY, DEFAULT_MODEL, by)
        else:
            if model == DEFAULT_MODEL:
                raise NotReady("pick a semantic model for the meaning-based check")
            if method == "both":
                have, total = coverage(conn, business, DEFAULT_MODEL)
                if total and have < total:
                    raise NotReady(
                        f"{DEFAULT_MODEL} covers {have} of {total} active ideas; run "
                        f"`embeddings backfill --model {DEFAULT_MODEL}` first"
                    )
            use(conn, env, business, model, by)
        _put(conn, env, COMBINE_KEY, method == "both", by)


def duplicate_candidates(
    conn: psycopg.Connection,
    business: UUID,
    model: str,
    thresholds: Thresholds,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Pairs of active ideas the model judges the same concept (duplicate or close variant),
    most similar first. A report for a person: nothing is marked."""
    cut = min(thresholds.duplicate, thresholds.variant)
    rows = conn.execute(
        """SELECT e.idea_id, e.vec::text, v.title FROM embedding e
           JOIN idea i ON i.id = e.idea_id AND e.version = i.current_version
           JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE e.business_id = %s AND e.model = %s AND i.status = 'active'
           ORDER BY i.created_at""",
        (business, model),
    ).fetchall()
    titles = {r[0]: r[2] for r in rows}
    seen: set[tuple[UUID, UUID]] = set()
    out: list[dict[str, Any]] = []
    for idea_id, vec_text, _ in rows:
        vec = [float(x) for x in vec_text.strip("[]").split(",")]
        for n in nearest(conn, business, model, vec, k=5, exclude=idea_id, active_only=True):
            if n.similarity < cut:
                continue
            key = (min(idea_id, n.idea_id), max(idea_id, n.idea_id))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "a": str(key[0]),
                    "b": str(key[1]),
                    "a_title": titles.get(key[0], ""),
                    "b_title": titles.get(key[1], ""),
                    "similarity": round(n.similarity, 4),
                }
            )
    out.sort(key=lambda d: -float(d["similarity"]))
    return out[:limit]


def relate(
    conn: psycopg.Connection,
    business: UUID,
    model: str,
    thresholds: Thresholds,
    *,
    limit: int = 1000,
) -> int:
    """Add relationship edges between existing ideas with this model (from newer to older).
    Returns how many edges were added. Statuses are not changed."""
    rows = conn.execute(
        """SELECT e.idea_id, e.vec::text, i.created_at FROM embedding e
           JOIN idea i ON i.id = e.idea_id AND e.version = i.current_version
           WHERE e.business_id = %s AND e.model = %s AND i.status = 'active'
           ORDER BY i.created_at DESC LIMIT %s""",
        (business, model, limit),
    ).fetchall()
    made = {r[0]: r[2] for r in rows}
    added = 0
    for idea_id, vec_text, created in rows:
        vec = [float(x) for x in vec_text.strip("[]").split(",")]
        for n in nearest(conn, business, model, vec, k=thresholds.neighbours, exclude=idea_id):
            older = made.get(n.idea_id)
            if older is None:  # a neighbour outside the newest `limit` ideas
                row = conn.execute(
                    "SELECT created_at FROM idea WHERE id = %s", (n.idea_id,)
                ).fetchone()
                older = made[n.idea_id] = row[0] if row else None
            if older is None or older >= created or n.status != "active":
                continue
            if n.similarity >= thresholds.variant:
                kind = "variant_of"
            elif n.similarity >= thresholds.similar:
                kind = "similar_to"
            else:
                continue
            cur = conn.execute(
                """INSERT INTO idea_edge (source_id, target_id, business_id, kind, score,
                       created_by) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (idea_id, n.idea_id, business, kind, round(n.similarity, 4), f"relate:{model}"),
            )
            added += cur.rowcount
    return added
