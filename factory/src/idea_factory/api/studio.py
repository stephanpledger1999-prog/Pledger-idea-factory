"""Creative Studio workspace endpoints (ADR 0025).

A design gathers a piece of art, its references (each with a role and a strength), every
version made from it, and the product layouts made from those versions. A pass is
recorded with its compiled instruction before it runs, so the instruction a person
previewed is the one that was sent; it then runs as a `studio_pass` job (one image call
per output). Layouts are rendered here, locally, from an untouched version; mockups of a
layout are a `studio_mockup` job and are stored apart from the art.
"""

from __future__ import annotations

import io
import uuid as uuidlib
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Query, Request
from PIL import Image, UnidentifiedImageError
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from idea_factory.api import models as m
from idea_factory.api.context import DB, Ctx, database_url
from idea_factory.api.routes import asset_root, start_job
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge import studio as st
from idea_factory.knowledge import studio_db as sdb
from idea_factory.knowledge import style_library as sl
from idea_factory.knowledge import taxonomy as taxo

router = APIRouter(prefix="/api/studio")

Role = Literal["composition", "subject", "palette", "typography", "style"]
Action = Literal["generate", "refine", "variation"]
ProductKey = Literal["tee_back", "hat_front", "tumbler_wrap"]
MAX_UPLOAD = 15 * 1024 * 1024


class Controls(BaseModel):
    subject: str = Field(default="", max_length=600)
    composition: str = Field(default="", max_length=600)
    palette: str = Field(default="", max_length=600)
    palette_hex: list[Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]] = Field(
        default_factory=list, max_length=8
    )
    enforce_palette: bool = False
    typography: str = Field(default="", max_length=600)
    texture: str = Field(default="", max_length=600)
    aspect: Literal["keep", "1:1", "4:5", "3:4", "2:3", "16:9"] = "keep"
    background: Literal["keep", "transparent", "black", "white"] = "keep"
    keep: str = Field(default="", max_length=600)
    change: str = Field(default="", max_length=600)
    avoid: str = Field(default="", max_length=600)
    # Visual Style Studio (ADR 0034): change only the artistic treatment to this blend,
    # keeping subject, composition, proportions and placement.
    restyle: vs.StyleBlend | None = None
    # A design variant of the starting version (ADR 0036): alternate composition or
    # typography, typography- or illustration-led, distressed or clean.
    variant: Literal[
        "", "alt_composition", "alt_typography", "type_heavy", "illustration_heavy",
        "distressed", "clean",
    ] = ""  # fmt: skip


class PassSpec(BaseModel):
    action: Action
    base_version_id: UUID | None = None
    controls: Controls = Field(default_factory=Controls)
    count: int = Field(default=1, ge=1, le=4)
    backend: Literal["codex_cli"] = "codex_cli"


class PassStart(PassSpec, m.Acting):
    pass


class DesignCreate(m.Acting):
    title: str = Field(default="", max_length=120)
    source_artwork_id: UUID | None = None
    brief: str = Field(default="", max_length=4000)
    mode: str | None = Field(default=None, pattern=r"^[a-z0-9_]{1,40}$")


class DesignUpdate(m.Acting):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    brief: str | None = Field(default=None, max_length=4000)
    status: Literal["active", "archived"] | None = None


class LeadPick(m.Acting):
    version_id: UUID


class RefCreate(m.Acting):
    artwork_id: UUID | None = None
    asset_id: UUID | None = None
    role: Role
    strength: int = Field(default=60, ge=0, le=100)
    note: str = Field(default="", max_length=300)


class RefUpdate(m.Acting):
    role: Role | None = None
    strength: int | None = Field(default=None, ge=0, le=100)
    note: str | None = Field(default=None, max_length=300)
    active: bool | None = None


class LayoutCreate(m.Acting):
    version_id: UUID
    product: ProductKey
    process: str = Field(min_length=1, max_length=40)
    equipment_model_ids: list[UUID] = Field(default_factory=list, max_length=24)
    width_in: float | None = Field(default=None, gt=0.5, le=40)
    height_in: float | None = Field(default=None, gt=0.5, le=40)
    diameter_in: float | None = Field(default=None, gt=1, le=6)
    scale: float = Field(default=0.9, ge=0.1, le=1.0)
    offset_x_in: float = Field(default=0, ge=-20, le=20)
    offset_y_in: float = Field(default=0.5, ge=0, le=30)
    repeat: int = Field(default=1, ge=1, le=3)
    remove_background: bool = True


