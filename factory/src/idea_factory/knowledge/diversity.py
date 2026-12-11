"""Repetition at many levels, not only titles (ADR 0030).

Every concept (and every artwork made from one) carries a fingerprint: short neutral labels
for subject, concept, composition, typography, slogan structure, palette, character, style
and commercial concept. Two pieces repeat each other at a level when those labels mean the
same thing. Meaning is compared with the active embedder (the local semantic model when
one is in use, otherwise word and character features), so different wording of one idea
still counts; images are compared separately by `visual_similarity`.

Pieces of one collection may share style, palette and typography on purpose; that is not
counted against them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

import psycopg

from idea_factory.knowledge.embeddings import Embedder, HashingEmbedder

LEVELS = (
    "subject", "concept", "composition", "typography", "slogan_structure", "palette",
    "character", "style", "commercial_concept",
)  # fmt: skip
EMPTY = {"", "none", "n/a", "no text", "no slogan", "no character", "na"}
# Cosine at or above which two labels mean the same thing, per kind of embedder.
THRESHOLD = {"semantic": 0.86, "hashing": 0.72}
_STOP = {"a", "an", "the", "of", "and", "with", "in", "on", "for", "to", "as"}


def _norm(s: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in _STOP]
    return " ".join(words)


class Comparer:
    """Compares fingerprints level by level, caching label vectors."""

    def __init__(self, embedder: Embedder | None = None) -> None:
        self.embedder: Embedder = embedder or HashingEmbedder()
        kind = "hashing" if self.embedder.name.startswith("hashing") else "semantic"
        self.threshold = THRESHOLD[kind]
        self._cache: dict[str, list[float]] = {}

    def _vecs(self, texts: Sequence[str]) -> list[list[float]]:
        missing = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if missing:
            for t, v in zip(missing, self.embedder.embed(missing), strict=True):
                self._cache[t] = v
        return [self._cache[t] for t in texts]

    def scores(self, a: dict[str, Any], b: dict[str, Any]) -> dict[str, float]:
        """Similarity 0..1 per level both fingerprints fill (empty labels never match)."""
        pairs: list[tuple[str, str, str]] = []
        for level in LEVELS:
            x, y = _norm(str(a.get(level, ""))), _norm(str(b.get(level, "")))
            if x in EMPTY or y in EMPTY:
                continue
            pairs.append((level, x, y))
        if not pairs:
            return {}
        vecs = self._vecs([p[1] for p in pairs] + [p[2] for p in pairs])
        n = len(pairs)
        out: dict[str, float] = {}
        for i, (level, x, y) in enumerate(pairs):
            if x == y:
                out[level] = 1.0
                continue
            cos = sum(p * q for p, q in zip(vecs[i], vecs[n + i], strict=True))
            out[level] = round(max(0.0, cos), 4)
        return out

    def repeats(self, a: dict[str, Any], b: dict[str, Any]) -> dict[str, float]:
        """1.0 for each level where the two repeat each other, 0.0 otherwise."""
        return {k: (1.0 if v >= self.threshold else 0.0) for k, v in self.scores(a, b).items()}


def comparer_for(conn: psycopg.Connection, env: str) -> Comparer:
    """The active embedder when it loads; word features otherwise (never fails)."""
    try:
        from idea_factory.knowledge.embeddings import active_embedder

        emb, _ = active_embedder(conn, env)
        emb.embed(["probe"])
        return Comparer(emb)
    except Exception:  # noqa: BLE001 - the semantic model may be missing on this machine
        return Comparer()


def legacy_fingerprint(brief: dict[str, Any], title: str = "") -> dict[str, str]:
    """A rough fingerprint for artwork made before fingerprints existed."""
    typ = brief.get("typography") or {}
    text = typ.get("text", "") if isinstance(typ, dict) else ""
    return {
        "subject": str(brief.get("subject", ""))[:80],
        "concept": (title or str(brief.get("title", "")))[:120],
        "composition": str(brief.get("composition", ""))[:80],
        "typography": "lettering" if text else "none",
        "slogan_structure": "none",
        "palette": ", ".join(map(str, brief.get("palette", [])[:4])),
        "character": ", ".join(map(str, brief.get("characters", [])[:2])) or "none",
        "style": str(brief.get("style", ""))[:80],
        "commercial_concept": ", ".join(map(str, brief.get("product_applications", [])[:3])),
    }


def library_fingerprints(
    conn: psycopg.Connection, business: UUID, limit: int = 60
) -> list[dict[str, Any]]:
    """Recent artworks' fingerprints (with title and collection ids), newest first."""
    rows = conn.execute(
        """SELECT a.id, a.title, a.brief,
                  COALESCE((SELECT array_agg(m.collection_id) FROM collection_member m
                            WHERE m.artwork_id = a.id), '{}')
           FROM artwork a WHERE a.business_id = %s AND a.status <> 'rejected'
           ORDER BY a.created_at DESC LIMIT %s""",
        (business, limit),
    ).fetchall()
    out = []
    for art_id, title, brief, cols in rows:
        b = brief or {}
        fp = b.get("fingerprint") if isinstance(b.get("fingerprint"), dict) else None
        out.append(
            {
                "id": str(art_id),
                "title": title,
                "fingerprint": fp or legacy_fingerprint(b, title),
                "collections": [str(c) for c in cols],
                "strategy": b.get("strategy", ""),
            }
        )
    return out


def repetition_report(
    items: list[dict[str, Any]],
    compare: Callable[[dict[str, Any], dict[str, Any]], dict[str, float]],
) -> dict[str, Any]:
    """Share of pieces that repeat an earlier piece, per level, among `items` (oldest
    first). Pieces in the same collection are not counted at the levels a collection
    shares on purpose."""
    from idea_factory.generation.creative.concepts import COLLECTION_SHARED

    counts = dict.fromkeys(LEVELS, 0)
    any_repeat = 0
    distinct_concepts = 0
    for i, it in enumerate(items):
        hit: set[str] = set()
        for prev in items[:i]:
            same_col = bool(set(it.get("collections", [])) & set(prev.get("collections", [])))
            for level, v in compare(it["fingerprint"], prev["fingerprint"]).items():
                if v >= 1.0 and not (same_col and level in COLLECTION_SHARED):
                    hit.add(level)
        for level in hit:
            counts[level] += 1
        any_repeat += 1 if {"concept", "composition"} & hit else 0
        distinct_concepts += 0 if "concept" in hit else 1
    n = len(items) or 1
    return {
        "pieces": len(items),
        "repeat_rate": {k: round(v / n, 3) for k, v in counts.items()},
        "concept_or_composition_repeats": round(any_repeat / n, 3),
        "distinct_concepts": distinct_concepts,
    }
