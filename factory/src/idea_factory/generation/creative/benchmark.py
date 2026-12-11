"""Benchmark (ADR 0030): the old art prompts (baseline) against the Creative Intelligence
Engine on identical directions and the same number of images, category by category.

Both arms are judged the same way: the same vision review (the baseline's review is an
evaluation call, not part of its generation cost), the same measured production checks,
the same repetition measure (fingerprints derived from the briefs of both arms), and blind
pairwise votes by people. More calls are never assumed to be better: calls per piece and
per accepted piece are reported next to the quality numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Any
from uuid import UUID

import psycopg


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    direction: str
    baseline_mode: str  # the closest mode the old system had
    engine_mode: str


CATEGORIES: dict[str, Category] = {
    c.key: c
    for c in (
        Category("gym_apparel", "Gym apparel", "Apparel graphics for people who lift weights.",
                 "gym_apparel", "gym_apparel"),
        Category("original_anime", "Original anime", "Original anime artwork for posters and "
                 "tees, with invented characters.", "original_anime", "original_anime"),
        Category("christian", "Christian artwork", "Christian artwork for apparel and wall art.",
                 "faith", "faith"),
        Category("luxury", "Luxury design", "Luxury minimal design for premium goods: refined "
                 "and restrained.", "apparel_graphic", "graphic_design"),
        Category("headwear", "Headwear", "Designs for caps and hats: a front patch, embroidery "
                 "or a small side mark.", "apparel_graphic", "merch_design"),
        Category("engraving", "Engraving artwork", "Artwork for laser engraving on wood, slate "
                 "and metal.", "fine_art", "engraving"),
        Category("unrestricted", "Unrestricted", "", "open_exploration", "open_exploration"),
    )
}  # fmt: skip

CRITERIA = ("originality", "aesthetic", "composition", "emotional_impact", "typography",
            "brief_compliance", "artifacts")  # fmt: skip


def _avg(xs: list[float]) -> float | None:
    return round(mean(xs), 2) if xs else None


def report(conn: psycopg.Connection, benchmark_id: UUID, compare: Any) -> dict[str, Any]:
    """Every metric per arm, overall and per category."""
    from idea_factory.knowledge.diversity import legacy_fingerprint, repetition_report

    head = conn.execute(
        """SELECT name, categories, per_arm, engine_mode, status, created_by, created_at
           FROM creative_benchmark WHERE id = %s""",
        (benchmark_id,),
    ).fetchone()
    if head is None:
        raise LookupError("no such benchmark")
    rows = conn.execute(
        """SELECT i.category, i.arm, i.artwork_id, i.calls, w.title, w.brief, w.status,
                  (SELECT e.scores FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'visual_quality' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  (SELECT e.overall FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'visual_quality' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  (SELECT e.scores FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'technical' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  EXISTS (SELECT 1 FROM artwork_feedback f WHERE f.artwork_id = w.id
                          AND f.rating >= 4)
           FROM creative_benchmark_item i JOIN artwork w ON w.id = i.artwork_id
           WHERE i.benchmark_id = %s ORDER BY i.created_at, w.created_at""",
        (benchmark_id,),
    ).fetchall()
    votes = conn.execute(
        """SELECT v.winner, i.category FROM creative_benchmark_vote v
           JOIN creative_benchmark_item i ON i.benchmark_id = v.benchmark_id
                                         AND i.artwork_id = v.baseline_id
           WHERE v.benchmark_id = %s""",
        (benchmark_id,),
    ).fetchall()
    # Calls come from every attempt (also those that made nothing); older benchmarks
    # without attempt rows fall back to the per-piece shares.
    attempts = conn.execute(
        """SELECT category, arm, sum(calls) FROM creative_benchmark_attempt
           WHERE benchmark_id = %s GROUP BY category, arm""",
        (benchmark_id,),
    ).fetchall()
    attempt_calls = {(str(r[0]), str(r[1])): float(r[2]) for r in attempts}
    pieces = [
        {
            "category": r[0], "arm": r[1], "id": str(r[2]), "calls": float(r[3]), "title": r[4],
            "brief": r[5] or {}, "accepted": r[6] in ("shortlisted", "favorite") or bool(r[10]),
            "review": r[7], "overall": float(r[8]) if r[8] is not None else None,
            "technical": r[9],
        }
        for r in rows
    ]  # fmt: skip

    def summarise(
        items: list[dict[str, Any]],
        vote_rows: list[tuple[str, str]],
        arm: str,
        category: str | None = None,
    ) -> dict[str, Any]:
        reviewed = [p for p in items if p["review"]]
        crit = {
            k: _avg([float(p["review"]["scores"][k]) for p in reviewed
                     if (p["review"].get("scores") or {}).get(k) is not None])
            for k in CRITERIA
        }  # fmt: skip
        with_text = [p for p in reviewed if p["review"].get("spelling_ok") is not None]
        tech = [p["technical"] for p in items if p["technical"]]
        sizes = [s for t in tech for s in t.get("print_sizes", [])]
        fps = [
            {"fingerprint": legacy_fingerprint(p["brief"], p["title"]), "collections": []}
            for p in items
        ]
        rep = repetition_report(fps, compare)
        accepted = sum(1 for p in items if p["accepted"])
        if attempt_calls:
            calls = sum(
                v for (c, a), v in attempt_calls.items() if a == arm and category in (None, c)
            )
        else:
            calls = sum(p["calls"] for p in items)
        won = sum(1 for w, _ in vote_rows if w == arm)
        lost = sum(1 for w, _ in vote_rows if w not in (arm, "tie"))
        return {
            "pieces": len(items),
            "reviewed": len(reviewed),
            "overall": _avg([p["overall"] for p in reviewed if p["overall"] is not None]),
            "criteria": crit,
            "spelling_ok_rate": round(sum(1 for p in with_text if p["review"]["spelling_ok"])
                                      / len(with_text), 3) if with_text else None,
            "defects_per_piece": _avg([float(len(p["review"].get("defects") or []))
                                       for p in reviewed]),
            "technical_ready_rate": round(sum(1 for t in tech if t.get("ready")) / len(tech), 3)
            if tech else None,
            "print_size_good_rate": round(sum(1 for s in sizes if s["status"] == "good")
                                          / len(sizes), 3) if sizes else None,
            "repetition": rep["repeat_rate"],
            "concept_or_composition_repeats": rep["concept_or_composition_repeats"],
            "distinct_concepts": rep["distinct_concepts"],
            "votes_won": won,
            "votes_lost": lost,
            "votes_tied": sum(1 for w, _ in vote_rows if w == "tie"),
            "preference": round(won / (won + lost), 3) if won + lost else None,
            "accepted": accepted,
            "acceptance_rate": round(accepted / len(items), 3) if items else None,
            "calls": round(calls, 2),
            "calls_per_piece": round(calls / len(items), 2) if items else None,
            "calls_per_accepted": round(calls / accepted, 2) if accepted else None,
        }  # fmt: skip

    arms = ("baseline", "engine")
    out: dict[str, Any] = {
        "id": str(benchmark_id),
        "name": head[0],
        "categories": head[1],
        "per_arm": head[2],
        "engine_mode": head[3],
        "status": head[4],
        "created_by": head[5],
        "created_at": head[6].isoformat(),
        "votes": len(votes),
        "overall": {a: summarise([p for p in pieces if p["arm"] == a], votes, a) for a in arms},
        "by_category": {},
    }
    for cat in head[1]:
        cv = [v for v in votes if v[1] == cat]
        out["by_category"][cat] = {
            a: summarise([p for p in pieces if p["arm"] == a and p["category"] == cat], cv, a, cat)
            for a in arms
        }
    return out