class LayoutStatus(m.Acting):
    status: Literal["draft", "approved", "rejected"]


def _design_or_404(ctx: Ctx, design_id: UUID) -> dict[str, Any]:
    try:
        d = sdb.design(ctx.conn, design_id)
    except LookupError:
        raise HTTPException(404, "no such design") from None
    if d["business_id"] != ctx.business_id:
        raise HTTPException(404, "no such design")
    return d


def _owned(ctx: Ctx, table: str, item: UUID) -> None:
    allowed = {"artwork", "asset", "studio_reference", "studio_layout", "equipment_model"}
    assert table in allowed  # noqa: S101
    if not ctx.conn.execute(
        f"SELECT 1 FROM {table} WHERE id = %s AND business_id = %s",  # noqa: S608
        (item, ctx.business_id),
    ).fetchone():
        raise HTTPException(404, f"no such {table.replace('studio_', '').replace('_', ' ')}")


# ---- static -------------------------------------------------------------------------------


@router.get("/capabilities")
def capabilities(ctx: DB) -> dict[str, Any]:
    """Roles, format choices, products and what each image backend takes directly."""
    return {
        "roles": list(st.ROLES),
        "role_use": st.ROLE_USE,
        "aspects": list(st.ASPECTS),
        "backgrounds": list(st.BACKGROUNDS),
        "variants": [
            {"key": k, "label": v[0], "changes": v[1], "keeps": v[2]}
            for k, v in st.VARIANTS.items()
        ],
        "backends": [
            {"key": b.key, "label": b.label, "model": b.model, "controls": st.capabilities(b.key)}
            for b in st.CAPABILITIES.values()
        ],
        "products": [
            {
                "key": p.key,
                "name": p.name,
                "placement": p.placement,
                "width_in": p.width_in,
                "height_in": p.height_in,
                "area_evidence": p.area_evidence,
                "area_note": p.area_note,
                "processes": list(p.processes),
                "wrap": p.wrap,
            }
            for p in st.PRODUCTS.values()
        ],
    }


# ---- designs ------------------------------------------------------------------------------


@router.get("/designs")
def list_designs(ctx: DB) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT d.id, d.title, d.status, d.source_artwork_id, d.updated_at,
                  (SELECT count(*) FROM studio_version v WHERE v.design_id = d.id),
                  lw.thumbnail_asset_id, lw.master_asset_id, lv.number
           FROM studio_design d
           LEFT JOIN studio_version lv ON lv.id = d.lead_version_id
           LEFT JOIN artwork lw ON lw.id = lv.artwork_id
           WHERE d.business_id = %s ORDER BY d.status, d.updated_at DESC LIMIT 200""",
        (ctx.business_id,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "title": r[1],
            "status": r[2],
            "source_artwork_id": r[3],
            "updated_at": r[4],
            "versions": int(r[5]),
            "lead_image": r[6] or r[7],
            "lead_number": r[8],
        }
        for r in rows
    ]


@router.post("/designs")
def create_design(body: DesignCreate, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    title = body.title.strip()
    mode = body.mode or "open_exploration"
    if body.source_artwork_id is not None:
        _owned(ctx, "artwork", body.source_artwork_id)
        row = ctx.conn.execute(
            "SELECT title, mode, status FROM artwork WHERE id = %s", (body.source_artwork_id,)
        ).fetchone()
        assert row is not None  # noqa: S101
        if row[2] == "quarantined":
            raise HTTPException(409, "this artwork is held by an exclusion; release it first")
        title = title or str(row[0]).strip()[:120].rstrip()
        mode = row[1]
    elif not body.brief.strip():
        raise HTTPException(422, "start from an artwork or write a brief")
    if not title:
        raise HTTPException(422, "give the design a title")
    r = ctx.conn.execute(
        """INSERT INTO studio_design (business_id, title, brief, mode, source_artwork_id,
               created_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (ctx.business_id, title, body.brief.strip(), mode, body.source_artwork_id, actor),
    ).fetchone()
    assert r is not None  # noqa: S101
    design_id = r[0]
    if body.source_artwork_id is not None:
        sdb.add_source_version(ctx.conn, ctx.business_id, design_id, body.source_artwork_id, actor)
    ctx.audit(
        actor,
        "studio.design_created",
        str(design_id),
        {"title": title, "source_artwork_id": str(body.source_artwork_id or "")},
    )
    return {"id": design_id}


