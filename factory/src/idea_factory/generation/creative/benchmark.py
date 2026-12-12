"""Benchmark: two creative pipelines on identical briefs and the same number of images,
category by category.

ADR 0030 compared the old art prompts (baseline "legacy") with the Creative Intelligence
Engine over seven categories. ADR 0032 compares that engine (baseline "engine_v1") with the
artistic-intelligence pipeline (engine "v2") over twelve categories, each with one concrete
brief that both arms receive word for word, in the same mode and quality mode.

Both arms are judged the same way: one judge reviews every piece (for v2 benchmarks the
observation-based critique by the configured critic; the engine's own critiques count only
when they came from that judge), the same measured production checks, the same repetition
measure, and blind pairwise votes by people, which decide. More calls are never assumed to
be better: calls per piece and per accepted piece are reported next to everything else. No
average quality score is computed for v2 benchmarks: the critique reports what it found,
counted.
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


# ADR 0030's seven categories (benchmarks whose baseline is the legacy prompts).
CATEGORIES_V1: dict[str, Category] = {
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

# ADR 0032's twelve categories: one brief each, the same mode for both arms.
CATEGORIES: dict[str, Category] = {
    c.key: c
    for c in (
        Category("gym_apparel", "Gym and fitness apparel", "Back print for an oversized tee "
                 "about the grind of early-morning training.", "gym_apparel", "gym_apparel"),
        Category("original_anime", "Anime-inspired original artwork", "Original anime "
                 "character art for a poster: a quiet moment before a rival match.",
                 "original_anime", "original_anime"),
        Category("streetwear", "Streetwear", "Graphic for a heavyweight tee about city "
                 "nights; no brand references.", "apparel_graphic", "apparel_graphic"),
        Category("gothic", "Gothic artwork", "Long-sleeve artwork: memento mori with "
                 "tenderness, not horror.", "speculative", "speculative"),
        Category("luxury", "Luxury branding", "Monogram and mark for a quiet-luxury leather "
                 "goods line.", "graphic_design", "graphic_design"),
        Category("minimalist", "Minimalist graphics", "Small chest graphic: one idea in one "
                 "shape.", "apparel_graphic", "apparel_graphic"),
        Category("typography", "Typography-driven design", "Tee where the words are the "
                 "artwork, on the theme of patience.", "typography", "typography"),
        Category("religious_symbolic", "Religious and symbolic artwork", "Psalm 23 for wall "
                 "art and a tee, symbolic rather than literal.", "faith", "faith"),
        Category("humor_slang", "Humorous and slang-based design", "Tee that uses lifter "
                 "slang (PR, deload, one more rep) so insiders laugh.", "gym_apparel",
                 "gym_apparel"),
        Category("traditional_illustration", "Traditional illustration", "Pen-and-ink "
                 "illustration of a working harbour for a framed print.", "fine_art",
                 "fine_art"),
        Category("experimental", "Experimental artwork", "A piece about memory that breaks "
                 "one composition rule on purpose.", "abstract_surreal", "abstract_surreal"),
        Category("engraving", "Engraving-oriented graphics", "One-tone laser engraving for a "
                 "walnut cutting board: a mountain cabin.", "engraving", "engraving"),
    )
}  # fmt: skip


def categories_for(baseline: str) -> dict[str, Category]:
    return CATEGORIES_V1 if baseline == "legacy" else CATEGORIES


def category(key: str, baseline: str = "engine_v1") -> Category | None:
    return categories_for(baseline).get(key) or CATEGORIES.get(key) or CATEGORIES_V1.get(key)


CRITERIA = ("originality", "aesthetic", "composition", "emotional_impact", "typography",
            "brief_compliance", "artifacts")  # fmt: skip


def _avg(xs: list[float]) -> float | None:
    return round(mean(xs), 2) if xs else None


def report(conn: psycopg.Connection, benchmark_id: UUID, compare: Any) -> dict[str, Any]:
    """Every metric per arm, overall and per category."""
    from idea_factory.knowledge.diversity import legacy_fingerprint, repetition_report

    head = conn.execute(
        """SELECT name, categories, per_arm, engine_mode, status, created_by, created_at,
                  baseline, engine_version, judge
           FROM creative_benchmark WHERE id = %s""",
        (benchmark_id,),
    ).fetchone()
    if head is None:
        raise LookupError("no such benchmark")
    v2 = head[8] == "v2"
    # v2: only the judge's critique counts (the same reviewer for both arms).
    judge = str(head[9] or "") if v2 else ""
    rows = conn.execute(
        """SELECT i.category, i.arm, i.artwork_id, i.calls, w.title, w.brief, w.status,
                  (SELECT e.scores FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'visual_quality' AND (%s = '' OR e.evaluator = %s)
                     ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  (SELECT e.overall FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'visual_quality' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  (SELECT e.scores FROM artwork_evaluation e WHERE e.artwork_id = w.id
                     AND e.kind = 'technical' ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  EXISTS (SELECT 1 FROM artwork_feedback f WHERE f.artwork_id = w.id
                          AND f.rating >= 4),
                  w.master_asset_id
           FROM creative_benchmark_item i JOIN artwork w ON w.id = i.artwork_id
           WHERE i.benchmark_id = %s ORDER BY i.created_at, w.created_at""",
        (judge, judge, benchmark_id),
    ).fetchall()
    fixes = _refinements(conn, benchmark_id, judge) if v2 else {}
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
            "review": r[7],
            "overall": float(r[8]) if r[8] is not None and not v2 else None,
            "technical": r[9],
            "asset": str(r[11]) if r[11] else None,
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
        crit = (
            {}
            if v2
            else {
                k: _avg([float(p["review"]["scores"][k]) for p in reviewed
                         if (p["review"].get("scores") or {}).get(k) is not None])
                for k in CRITERIA
            }
        )  # fmt: skip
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
            **({"critique": critique_summary([p["review"] for p in reviewed]),
                "refinements": refinement_summary(
                    [f for p in items for f in fixes.get(p["id"], [])])}
               if v2 else {}),
        }  # fmt: skip

    arms = ("baseline", "engine")
    out: dict[str, Any] = {
        "id": str(benchmark_id),
        "baseline": head[7],
        "engine_version": head[8],
        "judge": head[9],
        "arm_labels": arm_labels(head[7], head[8]),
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
    if v2:
        from idea_factory.generation.creative.critic import LABELS

        out["dimension_labels"] = dict(LABELS)
    out["category_info"] = {
        cat: {"label": c.label, "brief": c.direction}
        for cat in head[1]
        if (c := category(cat, head[7])) is not None
    }
    # The evidence: every piece by category and arm, with what its critique found.
    out["pieces"] = [
        {
            "category": p["category"], "arm": p["arm"], "id": p["id"], "title": p["title"],
            "asset": p["asset"],
            "summary": (p["review"] or {}).get("summary", ""),
            "counts": (p["review"] or {}).get("counts") if v2 else None,
            "overall": p["overall"],
        }
        for p in pieces
    ]  # fmt: skip
    for cat in head[1]:
        cv = [v for v in votes if v[1] == cat]
        out["by_category"][cat] = {
            a: summarise([p for p in pieces if p["arm"] == a and p["category"] == cat], cv, a, cat)
            for a in arms
        }
    return out


def arm_labels(baseline: str, engine_version: str) -> dict[str, str]:
    return {
        "baseline": "Old prompts" if baseline == "legacy" else "Current engine (v1)",
        "engine": "Creative engine (v1)" if engine_version == "v1" else "Artistic pipeline (v2)",
    }


def critique_summary(reviews: list[dict[str, Any]]) -> dict[str, Any]:
    """What the observation-based critiques found, counted per piece (never a score)."""
    from idea_factory.generation.creative.critic import DIMENSIONS

    found = [r for r in reviews if r.get("version") == "critique-v2" or "findings" in r]
    n = len(found)

    def per_piece(key: str) -> float | None:
        return round(sum((r.get("counts") or {}).get(key, 0) for r in found) / n, 2) if n else None

    dims: dict[str, dict[str, int]] = {
        d: {"strong": 0, "works": 0, "mixed": 0, "weak": 0, "not_applicable": 0} for d in DIMENSIONS
    }
    for r in found:
        for f in r.get("findings") or []:
            if f.get("dimension") in dims and f.get("assessment") in dims[f["dimension"]]:
                dims[f["dimension"]][f["assessment"]] += 1
    with_text = [r for r in found if r.get("spelling_ok") is not None]
    return {
        "pieces": n,
        "strong_per_piece": per_piece("strong"),
        "weak_per_piece": per_piece("weak"),
        "major_defects_per_piece": per_piece("major_defects"),
        "ai_habits_per_piece": per_piece("ai_habits"),
        "misspelled": sum(1 for r in with_text if r["spelling_ok"] is False),
        "with_text": len(with_text),
        # ADR 0033: pieces whose critique says they miss their art direction settings
        # (only pieces made with settings are compared with any).
        "off_direction": sum(1 for r in found if (r.get("counts") or {}).get("off_direction")),
        "with_direction": sum(1 for r in found if r.get("direction_check")),
        "intentional_breaks": sum(len(r.get("intentional_breaks") or []) for r in found),
        "dimensions": dims,
    }


def _refinements(
    conn: psycopg.Connection, benchmark_id: UUID, judge: str
) -> dict[str, list[dict[str, Any]]]:
    """Automatic fixes made for each benchmark piece (the piece is the original or the
    revision kept in its place): what was fixed, whether pixels outside a region fix
    stayed the same, and whether the judge's critique of the revision says it worked."""
    rows = conn.execute(
        """WITH items AS (
               SELECT i.artwork_id AS item, coalesce(
                   CASE WHEN w.relation_to_parent = 'revision' THEN w.parent_artwork_id END,
                   w.id) AS original
               FROM creative_benchmark_item i JOIN artwork w ON w.id = i.artwork_id
               WHERE i.benchmark_id = %s)
           SELECT items.item, r.id, r.brief->'refinement',
                  (SELECT e.scores->'fix_check' FROM artwork_evaluation e
                   WHERE e.artwork_id = r.id AND e.kind = 'visual_quality'
                     AND (%s = '' OR e.evaluator = %s)
                   ORDER BY e.created_at DESC, e.id DESC LIMIT 1),
                  r.id = items.item
           FROM items JOIN artwork r ON r.parent_artwork_id = items.original
                                    AND r.relation_to_parent = 'revision'""",
        (benchmark_id, judge, judge),
    ).fetchall()
    out: dict[str, list[dict[str, Any]]] = {}
    for item, rid, ref, check, kept in rows:
        ref = ref or {}
        region = ref.get("region") or {}
        out.setdefault(str(item), []).append(
            {
                "id": str(rid),
                "scope": ref.get("scope"),
                "outside_unchanged": (region.get("checks") or {}).get("outside_unchanged"),
                "resolved": (check or {}).get("resolved"),
                "regressions": len((check or {}).get("regressions") or []),
                "kept": bool(kept),
            }
        )
    return out


def refinement_summary(fixes: list[dict[str, Any]]) -> dict[str, Any]:
    region = [f for f in fixes if f["outside_unchanged"] is not None]
    checked = [f for f in fixes if f["resolved"] is not None]
    return {
        "made": len(fixes),
        "kept": sum(1 for f in fixes if f["kept"]),
        "region_fixes": len(region),
        "outside_unchanged_rate": round(
            sum(1 for f in region if f["outside_unchanged"]) / len(region), 3
        )
        if region
        else None,
        "resolved_rate": round(sum(1 for f in checked if f["resolved"]) / len(checked), 3)
        if checked
        else None,
        "with_regressions": sum(1 for f in fixes if f["regressions"]),
    }
