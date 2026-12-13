"""Artwork DNA commands (ADR 0035): analyse images, build project/brand DNA."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from typing import Any
from uuid import UUID

from idea_factory import cli as base
from idea_factory.ops.environment import current_environment
from idea_factory.ops.routing import resolve

MAX_BATCH = 24  # pieces per analyze-dna command (one image-reading call each)


def _targets(conn: Any, business: UUID, args: argparse.Namespace) -> list[tuple[str, UUID]]:
    from idea_factory.knowledge import dna_store as ds

    out: list[tuple[str, UUID]] = [("artwork", UUID(a)) for a in args.artwork_ids]
    if args.asset:
        out += [("asset", UUID(a)) for a in args.asset]
    if args.run:
        out += [("artwork", a) for a in ds.run_artworks(conn, business, UUID(args.run))]
    if args.project:
        out += [("artwork", a) for a in ds.project_artwork_ids(conn, business, UUID(args.project))]
    if args.brand:
        out += [("artwork", a) for a in ds.brand_artwork_ids(conn, business, UUID(args.brand))]
    if args.missing:
        rows = conn.execute(
            """SELECT w.id FROM artwork w WHERE w.business_id = %s
               AND w.status NOT IN ('quarantined', 'rejected')
               AND NOT EXISTS (SELECT 1 FROM artwork_dna d WHERE d.artwork_id = w.id)
               ORDER BY (w.status = 'favorite') DESC, w.created_at DESC LIMIT %s""",
            (business, args.missing),
        ).fetchall()
        out += [("artwork", UUID(str(r[0]))) for r in rows]
    seen: set[UUID] = set()
    uniq = []
    for kind, i in out:
        if i not in seen:
            seen.add(i)
            uniq.append((kind, i))
    if not args.again:
        done = {
            UUID(str(r[0]))
            for r in conn.execute(
                "SELECT DISTINCT coalesce(artwork_id, asset_id) FROM artwork_dna "
                "WHERE business_id = %s AND coalesce(artwork_id, asset_id) = ANY(%s)",
                (business, [i for _, i in uniq]),
            ).fetchall()
        }
        skipped = [i for _, i in uniq if i in done]
        if skipped:
            print(f"{len(skipped)} already analysed (use --again to analyse them again)")
        uniq = [(k, i) for k, i in uniq if i not in done]
    return uniq[: args.limit]


def cmd_analyze_dna(args: argparse.Namespace) -> None:
    """Analyse the DNA of artworks (or uploaded references): one image-reading call by
    the art critic per image, plus measurements of the pixels."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.creative import settings as cset
    from idea_factory.generation.creative.dna_analysis import artwork_dna, inputs

    env = current_environment()
    conn = base._conn()
    business = base._business(conn)
    targets = _targets(conn, business, args)
    if not targets:
        print("Nothing to analyse.")
        conn.close()
        return
    critic, critic_model = cset.critic(conn, env)
    claude = critic == cset.CLAUDE_CRITIC
    gate = (
        base._launch_reasoning(args, conn, env, route=base.ART_BRIEFS)
        if claude
        else base._launch_images(args, conn, env, route=base.ART_RENDER)
    )
    asset_root = base._asset_root(conn, args.assets)
    done = 0
    failed = 0
    try:
        for kind, tid in targets:
            route = resolve(
                conn,
                env,
                base.ART_BRIEFS if claude else base.ART_RENDER,
                lambda b: gate.check().allowed,
            )
            if route.target is None:
                print(f"Waiting: {route.reason} ({'; '.join(route.skipped)})")
                sys.exit(base.EXIT_INCOMPLETE)
            try:
                got = inputs(
                    conn,
                    business,
                    asset_root,
                    artwork_id=tid if kind == "artwork" else None,
                    asset_id=tid if kind == "asset" else None,
                )
            except LookupError as exc:
                print(f"{tid}: skipped ({exc})")
                failed += 1
                continue
            key = uuid.uuid4().hex
            req = {
                "business_id": str(business),
                "environment": env,
                "backend": critic if claude else route.target.backend,
                "category": "subscription_usage",
                "idempotency_key": base.job_prefix() + key,
                "image": got["image"],
                "prompt": got["prompt"],
                "by": args.by,
                "measured": json.loads(json.dumps(got["measured"])),
                "brief_text": got["brief_text"],
                "artwork_id": str(tid) if kind == "artwork" else None,
                "asset_id": str(tid) if kind == "asset" else None,
                "generation_id": got["generation_id"],
                "model": (critic_model or route.target.model) if claude else None,
                "effort": route.target.effort if claude else None,
            }
            with SetWorkflowID(f"{base.job_prefix()}dna-{key}"):
                result = DBOS.start_workflow(artwork_dna, req).get_result()
            if result.get("status") != "analyzed":
                detail = f" ({result['detail']})" if result.get("detail") else ""
                print(f"{tid}: {result.get('status')}{detail}")
                failed += 1
                continue
            done += 1
            line = f"{tid}: {', '.join(result.get('top') or [])}"
            cmp = result.get("comparison")
            if cmp:
                line += f" | vs requested: {cmp['followed']} followed, {cmp['deviated']} deviated"
            print(line)
        print(f"Artwork DNA: {done} analysed, {failed} not.")
        if failed:
            sys.exit(base.EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_dna_aggregate(args: argparse.Namespace) -> None:
    """Project or brand DNA from its analysed artwork (no model call)."""
    from idea_factory.knowledge.dna_aggregate import build

    with base._conn() as conn:
        business = base._business(conn)
        out = build(
            conn,
            business,
            project_id=UUID(args.project) if args.project else None,
            brand_id=UUID(args.brand) if args.brand else None,
            by=args.by,
            signature=args.signature,
        )
        conn.commit()
        agg = out["aggregate"]
        print(f"{agg['pieces']} analysed pieces; profile {out['profile_id']}")
        for s in agg.get("signature", [])[:10]:
            print(f"  signature: {s['label']} ({s['category']}, {s['pieces']} pieces)")


def add_commands(sub: Any, image_args: Any) -> None:
    s = sub.add_parser("analyze-dna", help="analyse the Artwork DNA of images (one call each)")
    s.add_argument("artwork_ids", nargs="*")
    s.add_argument("--asset", action="append", help="an uploaded reference asset id")
    s.add_argument("--run", help="every artwork a generation run made")
    s.add_argument("--project", help="every artwork in a project")
    s.add_argument("--brand", help="every artwork of a brand")
    s.add_argument("--missing", type=int, default=0, help="up to N artworks never analysed")
    s.add_argument("--again", action="store_true", help="analyse already-analysed images too")
    s.add_argument("--limit", type=int, default=MAX_BATCH)
    s.add_argument("--by", default="cli")
    image_args(s)
    s.set_defaults(func=cmd_analyze_dna)

    s = sub.add_parser("dna-aggregate", help="project or brand DNA from its analysed artwork")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--project")
    g.add_argument("--brand")
    s.add_argument("--signature", action="store_true", help="make it the signature identity")
    s.add_argument("--by", default="cli")
    s.set_defaults(func=cmd_dna_aggregate)