def _versions(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT v.id, v.number, v.artwork_id, v.parent_version_id, v.pass_id, v.action,
                  v.label, v.checks, v.created_by, v.created_at, w.title, w.master_asset_id,
                  w.thumbnail_asset_id, w.status, w.ip_basis, w.commercial_status, w.width,
                  w.height, w.palette, p.controls, p.refs, p.prompts, p.backend, p.model,
                  v.state, v.decided_by, v.decided_at, p.mask_asset_id
           FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
           LEFT JOIN studio_pass p ON p.id = v.pass_id
           WHERE v.design_id = %s ORDER BY v.number""",
        (design_id,),
    ).fetchall()
    out = []
    for r in rows:
        variation = None
        if r[5] == "variation":
            tail = (r[6] or "").rsplit(" ", 1)[-1]
            variation = int(tail) if tail.isdigit() else None
        prompts = r[21] or []
        out.append(
            {
                "id": r[0],
                "number": r[1],
                "artwork_id": r[2],
                "parent_version_id": r[3],
                "pass_id": r[4],
                "action": r[5],
                "label": r[6],
                "checks": r[7],
                "created_by": r[8],
                "created_at": r[9],
                "title": r[10],
                "image": r[11],
                "thumbnail": r[12] or r[11],
                "status": r[13],
                "ip_basis": r[14],
                "commercial_status": r[15],
                "width": r[16],
                "height": r[17],
                "palette": r[18],
                "controls": r[19],
                "refs": r[20] or [],
                "instruction": prompts[(variation or 1) - 1] if prompts else None,
                "backend": r[22],
                "model": r[23],
                "state": r[24],
                "decided_by": r[25],
                "decided_at": r[26],
                "mask": r[27],
            }
        )
    return out


def _layouts(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT l.id, l.version_id, l.artwork_id, l.product, l.process, l.print_area,
                  l.placement, l.checks, l.status, l.created_by, l.created_at,
                  l.equipment_model_id, v.number,
                  coalesce(json_agg(json_build_object('id', a.id, 'purpose', a.purpose,
                      'asset_id', a.asset_id, 'operations', a.operations,
                      'created_at', a.created_at) ORDER BY a.created_at)
                      FILTER (WHERE a.id IS NOT NULL), '[]')
           FROM studio_layout l JOIN studio_version v ON v.id = l.version_id
           LEFT JOIN product_adaptation a ON a.layout_id = l.id
           WHERE l.design_id = %s GROUP BY l.id, v.number ORDER BY l.created_at DESC""",
        (design_id,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "version_id": r[1],
            "artwork_id": r[2],
            "product": r[3],
            "process": r[4],
            "print_area": r[5],
            "placement": r[6],
            "checks": r[7],
            "status": r[8],
            "created_by": r[9],
            "created_at": r[10],
            "equipment_model_id": r[11],
            "version_number": r[12],
            "production": [a for a in r[13] if a["purpose"] == "production"],
            "mockups": [a for a in r[13] if a["purpose"] == "mockup"],
        }
        for r in rows
    ]


