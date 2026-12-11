"""Equipment commands (ADR 0021): browse the registry, research a machine, plan ideas.

Everything a person decides (ownership, verification, rules) is done in the app or with
the person-only commands here; workflows only propose (research) and check (plans).
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from typing import Any
from uuid import UUID

from idea_factory import cli as base
from idea_factory.ops.environment import current_environment


def cmd_equipment(args: argparse.Namespace) -> None:
    """Print the taxonomy, the machine library and My Equipment."""
    from idea_factory.knowledge import equipment as eq
    from idea_factory.knowledge import taxonomy as taxo

    with base._conn() as conn:
        business = base._business(conn)
        taxo.ensure_seed(conn, business)
        reg = eq.load(conn, business)
        if args.what == "taxonomy":
            root = reg.tax.by_slug[eq.ROOT]
            for cid in reg.tax.children.get(root.id, []):
                cat = reg.tax.by_id[cid]
                types = [reg.tax.by_id[t].name for t in reg.tax.children.get(cid, [])]
                print(f"{cat.name} ({cat.slug}): {', '.join(types)}")
        elif args.what == "library":
            for m in sorted(reg.models.values(), key=lambda m: m.name):
                print(f"{m.id}  {m.name}  [{m.type_slug}]  {m.status}  {reg.ownership(m.id)}")
        else:
            for h in reg.holdings:
                print(f"{h.id}  {h.label}  {h.capability_class}  verified={h.verified}")
            if not reg.holdings:
                print("My Equipment is empty: nothing is recorded as owned, planned or outsourced.")


def cmd_research_equipment(args: argparse.Namespace) -> None:
    """Research a machine (AI-generated, every field unverified) into a proposed model."""
    from dbos import DBOS, SetWorkflowID
    from psycopg.types.json import Jsonb

    from idea_factory.cli_creative import _runtime
    from idea_factory.generation import equipment_gen as eg
    from idea_factory.knowledge import equipment as eq
    from idea_factory.knowledge import taxonomy as taxo

    env = current_environment()
    conn = base._conn()
    rt = _runtime(args, conn, env, False, model=args.model, effort=args.effort)
    try:
        # A fresh database may not have the taxonomy yet; research files proposals under it.
        taxo.ensure_seed(conn, rt.business)
        if args.id:
            row = conn.execute(
                "SELECT id, query FROM equipment_research WHERE id = %s AND business_id = %s",
                (UUID(args.id), rt.business),
            ).fetchone()
            if row is None:
                sys.exit("no such research request")
            rid, query = UUID(str(row[0])), str(row[1])
        elif args.query:
            query = args.query
            made = conn.execute(
                """INSERT INTO equipment_research (business_id, query, requested_by)
                   VALUES (%s, %s, %s) RETURNING id""",
                (rt.business, query, args.by),
            ).fetchone()
            assert made is not None  # noqa: S101
            rid = UUID(str(made[0]))
        else:
            sys.exit("give --id or --query")
        conn.execute(
            "UPDATE equipment_research SET status = 'running' WHERE id = %s",
            (rid,),
        )
        reg = eq.load(conn, rt.business)
        key = base.job_prefix() + uuid.uuid4().hex
        with SetWorkflowID(f"{base.job_prefix()}research-{key.removeprefix(base.job_prefix())}"):
            out = DBOS.start_workflow(
                eg.research_equipment,
                {
                    "environment": env,
                    "backend": rt.reasoning.backend,
                    "model": rt.reasoning.model,
                    "effort": rt.reasoning.effort,
                    "category": "subscription_usage",
                    "idempotency_key": key,
                    "prompt": eg.research_prompt(reg, query),
                },
            ).get_result()
        if out.get("status") != "succeeded":
            conn.execute(
                """UPDATE equipment_research SET status = 'failed', finished_at = now(),
                       result = %s WHERE id = %s""",
                (Jsonb({"error": str(out.get("detail") or out.get("status"))}), rid),
            )
            print(json.dumps({"research_id": str(rid), "status": out.get("status")}))
            sys.exit(base.EXIT_INCOMPLETE)
        mid = eg.store_research(
            conn, rt.business, reg, rid, out.get("structured"), out.get("operation_id")
        )
        print(json.dumps({"research_id": str(rid), "model_id": str(mid) if mid else None}))
        if mid is None:
            sys.exit(base.EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def _ideas_to_plan(conn: Any, business: UUID, args: argparse.Namespace) -> list[UUID]:
    if args.idea:
        return [UUID(i) for i in args.idea]
    rows = conn.execute(
        """SELECT i.id FROM idea i WHERE i.business_id = %s AND i.status = 'active'
             AND NOT EXISTS (SELECT 1 FROM manufacturing_plan p WHERE p.idea_id = i.id)
           ORDER BY i.created_at DESC LIMIT %s""",
        (business, args.limit),
    ).fetchall()
    return [UUID(str(r[0])) for r in rows]


def cmd_plan_ideas(args: argparse.Namespace) -> None:
    """Draft manufacturing plans for existing ideas and check them against the registry.

    Plans are advisory: nothing is held or quarantined here (a run does that for its own
    outputs); each plan's deterministic check status is stored with it."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.cli_creative import _runtime
    from idea_factory.generation import equipment_gen as eg
    from idea_factory.generation import runs

    env = current_environment()
    conn = base._conn()
    rt = _runtime(args, conn, env, False, model=args.model, effort=args.effort)
    try:
        sel = eg.EquipmentSelection.model_validate(json.loads(args.selection or "{}"))
        cfg = runs.GenerationConfig(equipment=sel)
        tax, _rules, eff = runs.resolve_config(conn, rt.business, cfg)
        reg, ctx = runs.equipment_context(conn, rt.business, tax, eff, cfg)
        if ctx.blocked:
            print(json.dumps({"status": "blocked", "conflicts": ctx.conflicts}))
            sys.exit(base.EXIT_INCOMPLETE)
        ids = _ideas_to_plan(conn, rt.business, args)
        counts: dict[str, int] = {}
        from idea_factory.knowledge import equipment as eq

        for start in range(0, len(ids), 6):
            chunk = ids[start : start + 6]
            rows = conn.execute(
                """SELECT i.id, v.title, concat_ws(' ', v.title, v.summary,
                          (v.body - 'offer')::text), v.body->'offer'
                   FROM idea i JOIN idea_version v ON v.idea_id = i.id
                     AND v.version = i.current_version WHERE i.id = ANY(%s)""",
                (chunk,),
            ).fetchall()
            items = [
                {"ref": n, "idea_id": r[0], "title": r[1], "text": r[2], "offer": r[3]}
                for n, r in enumerate(rows)
            ]
            key = base.job_prefix() + uuid.uuid4().hex
            with SetWorkflowID(f"{base.job_prefix()}plan-{key.removeprefix(base.job_prefix())}"):
                out = DBOS.start_workflow(
                    eg.draft_plans,
                    {
                        "environment": env,
                        "backend": rt.reasoning.backend,
                        "model": rt.reasoning.model,
                        "effort": rt.reasoning.effort,
                        "category": "subscription_usage",
                        "idempotency_key": key,
                        "prompt": eg.plan_prompt(reg, ctx, ctx.units, items),
                    },
                ).get_result()
            if out.get("status") != "succeeded":
                print(json.dumps({"status": out.get("status"), "planned": counts}))
                sys.exit(base.EXIT_INCOMPLETE)
            parsed = eg.parse_plans(out.get("structured"))
            op = out.get("operation_id")
            for it in items:
                p = parsed.get(it["ref"])
                if p is None:
                    counts["no_plan"] = counts.get("no_plan", 0) + 1
                    continue
                # Every machine the offer names is checked too (same as in a run).
                p = eg.with_offer_equipment(reg, p, it.get("offer"))
                check = eq.check_plan(reg, ctx, p)
                eq.store_plan(
                    conn, rt.business, reg, idea_id=it["idea_id"], plan=p, check=check,
                    strategy=ctx.strategy, run_id=None, by=args.by,
                    operation_id=UUID(str(op)) if op else None,
                )  # fmt: skip
                counts[check["status"]] = counts.get(check["status"], 0) + 1
        print(json.dumps({"status": "done", "ideas": len(ids), "planned": counts}))
    finally:
        DBOS.destroy()
        conn.close()


def add_commands(sub: Any, image_args: Any) -> None:
    s = sub.add_parser("equipment", help="show the equipment taxonomy, library or My Equipment")
    s.add_argument("what", choices=["taxonomy", "library", "mine"], nargs="?", default="library")
    s.set_defaults(func=cmd_equipment)

    s = sub.add_parser("research-equipment", help="research a machine (proposed, unverified)")
    s.add_argument("--id", help="a research request recorded by the app")
    s.add_argument("--query", help="what to research, e.g. 'xTool S1 40W'")
    s.add_argument("--by", default="command line")
    s.add_argument("--model")
    s.add_argument("--effort")
    image_args(s)
    s.set_defaults(func=cmd_research_equipment)

    s = sub.add_parser("plan-ideas", help="draft and check manufacturing plans for ideas")
    s.add_argument("--idea", action="append", help="idea ids (default: unplanned ideas)")
    s.add_argument("--limit", type=int, default=12)
    s.add_argument("--selection", help="Equipment Selection JSON (default: unrestricted)")
    s.add_argument("--by", default="command line")
    s.add_argument("--model")
    s.add_argument("--effort")
    image_args(s)
    s.set_defaults(func=cmd_plan_ideas)
