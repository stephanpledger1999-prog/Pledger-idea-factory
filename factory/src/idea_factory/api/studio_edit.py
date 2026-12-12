"""Studio: edit part of an artwork, and arrange art and text on a product (ADR 0026).

Area edit: the browser sends the selection as a PNG mask the size of the version
(white or painted = change). Preview shows the instruction; starting it stores the mask
as an asset, records a pass and runs it as an app job like any Studio pass. The result is
a *proposed* version: the person compares it and accepts or discards it, and can undo.

Arrangement: art layers (accepted versions) and text layers placed on a product's print
area. The browser renders the print file (300 dpi, transparent) and the product picture
from exactly what the person arranged, so the fonts match; the server checks the files,
stores them as assets and keeps the layers so the layout can be reopened and changed.
"""

from __future__ import annotations

import base64
import binascii
import io
import uuid as uuidlib
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from idea_factory.api import models as m
from idea_factory.api import studio as studio_api
from idea_factory.api.context import DB, Ctx, database_url
from idea_factory.api.routes import asset_root
from idea_factory.api.studio import ProductKey, _design_or_404, get_design
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import studio as st
from idea_factory.knowledge import studio_db as sdb
from idea_factory.knowledge.art_color import ArtColor, check_print

router = APIRouter(prefix="/api/studio")

MAX_B64 = 40 * 1024 * 1024  # a 300 dpi print file of a large print area, as base64
DPI = 300
FONTS = (
    "Impact",
    "Arial Black",
    "Arial",
    "Georgia",
    "Times New Roman",
    "Courier New",
    "Trebuchet MS",
    "Verdana",
)


class AreaEditSpec(BaseModel):
    version_id: UUID
    mask_png: str = Field(min_length=20, max_length=MAX_B64)
    change: str = Field(default="", max_length=600)
    # Visual Style Studio (ADR 0034): re-render only the selected element in this blend.
    styles: vs.StyleBlend | None = None
    keep: str = Field(default="", max_length=600)
    avoid: str = Field(default="", max_length=600)
    backend: Literal["codex_cli"] = "codex_cli"


class AreaEditStart(AreaEditSpec, m.Acting):
    pass


class Decision(m.Acting):
    decision: Literal["accept", "discard", "undo"]


