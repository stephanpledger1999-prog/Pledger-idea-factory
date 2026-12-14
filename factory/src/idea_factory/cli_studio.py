"""Creative Studio commands (ADR 0025): run a pass the app recorded, make a layout mockup."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from idea_factory import cli as base
from idea_factory.ops.environment import current_environment
from idea_factory.ops.routing import resolve

STUDIO_RENDER = "studio_render"


def _finish_pass(conn: Any, pass_id: UUID, status: str, result: dict[str, Any]) -> None:
    conn.execute(
        """UPDATE studio_pass SET status = %s, result = %s, finished_at = now()
           WHERE id = %s""",
        (status, Jsonb(json.loads(json.dumps(result, default=str))), pass_id),
    )
    conn.commit()


def cmd_studio_pass(args: argparse.Namespace) -> None:
    """Run a recorded Studio pass: one image call per output, each a new version."""
    from dbos import DBOS, SetWorkflowID

    from idea_factory.generation.studio import studio_render
    from idea_factory.knowledge import studio_db

    env = current_environment()
    conn = base._conn()
    pass_id = UUID(args.pass_id)
    gate = base._launch_images(args, conn, env, route=STUDIO_RENDER)
    try:
        try:
            p = studio_db.pass_inputs(conn, Path(args.assets), pass_id)
        except LookupError as e:
            sys.exit(str(e))
        if p["status"] != "ready":
            print(f"Not running: this pass is {p['status']}; record a new pass to run again.")
            sys.exit(base.EXIT_INCOMPLETE)
        if p["base_state"] not in (None, "accepted"):
            # An edit can be undone or discarded after a pass was recorded from it.
            print(f"Not running: its starting version is {p['base_state']} now.")
            sys.exit(base.EXIT_INCOMPLETE)
        business = p["business_id"]
        locked = studio_db.ai_lock(
            conn, p["design"]["id"], p["base_artwork_id"] or p["design"]["source_artwork_id"]
        )
        if locked:  # locked after the pass was recorded
            print(f"Not running: {locked}.")
            sys.exit(base.EXIT_INCOMPLETE)
        if p["base_artwork_id"] is not None:
            base._check_source(conn, "artwork", p["base_artwork_id"], "work on it")
        for r in p["refs"]:
            if r.get("artwork_id"):
                base._check_source(conn, "artwork", UUID(r["artwork_id"]), "use it as a reference")
            else:
                base._check_source(conn, "asset", UUID(r["asset_id"]), "use it as a reference")
        area: dict[str, Any] = {}
        if p["action"] == "area_edit":
            # Image 2: the same artwork with the selection highlighted (Codex takes no mask).
            from PIL import Image

            from idea_factory.knowledge import studio_area as sa

            original = Path(p["input_images"][0])
            with Image.open(original) as im:
                size = im.size
            mask = sa.load_mask(Path(p["mask_path"]), size)
            shown = sa.highlight(original, mask, Path(args.assets) / "_tmp")
            p["input_images"] = [str(original), str(shown)]
            area = {
                "original_path": str(original),
                "mask_path": p["mask_path"],
                "knock_out_patch": sa.has_transparency(original),
            }
        mode = p["art"]["mode"]
        count = base._mode_room(conn, env, mode, business, len(p["prompts"]))
        prompts = p["prompts"][:count]
        guard = base._guard(conn, business, "artwork", len(prompts), mode)
        exclusions = guard.direction()
        conn.execute(
            """UPDATE studio_pass SET status = 'running', started_at = now(), job_id = %s
               WHERE id = %s""",
            (os.environ.get(base.JOB_ID_ENV) or None, pass_id),
        )
        conn.commit()
        made: list[dict[str, Any]] = []
        problems: list[str] = []
        for i, prompt in enumerate(prompts, start=1):
            decision = resolve(conn, env, STUDIO_RENDER, lambda b: gate.check().allowed)
            if decision.target is None:
                problems.append(f"waiting: {decision.reason}")
                print(f"Waiting: {decision.reason} ({'; '.join(decision.skipped)})")
                break
            sent = prompt + (
                f"\nAlso avoid (active exclusions): {exclusions}" if exclusions else ""
            )
            key = uuid.uuid4().hex
            req = {
                "business_id": str(business),
                "environment": env,
                "pass_id": str(pass_id),
                "design_id": str(p["design"]["id"]),
                "action": p["action"],
                "prompt": sent,
                "input_images": p["input_images"],
                "image_backend": decision.target.backend,
                "category": "subscription_usage",
                "idempotency_key": base.job_prefix() + key,
                "asset_root": args.assets,
                "created_by": args.by,
                "art": p["art"],
                "parent_version_id": p["base_version_id"],
                "variation": i if p["action"] == "variation" else None,
                "background": p["controls"].get("background", "keep"),
                "palette_hex": p["controls"].get("palette_hex") or [],
                "enforce_palette": bool(p["controls"].get("enforce_palette")),
                "run_id": guard.run_id,
                # Any active exclusion, soft ones too, gets the image check: the person
                # writes the instruction, so there is no brief screening before rendering,
                # and soft exclusions still hold a result whose core subject they cover.
                "visual_check": guard.run_id is not None,
                **area,
            }
            with SetWorkflowID(f"{base.job_prefix()}studio-{key}"):
                out = DBOS.start_workflow(studio_render, req).get_result()
            if out["status"] in ("done", "held"):
                made.append(out)
                print(f"version  {out['version_id']}  {out['status']}  artwork {out['artwork_id']}")
            else:
                problems.append(f"output {i}: {out['status']} {out.get('detail') or ''}".strip())
                print(f"output {i} not made: {out['status']} {out.get('detail') or ''}")
                if out["status"] != "no_image":
                    break
        if area:
            Path(p["input_images"][1]).unlink(missing_ok=True)
        items = base._artwork_items(conn, [{"id": m["artwork_id"]} for m in made])
        result = {
            "status": "done" if made and not problems else "partial",
            "made": made,
            "problems": problems,
            "exclusions_added": bool(exclusions),
            "asked": len(p["prompts"]),
            "allowed": count,
        }
        base._finish_guard(guard, result, "artwork", items)
        status = "done" if len(made) == len(p["prompts"]) else ("partial" if made else "failed")
        _finish_pass(conn, pass_id, status, result)
        print(f"Studio pass {status}: {len(made)} of {len(p['prompts'])} versions made.")
        if status != "done":
            sys.exit(base.EXIT_INCOMPLETE)
    finally:
        DBOS.destroy()
        conn.close()


def cmd_studio_mockup(args: argparse.Namespace) -> None:
    """A product mockup of a layout, stored apart from the art (purpose 'mockup')."""
    from dbos import DBOS

    from idea_factory.knowledge.studio import PRODUCTS

    env = current_environment()
    conn = base._conn()
    gate = base._launch_images(args, conn, env)
    try:
        row = conn.execute(
            """SELECT l.business_id, l.artwork_id, l.product, l.process, l.print_area,
                      a.asset_id
               FROM studio_layout l
               JOIN product_adaptation a ON a.layout_id = l.id AND a.purpose = 'production'
               WHERE l.id = %s ORDER BY a.created_at DESC LIMIT 1""",
            (UUID(args.layout),),
        ).fetchone()
        if row is None:
            sys.exit("no such layout, or it has no production file yet")
        business, art_id, product, process, area, prod_asset = row
        base._check_source(conn, "artwork", art_id, "make a mockup of it", "adaptation")
        base._mode_room(conn, env, "adaptation", business, 1)
        spec = PRODUCTS[product]
        result = base._run_visual_result(
            conn,
            env,
            gate,
            {
                "business_id": str(business),
                "asset_root": str(Path(args.assets)),
                "idea_id": None,
                "parent_asset_id": str(prod_asset),
                "instruction": (
                    f"Product mockup only: show this exact print on a {spec.name.lower()} "
                    f"({spec.placement}, about {area['width_in']} x {area['height_in']} in), "
                    "photographed realistically on a neutral background. Do not redesign, "
                    "recolour or re-letter the artwork."
                ),
            },
        )
        if not result or result.get("status") != "stored":
            print("mockup not made")
            sys.exit(base.EXIT_INCOMPLETE)
        for asset_id in result["assets"]:
            conn.execute(
                """INSERT INTO product_adaptation (business_id, artwork_id, product_kind,
                       placement, method, purpose, asset_id, operations, created_by, layout_id)
                   VALUES (%s, %s, %s, %s, %s, 'mockup', %s, %s, %s, %s)""",
                (
                    business,
                    art_id,
                    spec.key,
                    spec.placement,
                    process,
                    UUID(asset_id),
                    Jsonb([{"op": "mockup", "provider": "image backend"}]),
                    args.by,
                    UUID(args.layout),
                ),
            )
            conn.commit()
            print(f"mockup  asset {asset_id}")
    finally:
        DBOS.destroy()
        conn.close()


def add_commands(sub: Any, image_args: Any) -> None:
    s = sub.add_parser("studio-pass", help="run a Creative Studio pass recorded by the app")
    s.add_argument("--pass", dest="pass_id", required=True)
    s.add_argument("--by", default="command line")
    image_args(s)
    s.set_defaults(func=cmd_studio_pass)

    s = sub.add_parser("studio-mockup", help="make a product mockup of a Studio layout")
    s.add_argument("--layout", required=True)
    s.add_argument("--by", default="command line")
    image_args(s)
    s.set_defaults(func=cmd_studio_mockup)
