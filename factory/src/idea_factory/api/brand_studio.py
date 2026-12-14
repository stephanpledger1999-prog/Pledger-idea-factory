"""Brand Studio endpoints (ADR 0037): one workspace per brand.

Everything a person does here is recorded in the audit log with the brand's id, which is
what the History tab shows. Nothing here calls a model: generation (next scene, section
regeneration, variations) runs as app jobs, and every AI write goes through the lock checks
in knowledge/brand_studio.py.
"""

from __future__ import annotations

import base64
import binascii
import io
import tempfile
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from idea_factory.api.context import DB, Ctx
from idea_factory.api.models import Acting
from idea_factory.api.routes import asset_root
from idea_factory.knowledge import brand_studio as bs
from idea_factory.knowledge import projects as pj

router = APIRouter(prefix="/api")

MemoryRole = Literal[
    "primary",
    "style",
    "subject",
    "character",
    "composition",
    "color",
    "typography",
    "supporting",
    "excluded",
]
AssetRole = Literal[
    "primary_logo",
    "secondary_logo",
    "wordmark",
    "emblem",
    "monogram",
    "sleeve_graphic",
    "neck_label",
    "pattern",
    "typography",
    "palette",
    "packaging",
    "hero_artwork",
    "reference",
    "other",
]
ApprovalStatus = Literal[
    "concept",
    "draft",
    "needs_revision",
    "shortlisted",
    "approved",
    "official",
    "production_ready",
    "archived",
    "rejected",
]
UPLOAD_SUFFIX = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
MAX_UPLOAD = 25_000_000


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, bs.DuplicateBrandError):
        return HTTPException(409, {"message": str(exc), "existing_brand_id": str(exc.existing)})
    if isinstance(exc, bs.LockedError):
        return HTTPException(409, str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc).strip("'\""))
    return HTTPException(422, str(exc))


def _brand(ctx: Ctx, brand: UUID, *, live: bool = True) -> tuple[Any, ...]:
    row = ctx.conn.execute(
        "SELECT id, name, status, lifecycle_stage FROM brand WHERE id = %s AND business_id = %s",
        (brand, ctx.business_id),
    ).fetchone()
    if row is None or row[2] == "deleted":
        raise HTTPException(404, "no such brand")
    if live and row[2] == "trashed":
        raise HTTPException(409, "this brand is in the trash: restore it first")
    return tuple(row)


def _audit(ctx: Ctx, actor: str, action: str, brand: UUID, details: dict[str, Any]) -> None:
    ctx.audit(actor, action, str(brand), {"brand_id": str(brand), **details})


# ---- uploads ---------------------------------------------------------------------------------


class FileIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    data_base64: str = Field(min_length=8, max_length=34_000_000)


def _store(ctx: Ctx, f: FileIn) -> Any:
    """Check an uploaded image and put it in the content-addressed asset store."""
    from PIL import Image, UnidentifiedImageError

    from idea_factory.knowledge.assets import store_file

    try:
        raw = base64.b64decode(f.data_base64.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, f"{f.filename}: not valid base64") from exc
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, f"{f.filename}: images up to 25 MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            fmt = im.format or ""
            im.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(422, f"{f.filename}: not a readable image") from exc
    if fmt not in UPLOAD_SUFFIX:
        raise HTTPException(422, f"{f.filename}: upload a PNG, JPEG or WebP image")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"upload{UPLOAD_SUFFIX[fmt]}"
        src.write_bytes(raw)
        return store_file(asset_root(ctx), src)


def import_artwork(
    ctx: Ctx,
    f: FileIn,
    *,
    actor: str,
    title: str,
    owned: bool,
    brand: UUID | None,
    mode: str = "imported",
    note: str = "",
) -> UUID:
    """A person's existing artwork as an artwork record (so the Studio, layers, mockups and
    DNA can use it). 'owned' records the person's statement that it is theirs; otherwise
    anything made from it needs a rights review. The file is stored unchanged."""
    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork

    stored = _store(ctx, f)
    clean = " ".join(title.split())[:120] or Path(f.filename).stem[:120] or "Imported artwork"
    return record_artwork(
        ctx.conn,
        asset_root(ctx),
        stored,
        ArtworkInput(
            business_id=ctx.business_id,
            title=clean,
            description=note or f"Imported by {actor} from {f.filename}",
            mode=mode,
            style="as imported",
            subject=clean,
            prompt="",
            brief={
                "imported": {"filename": f.filename[:200], "by": actor, "owned": owned},
                "prompt_version": "brand-import-v1",
            },
            provider=pj.UPLOAD_PROVIDER,
            ip_basis="original" if owned else "reference_inspired",
            ip_references=[]
            if owned
            else [
                {"work": f.filename[:200], "owner": "unknown", "elements": "uploaded by a person"}
            ],
            brand_id=brand,
            created_by=actor,
            license_terms=(
                f"Imported by {actor}, who stated they own it."
                if owned
                else "Uploaded by a person. Rights not verified: work derived from it "
                "needs a rights review."
            ),
        ),
    )


# ---- brands ----------------------------------------------------------------------------------


class CreateBrand(Acting):
    name: str = Field(min_length=2, max_length=80)
    slogan: str = Field(default="", max_length=120)
    direction: str = Field(default="", max_length=2000)
    allow_duplicate: bool = False


class BrandListItem(BaseModel):
    id: UUID
    name: str
    status: str
    stage: str
    slogan: str
    cover_asset_id: UUID | None
    artwork_count: int
    asset_count: int


