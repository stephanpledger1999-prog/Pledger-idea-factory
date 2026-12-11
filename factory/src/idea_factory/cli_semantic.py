"""Command line for semantic similarity (ADR 0024): `embeddings status|calibrate|backfill|
use|duplicates|relate`. Everything runs locally; nothing here calls a paid service."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from idea_factory.cli import EXIT_INCOMPLETE, _business, _conn
from idea_factory.knowledge import semantic as sem
from idea_factory.knowledge.embeddings import (
    DEFAULT_MODEL,
    SEMANTIC_DEFAULT,
    SEMANTIC_MODELS,
    EmbedderUnavailable,
    active_model,
    get_embedder,
    method,
    thresholds_for,
)
from idea_factory.ops.environment import current_environment


def cmd_embeddings(args: argparse.Namespace) -> None:
    env = current_environment()
    model = args.model or SEMANTIC_DEFAULT
    with _conn() as conn:
        business = _business(conn)
        try:
            if args.action == "status":
                _status(conn, env, business)
            elif args.action == "calibrate":
                emb = get_embedder(model)
                cal = sem.calibrate(emb, sem.load_benchmark(args.benchmark))
                _print_calibration(cal)
                if not args.dry_run:
                    sem.save_calibration(conn, env, cal, args.by)
                    print(f"Saved thresholds for {model}.")
            elif args.action == "backfill":
                n = sem.backfill(conn, business, get_embedder(model), limit=args.limit)
                have, total = sem.coverage(conn, business, model)
                print(f"Embedded {n} ideas with {model}; covers {have} of {total} active ideas.")
            elif args.action == "use":
                how = args.method or ("lexical" if model == DEFAULT_MODEL else "semantic")
                sem.set_method(conn, env, business, how, model, args.by)
                print(_describe(conn, env))
            elif args.action.startswith("artwork"):
                _artwork(conn, business, args)
            elif args.action in ("duplicates", "relate"):
                t = thresholds_for(conn, env, model)
                if t is None:
                    print(f"Calibrate {model} first.")
                    sys.exit(EXIT_INCOMPLETE)
                if args.action == "duplicates":
                    rows = sem.duplicate_candidates(conn, business, model, t, limit=args.limit)
                    for r in rows:
                        print(f"{r['similarity']:.3f}  {r['a_title']}  <->  {r['b_title']}")
                    print(f"{len(rows)} candidate pairs (nothing marked; a person decides).")
                else:
                    n = sem.relate(conn, business, model, t, limit=args.limit)
                    print(f"Added {n} relationship edges with {model}.")
        except EmbedderUnavailable as e:
            print(f"Not available here: {e}")
            sys.exit(EXIT_INCOMPLETE)
        except sem.NotReady as e:
            print(f"Not yet: {e}")
            sys.exit(EXIT_INCOMPLETE)


def _artwork(conn: Any, business: Any, args: argparse.Namespace) -> None:
    from uuid import UUID

    from idea_factory.cli import _asset_root
    from idea_factory.knowledge import visual_similarity as vs

    if args.action == "artwork":
        n, problems = vs.embed_missing(conn, business, _asset_root(conn, args.assets),
                                       limit=args.limit)  # fmt: skip
        for p in problems:
            print(f"skipped {p}")
        print(f"Embedded {n} artworks with {vs.IMAGE_MODEL}.")
    elif args.action == "artwork-duplicates":
        rows = vs.duplicates(conn, business, limit=args.limit)
        for r in rows:
            rel = f" ({r['relation']})" if r["relation"] else ""
            print(f"{r['similarity']:.3f}  {r['a']}  {r['b']}{rel}")
        print(f"{len(rows)} pairs look like the same picture (provisional threshold "
              f"{vs.SAME_PICTURE}; nothing marked).")  # fmt: skip
    else:
        if not args.artwork:
            sys.exit("--artwork is required")
        for m in vs.similar(conn, UUID(args.artwork)):
            rel = f" ({m.relation})" if m.relation else ""
            print(f"{m.similarity:.3f}  {m.artwork_id}  {m.title}{rel}")


def _describe(conn: Any, env: str) -> str:
    how = method(conn, env)
    if how == "lexical":
        return f"New ideas are checked by word overlap ({DEFAULT_MODEL})."
    both = f" and by word overlap ({DEFAULT_MODEL})" if how == "both" else ""
    return f"New ideas are checked by meaning ({active_model(conn, env)}){both}."


def _status(conn: Any, env: str, business: Any) -> None:
    print(f"Active model: {active_model(conn, env)} (method: {method(conn, env)})")
    print(_describe(conn, env))
    for name in [DEFAULT_MODEL, *SEMANTIC_MODELS]:
        have, total = sem.coverage(conn, business, name)
        t = thresholds_for(conn, env, name)
        cal = "calibrated" if t and not name.startswith("hashing") else (
            "defaults (lexical)" if t else "not calibrated"
        )  # fmt: skip
        print(f"  {name:<28} covers {have}/{total} active ideas, {cal}")


def _print_calibration(cal: sem.Calibration) -> None:
    print(f"Model {cal.model} on {cal.benchmark} ({cal.pairs} pairs)")
    print("Mean similarity by label: " + json.dumps(cal.mean_by_label))
    print(f"Ranking accuracy (closer pairs score higher): {cal.ranking_accuracy:.0%}")
    if not cal.auto_duplicates:
        print(
            "No threshold separates duplicates from variants with 90% precision: this model "
            "will not mark duplicates by itself; same-concept pairs become variant links and "
            "`embeddings duplicates` candidates for a person."
        )
    for label, cut in (("duplicate", cal.duplicate), ("variant+", cal.variant),
                       ("related+", cal.similar)):  # fmt: skip
        print(
            f"  {label:<10} threshold {cut.threshold:.3f}  precision {cut.precision:.0%}  "
            f"recall {cut.recall:.0%}  F1 {cut.f1:.2f}"
        )


def add_commands(sub: Any) -> None:
    s = sub.add_parser("embeddings", help="semantic similarity: calibrate, backfill, switch")
    s.add_argument(
        "action",
        choices=[
            "status", "calibrate", "backfill", "use", "duplicates", "relate",
            "artwork", "artwork-duplicates", "artwork-similar",
        ],
        help="artwork* actions use the local image model on artwork master files",
    )  # fmt: skip
    s.add_argument("--artwork", help="artwork id (artwork-similar)")
    s.add_argument("--assets", help="asset root (default: the shared setting)")
    s.add_argument("--model", help=f"default {SEMANTIC_DEFAULT}; also {DEFAULT_MODEL}")
    s.add_argument(
        "--method",
        choices=sem.METHODS,
        help="use: lexical (word overlap), semantic (the --model), or both together",
    )
    s.add_argument("--benchmark", help="labelled pairs JSON (default: the built-in one)")
    s.add_argument("--limit", type=int, default=500)
    s.add_argument("--dry-run", action="store_true", help="calibrate without saving")
    s.add_argument("--by", default="command line")
    s.set_defaults(func=cmd_embeddings)
