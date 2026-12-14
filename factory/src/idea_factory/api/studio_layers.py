"""Studio: layered artwork editing (ADR 0028).

The browser edits a layered document with Fabric.js: the artwork as an image layer,
cut-outs of it (lasso, "cut to new layer"), typed text, SVG shapes and transparent images.
Each layer can be moved, resized, rotated, stretched, hidden, locked, grouped and put in
another order. Saving sends two things:

  * the editable document (Fabric's JSON). Every embedded image (an upload, a cut-out, the
    artwork with the gap filled) is taken out of it, stored as an asset and replaced by
    ``asset:<id>``, so the document stays small and reopens exactly;
  * the flattened, transparent PNG at the document's own pixel size, which becomes a new
    accepted version (and artwork) of the design, so it can go on any product, or on the
    front or back of the showcase shirt.

Earlier versions and the source artwork are never changed. Rights follow the art the
document was built from; an uploaded image or SVG makes the result need a rights review.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
import uuid as uuidlib
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from PIL import Image, UnidentifiedImageError
from pydantic import Field

from idea_factory.api import models as m
from idea_factory.api.context import DB, Ctx
from idea_factory.api.routes import asset_root
from idea_factory.api.studio import _design_or_404, get_design
from idea_factory.api.studio_edit import MAX_B64, _decode_png, _tmp_png, m_json

router = APIRouter(prefix="/api/studio")

MAX_DOC = 4 * 1024 * 1024  # the document once its images are taken out
MAX_IMAGES = 40
MAX_LAYERS = 200
ASSET_SRC = re.compile(r"^asset:([0-9a-fA-F-]{36})$")
DATA_SRC = re.compile(r"^data:image/(png|jpeg|webp);base64,", re.IGNORECASE)


class LayeredSave(m.Acting):
    name: str = Field(min_length=1, max_length=120)
    width: int = Field(ge=8, le=8000)
    height: int = Field(ge=8, le=8000)
    document: dict[str, Any]
    flat_png: str = Field(min_length=20, max_length=MAX_B64)


class LayeredStart(LayeredSave):
    base_version_id: UUID


# ---- the document ---------------------------------------------------------------------------


def _count_layers(objs: list[Any]) -> int:
    n = 0
    for o in objs:
        if isinstance(o, dict):
            n += 1
            kids = o.get("objects")
            if isinstance(kids, list):
                n += _count_layers(kids)
    return n


def _store_image(ctx: Ctx, data: str, actor: str, name: str) -> UUID:
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    raw = data.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw, validate=True)
        with Image.open(io.BytesIO(blob)) as probe:
            probe.verify()
        im: Image.Image = Image.open(io.BytesIO(blob))
        im.load()
    except (binascii.Error, UnidentifiedImageError, OSError, SyntaxError, ValueError) as e:
        raise HTTPException(422, "a layer image is not a readable image") from e
    except Image.DecompressionBombError as e:
        raise HTTPException(422, "a layer image is too large") from e
    if im.width > 8000 or im.height > 8000:
        raise HTTPException(422, "a layer image is larger than 8000 px")
    if im.mode not in ("RGBA", "RGB"):
        im = im.convert("RGBA")
    path = _tmp_png(ctx, im, "layer")
    try:
        stored = store_file(asset_root(ctx), path)
    finally:
        path.unlink(missing_ok=True)
    return record_asset(
        ctx.conn,
        stored,
        AssetLineage(
            business_id=ctx.business_id,
            kind="layer_image",
            brief=f"{name}: a layer image",
            prompt="placed or cut by hand in the Studio layer editor",
            prompt_version="studio-layers-v1",
            provider="local",
            license_terms="Placed by hand in the Studio; see the layered document.",
            created_by=actor,
        ),
    )


def _clean_document(
    ctx: Ctx, doc: dict[str, Any], actor: str, name: str
) -> tuple[dict[str, Any], int]:
    """Take embedded images out of the document (stored as assets), refuse any other
    image source (no outside links), and check the asset ids it points to are ours.
    Returns the document and how many images were uploads (not the design's own art)."""
    stored: dict[str, UUID] = {}
    uploads = 0
    known: set[UUID] = set()

    def walk(node: Any) -> Any:
        nonlocal uploads
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                if k == "src" and isinstance(v, str):
                    out[k] = src(v)
                elif k == "layerSource" and isinstance(v, str):
                    out[k] = v[:20]
                    if v == "upload" and node.get("layerUpload") is not True:
                        uploads += 1
                elif k == "layerUpload":
                    out[k] = v is True
                    if v is True:
                        uploads += 1
                else:
                    out[k] = walk(v)
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    def src(v: str) -> str:
        found = ASSET_SRC.match(v)
        if found:
            known.add(UUID(found.group(1)))
            return v
        if DATA_SRC.match(v):
            if v not in stored:
                if len(stored) >= MAX_IMAGES:
                    raise HTTPException(422, f"at most {MAX_IMAGES} images in one document")
                if len(v) > MAX_B64:
                    raise HTTPException(422, "a layer image is too large")
                stored[v] = _store_image(ctx, v, actor, name)
            return f"asset:{stored[v]}"
        raise HTTPException(
            422, "layer images must be the design's own art or images added in the editor"
        )

    objs = doc.get("objects")
    if not isinstance(objs, list):
        raise HTTPException(422, "the document has no layers")
    clean = walk(doc)
    if _count_layers(objs) > MAX_LAYERS:
        raise HTTPException(422, f"at most {MAX_LAYERS} layers")
    if known:
        rows = ctx.conn.execute(
            "SELECT id FROM asset WHERE id = ANY(%s) AND business_id = %s",
            (list(known), ctx.business_id),
        ).fetchall()
        if len(rows) != len(known):
            raise HTTPException(404, "a layer points to an image that is not in this factory")
    if len(json.dumps(clean)) > MAX_DOC:
        raise HTTPException(422, "the document is too large")
    return clean, uploads


def _art_ids(ctx: Ctx, design_id: UUID, doc: dict[str, Any]) -> list[UUID]:
    """Artworks of this design that the document draws on (for rights): those whose
    masters appear in it, and those named as a layer's origin (cut-outs and edited
    pieces keep layerArt after their pixels stop pointing at the master)."""
    text = json.dumps(doc)
    masters = {UUID(x) for x in re.findall(r'"asset:([0-9a-fA-F-]{36})"', text)}
    origins: set[UUID] = set()
    for x in re.findall(r'"layerArt": "([^"]*)"', text):
        try:
            origins.add(UUID(x))
        except ValueError:
            continue
    if not masters and not origins:
        return []
    # A layer's named origin counts even when it is not a version of this design (a brand
    # print places the official logo artwork), so its rights limits always carry over.
    rows = ctx.conn.execute(
        """SELECT DISTINCT w.id FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
           WHERE v.design_id = %s AND (w.master_asset_id = ANY(%s) OR w.id = ANY(%s))
           UNION
           SELECT w.id FROM artwork w WHERE w.id = ANY(%s)
             AND w.business_id = (SELECT business_id FROM studio_design WHERE id = %s)""",
        (design_id, list(masters), list(origins), list(origins), design_id),
    ).fetchall()
    return [r[0] for r in rows]


# ---- the flattened result as a version -------------------------------------------------------


def _base(ctx: Ctx, design_id: UUID, version_id: UUID) -> UUID:
    from idea_factory.generation.guard import Blocked, check_source

    row = ctx.conn.execute(
        """SELECT v.artwork_id, v.state, w.status FROM studio_version v
           JOIN artwork w ON w.id = v.artwork_id
           WHERE v.id = %s AND v.design_id = %s""",
        (version_id, design_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "that version is not part of this design")
    if row[1] != "accepted":
        raise HTTPException(409, "accept the edit before editing its layers")
    if row[2] == "quarantined":
        raise HTTPException(409, "this artwork is held by an exclusion")
    try:
        check_source(ctx.conn, "artwork", row[0], action="edit its layers")
    except Blocked as e:
        raise HTTPException(409, f"Not saving: {e}") from e
    return UUID(str(row[0]))


def _record_flat(
    ctx: Ctx,
    design_id: UUID,
    body: LayeredSave,
    doc: dict[str, Any],
    uploads: int,
    base_art: UUID,
    parent_version: UUID,
    doc_id: UUID,
    actor: str,
) -> UUID:
    from idea_factory.generation.studio import record_version_row
    from idea_factory.knowledge import studio_db as sdb
    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
    from idea_factory.knowledge.assets import store_file

    flat = _decode_png(body.flat_png, "flattened artwork")
    if flat.size != (body.width, body.height):
        raise HTTPException(
            422,
            f"the flattened artwork is {flat.size[0]}x{flat.size[1]} px; the document is "
            f"{body.width}x{body.height}",
        )
    if flat.mode != "RGBA":
        flat = flat.convert("RGBA")
    if flat.getchannel("A").getbbox() is None:
        raise HTTPException(422, "the flattened artwork is empty: every layer is hidden")
    d = sdb.design(ctx.conn, design_id)
    others = [
        {"artwork_id": a, "role": "layer", "strength": 100}
        for a in _art_ids(ctx, design_id, doc)
        if a != base_art
    ]
    uploaded = [{"role": "uploaded layer", "strength": 100}] * min(uploads, 1)
    a = sdb.inherited(ctx.conn, d, base_art, others + uploaded, {}, "refine")
    path = _tmp_png(ctx, flat, "layered")
    try:
        stored = store_file(asset_root(ctx), path)
    finally:
        path.unlink(missing_ok=True)
    art_id = record_artwork(
        ctx.conn,
        asset_root(ctx),
        stored,
        ArtworkInput(
            business_id=ctx.business_id,
            title=f"{a['title']} ({body.name})",
            description=a["description"],
            mode=a["mode"],
            style=a["style"],
            subject=a["subject"],
            mood=a.get("mood"),
            prompt="edited by hand in the Studio layer editor",
            brief={
                "studio": {"design_id": str(design_id), "action": "layer_edit"},
                "layered_doc_id": str(doc_id),
                "prompt_version": "studio-layers-v1",
            },
            provider="local",
            ip_basis=a["ip_basis"],
            ip_references=a.get("ip_references") or [],
            product_applications=a.get("product_applications") or [],
            tags={"category": ["studio: layer edit"]},
            parent_artwork_id=base_art,
            relation_to_parent="revision",
            universe_id=UUID(a["universe_id"]) if a.get("universe_id") else None,
            brand_id=UUID(a["brand_id"]) if a.get("brand_id") else None,
            created_by=actor,
            license_terms="Edited by hand in the Studio from the design's own versions"
            + ("; includes uploaded images (rights to check)." if uploads else "."),
            commercial_status=a.get("commercial_status"),
            dedupe=False,  # every save is a new version, even with pixels seen before
        ),
    )
    hidden = sum(
        1 for o in doc.get("objects", []) if isinstance(o, dict) and o.get("visible") is False
    )
    return record_version_row(
        ctx.conn,
        business=ctx.business_id,
        design=design_id,
        artwork=art_id,
        parent=parent_version,
        pass_id=None,
        action="layer_edit",
        label=body.name,
        checks={
            "layered_doc_id": str(doc_id),
            "layers": _count_layers(doc.get("objects", [])),
            "hidden_layers": hidden,
            "uploaded_images": uploads,
        },
        created_by=actor,
        state="accepted",
    )


# ---- endpoints --------------------------------------------------------------------------------


def list_docs(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT d.id, d.name, d.base_version_id, d.version_id, d.width, d.height,
                  d.layer_count, d.saves, d.created_by, d.created_at, d.updated_by,
                  d.updated_at, v.number, w.thumbnail_asset_id, w.id
           FROM studio_layered_doc d
           JOIN studio_version v ON v.id = d.version_id
           JOIN artwork w ON w.id = v.artwork_id
           WHERE d.design_id = %s ORDER BY d.updated_at DESC""",
        (design_id,),
    ).fetchall()
    keys = (
        "id",
        "name",
        "base_version_id",
        "version_id",
        "width",
        "height",
        "layer_count",
        "saves",
        "created_by",
        "created_at",
        "updated_by",
        "updated_at",
        "version_number",
        "thumbnail",
        "artwork_id",
    )
    return [dict(zip(keys, r, strict=True)) for r in rows]


@router.get("/layered/{doc_id}")
def get_doc(doc_id: UUID, ctx: DB) -> dict[str, Any]:
    """A saved layered document, to reopen in the editor."""
    row = ctx.conn.execute(
        "SELECT design_id, document FROM studio_layered_doc WHERE id = %s AND business_id = %s",
        (doc_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such layered document")
    info = next(x for x in list_docs(ctx, row[0]) if x["id"] == doc_id)
    return {**info, "design_id": row[0], "document": row[1]}


@router.post("/designs/{design_id}/layered")
def create_doc(design_id: UUID, body: LayeredStart, ctx: DB) -> dict[str, Any]:
    """Save a new layered document and its flattened result as a new version."""
    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    base_art = _base(ctx, design_id, body.base_version_id)
    doc_id = uuidlib.uuid4()
    doc, uploads = _clean_document(ctx, body.document, actor, body.name)
    version = _record_flat(
        ctx, design_id, body, doc, uploads, base_art, body.base_version_id, doc_id, actor
    )
    ctx.conn.execute(
        """INSERT INTO studio_layered_doc (id, business_id, design_id, base_version_id,
               version_id, name, width, height, document, layer_count, created_by, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            doc_id,
            ctx.business_id,
            design_id,
            body.base_version_id,
            version,
            body.name.strip(),
            body.width,
            body.height,
            m_json(doc),
            _count_layers(doc["objects"]),
            actor,
            actor,
        ),
    )
    ctx.audit(actor, "studio.layered_saved", str(doc_id), {"version_id": str(version)})
    return {
        "id": doc_id,
        "version_id": version,
        "document": doc,
        "design": get_design(design_id, ctx),
    }


@router.put("/layered/{doc_id}")
def update_doc(doc_id: UUID, body: LayeredSave, ctx: DB) -> dict[str, Any]:
    """Save changes: the document is replaced and the result is added as a new version
    (the earlier result stays, so nothing already placed on a product changes)."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        """SELECT design_id, base_version_id, version_id FROM studio_layered_doc
           WHERE id = %s AND business_id = %s FOR UPDATE""",
        (doc_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such layered document")
    design_id, base_version, last = row
    _design_or_404(ctx, design_id)
    base_art = _base(ctx, design_id, base_version)
    doc, uploads = _clean_document(ctx, body.document, actor, body.name)
    version = _record_flat(ctx, design_id, body, doc, uploads, base_art, last, doc_id, actor)
    ctx.conn.execute(
        """UPDATE studio_layered_doc SET version_id = %s, name = %s, width = %s, height = %s,
               document = %s, layer_count = %s, saves = saves + 1, updated_by = %s,
               updated_at = now()
           WHERE id = %s""",
        (
            version,
            body.name.strip(),
            body.width,
            body.height,
            m_json(doc),
            _count_layers(doc["objects"]),
            actor,
            doc_id,
        ),
    )
    ctx.audit(actor, "studio.layered_updated", str(doc_id), {"version_id": str(version)})
    return {
        "id": doc_id,
        "version_id": version,
        "document": doc,
        "design": get_design(design_id, ctx),
    }