@router.get("/brand-studio")
def list_studio_brands(ctx: DB, include: str = "active") -> list[BrandListItem]:
    """Brands for the Brand Studio. include: active (default, also archived) | archived |
    all (also trashed)."""
    statuses = {
        "active": ["active", "archived"],
        "archived": ["archived"],
        "all": ["active", "archived", "trashed"],
    }.get(include, ["active", "archived"])
    rows = ctx.conn.execute(
        """SELECT b.id, b.name, b.status, b.lifecycle_stage,
                  coalesce((SELECT v.content->>'text' FROM brand_section s
                            JOIN brand_section_version v ON v.brand_id = s.brand_id
                             AND v.section = s.section AND v.version = s.current_version
                            WHERE s.brand_id = b.id AND s.section = 'slogan'),
                           (SELECT c.concept->>'tagline' FROM brand_concept c
                            WHERE c.brand_id = b.id ORDER BY version DESC LIMIT 1), ''),
                  coalesce(
                    (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
                     FROM collection k JOIN collection_member m ON m.collection_id = k.id
                     JOIN artwork w ON w.id = m.artwork_id
                     WHERE k.brand_id = b.id AND k.kind = 'project'
                       AND k.parent_collection_id IS NULL AND m.state = 'member'
                       AND w.status <> 'quarantined'
                     ORDER BY m.featured DESC, (k.cover_artwork_id = w.id) DESC, m.position
                     LIMIT 1),
                    (SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id) FROM artwork w
                     WHERE w.brand_id = b.id AND w.status <> 'quarantined'
                     ORDER BY (w.mode = 'logo') DESC, w.created_at LIMIT 1)),
                  (SELECT count(*) FROM collection k JOIN collection_member m
                     ON m.collection_id = k.id
                   WHERE k.brand_id = b.id AND k.kind = 'project'
                     AND k.parent_collection_id IS NULL AND m.artwork_id IS NOT NULL
                     AND m.state = 'member'),
                  (SELECT count(*) FROM brand_asset a WHERE a.brand_id = b.id
                     AND a.state = 'active')
           FROM brand b WHERE b.business_id = %s AND b.status = ANY(%s)
             AND b.lifecycle_stage <> 'quarantined'
           ORDER BY (b.status = 'active') DESC, b.updated_at DESC""",
        (ctx.business_id, statuses),
    ).fetchall()
    return [
        BrandListItem(
            id=r[0],
            name=r[1],
            status=r[2],
            stage=r[3],
            slogan=r[4] or "",
            cover_asset_id=r[5],
            artwork_count=int(r[6]),
            asset_count=int(r[7]),
        )
        for r in rows
    ]


@router.post("/brand-studio")
def create_brand(body: CreateBrand, ctx: DB) -> dict[str, Any]:
    """Create a brand by hand. A brand with the same name (ignoring case and spacing) is
    reported (409 with its id) unless allow_duplicate is set, so brands aren't doubled."""
    actor = ctx.actor(body.actor)
    try:
        brand = bs.create_brand(
            ctx.conn,
            ctx.business_id,
            name=body.name,
            by=actor,
            slogan=body.slogan,
            direction=body.direction,
            allow_duplicate=body.allow_duplicate,
        )
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.create", brand, {"name": body.name})
    return workspace(brand, ctx)


@router.get("/brand-studio/find")
def find_brand(name: str, ctx: DB) -> dict[str, Any]:
    found = bs.find_brand_by_name(ctx.conn, ctx.business_id, name)
    return {"brand_id": str(found) if found else None}


@router.get("/brand-studio/{brand_id}")
def workspace(brand_id: UUID, ctx: DB) -> dict[str, Any]:
    """Everything the brand workspace shows, in one read. Opening a brand the incubator made
    fills its empty identity sections from the incubator concept and gathers its artwork
    into the brand workspace (both recorded, nothing else changes)."""
    bid, name, status, stage = _brand(ctx, brand_id, live=False)
    c = ctx.conn
    ws: UUID | None
    if status != "trashed":
        seeded = bs.seed_from_concept(c, ctx.business_id, brand_id)
        ws = bs.ensure_workspace(c, ctx.business_id, brand_id, "factory")
        if seeded:
            ctx.audit(
                "factory",
                "brand.sections_imported",
                str(brand_id),
                {"brand_id": str(brand_id), "sections": seeded},
            )
    else:
        ws = bs.workspace_id(c, ctx.business_id, brand_id)
    sections = bs.sections_view(c, brand_id)
    assets = bs.assets_view(c, brand_id)
    members = _members(ctx, ws) if ws else []
    collections = _collections(ctx, brand_id, ws)
    products = _products(ctx, [m["artwork_id"] for m in members if m["artwork_id"]], brand_id)
    filled = {s["key"] for s in sections if s["content"] and not bs.is_empty(s["content"])}
    have_roles = {a["role"] for a in assets if a["official"]}
    steps = [
        {
            "key": "identity",
            "label": "Write the brand's name, slogan and philosophy",
            "done": {"name", "slogan", "philosophy"} <= filled,
        },
        {
            "key": "logo",
            "label": "Add the primary logo and choose its official version",
            "done": "primary_logo" in have_roles,
        },
        {"key": "palette", "label": "Set the colour palette", "done": "palette" in filled},
        {"key": "typography", "label": "Describe the typography", "done": "typography" in filled},
        {
            "key": "artwork",
            "label": "Add the brand's artwork",
            "done": any(m["artwork_id"] for m in members),
        },
        {
            "key": "memory",
            "label": "Mark the artwork that represents the brand (primary inspiration)",
            "done": any(m["role"] == "primary" for m in members),
        },
        {"key": "collection", "label": "Start the first collection", "done": bool(collections)},
        {"key": "mockup", "label": "Put a design on a product", "done": bool(products)},
    ]
    concept = c.execute(
        "SELECT concept, version FROM brand_concept WHERE brand_id = %s ORDER BY version DESC "
        "LIMIT 1",
        (brand_id,),
    ).fetchone()
    return {
        "id": bid,
        "name": name,
        "status": status,
        "stage": stage,
        "workspace_id": ws,
        "sections": sections,
        "assets": assets,
        "asset_roles": bs.ASSET_ROLES,
        "memory_roles": bs.MEMORY_ROLES,
        "approval_statuses": list(bs.APPROVAL),
        "members": members,
        "collections": collections,
        "products": products,
        "next_steps": steps,
        "guidance": bs.brand_guidance(c, ctx.business_id, brand_id),
        "concept_version": concept[1] if concept else None,
        "trash": bs.trash_view(c, ctx.business_id, brand_id),
    }


