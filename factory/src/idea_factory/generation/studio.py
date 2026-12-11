"""Creative Studio passes: one image call per output, each stored as a new version
(ADR 0025).

The pass was recorded by the app with its compiled instruction; the command line
(`studio-pass`) starts one `studio_render` workflow per output. The starting version and
the references go to the image backend as input images. What comes back is post-processed
locally when the pass asked for it (background removed, palette enforced), measured
against the palette, screened against the exclusions of a recorded run, and stored as a
child artwork plus a `studio_version` row that names its parent version and its pass.
Never retried: an image call costs plan limits.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.knowledge.assets import StoredFile, store_file
from idea_factory.ops.dispatch import dispatch

RENDER_WORKFLOW = "studio_render"


@dataclass(frozen=True)
class StudioRender:
    business_id: str
    environment: str
    pass_id: str
    design_id: str
    action: str
    prompt: str
    input_images: list[str]
    image_backend: str
    category: str
    idempotency_key: str
    asset_root: str
    created_by: str
    art: dict[str, Any]  # how to record the artwork (parent, relation, inherited fields)
    parent_version_id: str | None = None
    variation: int | None = None
    background: str = "keep"
    palette_hex: list[str] = field(default_factory=list)
    enforce_palette: bool = False
    run_id: str | None = None
    visual_check: bool = False
    # Area edit (ADR 0026): composite the result onto this original through this mask.
    original_path: str | None = None
    mask_path: str | None = None
    knock_out_patch: bool = False


def _post_process(req: StudioRender, path: Path) -> tuple[Path, dict[str, Any]]:
    """Local steps the pass asked for; returns the file to store and what was done."""
    from idea_factory.knowledge.colorways import knock_out
    from idea_factory.knowledge.studio import palette_check, snap_to_palette

    tmp = Path(req.asset_root) / "_tmp"
    if req.action == "area_edit":
        from PIL import Image

        from idea_factory.knowledge import studio_area as sa

        if not (req.original_path and req.mask_path):
            raise ValueError("an area edit needs its original and its mask")
        original = Path(req.original_path)
        with Image.open(original) as im:
            size = im.size
        mask = sa.load_mask(Path(req.mask_path), size)
        return sa.composite(original, path, mask, tmp, knock_out_bg=req.knock_out_patch)
    checks: dict[str, Any] = {"local_steps": []}
    current = path
    if req.background == "transparent":
        current, removal = knock_out(current, tmp)
        checks["local_steps"].append({"op": "remove_background", **removal})
    if req.palette_hex:
        checks["palette_before"] = palette_check(current, req.palette_hex)
        if req.enforce_palette:
            snapped = snap_to_palette(current, req.palette_hex, tmp)
            if current != path:
                current.unlink(missing_ok=True)
            current = snapped
            checks["local_steps"].append({"op": "snap_to_palette", "palette": req.palette_hex})
        checks["palette"] = palette_check(current, req.palette_hex)
    return current, checks


@DBOS.step()
def record_studio_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any] | None:
    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork

    req = StudioRender(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    root = Path(req.asset_root)
    raw = StoredFile(**images[-1])
    final, checks = _post_process(req, root / raw.relpath)
    stored = store_file(root, final) if final != root / raw.relpath else raw
    if final != root / raw.relpath:
        final.unlink(missing_ok=True)
    checks["raw_sha256"] = raw.sha256
    a = req.art
    label = {
        "generate": "generated",
        "refine": "refined",
        "variation": "variation",
        "area_edit": "area edit",
    }[req.action]
    if req.variation is not None:
        label += f" {req.variation}"
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        parent = UUID(a["parent_artwork_id"]) if a.get("parent_artwork_id") else None
        art_id = record_artwork(
            conn,
            root,
            stored,
            ArtworkInput(
                business_id=UUID(req.business_id),
                title=f"{a['title']} ({label})",
                description=a["description"],
                mode=a["mode"],
                style=a["style"],
                subject=a["subject"],
                mood=a.get("mood"),
                prompt=req.prompt,
                brief={
                    "studio": {
                        "pass_id": req.pass_id,
                        "design_id": req.design_id,
                        "action": req.action,
                        "variation": req.variation,
                    },
                    "prompt_version": "studio-v1",
                },
                provider=req.image_backend,
                model=result.get("model"),
                ip_basis=a["ip_basis"],
                ip_references=a.get("ip_references") or [],
                product_applications=a.get("product_applications") or [],
                tags={"category": [f"studio: {req.action}"]},
                parent_artwork_id=parent,
                relation_to_parent=a.get("relation") if parent else None,
                universe_id=UUID(a["universe_id"]) if a.get("universe_id") else None,
                brand_id=UUID(a["brand_id"]) if a.get("brand_id") else None,
                created_by=req.created_by,
                operation_id=UUID(operation_id),
                provider_ref=result.get("thread_id"),
                license_terms=a.get("license_terms")
                or "Made in the Creative Studio; see the pass for its references.",
                commercial_status=a.get("commercial_status"),
            ),
        )
        version = record_version_row(
            conn,
            business=UUID(req.business_id),
            design=UUID(req.design_id),
            artwork=art_id,
            parent=UUID(req.parent_version_id) if req.parent_version_id else None,
            pass_id=UUID(req.pass_id),
            action=req.action,
            label=label,
            checks=checks,
            created_by=req.created_by,
            state="proposed" if req.action == "area_edit" else "accepted",
        )
    return {"artwork_id": str(art_id), "version_id": str(version), "title": a["title"]}


def record_version_row(
    conn: psycopg.Connection,
    *,
    business: UUID,
    design: UUID,
    artwork: UUID,
    parent: UUID | None,
    pass_id: UUID | None,
    action: str,
    label: str,
    checks: dict[str, Any],
    created_by: str,
    state: str = "accepted",
) -> UUID:
    """Add a version with the design's next number (idempotent per artwork)."""
    with conn.transaction():
        conn.execute("SELECT 1 FROM studio_design WHERE id = %s FOR UPDATE", (design,))
        found = conn.execute(
            "SELECT id FROM studio_version WHERE design_id = %s AND artwork_id = %s",
            (design, artwork),
        ).fetchone()
        if found:
            return UUID(str(found[0]))
        row = conn.execute(
            """INSERT INTO studio_version (business_id, design_id, number, artwork_id,
                   parent_version_id, pass_id, action, label, checks, created_by, state)
               SELECT %s, %s, coalesce(max(number), 0) + 1, %s, %s, %s, %s, %s, %s, %s, %s
               FROM studio_version WHERE design_id = %s
               RETURNING id""",
            (
                business,
                design,
                artwork,
                parent,
                pass_id,
                action,
                label,
                Jsonb(checks),
                created_by,
                state,
                design,
            ),
        ).fetchone()
        conn.execute("UPDATE studio_design SET updated_at = now() WHERE id = %s", (design,))
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


@DBOS.workflow()
def studio_render(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.generation.art import apply_visual_step, visual_inputs_step
    from idea_factory.generation.constraints import visual_check

    req = StudioRender(**req_fields)
    prompt = image_prompt(req.prompt)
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
                "input_images": req.input_images,
                "workflow": RENDER_WORKFLOW,
            },
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": f"render_{out.get('status')}", "detail": out.get("error")}
    made = record_studio_step(asdict(req), out["operation_id"], out["result"])
    if made is None:
        return {"status": "no_image"}
    if req.run_id and req.visual_check:
        vin = visual_inputs_step(req.run_id, made["artwork_id"], req.asset_root)
        if not vin.get("skip"):
            check = visual_check(
                {
                    "environment": req.environment,
                    "backend": req.image_backend,
                    "category": req.category,
                    "idempotency_key": f"{req.idempotency_key}/look",
                    "prompt": vin["prompt"],
                    "image_path": vin["path"],
                }
            )
            if apply_visual_step(req.run_id, made["artwork_id"], made["title"], check):
                return {"status": "held", **made}
    return {"status": "done", **made}