def layered_docs(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    from idea_factory.api.studio_layers import list_docs

    return list_docs(ctx, design_id)


def _arrangements(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT id, product, name, print_area, layers, warnings, production_asset_id,
                  mockup_asset_id, created_by, created_at, updated_by, updated_at, product_color,
                  art_color, art_color_swap
           FROM studio_arrangement WHERE design_id = %s ORDER BY updated_at DESC""",
        (design_id,),
    ).fetchall()
    keys = (
        "id",
        "product",
        "name",
        "print_area",
        "layers",
        "warnings",
        "production_asset_id",
        "mockup_asset_id",
        "created_by",
        "created_at",
        "updated_by",
        "updated_at",
        "product_color",
        "art_color",
        "art_color_swap",
    )
    return [dict(zip(keys, r, strict=True)) for r in rows]


def _passes(ctx: Ctx, design_id: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT p.id, p.action, p.base_version_id, p.status, p.result, p.created_by,
                  p.created_at, p.finished_at, jsonb_array_length(p.prompts), bv.number
           FROM studio_pass p LEFT JOIN studio_version bv ON bv.id = p.base_version_id
           WHERE p.design_id = %s ORDER BY p.created_at DESC LIMIT 30""",
        (design_id,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "action": r[1],
            "base_version_id": r[2],
            "status": r[3],
            "problems": (r[4] or {}).get("problems", []),
            "created_by": r[5],
            "created_at": r[6],
            "finished_at": r[7],
            "outputs": r[8],
            "base_number": r[9],
        }
        for r in rows
    ]


@router.get("/designs/{design_id}")
def get_design(design_id: UUID, ctx: DB) -> dict[str, Any]:
    d = _design_or_404(ctx, design_id)
    src = None
    if d["source_artwork_id"]:
        row = ctx.conn.execute(
            "SELECT id, title, master_asset_id, status FROM artwork WHERE id = %s",
            (d["source_artwork_id"],),
        ).fetchone()
        if row:
            src = {"id": row[0], "title": row[1], "image": row[2], "status": row[3]}
    refs = ctx.conn.execute(
        """SELECT r.id, r.asset_id, r.artwork_id, r.role, r.strength, r.note, r.active,
                  coalesce(w.title, 'uploaded image'), r.created_by, r.created_at
           FROM studio_reference r LEFT JOIN artwork w ON w.id = r.artwork_id
           WHERE r.design_id = %s ORDER BY r.active DESC, r.created_at""",
        (design_id,),
    ).fetchall()
    return {
        "id": d["id"],
        "title": d["title"],
        "brief": d["brief"],
        "mode": d["mode"],
        "status": d["status"],
        "lead_version_id": d["lead_version_id"],
        "source": src,
        "versions": _versions(ctx, design_id),
        "references": [
            {
                "id": r[0],
                "asset_id": r[1],
                "artwork_id": r[2],
                "role": r[3],
                "strength": r[4],
                "note": r[5],
                "active": r[6],
                "label": r[7],
                "created_by": r[8],
                "created_at": r[9],
            }
            for r in refs
        ],
        "passes": _passes(ctx, design_id),
        "layouts": _layouts(ctx, design_id),
        "arrangements": _arrangements(ctx, design_id),
        "layered": layered_docs(ctx, design_id),
        "max_refs": sdb.MAX_REFS,
    }


@router.put("/designs/{design_id}")
def update_design(design_id: UUID, body: DesignUpdate, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    changes = body.model_dump(exclude={"actor"}, exclude_none=True)
    for k, v in changes.items():
        ctx.conn.execute(
            f"UPDATE studio_design SET {k} = %s, updated_at = now() WHERE id = %s",  # noqa: S608
            (v.strip() if isinstance(v, str) else v, design_id),
        )
    ctx.audit(actor, "studio.design_updated", str(design_id), changes)
    return get_design(design_id, ctx)


@router.post("/designs/{design_id}/lead")
def pick_lead(design_id: UUID, body: LeadPick, ctx: DB) -> dict[str, Any]:
    """The lead design: the version layouts and follow-up work start from by default."""
    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    row = ctx.conn.execute(
        """SELECT v.number, w.status, v.state FROM studio_version v
           JOIN artwork w ON w.id = v.artwork_id
           WHERE v.id = %s AND v.design_id = %s""",
        (body.version_id, design_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "that version is not part of this design")
    if row[1] == "quarantined":
        raise HTTPException(409, "that version is held by an exclusion")
    if row[2] != "accepted":
        raise HTTPException(409, "accept this edit before making it the lead design")
    ctx.conn.execute(
        "UPDATE studio_design SET lead_version_id = %s, updated_at = now() WHERE id = %s",
        (body.version_id, design_id),
    )
    ctx.audit(
        actor,
        "studio.lead_selected",
        str(design_id),
        {"version_id": str(body.version_id), "number": row[0]},
    )
    return get_design(design_id, ctx)


# ---- references ---------------------------------------------------------------------------


@router.post("/designs/{design_id}/references")
def add_reference(design_id: UUID, body: RefCreate, ctx: DB) -> dict[str, Any]:
    """Use library art (its master image) or an existing image as a reference."""
    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    if (body.artwork_id is None) == (body.asset_id is None):
        raise HTTPException(422, "give an artwork or an image, not both")
    asset_id = body.asset_id
    if body.artwork_id is not None:
        _owned(ctx, "artwork", body.artwork_id)
        row = ctx.conn.execute(
            "SELECT master_asset_id FROM artwork WHERE id = %s", (body.artwork_id,)
        ).fetchone()
        assert row is not None  # noqa: S101
        asset_id = row[0]
    else:
        assert asset_id is not None  # noqa: S101
        _owned(ctx, "asset", asset_id)
    r = ctx.conn.execute(
        """INSERT INTO studio_reference (business_id, design_id, asset_id, artwork_id, role,
               strength, note, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id""",
        (
            ctx.business_id,
            design_id,
            asset_id,
            body.artwork_id,
            body.role,
            body.strength,
            body.note.strip(),
            actor,
        ),
    ).fetchone()
    assert r is not None  # noqa: S101
    ctx.audit(
        actor,
        "studio.reference_added",
        str(design_id),
        {"reference": str(r[0]), "role": body.role, "strength": body.strength},
    )
    return get_design(design_id, ctx)


@router.post(
    "/designs/{design_id}/references/upload",
    openapi_extra={
        "requestBody": {
            "content": {"image/png": {}, "image/jpeg": {}, "image/webp": {}},
            "required": True,
        }
    },
)
async def upload_reference(
    design_id: UUID,
    request: Request,
    ctx: DB,
    actor: Annotated[str, Query(min_length=1, max_length=60)],
    role: Role,
    strength: Annotated[int, Query(ge=0, le=100)] = 60,
    note: Annotated[str, Query(max_length=300)] = "",
) -> dict[str, Any]:
    """An image from your computer as a reference. Re-encoded as PNG (metadata dropped).
    Its rights are unknown, so versions made with it need a rights review."""
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    who = ctx.actor(actor)
    _design_or_404(ctx, design_id)
    data = await request.body()
    if not data or len(data) > MAX_UPLOAD:
        raise HTTPException(413 if data else 422, "send one image of at most 15 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 40_000_000:
                raise HTTPException(413, "image too large (over 40 megapixels)")
            clean = im.convert("RGBA")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "that file is not an image this app can read") from None
    root = asset_root(ctx)
    tmp = root / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    path = tmp / f"upload-{uuidlib.uuid4().hex}.png"
    clean.save(path, "PNG", optimize=True)
    try:
        stored = store_file(root, path)
    finally:
        path.unlink(missing_ok=True)
    asset = record_asset(
        ctx.conn,
        stored,
        AssetLineage(
            business_id=ctx.business_id,
            kind="reference_upload",
            brief=f"Studio reference ({role}) uploaded by {who}",
            prompt="uploaded",
            prompt_version="upload",
            provider="upload",
            license_terms="Uploaded by a person; rights unknown until they say otherwise.",
            created_by=who,
        ),
    )
    ctx.conn.execute(
        """INSERT INTO studio_reference (business_id, design_id, asset_id, role, strength,
               note, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (ctx.business_id, design_id, asset, role, strength, note.strip(), who),
    )
    ctx.audit(who, "studio.reference_uploaded", str(design_id), {"asset": str(asset)})
    return get_design(design_id, ctx)


@router.put("/references/{ref_id}")
def update_reference(ref_id: UUID, body: RefUpdate, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _owned(ctx, "studio_reference", ref_id)
    changes = body.model_dump(exclude={"actor"}, exclude_none=True)
    for k, v in changes.items():
        ctx.conn.execute(
            f"UPDATE studio_reference SET {k} = %s WHERE id = %s",  # noqa: S608
            (v.strip() if isinstance(v, str) else v, ref_id),
        )
    row = ctx.conn.execute(
        "SELECT design_id FROM studio_reference WHERE id = %s", (ref_id,)
    ).fetchone()
    assert row is not None  # noqa: S101
    ctx.audit(actor, "studio.reference_updated", str(ref_id), changes)
    return get_design(row[0], ctx)


# ---- passes -------------------------------------------------------------------------------


def restyle_text(ctx: Ctx, blend: vs.StyleBlend | None, *, area: bool = False) -> tuple[str, str]:
    """A Studio restyle's instruction and its label, from a style blend (ADR 0034)."""
    if blend is None or blend.empty():
        return "", ""
    lib = sl.full_library(blend, sl.load_library(ctx.conn, ctx.business_id))
    unknown = [p.key for p in blend.picks if p.key not in lib]
    if unknown:
        raise HTTPException(422, f"no visual style named {unknown[0]}")
    try:
        text = vs.restyle_instruction(blend, lib, area=area)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return text, vs.short_text(blend, lib)


def _prepare(ctx: Ctx, design_id: UUID, spec: PassSpec) -> dict[str, Any]:
    _design_or_404(ctx, design_id)
    controls = spec.controls.model_dump(exclude={"restyle"})
    controls["restyle"], controls["restyle_label"] = restyle_text(ctx, spec.controls.restyle)
    if controls["restyle"] and spec.action == "generate":
        raise HTTPException(422, "a restyle starts from a version: choose one to restyle")
    if spec.controls.variant and spec.action == "generate":
        raise HTTPException(422, "a design variant starts from a version: choose one first")
    try:
        return sdb.prepare_pass(
            ctx.conn,
            design_id,
            spec.action,
            spec.base_version_id,
            controls,
            spec.count,
            spec.backend,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/designs/{design_id}/preview")
def preview_pass(design_id: UUID, body: PassSpec, ctx: DB) -> dict[str, Any]:
    """The exact instruction(s) a pass would send, and how each control is applied.
    Nothing is recorded or sent."""
    prep = _prepare(ctx, design_id, body)
    prep["note"] = (
        "Exclusions active when the pass runs are added under AVOID; the pass records them."
    )
    return prep


def _run_pass(ctx: Ctx, pass_id: UUID, actor: str) -> tuple[Any, str]:
    try:
        job = start_job(m.JobRequest(kind="studio_pass", actor=actor, pass_id=pass_id), ctx)
    except HTTPException as exc:
        return None, f"Recorded, not started: {exc.detail}"
    return job.model_dump(mode="json"), "Started."


@router.post("/designs/{design_id}/passes")
def start_pass(design_id: UUID, body: PassStart, ctx: DB) -> dict[str, Any]:
    """Record the pass exactly as previewed, then run it (one step at a time app-wide)."""
    actor = ctx.actor(body.actor)
    prep = _prepare(ctx, design_id, body)
    # The job's process reads the pass: commit it on its own connection first (same role
    # and business), as the run and research endpoints do.
    with (
        psycopg.connect(database_url(), autocommit=True, connect_timeout=5) as own,
        own.transaction(),
    ):
        own.execute("SET LOCAL ROLE factory_app")
        own.execute("SELECT set_config('app.business_id', %s, true)", (str(ctx.business_id),))
        pass_id = sdb.record_pass(own, ctx.business_id, design_id, prep, actor)
    job, message = _run_pass(ctx, pass_id, actor)
    ctx.audit(
        actor,
        "studio.pass",
        str(pass_id),
        {"design": str(design_id), "action": body.action, "started": job is not None},
    )
    return {"pass_id": pass_id, "job": job, "message": message}


@router.post("/passes/{pass_id}/run")
def run_recorded_pass(pass_id: UUID, body: m.Acting, ctx: DB) -> dict[str, Any]:
    """Start a pass that was recorded but could not start (another step was running)."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        """SELECT p.status, v.state FROM studio_pass p
           LEFT JOIN studio_version v ON v.id = p.base_version_id
           WHERE p.id = %s AND p.business_id = %s""",
        (pass_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such pass")
    if row[0] != "ready":
        raise HTTPException(409, f"this pass is {row[0]}; record a new one to run again")
    if row[1] not in (None, "accepted"):
        raise HTTPException(409, f"its starting version is {row[1]} now; record a new pass")
    job, message = _run_pass(ctx, pass_id, actor)
    return {"pass_id": pass_id, "job": job, "message": message}


# ---- products and layouts -----------------------------------------------------------------


def _registry(ctx: Ctx) -> eq.Registry:
    taxo.ensure_seed(ctx.conn, ctx.business_id)
    return eq.load(ctx.conn, ctx.business_id)


def _spec_view(mdl: eq.Model) -> dict[str, Any]:
    keep = (
        "working_area",
        "max_object_dimensions",
        "resolution_precision",
        "supported_colors_finishes",
        "technical_specifications",
    )
    return {k: mdl.specs[k] for k in keep if isinstance(mdl.specs.get(k), dict)}


@router.get("/products/{product}")
def product_options(product: ProductKey, ctx: DB) -> dict[str, Any]:
    """Dimensions, placement and processes for a product, matched against My Equipment
    (owned, planned, future and outsourced machines). Nothing is assumed owned."""
    p = st.PRODUCTS[product]
    reg = _registry(ctx)
    opts = st.equipment_options(p, reg.models, reg.holdings)
    used = {mm["id"] for o in opts for s in o["steps"] for mm in s["machines"]}
    return {
        "product": {
            "key": p.key,
            "name": p.name,
            "placement": p.placement,
            "width_in": p.width_in,
            "height_in": p.height_in,
            "area_evidence": p.area_evidence,
            "area_note": p.area_note,
            "wrap": p.wrap,
            "default_diameter_in": 2.95 if p.wrap else None,
        },
        "processes": opts,
        "machines": {
            mid: {
                "name": reg.models[mid].name,
                "type": reg.models[mid].type_slug,
                "ownership": reg.ownership(mid),
                "specs": _spec_view(reg.models[mid]),
            }
            for mid in used
        },
        "holdings": len(reg.holdings),
    }


def _layout_allowed(ctx: Ctx, art_id: UUID) -> None:
    """The same gates as `adapt`: the artwork must not match a strict exclusion now, and
    the adaptation mode must be on with room under its caps (ADR 0019, ADR 0023)."""
    from idea_factory.generation.guard import Blocked, check_source
    from idea_factory.knowledge.modes import allowance

    try:
        check_source(ctx.conn, "artwork", art_id, action="make a product layout", mode="adaptation")
    except Blocked as e:
        raise HTTPException(409, f"Not making a layout: {e}") from e
    a = allowance(ctx.conn, ctx.env, "adaptation", ctx.business_id, 1)
    if a.allowed <= 0:
        raise HTTPException(409, f"Not making a layout: {a.reason}")


@router.post("/designs/{design_id}/layouts")
def create_layout(design_id: UUID, body: LayoutCreate, ctx: DB) -> dict[str, Any]:
    """Place a version on a product's print area: a production file made locally from the
    untouched version, plus size checks against the chosen machines."""
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    actor = ctx.actor(body.actor)
    _design_or_404(ctx, design_id)
    p = st.PRODUCTS[body.product]
    if body.process not in p.processes:
        raise HTTPException(422, f"{p.name} {p.placement} uses {', '.join(p.processes)}")
    row = ctx.conn.execute(
        """SELECT v.artwork_id, w.master_asset_id, a.storage_path, w.status, w.title,
                  a.license_terms
           FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
           JOIN asset a ON a.id = w.master_asset_id
           WHERE v.id = %s AND v.design_id = %s AND v.state = 'accepted'""",
        (body.version_id, design_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "that version is not an accepted version of this design")
    art_id, master_id, rel, status, title, terms = row
    if status == "quarantined":
        raise HTTPException(409, "that version is held by an exclusion")
    _layout_allowed(ctx, art_id)
    reg = _registry(ctx)
    machines = []
    for mid in body.equipment_model_ids:
        mdl = reg.models.get(str(mid))
        if mdl is None:
            raise HTTPException(404, "no such machine")
        machines.append(mdl)
    diameter = body.diameter_in or (2.95 if p.wrap else None)
    width = body.width_in or (st.wrap_width(diameter, 0.25) if p.wrap and diameter else p.width_in)
    height = body.height_in or p.height_in
    root = asset_root(ctx)
    master = root / rel
    if not master.exists():
        raise HTTPException(409, f"the version's file is missing from the asset store: {rel}")
    out, ops = st.render_layout(
        master,
        root / "_tmp",
        width_in=width,
        height_in=height,
        scale=body.scale,
        offset_x_in=body.offset_x_in,
        offset_y_in=body.offset_y_in,
        repeat=body.repeat,
        knock_out_bg=body.remove_background,
    )
    try:
        stored = store_file(root, out)
    finally:
        out.unlink(missing_ok=True)
    fit = st.equipment_checks(p, width, height, diameter, machines)
    place = next(o for o in ops if o["op"] == "place")
    if place["effective_dpi"] < 150:
        fit.append(
            {
                "machine": "",
                "spec": "resolution",
                "evidence": "measured",
                "level": "problem",
                "detail": f"the art prints at {place['effective_dpi']} dpi at this size "
                "(enlarged); redraw larger or shrink the placement",
            }
        )
    chain = st.process_chain(body.process, list(reg.models.values()), reg.holdings)
    checks = {
        "fit": fit,
        "chain": chain,
        "notes": list(st.PROCESSES[body.process].notes),
        "equipment": [
            {"id": mm.id, "name": mm.name, "ownership": reg.ownership(mm.id)} for mm in machines
        ],
        "verified": False,
    }
    asset_id = record_asset(
        ctx.conn,
        stored,
        AssetLineage(
            business_id=ctx.business_id,
            kind="production_file",
            brief=f"{title}: {p.name} {p.placement} ({body.process})",
            prompt="layout: " + ", ".join(o["op"] for o in ops),
            prompt_version="studio-layout-v1",
            provider="local",
            license_terms=terms,
            created_by=actor,
            parent_id=master_id,
        ),
    )
    lr = ctx.conn.execute(
        """INSERT INTO studio_layout (business_id, design_id, version_id, artwork_id, product,
               equipment_model_id, process, print_area, placement, checks, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            ctx.business_id,
            design_id,
            body.version_id,
            art_id,
            p.key,
            machines[0].id if machines else None,
            body.process,
            Jsonb(
                {
                    "width_in": width,
                    "height_in": height,
                    "diameter_in": diameter,
                    "evidence": "person" if body.width_in else p.area_evidence,
                    "note": p.area_note,
                }
            ),
            Jsonb(
                {
                    "scale": body.scale,
                    "offset_x_in": body.offset_x_in,
                    "offset_y_in": body.offset_y_in,
                    "repeat": body.repeat,
                    "remove_background": body.remove_background,
                }
            ),
            Jsonb(checks),
            actor,
        ),
    ).fetchone()
    assert lr is not None  # noqa: S101
    ctx.conn.execute(
        """INSERT INTO product_adaptation (business_id, artwork_id, product_kind, placement,
               method, purpose, asset_id, operations, created_by, layout_id)
           VALUES (%s, %s, %s, %s, %s, 'production', %s, %s, %s, %s)""",
        (
            ctx.business_id,
            art_id,
            p.key,
            p.placement,
            body.process,
            asset_id,
            Jsonb(ops),
            actor,
            lr[0],
        ),
    )
    ctx.conn.execute("UPDATE studio_design SET updated_at = now() WHERE id = %s", (design_id,))
    ctx.audit(
        actor,
        "studio.layout_created",
        str(lr[0]),
        {"design": str(design_id), "product": p.key, "process": body.process},
    )
    return get_design(design_id, ctx)


@router.post("/layouts/{layout_id}/status")
def layout_status(layout_id: UUID, body: LayoutStatus, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _owned(ctx, "studio_layout", layout_id)
    row = ctx.conn.execute(
        "UPDATE studio_layout SET status = %s WHERE id = %s RETURNING design_id",
        (body.status, layout_id),
    ).fetchone()
    assert row is not None  # noqa: S101
    ctx.audit(actor, "studio.layout_status", str(layout_id), {"status": body.status})
    return get_design(row[0], ctx)


@router.post("/layouts/{layout_id}/mockup")
def layout_mockup(layout_id: UUID, body: m.Acting, ctx: DB) -> dict[str, Any]:
    """A product mockup of the layout (one image call), stored apart from the art."""
    actor = ctx.actor(body.actor)
    _owned(ctx, "studio_layout", layout_id)
    job = start_job(m.JobRequest(kind="studio_mockup", actor=actor, layout_id=layout_id), ctx)
    return {"job": job.model_dump(mode="json")}