def _members(ctx: Ctx, project: UUID) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT m.id, m.artwork_id, m.asset_id, m.reference_role, m.reference_strength,
                  m.featured, m.position, coalesce(w.title, a.brief, 'image'),
                  coalesce(w.thumbnail_asset_id, w.master_asset_id, a.id), w.mode, w.status,
                  w.ip_basis, w.width, w.height, m.added_by, m.added_at,
                  ap.status, coalesce(ap.locked, false), w.parent_artwork_id
           FROM collection_member m LEFT JOIN artwork w ON w.id = m.artwork_id
           LEFT JOIN asset a ON a.id = m.asset_id
           LEFT JOIN approval_state ap ON ap.subject_kind = 'artwork' AND ap.subject_id = w.id
           WHERE m.collection_id = %s AND m.state = 'member'
             AND (m.artwork_id IS NOT NULL OR m.asset_id IS NOT NULL)
             AND (w.id IS NULL OR w.status <> 'quarantined')
           ORDER BY m.featured DESC, m.position, m.added_at""",
        (project,),
    ).fetchall()
    return [
        {
            "member_id": r[0],
            "artwork_id": r[1],
            "asset_id": r[2],
            "role": r[3],
            "strength": float(r[4]),
            "featured": bool(r[5]),
            "position": r[6],
            "title": r[7],
            "image": r[8],
            "mode": r[9],
            "library_status": r[10],
            "ip_basis": r[11],
            "width": r[12],
            "height": r[13],
            "added_by": r[14],
            "added_at": r[15],
            "approval": r[16],
            "locked": bool(r[17]),
            "parent_artwork_id": r[18],
        }
        for r in rows
    ]


def _collections(ctx: Ctx, brand: UUID, ws: UUID | None) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT k.id, k.name, k.description, k.kind, k.parent_collection_id, k.status,
                  k.cover_artwork_id,
                  coalesce((SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
                            FROM artwork w WHERE w.id = k.cover_artwork_id), NULL),
                  array_remove(array_agg(m.artwork_id ORDER BY m.featured DESC, m.position),
                               NULL),
                  array_remove(array_agg(m.id ORDER BY m.featured DESC, m.position)
                               FILTER (WHERE m.artwork_id IS NOT NULL), NULL),
                  k.created_at
           FROM collection k
           LEFT JOIN collection_member m ON m.collection_id = k.id AND m.state = 'member'
           WHERE k.brand_id = %s AND k.business_id = %s AND k.status <> 'trashed'
             AND k.id IS DISTINCT FROM %s
           GROUP BY k.id ORDER BY k.parent_collection_id NULLS FIRST, k.created_at""",
        (brand, ctx.business_id, ws),
    ).fetchall()
    return [
        {
            "id": r[0],
            "name": r[1],
            "description": r[2],
            "kind": r[3],
            "parent_id": r[4],
            "status": r[5],
            "cover_artwork_id": r[6],
            "cover_asset_id": r[7],
            "artwork_ids": list(r[8] or []),
            "member_ids": list(r[9] or []),
            "created_at": r[10],
        }
        for r in rows
    ]


def _products(ctx: Ctx, artwork_ids: list[UUID], brand: UUID) -> list[dict[str, Any]]:
    """Product layouts, front/back showcases and product files made from the brand's
    artwork (or tagged with the brand)."""
    if not artwork_ids:
        return []
    c = ctx.conn
    out: list[dict[str, Any]] = []
    for r in c.execute(
        """SELECT s.id, s.name, s.garment, s.color,
                  ARRAY(SELECT DISTINCT (l->>'artwork_id')::uuid FROM jsonb_array_elements(
                          coalesce(s.front->'layers', '[]') || coalesce(s.back->'layers', '[]')) l
                        WHERE l->>'artwork_id' IS NOT NULL),
                  s.showcase_asset_id, s.created_at
           FROM studio_showcase s WHERE s.business_id = %s
             AND EXISTS (SELECT 1 FROM jsonb_array_elements(
                           coalesce(s.front->'layers', '[]') || coalesce(s.back->'layers', '[]')) l
                         WHERE l->>'artwork_id' = ANY(%s))
           ORDER BY s.created_at DESC LIMIT 60""",
        (ctx.business_id, [str(a) for a in artwork_ids]),
    ).fetchall():
        out.append(
            {
                "kind": "showcase",
                "id": r[0],
                "name": r[1],
                "product": r[2],
                "color": r[3],
                "artwork_ids": list(r[4] or []),
                "image": r[5],
                "created_at": r[6],
            }
        )
    for r in c.execute(
        """SELECT a.id, a.product_kind, a.placement, a.purpose, a.asset_id, a.artwork_id,
                  a.status, a.created_at
           FROM product_adaptation a WHERE a.business_id = %s AND a.artwork_id = ANY(%s)
           ORDER BY a.created_at DESC LIMIT 60""",
        (ctx.business_id, artwork_ids),
    ).fetchall():
        out.append(
            {
                "kind": "mockup" if r[3] == "mockup" else "production_file",
                "id": r[0],
                "name": f"{r[1]} ({r[2]})",
                "product": r[1],
                "color": None,
                "artwork_ids": [r[5]],
                "image": r[4],
                "created_at": r[7],
                "status": r[6],
            }
        )
    return out


class SectionIn(Acting):
    content: dict[str, Any]
    note: str = Field(default="", max_length=500)