class Layer(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    kind: Literal["art", "text"]
    version_id: UUID | None = None
    # Centre of the layer, in inches from the print area's top-left corner.
    x: float = Field(ge=-40, le=80)
    y: float = Field(ge=-40, le=80)
    w: float = Field(gt=0, le=60)
    h: float = Field(gt=0, le=60)
    rotation: float = Field(default=0, ge=-360, le=360)
    lock_aspect: bool = True
    text: str = Field(default="", max_length=200)
    font: str = Field(default="Arial Black", max_length=40)
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    bold: bool = False
    italic: bool = False


class PrintArea(BaseModel):
    width_in: float = Field(gt=0.5, le=40)
    height_in: float = Field(gt=0.5, le=40)


class ArrangementSave(m.Acting):
    product: ProductKey
    name: str = Field(min_length=1, max_length=120)
    print_area: PrintArea
    product_color: str = Field(default="#141414", pattern=r"^#[0-9a-fA-F]{6}$")
    # Artwork Color for the whole layout (ADR 0029); the print file must match it.
    art_color: ArtColor = "original"
    art_color_swap: bool = False
    layers: list[Layer] = Field(min_length=1, max_length=20)
    warnings: list[str] = Field(default_factory=list, max_length=40)
    production_png: str = Field(min_length=20, max_length=MAX_B64)
    mockup_png: str = Field(min_length=20, max_length=MAX_B64)


# ---- helpers --------------------------------------------------------------------------------


def _decode_png(data: str, what: str) -> Image.Image:
    raw = data.split(",", 1)[1] if data.startswith("data:") else data
    try:
        blob = base64.b64decode(raw, validate=True)
        with Image.open(io.BytesIO(blob)) as probe:
            probe.verify()
        im = Image.open(io.BytesIO(blob))
        im.load()
    except (binascii.Error, UnidentifiedImageError, OSError, SyntaxError, ValueError) as e:
        raise HTTPException(422, f"the {what} is not a readable PNG image") from e
    except Image.DecompressionBombError as e:
        raise HTTPException(422, f"the {what} is too large") from e
    return im


def _tmp_png(ctx: Ctx, im: Image.Image, prefix: str, dpi: int | None = None) -> Path:
    tmp = asset_root(ctx) / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    path = tmp / f"{prefix}-{uuidlib.uuid4().hex}.png"
    if dpi:  # print software reads the physical size from this
        im.save(path, format="PNG", dpi=(dpi, dpi))
    else:
        im.save(path, format="PNG")
    return path


def _own_conn(ctx: Ctx) -> psycopg.Connection:
    """A connection that commits on its own (as factory_app, this business), for rows an
    app job must see before the request ends."""
    own = psycopg.connect(database_url(), autocommit=True, connect_timeout=5)
    return own


def _area_prepare(ctx: Ctx, design_id: UUID, body: AreaEditSpec) -> tuple[dict[str, Any], Path]:
    _design_or_404(ctx, design_id)
    restyle, label = studio_api.restyle_text(ctx, body.styles, area=True)
    if not restyle and not body.change.strip():
        raise HTTPException(422, "say what should change in the selected area, or pick styles")
    mask = _decode_png(body.mask_png, "selection")
    path = _tmp_png(ctx, mask, "mask")
    try:
        prep = sdb.prepare_area_edit(
            ctx.conn,
            asset_root(ctx),
            design_id,
            body.version_id,
            path,
            body.change,
            body.keep,
            body.avoid,
            body.backend,
            restyle=restyle,
            restyle_label=label,
        )
    except (ValueError, LookupError) as e:
        path.unlink(missing_ok=True)
        raise HTTPException(422, str(e)) from None
    return prep, path


# ---- edit part of an artwork --------------------------------------------------------------------


@router.post("/designs/{design_id}/area-edit/preview")
def preview_area_edit(design_id: UUID, body: AreaEditSpec, ctx: DB) -> dict[str, Any]:
    """The instruction an area edit would send and how each part is carried out.
    Nothing is recorded or sent."""
    prep, path = _area_prepare(ctx, design_id, body)
    path.unlink(missing_ok=True)
    prep["note"] = (
        "Only the selected pixels can change: the result is composited onto the original "
        "through your selection. Exclusions active when it runs are added under AVOID."
    )
    return prep


@router.post("/designs/{design_id}/area-edit")
def start_area_edit(design_id: UUID, body: AreaEditStart, ctx: DB) -> dict[str, Any]:
    """Store the selection, record the edit as a pass and run it (one image call). The
    result comes back as a proposed version to accept or discard."""
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    actor = ctx.actor(body.actor)
    prep, path = _area_prepare(ctx, design_id, body)
    root = asset_root(ctx)
    try:
        stored = store_file(root, path)
    finally:
        path.unlink(missing_ok=True)
    parent = ctx.conn.execute(
        """SELECT w.master_asset_id FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
           WHERE v.id = %s""",
        (body.version_id,),
    ).fetchone()
    with _own_conn(ctx) as own, own.transaction():
        own.execute("SET LOCAL ROLE factory_app")
        own.execute("SELECT set_config('app.business_id', %s, true)", (str(ctx.business_id),))
        mask_id = record_asset(
            own,
            stored,
            AssetLineage(
                business_id=ctx.business_id,
                kind="selection_mask",
                brief="selection for an area edit: "
                + (prep["controls"]["change"] or prep["controls"].get("restyle_label", ""))[:200],
                prompt="selection painted or lassoed in the Studio",
                prompt_version="studio-area-v1",
                provider="local",
                license_terms="A selection mask made by a person in the Studio.",
                created_by=actor,
                parent_id=parent[0] if parent else None,
            ),
        )
        pass_id = sdb.record_pass(own, ctx.business_id, design_id, prep, actor, mask_id)
    job, message = studio_api._run_pass(ctx, pass_id, actor)
    ctx.audit(
        actor,
        "studio.area_edit",
        str(pass_id),
        {
            "design": str(design_id),
            "version": str(body.version_id),
            "share": prep["selection"]["share"],
            "started": job is not None,
        },
    )
    return {"pass_id": pass_id, "job": job, "message": message, "selection": prep["selection"]}


@router.post("/designs/{design_id}/versions/{version_id}/decide")
def decide(design_id: UUID, version_id: UUID, body: Decision, ctx: DB) -> dict[str, Any]:
    """Accept or discard a proposed area edit; undo puts a decided edit back to proposed."""
    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    try:
        state = sdb.decide_version(ctx.conn, design_id, version_id, body.decision, actor)
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    ctx.audit(
        actor,
        "studio.edit_decided",
        str(version_id),
        {"design": str(design_id), "decision": body.decision, "state": state},
    )
    return get_design(design_id, ctx)


# ---- arrange art and text on a product -------------------------------------------------------


def _check_layers(ctx: Ctx, design_id: UUID, body: ArrangementSave) -> list[UUID]:
    from idea_factory.generation.guard import Blocked, check_source

    arts: list[UUID] = []
    for layer in body.layers:
        if layer.kind == "art":
            if layer.version_id is None:
                raise HTTPException(422, "an art layer needs its version")
            row = ctx.conn.execute(
                """SELECT v.artwork_id, v.state, w.status FROM studio_version v
                   JOIN artwork w ON w.id = v.artwork_id
                   WHERE v.id = %s AND v.design_id = %s""",
                (layer.version_id, design_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "an art layer's version is not part of this design")
            if row[1] != "accepted":
                raise HTTPException(409, "accept the edit before placing it on a product")
            if row[2] == "quarantined":
                raise HTTPException(409, "an art layer is held by an exclusion")
            try:
                check_source(
                    ctx.conn, "artwork", row[0], action="place it on a product", mode="adaptation"
                )
            except Blocked as e:
                raise HTTPException(409, f"Not saving: {e}") from e
            arts.append(row[0])
        else:
            if not layer.text.strip():
                raise HTTPException(422, "a text layer needs some text")
            if layer.font not in FONTS:
                raise HTTPException(422, f"font must be one of {', '.join(FONTS)}")
    if not arts:
        raise HTTPException(422, "place the artwork on the product first")
    return arts


def _store_renders(
    ctx: Ctx, body: ArrangementSave, actor: str, art_master: UUID | None
) -> tuple[UUID, UUID, list[str]]:
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    notes: list[str] = []
    prod = _decode_png(body.production_png, "print file")
    want = (round(body.print_area.width_in * DPI), round(body.print_area.height_in * DPI))
    if abs(prod.size[0] - want[0]) > 2 or abs(prod.size[1] - want[1]) > 2:
        raise HTTPException(
            422,
            f"the print file is {prod.size[0]}x{prod.size[1]} px; at {DPI} dpi this print "
            f"area needs {want[0]}x{want[1]}",
        )
    if prod.mode != "RGBA":
        notes.append("print file has no transparency")
    wrong = check_print(prod, body.art_color)
    if wrong:
        raise HTTPException(422, f"Not saving: {wrong}.")
    mock = _decode_png(body.mockup_png, "product picture")
    root = asset_root(ctx)
    ids: list[UUID] = []
    for im, kind, label in (
        (prod, "production_file", "print file"),
        (mock, "mockup", "product picture"),
    ):
        path = _tmp_png(ctx, im, "arrange", DPI if kind == "production_file" else None)
        try:
            stored = store_file(root, path)
        finally:
            path.unlink(missing_ok=True)
        ids.append(
            record_asset(
                ctx.conn,
                stored,
                AssetLineage(
                    business_id=ctx.business_id,
                    kind=kind,
                    brief=f"{body.name}: {label} ({st.PRODUCTS[body.product].name})",
                    prompt="arranged by hand in the Studio: "
                    + ", ".join(f"{la.kind} {la.id}" for la in body.layers),
                    prompt_version="studio-arrange-v1",
                    provider="local",
                    license_terms="Arranged in the Studio from the design's versions.",
                    created_by=actor,
                    parent_id=art_master,
                ),
            )
        )
    return ids[0], ids[1], notes


def _rights_art(ctx: Ctx, arts: list[UUID]) -> UUID:
    """The layer artwork with the most restrictive rights, so the adaptation carries them
    whatever the layer order (all layers are listed in its operations)."""
    rows = ctx.conn.execute(
        "SELECT id, ip_basis, commercial_status FROM artwork WHERE id = ANY(%s)", (arts,)
    ).fetchall()
    by = {r[0]: (r[2] == "blocked", sdb.IP_RANK.get(r[1], 0)) for r in rows}
    return max(arts, key=lambda a: by.get(a, (False, 0)))


def _save_adaptations(
    ctx: Ctx,
    arrangement: UUID,
    arts: list[UUID],
    body: ArrangementSave,
    prod: UUID,
    mock: UUID,
    actor: str,
) -> None:
    """The print file and picture as production and mockup adaptations of the artwork, so
    they show with the art and count under the adaptation mode's caps."""
    p = st.PRODUCTS[body.product]
    ops = [
        {
            "op": "arrange",
            "layers": len(body.layers),
            "artworks": [str(a) for a in arts],
            "art_color": body.art_color,
            "art_color_swap": body.art_color_swap,
        }
    ]
    art = _rights_art(ctx, arts)
    existing = ctx.conn.execute(
        "SELECT id, purpose FROM product_adaptation WHERE arrangement_id = %s", (arrangement,)
    ).fetchall()
    if existing:
        for aid, purpose in existing:
            ctx.conn.execute(
                """UPDATE product_adaptation SET asset_id = %s, artwork_id = %s, operations = %s
                   WHERE id = %s""",
                (prod if purpose == "production" else mock, art, m_json(ops), aid),
            )
        return
    for purpose, asset in (("production", prod), ("mockup", mock)):
        ctx.conn.execute(
            """INSERT INTO product_adaptation (business_id, artwork_id, product_kind, placement,
                   method, purpose, asset_id, operations, created_by, arrangement_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                ctx.business_id,
                art,
                p.name.lower(),
                p.placement,
                "arranged in the Studio",
                purpose,
                asset,
                m_json(ops),
                actor,
                arrangement,
            ),
        )


def m_json(v: Any) -> Any:
    from psycopg.types.json import Jsonb

    return Jsonb(v)


def _master_of(ctx: Ctx, art: UUID) -> UUID | None:
    row = ctx.conn.execute("SELECT master_asset_id FROM artwork WHERE id = %s", (art,)).fetchone()
    return row[0] if row else None


@router.post("/designs/{design_id}/arrangements")
def save_arrangement(design_id: UUID, body: ArrangementSave, ctx: DB) -> dict[str, Any]:
    """Save a new product layout: its layers, print file and product picture."""
    from idea_factory.knowledge.modes import allowance

    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    arts = _check_layers(ctx, design_id, body)
    # A layout stores two adaptations (print file + product picture); both count.
    a = allowance(ctx.conn, ctx.env, "adaptation", ctx.business_id, 2)
    if a.allowed < 2:
        raise HTTPException(409, f"Not saving: a layout needs room for 2 adaptations ({a.reason})")
    prod, mock, notes = _store_renders(ctx, body, actor, _master_of(ctx, arts[0]))
    row = ctx.conn.execute(
        """INSERT INTO studio_arrangement (business_id, design_id, product, name, print_area,
               layers, warnings, production_asset_id, mockup_asset_id, created_by, updated_by,
               product_color, art_color, art_color_swap)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            ctx.business_id,
            design_id,
            body.product,
            body.name.strip(),
            m_json(body.print_area.model_dump()),
            m_json([la.model_dump(mode="json") for la in body.layers]),
            m_json([*body.warnings, *notes]),
            prod,
            mock,
            actor,
            actor,
            body.product_color.lower(),
            body.art_color,
            body.art_color_swap,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    _save_adaptations(ctx, row[0], arts, body, prod, mock, actor)
    ctx.conn.execute("UPDATE studio_design SET updated_at = now() WHERE id = %s", (design_id,))
    ctx.audit(
        actor,
        "studio.arrangement_saved",
        str(row[0]),
        {"design": str(design_id), "product": body.product, "layers": len(body.layers)},
    )
    return {"id": row[0], "design": get_design(design_id, ctx)}


@router.put("/arrangements/{arrangement_id}")
def update_arrangement(arrangement_id: UUID, body: ArrangementSave, ctx: DB) -> dict[str, Any]:
    """Save changes to a layout (same product): new files, same layout."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT design_id, product FROM studio_arrangement WHERE id = %s AND business_id = %s",
        (arrangement_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such layout")
    design_id, product = row
    if product != body.product:
        raise HTTPException(422, "a saved layout keeps its product; save a new one instead")
    arts = _check_layers(ctx, design_id, body)
    prod, mock, notes = _store_renders(ctx, body, actor, _master_of(ctx, arts[0]))
    ctx.conn.execute(
        """UPDATE studio_arrangement SET name = %s, print_area = %s, layers = %s, warnings = %s,
               production_asset_id = %s, mockup_asset_id = %s, updated_by = %s,
               product_color = %s, art_color = %s, art_color_swap = %s,
               updated_at = now()
           WHERE id = %s""",
        (
            body.name.strip(),
            m_json(body.print_area.model_dump()),
            m_json([la.model_dump(mode="json") for la in body.layers]),
            m_json([*body.warnings, *notes]),
            prod,
            mock,
            actor,
            body.product_color.lower(),
            body.art_color,
            body.art_color_swap,
            arrangement_id,
        ),
    )
    _save_adaptations(ctx, arrangement_id, arts, body, prod, mock, actor)
    ctx.audit(
        actor, "studio.arrangement_updated", str(arrangement_id), {"layers": len(body.layers)}
    )
    return {"id": arrangement_id, "design": get_design(design_id, ctx)}


@router.get("/fonts")
def fonts() -> dict[str, Any]:
    return {"fonts": list(FONTS), "dpi": DPI}
