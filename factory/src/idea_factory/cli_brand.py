"""Brand Studio commands (ADR 0037): import a brand's own design folder."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from idea_factory import cli as base


def cmd_brand_import(args: argparse.Namespace) -> None:
    """Import a folder with references.json into a brand. Safe to repeat."""
    from idea_factory.knowledge import brand_import as bi
    from idea_factory.knowledge import brand_studio as bs

    conn = base._conn()
    business = base._business(conn)
    root = base._asset_root(conn, args.assets)
    try:
        explicit = bi.parse_map(args.map or [])
    except bi.ImportError_ as e:
        sys.exit(str(e))
    if args.brand_id:
        brand = UUID(args.brand_id)
    else:
        found = bs.find_brand_by_name(conn, business, args.brand)
        if found is None:
            sys.exit(f"No brand named {args.brand!r}. Make it in the Brand Studio first.")
        brand = found
    if args.check:
        try:
            files = bi.check_folder(Path(args.folder), explicit)
        except bi.ImportError_ as e:
            sys.exit(f"Not importing: {e}")
        for f in files:
            t = f.target
            what = "skip" if t.skip else f"asset={t.asset_role} memory={t.memory_role}"
            print(f"ok  {f.rel}  {f.size[0]}x{f.size[1]}  {f.sha256[:12]}  {f.role}: {what}")
        return
    try:
        report = bi.import_folder(
            conn,
            business,
            root,
            brand,
            Path(args.folder),
            by=args.by,
            owned=args.owned,
            explicit=explicit,
        )
    except (bi.ImportError_, bs.BrandError) as e:
        sys.exit(f"Not importing: {e}")
    base_audit(conn, args.by, brand, report)
    print(
        f"brand {brand}  workspace {report.workspace_id}  "
        f"{report.new_artworks} new of {len(report.files)} files"
    )
    for entry in report.files:
        print(json.dumps(entry))


def base_audit(conn: Any, by: str, brand: UUID, report: Any) -> None:
    from psycopg.types.json import Jsonb

    from idea_factory.ops.environment import current_environment

    conn.execute(
        """INSERT INTO audit_log (environment, actor, action, subject, details)
           VALUES (%s, %s, 'brand.import', %s, %s)""",
        (
            current_environment(),
            by,
            str(brand),
            Jsonb({"brand_id": str(brand), "files": report.files}),
        ),
    )


def cmd_brand_section(args: argparse.Namespace) -> None:
    """Rewrite one identity section with the reasoning backend: stored as an AI draft
    version for the person to choose; a locked section is refused."""
    import uuid

    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.brand_writing import brand_section_writing, build_prompt
    from idea_factory.knowledge import brand_studio as bs
    from idea_factory.ops.environment import current_environment
    from idea_factory.ops.routing import resolve

    env = current_environment()
    conn = base._conn()
    gate = base._launch_reasoning(args, conn, env, route="brand_writing")
    try:
        business = base._business(conn)
        brand = UUID(args.brand_id)
        try:
            prompt = build_prompt(conn, business, brand, args.section, args.instruction or "")
        except (LookupError, bs.BrandError) as exc:
            sys.exit(f"Not writing: {exc}")
        decision = resolve(conn, env, "brand_writing", lambda b: gate.check().allowed)
        if decision.target is None:
            print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
            sys.exit(base.EXIT_INCOMPLETE)
        key = uuid.uuid4().hex
        req = {
            "business_id": str(business),
            "environment": env,
            "backend": decision.target.backend,
            "model": decision.target.model,
            "effort": decision.target.effort,
            "category": "subscription_usage",
            "idempotency_key": base.job_prefix() + key,
            "brand_id": str(brand),
            "section": args.section,
            "prompt": prompt,
            "by": args.by,
        }
        with SetWorkflowID(f"{base.job_prefix()}brand-section-{key}"):
            out = DBOS.start_workflow(brand_section_writing, req).get_result()
        if out["status"] != "written":
            print(f"Section: {out['status']}")
            sys.exit(base.EXIT_INCOMPLETE)
        print(f"Wrote an AI draft of {args.section}: version {out['version']} (not current yet)")
    finally:
        DBOS.destroy()
        conn.close()


def add_commands(sub: Any, image_args: Any) -> None:
    s = sub.add_parser("brand-section", help="AI draft of one brand identity section")
    s.add_argument("--brand-id", required=True)
    s.add_argument("--section", required=True)
    s.add_argument("--instruction", default="")
    s.add_argument("--by", required=True)
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--log-dir", default="slice-logs")
    s.set_defaults(func=cmd_brand_section)

    s = sub.add_parser(
        "brand-import", help="import a brand's design folder (references.json); safe to repeat"
    )
    s.add_argument("folder", help="the folder holding references.json")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--brand", help="brand name (as shown in the Brand Studio)")
    g.add_argument("--brand-id")
    s.add_argument(
        "--map",
        action="append",
        help="role=asset:<asset role>,memory:<memory role>,preserve:<text>, or role=skip",
    )
    s.add_argument("--owned", action="store_true", help="the person states they own the art")
    s.add_argument("--check", action="store_true", help="only check the folder")
    s.add_argument("--assets")
    s.add_argument("--by", required=True)
    s.set_defaults(func=cmd_brand_import)