@router.put("/brand-studio/{brand_id}/sections/{section}")
def save_section(brand_id: UUID, section: str, body: SectionIn, ctx: DB) -> dict[str, Any]:
    """A person edits one section. Only that section gets a new version."""
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        v = bs.save_section(
            ctx.conn,
            ctx.business_id,
            brand_id,
            section,
            body.content,
            source="person",
            by=actor,
            note=body.note,
        )
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.section", brand_id, {"section": section, "version": v})
    return {"section": section, "version": v, "sections": bs.sections_view(ctx.conn, brand_id)}


class VersionIn(Acting):
    version: int = Field(ge=1)


@router.post("/brand-studio/{brand_id}/sections/{section}/restore")
def restore_section(brand_id: UUID, section: str, body: VersionIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        bs.restore_section(ctx.conn, ctx.business_id, brand_id, section, body.version)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    _audit(
        ctx, actor, "brand.section_restore", brand_id, {"section": section, "version": body.version}
    )
    return {"sections": bs.sections_view(ctx.conn, brand_id)}


class LockIn(Acting):
    locked: bool


@router.post("/brand-studio/{brand_id}/sections/{section}/lock")
def lock_section(brand_id: UUID, section: str, body: LockIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        bs.lock_section(ctx.conn, ctx.business_id, brand_id, section, body.locked, actor)
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.section_lock", brand_id, {"section": section, "locked": body.locked})
    return {"sections": bs.sections_view(ctx.conn, brand_id)}


class StatusIn(Acting):
    status: Literal["active", "archived"]


@router.post("/brand-studio/{brand_id}/status")
def set_status(brand_id: UUID, body: StatusIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        old = bs.set_brand_status(ctx.conn, ctx.business_id, brand_id, body.status, actor)
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.status", brand_id, {"from": old, "to": body.status})
    return {"status": body.status}


class DuplicateIn(Acting):
    name: str = Field(min_length=2, max_length=80)


@router.post("/brand-studio/{brand_id}/duplicate")
def duplicate(brand_id: UUID, body: DuplicateIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        new = bs.duplicate_brand(ctx.conn, ctx.business_id, brand_id, name=body.name, by=actor)
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.duplicate", brand_id, {"new_brand_id": str(new)})
    _audit(ctx, actor, "brand.duplicated_from", new, {"source_brand_id": str(brand_id)})
    return {"brand_id": str(new)}


@router.post("/brand-studio/{brand_id}/trash")
def trash_brand(brand_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    """Move the brand to the trash (restorable). Its artwork stays in the library."""
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    try:
        item = bs.trash_brand(ctx.conn, ctx.business_id, brand_id, actor)
    except bs.BrandError as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.trash", brand_id, {"trash_id": str(item)})
    return {"trash_id": str(item)}


# ---- assets ----------------------------------------------------------------------------------


class AssetIn(Acting):
    role: AssetRole
    name: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=2000)
    preserve: str = Field(default="", max_length=1000)
    file: FileIn | None = None
    artwork_id: UUID | None = None
    data: dict[str, Any] | None = None
    owned: bool = True


def _version_source(
    ctx: Ctx, brand: UUID, role: str, name: str, body: AssetIn | AssetVersionIn, actor: str
) -> dict[str, Any]:
    """What a new asset version points at: an upload (stored as artwork for images that go on
    products, or as a plain reference image), an existing artwork, or data."""
    if body.file is not None:
        if role == "reference":
            from idea_factory.api.projects import store_upload

            aid = store_upload(ctx, body.file.data_base64, name or body.file.filename, actor)
            return {"asset_id": aid, "source": "upload"}
        art = import_artwork(
            ctx,
            body.file,
            actor=actor,
            title=name or body.file.filename,
            owned=body.owned,
            brand=brand,
            mode="logo" if role in bs.LOGO_ROLES else "brand_asset",
        )
        return {"artwork_id": art, "source": "upload"}
    if body.artwork_id is not None:
        return {"artwork_id": body.artwork_id, "source": "artwork"}
    if body.data:
        return {"data": body.data, "source": "person"}
    raise HTTPException(422, "upload a file, pick an artwork or give the data")


@router.post("/brand-studio/{brand_id}/assets")
def add_asset(brand_id: UUID, body: AssetIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    name = body.name or bs.ASSET_ROLES[body.role]
    try:
        aid = bs.create_asset(
            ctx.conn,
            ctx.business_id,
            brand_id,
            role=body.role,
            name=name,
            by=actor,
            notes=body.notes,
            preserve=body.preserve,
        )
        src = _version_source(ctx, brand_id, body.role, name, body, actor)
        v = bs.add_asset_version(ctx.conn, ctx.business_id, aid, by=actor, **src)
        if src.get("artwork_id"):
            _join_workspace(ctx, brand_id, [src["artwork_id"]], actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    _audit(
        ctx,
        actor,
        "brand.asset_add",
        brand_id,
        {"asset": str(aid), "role": body.role, "version": v},
    )
    return {"asset_id": str(aid), "assets": bs.assets_view(ctx.conn, brand_id)}


def _asset_brand(ctx: Ctx, asset: UUID) -> tuple[UUID, str, str]:
    row = ctx.conn.execute(
        "SELECT brand_id, role, name FROM brand_asset WHERE id = %s AND business_id = %s",
        (asset, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such brand asset")
    return UUID(str(row[0])), str(row[1]), str(row[2])


class AssetEdit(Acting):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    preserve: str | None = Field(default=None, max_length=1000)
    role: AssetRole | None = None


@router.put("/brand-studio/assets/{asset_id}")
def edit_asset(asset_id: UUID, body: AssetEdit, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    brand, _, _ = _asset_brand(ctx, asset_id)
    changes = body.model_dump(exclude={"actor"}, exclude_none=True)
    if not changes:
        raise HTTPException(422, "nothing to change")
    sets = ", ".join(f"{k} = %s" for k in changes)
    ctx.conn.execute(
        f"UPDATE brand_asset SET {sets}, updated_at = now() WHERE id = %s",  # noqa: S608 - fixed keys
        [*changes.values(), asset_id],
    )
    _audit(ctx, actor, "brand.asset_edit", brand, {"asset": str(asset_id), **changes})
    return {"assets": bs.assets_view(ctx.conn, brand)}


class AssetVersionIn(Acting):
    file: FileIn | None = None
    artwork_id: UUID | None = None
    data: dict[str, Any] | None = None
    note: str = Field(default="", max_length=500)
    owned: bool = True
    make_official: bool = False


@router.post("/brand-studio/assets/{asset_id}/versions")
def add_asset_version(asset_id: UUID, body: AssetVersionIn, ctx: DB) -> dict[str, Any]:
    """Replace or update an asset: a new version; the earlier ones (and the original) stay.
    It only becomes official when the person says so."""
    actor = ctx.actor(body.actor)
    brand, role, name = _asset_brand(ctx, asset_id)
    _brand(ctx, brand)
    try:
        src = _version_source(ctx, brand, role, name, body, actor)
        v = bs.add_asset_version(
            ctx.conn, ctx.business_id, asset_id, by=actor, note=body.note, **src
        )
        if body.make_official:
            bs.set_official(ctx.conn, ctx.business_id, asset_id, v)
        if src.get("artwork_id"):
            _join_workspace(ctx, brand, [src["artwork_id"]], actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    _audit(
        ctx,
        actor,
        "brand.asset_version",
        brand,
        {"asset": str(asset_id), "version": v, "official": body.make_official},
    )
    return {"version": v, "assets": bs.assets_view(ctx.conn, brand)}


@router.post("/brand-studio/assets/{asset_id}/official")
def set_official(asset_id: UUID, body: VersionIn, ctx: DB) -> dict[str, Any]:
    """Designate the official version (also restores an earlier one). Only a person can."""
    actor = ctx.actor(body.actor)
    brand, _, _ = _asset_brand(ctx, asset_id)
    try:
        bs.set_official(ctx.conn, ctx.business_id, asset_id, body.version)
    except LookupError as exc:
        raise _http(exc) from exc
    _audit(
        ctx, actor, "brand.asset_official", brand, {"asset": str(asset_id), "version": body.version}
    )
    return {"assets": bs.assets_view(ctx.conn, brand)}


@router.post("/brand-studio/assets/{asset_id}/trash")
def trash_asset(asset_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    brand, _, _ = _asset_brand(ctx, asset_id)
    try:
        item = bs.trash_asset(ctx.conn, ctx.business_id, asset_id, actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    _audit(ctx, actor, "brand.asset_trash", brand, {"asset": str(asset_id), "trash_id": str(item)})
    return {"trash_id": str(item), "assets": bs.assets_view(ctx.conn, brand)}


# ---- artwork ---------------------------------------------------------------------------------


def _join_workspace(
    ctx: Ctx, brand: UUID, artwork_ids: list[UUID], actor: str, role: str = "supporting"
) -> UUID:
    ws = bs.ensure_workspace(ctx.conn, ctx.business_id, brand, actor)
    pj.add_members(
        ctx.conn, ctx.business_id, ws, [("artwork", a) for a in artwork_ids], by=actor, role=role
    )
    return ws


def _target(ctx: Ctx, brand: UUID, collection: UUID | None) -> UUID | None:
    if collection is None:
        return None
    row = ctx.conn.execute(
        "SELECT brand_id, status FROM collection WHERE id = %s AND business_id = %s",
        (collection, ctx.business_id),
    ).fetchone()
    if row is None or row[1] == "trashed":
        raise HTTPException(404, "no such collection")
    return collection


class UploadArtwork(Acting):
    files: list[FileIn] = Field(min_length=1, max_length=24)
    titles: list[str] = Field(default_factory=list, max_length=24)
    collection_id: UUID | None = None
    role: MemoryRole = "supporting"
    owned: bool = True


@router.post("/brand-studio/{brand_id}/artwork/upload")
def upload_artwork(brand_id: UUID, body: UploadArtwork, ctx: DB) -> dict[str, Any]:
    """Upload existing artwork (several at once) into the brand, and optionally a collection.
    Each file becomes an artwork in the library, unchanged."""
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    target = _target(ctx, brand_id, body.collection_id)
    made = []
    for i, f in enumerate(body.files):
        title = body.titles[i] if i < len(body.titles) and body.titles[i].strip() else ""
        made.append(
            import_artwork(
                ctx,
                f,
                actor=actor,
                title=title or Path(f.filename).stem,
                owned=body.owned,
                brand=brand_id,
            )
        )
    _join_workspace(ctx, brand_id, made, actor, role=body.role)
    if target is not None:
        pj.add_members(ctx.conn, ctx.business_id, target, [("artwork", a) for a in made], by=actor)
    _audit(
        ctx,
        actor,
        "brand.artwork_upload",
        brand_id,
        {"artworks": [str(a) for a in made], "collection": str(target) if target else None},
    )
    return {"artwork_ids": [str(a) for a in made]}


class AddArtwork(Acting):
    artwork_ids: list[UUID] = Field(min_length=1, max_length=200)
    collection_id: UUID | None = None
    role: MemoryRole = "supporting"


@router.post("/brand-studio/{brand_id}/artwork")
def add_artwork(brand_id: UUID, body: AddArtwork, ctx: DB) -> dict[str, Any]:
    """Import artwork from the library. The same artwork can belong to any number of brands,
    projects and collections; nothing is copied."""
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    found = ctx.conn.execute(
        "SELECT count(*) FROM artwork WHERE id = ANY(%s) AND business_id = %s",
        (body.artwork_ids, ctx.business_id),
    ).fetchone()
    if not found or int(found[0]) != len(set(body.artwork_ids)):
        raise HTTPException(404, "an artwork was not found")
    target = _target(ctx, brand_id, body.collection_id)
    _join_workspace(ctx, brand_id, body.artwork_ids, actor, role=body.role)
    if target is not None:
        pj.add_members(
            ctx.conn, ctx.business_id, target, [("artwork", a) for a in body.artwork_ids], by=actor
        )
    _audit(
        ctx, actor, "brand.artwork_add", brand_id, {"artworks": [str(a) for a in body.artwork_ids]}
    )
    return {"added": len(body.artwork_ids)}


class BulkMembers(Acting):
    """One action on several members of a project or collection (the brand workspace is a
    project): remove (to the trash), role (creative memory), feature, unfeature, move or copy
    to another collection, or order (member_ids in their new order)."""

    project_id: UUID
    member_ids: list[UUID] = Field(min_length=1, max_length=500)
    action: Literal["remove", "role", "feature", "unfeature", "move", "copy", "order"]
    role: MemoryRole | None = None
    strength: float | None = Field(default=None, ge=0, le=1)
    target_id: UUID | None = None


@router.post("/members/bulk")
def bulk_members(body: BulkMembers, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    c = ctx.conn
    proj = c.execute(
        "SELECT brand_id, status FROM collection WHERE id = %s AND business_id = %s",
        (body.project_id, ctx.business_id),
    ).fetchone()
    if proj is None:
        raise HTTPException(404, "no such project or collection")
    rows = c.execute(
        """SELECT id, artwork_id, asset_id, idea_id FROM collection_member
           WHERE collection_id = %s AND id = ANY(%s)""",
        (body.project_id, body.member_ids),
    ).fetchall()
    if len(rows) != len(set(body.member_ids)):
        raise HTTPException(404, "a member was not found in this project")
    done = 0
    trash: list[str] = []
    if body.action == "remove":
        for r in rows:
            trash.append(str(bs.remove_member(c, ctx.business_id, body.project_id, r[0], actor)))
            done += 1
    elif body.action == "role":
        if body.role is None:
            raise HTTPException(422, "choose a role")
        strength = (
            body.strength if body.strength is not None else (0.8 if body.role == "primary" else 0.6)
        )
        done = c.execute(
            """UPDATE collection_member SET reference_role = %s, reference_strength = %s
               WHERE collection_id = %s AND id = ANY(%s)""",
            (body.role, round(strength, 2), body.project_id, body.member_ids),
        ).rowcount
    elif body.action in ("feature", "unfeature"):
        done = c.execute(
            "UPDATE collection_member SET featured = %s WHERE collection_id = %s AND id = ANY(%s)",
            (body.action == "feature", body.project_id, body.member_ids),
        ).rowcount
        if body.action == "feature":
            art = next((r[1] for r in rows if r[1]), None)
            if art:
                c.execute(
                    "UPDATE collection SET cover_artwork_id = %s WHERE id = %s",
                    (art, body.project_id),
                )
    elif body.action == "order":
        for pos, mid in enumerate(body.member_ids):
            c.execute(
                "UPDATE collection_member SET position = %s WHERE id = %s AND collection_id = %s",
                (pos, mid, body.project_id),
            )
        done = len(body.member_ids)
    else:
        if body.target_id is None:
            raise HTTPException(422, "choose where to move or copy to")
        tgt = c.execute(
            "SELECT status FROM collection WHERE id = %s AND business_id = %s",
            (body.target_id, ctx.business_id),
        ).fetchone()
        if tgt is None or tgt[0] == "trashed":
            raise HTTPException(404, "no such target")
        items = []
        for r in rows:
            for kind, val in (("artwork", r[1]), ("asset", r[2]), ("idea", r[3])):
                if val:
                    items.append((kind, UUID(str(val))))
        pj.add_members(c, ctx.business_id, body.target_id, items, by=actor)
        if body.action == "move":
            for r in rows:
                bs.remove_member(c, ctx.business_id, body.project_id, r[0], actor)
        done = len(items)
    c.execute("UPDATE collection SET updated_at = now() WHERE id = %s", (body.project_id,))
    details = body.model_dump(mode="json", exclude={"actor"}, exclude_none=True)
    if proj[0]:
        _audit(ctx, actor, f"brand.members_{body.action}", UUID(str(proj[0])), details)
    else:
        ctx.audit(actor, f"project.members_{body.action}", str(body.project_id), details)
    return {"done": done, "trash_ids": trash}


# ---- collections -----------------------------------------------------------------------------


class CollectionIn(Acting):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    parent_id: UUID | None = None
    artwork_ids: list[UUID] = Field(default_factory=list, max_length=200)
    kind: Literal["collection", "project", "album", "board"] = "collection"


@router.post("/brand-studio/{brand_id}/collections")
def create_collection(brand_id: UUID, body: CollectionIn, ctx: DB) -> dict[str, Any]:
    """A collection (or a folder inside one, with parent_id) in the brand, optionally made
    from selected artwork."""
    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    if body.parent_id is not None:
        _target(ctx, brand_id, body.parent_id)
    try:
        cid = pj.create_project(
            ctx.conn,
            ctx.business_id,
            name=body.name,
            by=actor,
            kind=body.kind,
            description=body.description,
            brand_id=brand_id,
            intake="auto",
            parent_id=body.parent_id,
        )
        if body.artwork_ids:
            pj.add_members(
                ctx.conn, ctx.business_id, cid, [("artwork", a) for a in body.artwork_ids], by=actor
            )
            _join_workspace(ctx, brand_id, body.artwork_ids, actor)
    except pj.ProjectError as exc:
        raise HTTPException(422, str(exc)) from exc
    _audit(
        ctx,
        actor,
        "brand.collection_create",
        brand_id,
        {"collection": str(cid), "name": body.name, "artworks": len(body.artwork_ids)},
    )
    return {"collection_id": str(cid)}


class CollectionEdit(Acting):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    parent_id: UUID | None = None
    clear_parent: bool = False
    brand_id: UUID | None = None
    disconnect_brand: bool = False
    cover_artwork_id: UUID | None = None


@router.put("/collections/{collection_id}")
def edit_collection(collection_id: UUID, body: CollectionEdit, ctx: DB) -> dict[str, Any]:
    """Rename, describe, nest (parent), change the cover, associate with a brand or
    disconnect from it. Works for projects and collections alike."""
    actor = ctx.actor(body.actor)
    c = ctx.conn
    row = c.execute(
        "SELECT brand_id, status FROM collection WHERE id = %s AND business_id = %s",
        (collection_id, ctx.business_id),
    ).fetchone()
    if row is None or row[1] == "trashed":
        raise HTTPException(404, "no such project or collection")
    sets: list[str] = []
    params: list[Any] = []
    if body.name is not None:
        sets += ["name = %s"]
        params.append(" ".join(body.name.split()))
    if body.description is not None:
        sets += ["description = %s", "concept = %s"]
        params += [body.description, body.description or (body.name or "")]
    if body.clear_parent:
        sets.append("parent_collection_id = NULL")
    elif body.parent_id is not None:
        if body.parent_id == collection_id:
            raise HTTPException(422, "a collection can't be inside itself")
        loop = c.execute(
            """WITH RECURSIVE up AS (SELECT id, parent_collection_id FROM collection WHERE id = %s
                 UNION SELECT k.id, k.parent_collection_id FROM collection k
                 JOIN up ON k.id = up.parent_collection_id)
               SELECT 1 FROM up WHERE id = %s""",
            (body.parent_id, collection_id),
        ).fetchone()
        if loop:
            raise HTTPException(422, "that would put the collection inside itself")
        sets.append("parent_collection_id = %s")
        params.append(body.parent_id)
    if body.disconnect_brand:
        sets.append("brand_id = NULL")
    elif body.brand_id is not None:
        _brand(ctx, body.brand_id)
        sets.append("brand_id = %s")
        params.append(body.brand_id)
    if body.cover_artwork_id is not None:
        member = c.execute(
            "SELECT 1 FROM collection_member WHERE collection_id = %s AND artwork_id = %s",
            (collection_id, body.cover_artwork_id),
        ).fetchone()
        if member is None:
            raise HTTPException(422, "the cover must be artwork in this collection")
        sets.append("cover_artwork_id = %s")
        params.append(body.cover_artwork_id)
    if not sets:
        raise HTTPException(422, "nothing to change")
    c.execute(
        f"UPDATE collection SET {', '.join(sets)}, updated_at = now() WHERE id = %s",  # noqa: S608
        [*params, collection_id],
    )
    details = body.model_dump(mode="json", exclude={"actor"}, exclude_none=True)
    for b in {row[0], body.brand_id} - {None}:
        _audit(
            ctx,
            actor,
            "brand.collection_edit",
            UUID(str(b)),
            {"collection": str(collection_id), **details},
        )
    if not row[0] and not body.brand_id:
        ctx.audit(actor, "project.edit", str(collection_id), details)
    return {"ok": True}


@router.post("/collections/{collection_id}/trash")
def trash_collection(collection_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    """Move a project or collection to the trash (restorable). Its artwork is untouched."""
    actor = ctx.actor(body.actor)
    try:
        item = bs.trash_collection(ctx.conn, ctx.business_id, collection_id, actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    brand = ctx.conn.execute(
        "SELECT brand_id FROM collection WHERE id = %s", (collection_id,)
    ).fetchone()
    if brand and brand[0]:
        _audit(
            ctx,
            actor,
            "brand.collection_trash",
            UUID(str(brand[0])),
            {"collection": str(collection_id)},
        )
    return {"trash_id": str(item)}


class MergeIn(Acting):
    source_ids: list[UUID] = Field(min_length=1, max_length=20)


@router.post("/collections/{collection_id}/merge")
def merge(collection_id: UUID, body: MergeIn, ctx: DB) -> dict[str, Any]:
    """Merge other projects/collections into this one: their members join it, and the merged
    ones go to the trash (restorable). No artwork is copied or deleted."""
    actor = ctx.actor(body.actor)
    c = ctx.conn
    if collection_id in body.source_ids:
        raise HTTPException(422, "a project can't be merged into itself")
    if (
        c.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s AND status <> 'trashed'",
            (collection_id, ctx.business_id),
        ).fetchone()
        is None
    ):
        raise HTTPException(404, "no such project or collection")
    moved = 0
    for src in body.source_ids:
        if (
            c.execute(
                "SELECT 1 FROM collection WHERE id = %s AND business_id = %s "
                "AND status <> 'trashed'",
                (src, ctx.business_id),
            ).fetchone()
            is None
        ):
            raise HTTPException(404, "a project to merge was not found")
        items = []
        for r in c.execute(
            """SELECT artwork_id, asset_id, idea_id, brand_id, character_id, universe_id,
                      adaptation_id FROM collection_member
               WHERE collection_id = %s AND state = 'member' AND note IS NULL ORDER BY position""",
            (src,),
        ).fetchall():
            for kind, val in zip(
                pj.MEMBER_KINDS, (r[0], r[2], r[1], r[3], r[4], r[5], r[6]), strict=True
            ):
                if val:
                    items.append((kind, UUID(str(val))))
        moved += pj.add_members(c, ctx.business_id, collection_id, items, by=actor)["added"]
        bs.trash_collection(c, ctx.business_id, src, actor)
    ctx.audit(
        actor,
        "project.merge",
        str(collection_id),
        {"sources": [str(s) for s in body.source_ids], "added": moved},
    )
    return {"added": moved}


class ConvertIn(Acting):
    name: str = Field(default="", max_length=80)
    allow_duplicate: bool = False


@router.post("/collections/{collection_id}/to-brand")
def convert_to_brand(collection_id: UUID, body: ConvertIn, ctx: DB) -> dict[str, Any]:
    """Make a brand from a project: a new brand whose workspace holds the project's artwork
    (with their roles). The project itself is kept and linked to the brand."""
    actor = ctx.actor(body.actor)
    c = ctx.conn
    row = c.execute(
        "SELECT name, brand_id FROM collection WHERE id = %s AND business_id = %s "
        "AND status <> 'trashed'",
        (collection_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such project")
    if row[1] is not None:
        raise HTTPException(409, "this project already belongs to a brand")
    try:
        brand = bs.create_brand(
            c,
            ctx.business_id,
            name=body.name or str(row[0]),
            by=actor,
            allow_duplicate=body.allow_duplicate,
        )
    except bs.BrandError as exc:
        raise _http(exc) from exc
    ws = bs.ensure_workspace(c, ctx.business_id, brand, actor)
    bs._copy_members(c, ctx.business_id, collection_id, ws, actor, skip_brand=brand)
    c.execute("UPDATE collection SET brand_id = %s WHERE id = %s", (brand, collection_id))
    _audit(ctx, actor, "brand.from_project", brand, {"project": str(collection_id)})
    return {"brand_id": str(brand)}


# ---- approval and trash ----------------------------------------------------------------------


class ApprovalIn(Acting):
    kind: Literal["artwork", "brand_asset", "studio_design", "layout", "showcase"]
    ids: list[UUID] = Field(min_length=1, max_length=200)
    status: ApprovalStatus | None = None
    locked: bool | None = None
    note: str = Field(default="", max_length=500)
    brand_id: UUID | None = None


@router.post("/approvals")
def set_approvals(body: ApprovalIn, ctx: DB) -> dict[str, Any]:
    """Set the approval status and/or lock of one or more items (bulk)."""
    actor = ctx.actor(body.actor)
    if body.status is None and body.locked is None:
        raise HTTPException(422, "give a status or a lock")
    out = {}
    try:
        for i in body.ids:
            out[str(i)] = bs.set_approval(
                ctx.conn,
                ctx.business_id,
                body.kind,
                i,
                by=actor,
                status=body.status,
                locked=body.locked,
                note=body.note,
            )
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    details = body.model_dump(mode="json", exclude={"actor"}, exclude_none=True)
    if body.brand_id:
        _audit(ctx, actor, "brand.approval", body.brand_id, details)
    else:
        ctx.audit(actor, "approval.set", body.kind, details)
    return {"approvals": out}


@router.get("/approvals/{kind}/{subject_id}")
def approval_history(kind: str, subject_id: UUID, ctx: DB) -> dict[str, Any]:
    rows = ctx.conn.execute(
        """SELECT status, locked, note, set_by, set_at FROM approval_event
           WHERE subject_kind = %s AND subject_id = %s ORDER BY set_at DESC, id DESC LIMIT 100""",
        (kind, subject_id),
    ).fetchall()
    cur = bs.approvals(ctx.conn, kind, [subject_id]).get(subject_id)
    return {
        "current": cur,
        "history": [
            {"status": r[0], "locked": r[1], "note": r[2], "by": r[3], "at": r[4]} for r in rows
        ],
    }


@router.get("/trash")
def trash(ctx: DB, brand_id: UUID | None = None) -> list[dict[str, Any]]:
    return bs.trash_view(ctx.conn, ctx.business_id, brand_id)


@router.post("/trash/{item_id}/restore")
def restore(item_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        got = bs.restore(ctx.conn, ctx.business_id, item_id, actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    row = ctx.conn.execute("SELECT brand_id FROM trash_item WHERE id = %s", (item_id,)).fetchone()
    if row and row[0]:
        _audit(
            ctx,
            actor,
            "brand.restore",
            UUID(str(row[0])),
            {"trash_id": str(item_id), **{k: str(v) for k, v in got.items()}},
        )
    return {k: str(v) for k, v in got.items()}


class PurgeIn(Acting):
    confirm: Literal["DELETE"]


@router.post("/trash/{item_id}/purge")
def purge(item_id: UUID, body: PurgeIn, ctx: DB) -> dict[str, Any]:
    """Permanent delete, only with confirm = "DELETE". The original artwork and files are
    never deleted by this: they stay in the library and the asset store."""
    actor = ctx.actor(body.actor)
    try:
        got = bs.purge(ctx.conn, ctx.business_id, item_id, actor)
    except (bs.BrandError, LookupError) as exc:
        raise _http(exc) from exc
    row = ctx.conn.execute("SELECT brand_id FROM trash_item WHERE id = %s", (item_id,)).fetchone()
    if row and row[0]:
        _audit(ctx, actor, "brand.purge", UUID(str(row[0])), {"trash_id": str(item_id)})
    return {k: str(v) for k, v in got.items()}


@router.get("/brand-studio/{brand_id}/history")
def history(brand_id: UUID, ctx: DB, limit: int = 200) -> list[dict[str, Any]]:
    _brand(ctx, brand_id, live=False)
    rows = ctx.conn.execute(
        """SELECT id, at, actor, action, details FROM audit_log
           WHERE subject = %s OR details->>'brand_id' = %s
           ORDER BY at DESC, id DESC LIMIT %s""",
        (str(brand_id), str(brand_id), max(1, min(limit, 500))),
    ).fetchall()
    return [{"id": r[0], "at": r[1], "actor": r[2], "action": r[3], "details": r[4]} for r in rows]


@router.get("/brand-studio/{brand_id}/guidance")
def guidance(brand_id: UUID, ctx: DB) -> dict[str, Any]:
    _brand(ctx, brand_id, live=False)
    return bs.brand_guidance(ctx.conn, ctx.business_id, brand_id)
