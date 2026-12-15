"""Rubric calibration (ADR 0038): compare the image critic's 100-point scores with the
person's own ratings and, when asked, move the pass mark to where their taste sits."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from idea_factory import cli as base

# A 1..5 star rating on the rubric's 0..100 scale.
STARS = {5: 92, 4: 82, 3: 65, 2: 45, 1: 30}


def pairs(conn: Any, business: Any, actor: str | None = None) -> list[dict[str, Any]]:
    """Each rated artwork with a rubric score: its latest score and the person's latest
    star rating. Without an actor, favourites count as 5 and rejected pieces as 1 when no
    one rated them; with one, only that person's own ratings count."""
    rows = conn.execute(
        """WITH score AS (
               SELECT DISTINCT ON (artwork_id) artwork_id, (scores->>'score')::int AS score
               FROM artwork_evaluation
               WHERE business_id = %(b)s AND kind = 'visual_quality'
                 AND scores ? 'score' AND jsonb_typeof(scores->'score') = 'number'
               ORDER BY artwork_id, created_at DESC
           ), rating AS (
               SELECT DISTINCT ON (artwork_id) artwork_id, rating
               FROM artwork_feedback
               WHERE business_id = %(b)s AND rating IS NOT NULL
                 AND (%(a)s::text IS NULL OR actor = %(a)s)
               ORDER BY artwork_id, created_at DESC
           )
           SELECT w.id, w.title, s.score,
                  COALESCE(r.rating, CASE WHEN %(a)s::text IS NOT NULL THEN NULL
                                          WHEN w.status = 'favorite' THEN 5
                                          WHEN w.status = 'rejected' THEN 1 END)
           FROM score s JOIN artwork w ON w.id = s.artwork_id
           LEFT JOIN rating r ON r.artwork_id = s.artwork_id
           WHERE w.business_id = %(b)s""",
        {"b": business, "a": actor},
    ).fetchall()
    return [
        {"artwork_id": str(r[0]), "title": r[1], "score": r[2], "stars": r[3]}
        for r in rows
        if r[3] is not None
    ]


def cmd_rubric_calibrate(args: argparse.Namespace) -> None:
    from idea_factory.generation.creative import rubric as rb
    from idea_factory.generation.creative import settings as cset

    conn = base._conn()
    try:
        business = base._business(conn)
        got = pairs(conn, business, args.actor)
        current = cset.rubric_target(conn)
        result = rb.calibrate(
            [(p["score"], STARS[int(p["stars"])]) for p in got],
            current=current or rb.DEFAULT_TARGET,
        )
        for p in sorted(got, key=lambda p: -p["score"]):
            print(f"{p['score']:>3}/100  {p['stars']} stars  {p['title']}")
        print(
            f"{result['pairs']} rated pieces with a score; target now "
            f"{current or rb.DEFAULT_TARGET}"
            + (f"; mean gap {result['mean_offset']:+}" if "mean_offset" in result else "")
            + (
                f"; correlation {result['correlation']}"
                if result.get("correlation") is not None
                else ""
            )
        )
        suggested = result.get("suggested")
        if suggested is None:
            print("Not enough rated, scored pieces to suggest a target (6 or more needed).")
            return
        print(f"Suggested statement-art target: {suggested}")
        if args.apply:
            if not args.by:
                sys.exit("--apply needs --by NAME")
            cset.set_rubric_target(
                conn, suggested, args.by, {"pairs": result["pairs"], "from": "calibration"}
            )
            conn.commit()
            print(f"Target set to {suggested}.")
    finally:
        conn.close()


def add_commands(sub: Any) -> None:
    s = sub.add_parser(
        "rubric-calibrate", help="compare image scores with ratings and suggest a target"
    )
    s.add_argument("--actor", help="only this person's ratings")
    s.add_argument("--apply", action="store_true", help="save the suggested target")
    s.add_argument("--by", help="who is changing the target (with --apply)")
    s.set_defaults(func=cmd_rubric_calibrate)
