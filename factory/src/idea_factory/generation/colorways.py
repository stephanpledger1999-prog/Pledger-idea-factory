"""AI-redrawn versions of an artwork (ADR 0019).

Local colorways (knowledge/colorways.py) recolour pixels; some art needs a real redraw to
work on a dark garment (light linework, rebalanced shading, fewer inks). This workflow asks
the image backend to redraw the master for a stated print target, with the master attached,
and stores the result as a `colorway` child artwork. One image call, never retried.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.knowledge.assets import StoredFile, asset_path
from idea_factory.ops.dispatch import dispatch

RENDER_WORKFLOW = "colorway_render"

TARGETS: dict[str, str] = {
    "dark_tee": "Redraw this exact artwork for screen printing on a black T-shirt: keep the "
    "composition, subject and style, turn dark linework and shadows into white or light "
    "ink, keep at most 3 accent colours that stay vivid on black, and make the background "
    "solid black so it disappears into the shirt.",
    "one_color_white": "Redraw this exact artwork as a single white ink design on solid "
    "black for a black garment: bold, clean shapes and lines, no gradients, no grey, keep "
    "the composition and subject recognisable.",
    "one_color_black": "Redraw this exact artwork as a single black ink design on solid "
    "white for a light garment: bold, clean shapes and lines, no gradients, keep the "
    "composition and subject recognisable.",
    "two_color": "Redraw this exact artwork for two-colour screen printing: one dark and "
    "one accent ink on a plain light background, flat shapes, no gradients.",
}


@dataclass(frozen=True)
class RedrawRequest:
    business_id: str
    environment: str
    artwork_id: str
    target: str
    image_backend: str
    category: str
    idempotency_key: str
    asset_root: str
    created_by: str = RENDER_WORKFLOW


@DBOS.step()
def master_path_step(req_fields: dict[str, Any]) -> str:
    req = RedrawRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        row = conn.execute(
            "SELECT master_asset_id FROM artwork WHERE id = %s", (UUID(req.artwork_id),)
        ).fetchone()
        if row is None:
            raise ValueError("no such artwork")
        return str(asset_path(conn, Path(req.asset_root), row[0]))


@DBOS.step()
def record_redraw_step(
    req_fields: dict[str, Any], prompt: str, operation_id: str, result: dict[str, Any]
) -> str | None:
    from idea_factory.knowledge.colorways import knock_out, record_version

    req = RedrawRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    root = Path(req.asset_root)
    stored = StoredFile(**images[-1])
    # The model paints a solid background; a garment file needs it transparent. The raw
    # redraw stays in the asset store as the operation's output.
    cut, removal = knock_out(root / stored.relpath, root / "_tmp")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        art = record_version(
            conn,
            root,
            UUID(req.artwork_id),
            cut,
            {
                "op": "colorway",
                "kind": f"redraw_{req.target}",
                "label": f"redrawn {req.target}",
                "background": removal,
                "raw_sha256": stored.sha256,
            },
            created_by=req.created_by,
            provider=req.image_backend,
            prompt=prompt,
            operation_id=UUID(operation_id),
            model=result.get("model"),
        )
    cut.unlink(missing_ok=True)
    return str(art)


@DBOS.workflow()
def colorway_redraw(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = RedrawRequest(**req_fields)
    master = master_path_step(asdict(req))
    prompt = image_prompt(TARGETS[req.target] + " Same aspect ratio as the attached image.")
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "workflow": RENDER_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {
                "prompt": prompt,
                "input_images": [master],
                "workflow": RENDER_WORKFLOW,
            },
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": f"render_{out.get('status')}", "detail": out.get("error")}
    art = record_redraw_step(asdict(req), prompt, out["operation_id"], out["result"])
    return {"status": "done" if art else "no_image", "artwork_id": art}
