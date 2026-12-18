"""Creative interpretation commands (ADR 0039): act on a concept board, and set a brand's
creative world."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

from idea_factory import cli as base


def cmd_board_act(args: argparse.Namespace) -> None:
    """Explore, combine or refine concepts on a board (two reasoning calls)."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative.board import board_action
    from idea_factory.ops.environment import current_environment
    from idea_factory.ops.routing import resolve

    concepts = list(dict.fromkeys(args.concept or []))
    if args.action in ("explore", "refine") and len(concepts) != 1:
        sys.exit(f"{args.action} works on exactly one concept")
    if args.action == "combine" and not 2 <= len(concepts) <= 4:
        sys.exit("combine takes two to four concepts")
    if args.action == "refine" and len((args.note or "").strip()) < 3:
        sys.exit("refine needs the feedback in --note")
    env = current_environment()
    conn = base._conn()
    gate = base._launch_reasoning(args, conn, env, route=base.ART_BRIEFS)
    try:
        business = base._business(conn)
        decision = resolve(conn, env, base.ART_BRIEFS, lambda b: gate.check().allowed)
        if decision.target is None:
            print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
            sys.exit(base.EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        fields = {
            "business_id": str(business),
            "board_id": str(UUID(args.board)),
            "action": args.action,
            "concept_ids": [str(UUID(c)) for c in concepts],
            "note": (args.note or "").strip()[:800],
            "count": args.count,
            "by": args.by,
            "backend": decision.target.backend,
            "model": decision.target.model,
            "effort": decision.target.effort,
            "idempotency_key": base.job_prefix() + key,
        }
        with SetWorkflowID(f"{base.job_prefix()}board-{key}"):
            out = DBOS.start_workflow(board_action, fields).get_result()
        if out["status"] != "done":
            print(f"Board: {out['status']} {out.get('error', '')}".strip())
            sys.exit(base.EXIT_INCOMPLETE)
        print(f"Board {args.action}: {len(out['concepts'])} new concept(s) on the board")
        if out.get("reading"):
            r = out["reading"]
            print(f"Understood: {r['intent']}")
            print("Changes: " + "; ".join(r["changes"]))
            if r.get("preserve"):
                print("Kept: " + "; ".join(r["preserve"]))
        for p in out.get("preferences") or []:
            print(f"Remembered ({p['scope']}): {p['statement']}")
    finally:
        DBOS.destroy()
        conn.close()


def cmd_creative_profile(args: argparse.Namespace) -> None:
    """Show or set a brand's creative world (read only for that brand's work)."""
    from idea_factory.generation.creative import psychology as psy
    from idea_factory.knowledge import brand_studio as bs
    from idea_factory.knowledge import interpretation_store as ist

    conn = base._conn()
    try:
        business = base._business(conn)
        if args.brand_id:
            brand = UUID(args.brand_id)
        else:
            found = bs.find_brand_by_name(conn, business, args.brand)
            if found is None:
                sys.exit(f"No brand named {args.brand!r}.")
            brand = found
        if args.file:
            if not args.by:
                sys.exit("say who is saving it: --by NAME")
            try:
                data: Any = json.loads(Path(args.file).read_text(encoding="utf-8"))
                profile = psy.CreativeProfile.model_validate(data)
            except (OSError, ValueError) as exc:
                sys.exit(f"Not saved: {exc}")
            ist.save_brand_profile(conn, business, brand, profile, args.by)
            _audit(conn, args.by, brand)
            print(f"Saved the creative world of {profile.name} ({len(profile.experiences)} "
                  f"experiences, {len(profile.worlds)} sources) for brand {brand}")  # fmt: skip
            return
        current = ist.brand_profile(conn, business, brand)
        if current is None:
            print("This brand has no creative world yet.")
            return
        print(json.dumps(current.model_dump(), indent=2, ensure_ascii=False))
    finally:
        conn.close()


def _audit(conn: Any, by: str, brand: UUID) -> None:
    from psycopg.types.json import Jsonb

    from idea_factory.ops.environment import current_environment

    conn.execute(
        """INSERT INTO audit_log (environment, actor, action, subject, details)
           VALUES (%s, %s, 'brand.creative_profile', %s, %s)""",
        (current_environment(), by, str(brand), Jsonb({"brand_id": str(brand)})),
    )


def add_commands(sub: Any) -> None:
    s = sub.add_parser("board-act", help="explore, combine or refine concepts on a board")
    s.add_argument("--board", required=True)
    s.add_argument("--action", required=True, choices=("explore", "combine", "refine"))
    s.add_argument("--concept", action="append", help="a concept id (repeat for combine)")
    s.add_argument("--note", default="", help="refine: the feedback; combine: optional note")
    s.add_argument("--count", type=int, default=4, choices=range(2, 7))
    s.add_argument("--by", required=True)
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_board_act)

    s = sub.add_parser("creative-profile", help="show or set a brand's creative world")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--brand")
    g.add_argument("--brand-id")
    s.add_argument("--file", help="a JSON creative profile to save")
    s.add_argument("--by", default="")
    s.set_defaults(func=cmd_creative_profile)
