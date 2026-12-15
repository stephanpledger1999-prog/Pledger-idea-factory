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
from PIL import Image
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
                  ap.status, coalesce(ap.locked, false), w.parent_artwork_id, m.member_note,
                  w.provider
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
            "note": r[19],
            # Pixels a person supplied (uploaded or imported) vs a new render: from the
            # artwork's provenance, not its creative mode.
            "supplied": r[1] is None or r[20] == pj.UPLOAD_PROVIDER,
        }
        for r in rows
    ]


def _collections(ctx: Ctx, brand: UUID, ws: UUID | None) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT k.id, k.name, k.description, k.kind, k.parent_collection_id, k.status,
                  k.cover_artwork_id,
                  coalesce((SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
                            FROM artwork w WHERE w.id = k.cover_artwork_id
                              AND w.status <> 'quarantined'), NULL),
                  array_remove(array_agg(m.artwork_id ORDER BY m.featured DESC, m.position),
                               NULL),
                  array_remove(array_agg(m.id ORDER BY m.featured DESC, m.position)
                               FILTER (WHERE m.artwork_id IS NOT NULL), NULL),
                  k.created_at,
                  array_agg(m.reference_role ORDER BY m.featured DESC, m.position)
                      FILTER (WHERE m.artwork_id IS NOT NULL),
                  array_agg(m.featured ORDER BY m.featured DESC, m.position)
                      FILTER (WHERE m.artwork_id IS NOT NULL),
                  array_agg(aw.title ORDER BY m.featured DESC, m.position)
                      FILTER (WHERE m.artwork_id IS NOT NULL),
                  array_agg(coalesce(aw.thumbnail_asset_id, aw.master_asset_id)
                            ORDER BY m.featured DESC, m.position)
                      FILTER (WHERE m.artwork_id IS NOT NULL)
           FROM collection k
           LEFT JOIN collection_member m ON m.collection_id = k.id AND m.state = 'member'
                 -- quarantined artwork is hidden here as in the Artwork tab
                 AND NOT EXISTS (SELECT 1 FROM artwork q WHERE q.id = m.artwork_id
                                 AND q.status = 'quarantined')
           LEFT JOIN artwork aw ON aw.id = m.artwork_id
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
            "member_roles": list(r[11] or []),
            "member_featured": list(r[12] or []),
            "member_titles": list(r[13] or []),
            "member_images": [str(x) if x else None for x in (r[14] or [])],
        }
        for r in rows
    ]


def _products(ctx: Ctx, artwork_ids: list[UUID], brand: UUID) -> list[dict[str, Any]]:
    """Product layouts, front/back showcases and product files made from the brand's
    artwork (or tagged with the brand)."""
    c = ctx.conn
    # The brand's logos and emblems are not in the Artwork grid but products use them too.
    logos = [
        r[0]
        for r in c.execute(
            """SELECT DISTINCT v.artwork_id FROM brand_asset_version v
               JOIN brand_asset a ON a.id = v.brand_asset_id
               WHERE a.brand_id = %s AND a.business_id = %s AND v.artwork_id IS NOT NULL""",
            (brand, ctx.business_id),
        ).fetchall()
    ]
    artwork_ids = list(dict.fromkeys([*artwork_ids, *logos]))
    if not artwork_ids:
        return []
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
    owned: bool = False  # a new file is only "owned" when the person says so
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
    # Make the workspace first: if it were made after the import, its automatic intake would
    # add the new pieces as "supporting" before the chosen role could be applied.
    ws = bs.ensure_workspace(ctx.conn, ctx.business_id, brand_id, actor)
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
    pj.add_members(
        ctx.conn, ctx.business_id, ws, [("artwork", a) for a in made], by=actor, role=body.role
    )
    if target is not None:
        pj.add_members(
            ctx.conn,
            ctx.business_id,
            target,
            [("artwork", a) for a in made],
            by=actor,
            role=body.role,
        )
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
            ctx.conn,
            ctx.business_id,
            target,
            [("artwork", a) for a in body.artwork_ids],
            by=actor,
            role=body.role,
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
        """SELECT id, artwork_id, asset_id, idea_id, reference_role, reference_strength,
                  featured, member_note FROM collection_member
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
        if body.target_id == body.project_id:
            raise HTTPException(422, "the artwork is already here: choose another collection")
        tgt = c.execute(
            "SELECT status FROM collection WHERE id = %s AND business_id = %s",
            (body.target_id, ctx.business_id),
        ).fetchone()
        if tgt is None or tgt[0] == "trashed":
            raise HTTPException(404, "no such target")
        # Every kind of member comes along (written directions, characters and the rest)
        # with its settings, before anything is removed from the source.
        done = bs.copy_members(
            c, ctx.business_id, body.project_id, body.target_id, actor, member_ids=body.member_ids
        )
        if body.action == "move":
            for r in rows:
                bs.remove_member(c, ctx.business_id, body.project_id, r[0], actor)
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
        for r in c.execute(
            """SELECT artwork_id, asset_id, idea_id, brand_id, character_id, universe_id,
                      adaptation_id, reference_role, reference_strength, featured, member_note
               FROM collection_member
               WHERE collection_id = %s AND state = 'member' AND note IS NULL ORDER BY position""",
            (src,),
        ).fetchall():
            for kind, val in zip(
                pj.MEMBER_KINDS, (r[0], r[2], r[1], r[3], r[4], r[5], r[6]), strict=True
            ):
                if not val:
                    continue
                # Reference settings come along (an excluded piece stays excluded); an item
                # already in the target keeps the target's settings.
                got = pj.add_members(
                    c,
                    ctx.business_id,
                    collection_id,
                    [(kind, UUID(str(val)))],
                    by=actor,
                    role=r[7],
                    strength=float(r[8]),
                )
                moved += got["added"]
                if got["added"] and (r[9] or r[10]):
                    c.execute(
                        f"UPDATE collection_member SET featured = %s, member_note = %s "  # noqa: S608
                        f"WHERE collection_id = %s AND {pj.COLUMN[kind]} = %s",
                        (r[9], r[10], collection_id, val),
                    )
        # Written creative directions (note members) come along with their settings.
        for text, role, strength in c.execute(
            """SELECT note, reference_role, reference_strength FROM collection_member
               WHERE collection_id = %s AND state = 'member' AND note IS NOT NULL
               ORDER BY position""",
            (src,),
        ).fetchall():
            nid = pj.add_note(c, ctx.business_id, collection_id, str(text), by=actor, role=role)
            c.execute(
                "UPDATE collection_member SET reference_strength = %s WHERE id = %s",
                (strength, nid),
            )
            moved += 1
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
    (with their roles). The project itself is kept, linked to the brand as a collection
    inside its workspace."""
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
    # The project is kept, linked to the brand and nested under its workspace, so the
    # workspace stays the brand's only root project (no second candidate to pick from).
    c.execute(
        "UPDATE collection SET brand_id = %s, parent_collection_id = %s WHERE id = %s",
        (brand, ws, collection_id),
    )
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


# ---- develop a piece for the brand (Studio passes with the brand's rules) --------------------


class DevelopIn(Acting):
    artwork_id: UUID
    kind: Literal["next_scene", "change_pose", "try_finish", "redo", "variations"]
    explore: str = Field(default="", max_length=400)
    unlock: list[Literal["name", "logo", "palette", "garment", "placement"]] = Field(
        default_factory=list
    )
    count: int = Field(default=1, ge=1, le=4)
    # The brand pieces this step should use as references (for example a brief's "02 and 03
    # in 01's stone"); None keeps the design's earlier picks, [] clears them.
    references: list[UUID] | None = Field(default=None, max_length=4)


@router.get("/brand-studio-develop-kinds")
def develop_kinds() -> dict[str, Any]:
    return {
        "kinds": {k: {"label": v["label"], "help": v["help"]} for k, v in bs.DEVELOP.items()},
        "keep": bs.KEEP_DEFAULTS,
    }


def _brand_design(
    ctx: Ctx, brand_id: UUID, name: str, artwork_id: UUID, art: Any, actor: str
) -> tuple[UUID, bool]:
    """The brand's Studio design for one piece: reused if it exists, else made with the
    piece as version 1 and the brand's creative memory as references."""
    from idea_factory.knowledge import studio_db as sdb

    c = ctx.conn
    body_artwork_id = artwork_id
    row = c.execute(
        """SELECT id FROM studio_design WHERE brand_id = %s AND source_artwork_id = %s
             AND status = 'active' AND business_id = %s ORDER BY created_at LIMIT 1""",
        (brand_id, body_artwork_id, ctx.business_id),
    ).fetchone()
    created = row is None
    if row is None:
        row = c.execute(
            """INSERT INTO studio_design (business_id, title, brief, mode, source_artwork_id,
                   created_by, brand_id) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                ctx.business_id,
                f"{name}: {art[0]}"[:120],
                f"Develop “{art[0]}” as another chapter of {name}.",
                art[1],
                body_artwork_id,
                actor,
                brand_id,
            ),
        ).fetchone()
        assert row is not None  # noqa: S101
        sdb.add_source_version(c, ctx.business_id, row[0], body_artwork_id, actor)
        _audit(
            ctx,
            actor,
            "brand.develop_design",
            brand_id,
            {"design": str(row[0]), "artwork": str(body_artwork_id)},
        )
    bs.sync_brand_refs(c, ctx.business_id, row[0], brand_id, body_artwork_id, actor)
    return row[0], created


class DesignIn(Acting):
    artwork_id: UUID


@router.post("/brand-studio/{brand_id}/design")
def brand_design(brand_id: UUID, body: DesignIn, ctx: DB) -> dict[str, Any]:
    """This brand's Studio design for one piece (made if missing), so any Studio step on it,
    such as editing a selected area, keeps the brand: results join the brand's artwork."""
    actor = ctx.actor(body.actor)
    _, name, _, _ = _brand(ctx, brand_id)
    art = ctx.conn.execute(
        "SELECT title, mode, status FROM artwork WHERE id = %s AND business_id = %s",
        (body.artwork_id, ctx.business_id),
    ).fetchone()
    if art is None:
        raise HTTPException(404, "no such artwork")
    if art[2] == "quarantined":
        raise HTTPException(409, "this artwork is held by an exclusion; release it first")
    design_id, created = _brand_design(ctx, brand_id, name, body.artwork_id, art, actor)
    return {"design_id": str(design_id), "design_created": created}


@router.get("/brand-studio/{brand_id}/picks")
def picks(brand_id: UUID, artwork_id: UUID, ctx: DB) -> dict[str, Any]:
    """The pieces chosen by hand as references for this piece's brand design (none when the
    piece has no brand design yet), so the Develop panel starts from the saved selection."""
    _brand(ctx, brand_id, live=False)
    row = ctx.conn.execute(
        """SELECT id FROM studio_design WHERE brand_id = %s AND source_artwork_id = %s
             AND status = 'active' AND business_id = %s ORDER BY created_at LIMIT 1""",
        (brand_id, artwork_id, ctx.business_id),
    ).fetchone()
    return {"chosen": bs.chosen_ids(ctx.conn, row[0]) if row else []}


def _has_cutout(ctx: Ctx, version_id: Any) -> bool:
    """Is this Studio version's image a cut-out (a transparent background)?"""
    if version_id is None:
        return False
    row = ctx.conn.execute(
        """SELECT a.storage_path FROM studio_version v JOIN artwork w ON w.id = v.artwork_id
           JOIN asset a ON a.id = w.master_asset_id WHERE v.id = %s""",
        (version_id,),
    ).fetchone()
    if row is None:
        return False
    try:
        with Image.open(Path(asset_root(ctx)) / str(row[0])) as im:
            if im.mode not in ("RGBA", "LA", "PA") and "transparency" not in im.info:
                return False
            low = im.convert("RGBA").getchannel("A").getextrema()[0]
    except OSError:
        return False
    return isinstance(low, int) and low < 255


@router.post("/brand-studio/{brand_id}/develop")
def develop(brand_id: UUID, body: DevelopIn, ctx: DB) -> dict[str, Any]:
    """Prepare a brand development step on one piece: open (or reuse) the piece's brand
    design in the Studio with the brand's memory as references, and return the exact pass
    (Keep, Explore, references used, the instruction) for review. Nothing is generated
    here: the person starts the pass from the review, and every result is a new version
    (the original is never changed; undo is the Studio's)."""
    from idea_factory.api import studio as studio_api
    from idea_factory.knowledge import studio_db as sdb

    actor = ctx.actor(body.actor)
    _, name, _, _ = _brand(ctx, brand_id)
    c = ctx.conn
    art = c.execute(
        "SELECT title, mode, status FROM artwork WHERE id = %s AND business_id = %s",
        (body.artwork_id, ctx.business_id),
    ).fetchone()
    if art is None:
        raise HTTPException(404, "no such artwork")
    if art[2] == "quarantined":
        raise HTTPException(409, "this artwork is held by an exclusion; release it first")
    logo = next(
        (
            a
            for a in bs.assets_view(c, brand_id)
            if a["role"] in ("primary_logo", "wordmark") and a["official"]
        ),
        None,
    )
    if logo is None and "logo" not in body.unlock:
        raise HTTPException(
            409,
            "this brand has no official logo yet: add one under Logos & Assets (or unlock "
            "Logo to develop without it)",
        )
    design_id, created = _brand_design(ctx, brand_id, name, body.artwork_id, art, actor)
    if body.references is not None:
        try:
            bs.choose_refs(c, ctx.business_id, design_id, brand_id, body.references, actor)
        except bs.BrandError as exc:
            raise _http(exc) from exc
        bs.sync_brand_refs(c, ctx.business_id, design_id, brand_id, body.artwork_id, actor)
    d = sdb.design(c, design_id)
    base = d["lead_version_id"]
    if base is None:
        v = c.execute(
            """SELECT id FROM studio_version WHERE design_id = %s AND state = 'accepted'
               ORDER BY number DESC LIMIT 1""",
            (design_id,),
        ).fetchone()
        base = v[0] if v else None
    hexes = [
        str(s["hex"])
        for s in (bs.current_sections(c, brand_id).get("palette", {}).get("swatches") or [])
    ][:8]
    try:
        controls = bs.develop_controls(body.kind, body.explore, set(body.unlock), hexes)
    except bs.BrandError as exc:
        raise _http(exc) from exc
    if controls.get("background") == "keep" and _has_cutout(ctx, base):
        # A cut-out piece must come back as one: the image model paints a solid background,
        # so the result is knocked out locally (the first Shredded Empire run came back on
        # solid black).
        controls["background"] = "transparent"
    spec = studio_api.PassSpec(
        action=bs.DEVELOP[body.kind]["action"],
        base_version_id=base,
        controls=studio_api.Controls(**controls),
        count=body.count if body.kind == "variations" else 1,
    )
    preview = studio_api.preview_pass(design_id, spec, ctx)
    keep = [
        {"key": k, "label": v, "locked": k not in body.unlock} for k, v in bs.KEEP_DEFAULTS.items()
    ]
    return {
        "design_id": design_id,
        "design_created": created,
        "pass": spec.model_dump(mode="json"),
        "preview": preview,
        "keep": keep,
        "explore": controls.get("change", ""),
        "logo": {"asset": logo["id"], "name": logo["name"], "version": logo["official_version"]}
        if logo
        else None,
        "references_used": [
            {
                "title": r["label"],
                "role": r["role"],
                "strength": r["strength"],
                "why": r.get("note") or "",
            }
            for r in preview["refs"]
        ],
        "chosen": bs.chosen_ids(c, design_id),
        "studio_link": f"/studio?design={design_id}",
    }


# ---- build a brand from my designs (beginner path) -------------------------------------------

DESIGN_ROLES: dict[str, dict[str, Any]] = {
    # role: (brand asset role, creative-memory role); priority decides the memory role.
    "logo": {"asset": "primary_logo", "memory": None, "label": "Logo"},
    "hero": {"asset": "hero_artwork", "memory": "primary", "label": "Hero"},
    "garment": {"asset": "reference", "memory": "composition", "label": "Garment layout"},
    "pose": {"asset": None, "memory": "composition", "label": "Pose"},
    "palette": {"asset": None, "memory": "color", "label": "Palette"},
    "texture": {"asset": None, "memory": "style", "label": "Texture"},
    "avoid": {"asset": None, "memory": "excluded", "label": "Avoid"},
}
MEMORY_PRIORITY = ("excluded", "primary", "composition", "style", "color")
DesignRole = Literal["logo", "hero", "garment", "pose", "palette", "texture", "avoid"]


class DesignItem(BaseModel):
    file: FileIn | None = None
    artwork_id: UUID | None = None
    roles: list[DesignRole] = Field(default_factory=list, max_length=7)
    note: str = Field(default="", max_length=500)


class BuildFromDesigns(Acting):
    name: str = Field(min_length=2, max_length=80)
    purpose: str = Field(default="", max_length=2000)
    items: list[DesignItem] = Field(min_length=1, max_length=24)
    owned: bool = True


@router.get("/brand-studio-design-roles")
def design_roles() -> dict[str, str]:
    return {k: v["label"] for k, v in DESIGN_ROLES.items()}


@router.post("/brand-studio/build-from-designs")
def build_from_designs(body: BuildFromDesigns, ctx: DB) -> dict[str, Any]:
    """Name and purpose, the person's own designs with simple roles, saved as one brand.
    An existing brand with the same name is developed instead of a second one being made.
    Same images (same bytes) are recorded once."""
    actor = ctx.actor(body.actor)
    c = ctx.conn
    if any((i.file is None) == (i.artwork_id is None) for i in body.items):
        raise HTTPException(422, "each design is an upload or a library artwork, not both")
    if sum("logo" in i.roles for i in body.items) > 1:
        raise HTTPException(422, "choose one logo (others can be added under Logos & Assets)")
    bs.lock_brand_names(c, ctx.business_id)  # find-or-create is one step per business
    brand = bs.find_brand_by_name(c, ctx.business_id, body.name)
    reused = brand is not None
    if brand is None:
        brand = bs.create_brand(
            c, ctx.business_id, name=body.name, by=actor, direction=body.purpose
        )
        _audit(ctx, actor, "brand.create", brand, {"name": body.name, "from": "designs"})
    else:
        _brand(ctx, brand)
        if body.purpose.strip() and not bs.current_sections(c, brand).get("direction"):
            bs.save_section(
                c,
                ctx.business_id,
                brand,
                "direction",
                {"text": body.purpose},
                source="person",
                by=actor,
            )
    ws = bs.ensure_workspace(c, ctx.business_id, brand, actor)
    made: list[dict[str, Any]] = []
    for item in body.items:
        if item.file is not None:
            art = import_artwork(
                ctx,
                item.file,
                actor=actor,
                title=Path(item.file.filename).stem,
                owned=body.owned,
                brand=brand,
                note=item.note,
            )
        else:
            assert item.artwork_id is not None  # noqa: S101
            if (
                c.execute(
                    "SELECT 1 FROM artwork WHERE id = %s AND business_id = %s",
                    (item.artwork_id, ctx.business_id),
                ).fetchone()
                is None
            ):
                raise HTTPException(404, "an artwork was not found")
            art = item.artwork_id
        memories = {DESIGN_ROLES[r]["memory"] for r in item.roles} - {None}
        memory = next((m for m in MEMORY_PRIORITY if m in memories), "supporting")
        assets = []
        for r in item.roles:
            role = DESIGN_ROLES[r]["asset"]
            # Avoid wins: an image marked Avoid never becomes a brand asset (no official logo
            # or layout made from it), whatever else was ticked.
            if role is None or memory == "excluded":
                continue
            had = c.execute(
                """SELECT a.id FROM brand_asset a JOIN brand_asset_version v
                       ON v.brand_asset_id = a.id
                   WHERE a.brand_id = %s AND a.state = 'active' AND a.role = %s
                     AND v.artwork_id = %s LIMIT 1""",
                (brand, role, art),
            ).fetchone()
            if had is not None:
                assets.append(str(had[0]))
                continue
            title = c.execute("SELECT title FROM artwork WHERE id = %s", (art,)).fetchone()
            aid = bs.create_asset(
                c,
                ctx.business_id,
                brand,
                role=role,
                name=(str(title[0]) if title else DESIGN_ROLES[r]["label"])[:120],
                by=actor,
                notes=item.note,
                preserve="the lettering, spelling and emblem exactly" if r == "logo" else "",
            )
            bs.add_asset_version(
                c, ctx.business_id, aid, by=actor, source="artwork", artwork_id=art
            )
            assets.append(str(aid))
        if "logo" not in item.roles or len(item.roles) > 1:
            pj.add_members(c, ctx.business_id, ws, [("artwork", art)], by=actor, role=memory)
            if item.note.strip():
                c.execute(
                    """UPDATE collection_member SET member_note = %s
                       WHERE collection_id = %s AND artwork_id = %s AND member_note = ''""",
                    (item.note.strip()[:500], ws, art),
                )
        made.append({"artwork_id": str(art), "memory_role": memory, "assets": assets})
    _audit(ctx, actor, "brand.from_designs", brand, {"items": made, "reused": reused})
    return {"brand_id": str(brand), "reused_existing": reused, "items": made}


class RegenerateIn(Acting):
    instruction: str = Field(default="", max_length=800)


@router.post("/brand-studio/{brand_id}/sections/{section}/regenerate")
def regenerate_section(brand_id: UUID, section: str, body: RegenerateIn, ctx: DB) -> dict[str, Any]:
    """Ask the AI for a new draft of one section (only that section). Locked sections are
    refused. The draft is saved as a version, not made current: the person chooses."""
    from idea_factory.api import models as m
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    _brand(ctx, brand_id)
    if section not in bs.SECTION:
        raise HTTPException(404, "no such section")
    if bs.section_locked(ctx.conn, brand_id, section):
        raise HTTPException(
            409, f"{bs.SECTION[section].label} is locked: unlock it to let AI rewrite it"
        )
    job = start_job(
        m.JobRequest(
            kind="brand_section",
            actor=actor,
            subject_kind="brand",
            subject_id=brand_id,
            section=section,
            instruction=body.instruction.strip() if len(body.instruction.strip()) >= 3 else None,
        ),
        ctx,
    )
    _audit(ctx, actor, "brand.section_regenerate", brand_id, {"section": section})
    return {"job": job.model_dump(mode="json")}


# ---- print layouts: art + the original mark as separate layers --------------------------------


class LayoutIn(Acting):
    artwork_id: UUID | None = None  # the art (front); not needed for a back print
    # Art on a solid background is cut out for the layout (the artwork is never changed).
    remove_background: bool = True
    side: Literal["front", "back"] = "front"
    mark_asset_id: UUID | None = None  # a brand asset; default: official logo / emblem
    back_width: int = Field(default=900, ge=64, le=4000)


def _cut_out(ctx: Ctx, path: Path, parent: Any, actor: str) -> tuple[Image.Image, dict[str, Any]]:
    """A cut-out copy of opaque art, stored as its own layer image, and what was removed.

    Only a plain background that touches the edges is removed (the conservative cut); when
    that can't be done the art is used as it is, never guessed from ink contrast."""
    from idea_factory.knowledge.adaptation import remove_background
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    with Image.open(path) as im:
        original = im.convert("RGBA")
    img, removal = remove_background(original)
    if not removal.get("applied"):
        return original, removal
    alpha = img.getchannel("A")
    kept = sum(alpha.histogram()[128:]) / (img.width * img.height)
    if kept < 0.02:  # it would remove the art itself (a plain image): keep it as it is
        return original, removal | {
            "applied": False,
            "reason": "removing the background would remove the art; kept as is",
        }
    with tempfile.TemporaryDirectory() as tmp:
        cut = Path(tmp) / "cutout.png"
        img.save(cut, "PNG", optimize=True)
        stored = store_file(asset_root(ctx), cut)
    asset_id = record_asset(
        ctx.conn,
        stored,
        AssetLineage(
            business_id=ctx.business_id,
            kind="layer_image",
            brief="the artwork with its solid background removed, for a print layout",
            prompt="background removed locally (flood fill from the edges)",
            prompt_version="brand-layout-cutout-v1",
            provider="local",
            license_terms="Derived locally from the brand's own artwork.",
            created_by=actor,
            parent_id=parent,
        ),
    )
    return img, removal | {"asset_id": asset_id}


def _official_mark(ctx: Ctx, brand: UUID, roles: tuple[str, ...], pick: UUID | None) -> Any:
    assets = bs.assets_view(ctx.conn, brand)
    if pick is not None:
        found = next((a for a in assets if str(a["id"]) == str(pick)), None)
        if found is None:
            raise HTTPException(404, "that brand asset is not part of this brand")
        return found
    for role in roles:
        a = next((a for a in assets if a["role"] == role and a["official"]), None)
        if a is not None:
            return a
    return None


@router.post("/brand-studio/{brand_id}/layout")
def make_layout(brand_id: UUID, body: LayoutIn, ctx: DB) -> dict[str, Any]:
    """A print layout: the art and the brand's official mark as separate layers in a saved
    layered document (open and adjust it in the Studio), flattened into a transparent print
    file with no garment pixels. The mark is the official file, scaled only, never redrawn;
    the checks prove its pixels are unchanged. A missing mark stops here."""
    import base64 as b64
    import uuid as uuidlib

    from PIL import Image

    from idea_factory.api import studio_layers as sl
    from idea_factory.knowledge import brand_layout as bl
    from idea_factory.knowledge import studio_db as sdb

    actor = ctx.actor(body.actor)
    _, name, _, _ = _brand(ctx, brand_id)
    c = ctx.conn
    roles = ("primary_logo", "wordmark") if body.side == "front" else ("emblem", "primary_logo")
    mark = _official_mark(ctx, brand_id, roles, body.mark_asset_id)
    if mark is None or not mark["official"] or not mark["official"].get("asset_id"):
        what = "logo" if body.side == "front" else "emblem or logo"
        raise HTTPException(409, f"no official {what} image yet: add it under Logos & Assets")
    off = mark["official"]
    mark_art = off.get("artwork_id")
    if mark_art:  # an exclusion hold on the logo artwork stops the layout too
        from idea_factory.generation.guard import Blocked, check_source

        held = c.execute("SELECT status FROM artwork WHERE id = %s", (mark_art,)).fetchone()
        if held is not None and held[0] == "quarantined":
            raise HTTPException(409, "the official mark is held by an exclusion; release it first")
        try:
            check_source(c, "artwork", mark_art, action="use it in a print layout")
        except Blocked as e:
            raise HTTPException(409, f"Not composing: {e}") from e
    root = asset_root(ctx)

    def path_of(asset_id: Any) -> Path:
        r = c.execute("SELECT storage_path FROM asset WHERE id = %s", (asset_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "an image is missing from the asset store")
        return Path(root) / str(r[0])

    mark_path = path_of(off["asset_id"])
    with Image.open(mark_path) as im:
        mark_img = im.convert("RGBA")
    base_art = body.artwork_id if body.side == "front" else (body.artwork_id or mark_art)
    if base_art is None:
        raise HTTPException(422, "choose the artwork")
    art_row = c.execute(
        "SELECT title, mode, status, master_asset_id FROM artwork WHERE id = %s "
        "AND business_id = %s",
        (base_art, ctx.business_id),
    ).fetchone()
    if art_row is None:
        raise HTTPException(404, "no such artwork")
    if art_row[2] == "quarantined":
        raise HTTPException(409, "this artwork is held by an exclusion; release it first")
    design_id, _ = _brand_design(ctx, brand_id, name, base_art, art_row, actor)
    d = sdb.design(c, design_id)
    base_version = d["lead_version_id"]
    if base_version is None:
        first = c.execute(
            "SELECT id FROM studio_version WHERE design_id = %s AND state = 'accepted' "
            "ORDER BY number LIMIT 1",
            (design_id,),
        ).fetchone()
        if first is None:
            raise HTTPException(409, "the design has no accepted version to start from")
        base_version = first[0]
    removal: dict[str, Any] | None = None
    art_asset = art_row[3]
    if body.side == "front":
        with Image.open(path_of(art_row[3])) as im:
            art_img = im.convert("RGBA")
        low = art_img.getchannel("A").getextrema()[0]
        if body.remove_background and isinstance(low, int) and low == 255:
            # Art painted on a solid background can't print on a garment as it is: the
            # layout uses a cut-out copy (the artwork itself is never changed).
            art_img, removal = _cut_out(ctx, path_of(art_row[3]), art_row[3], actor)
            if removal.get("asset_id"):
                art_asset = removal["asset_id"]
        flat, at_art, at_mark = bl.front(art_img, mark_img)
        objects = [
            bl.fabric_image(str(art_asset), str(base_art), at_art, name="Artwork",
                            locked=False, layer_id=uuidlib.uuid4().hex),
            bl.fabric_image(str(off["asset_id"]), str(mark_art) if mark_art else None, at_mark,
                            name=f"{mark['name']} (original, never redrawn)", locked=True,
                            layer_id=uuidlib.uuid4().hex),
        ]  # fmt: skip
    else:
        flat, at_mark = bl.back(mark_img, width=body.back_width)
        objects = [
            bl.fabric_image(str(off["asset_id"]), str(mark_art) if mark_art else None, at_mark,
                            name=f"{mark['name']} (original, never redrawn)", locked=True,
                            layer_id=uuidlib.uuid4().hex),
        ]  # fmt: skip
    check = bl.checks(flat, mark_path, mark_img, at_mark, body.side)
    if removal is not None:
        check["background"] = {k: v for k, v in removal.items() if k != "asset_id"}
    if not check["mark_pixels"]["unchanged"]:  # never expected; refuse rather than save
        raise HTTPException(500, "the mark's pixels changed while composing; nothing saved")
    buf = io.BytesIO()
    flat.save(buf, "PNG")
    label = f"{name} {body.side} print"[:120]
    saved = sl.create_doc(
        design_id,
        sl.LayeredStart(
            actor=actor,
            name=label,
            width=flat.width,
            height=flat.height,
            document={"version": "7.4.0", "objects": objects},
            flat_png="data:image/png;base64," + b64.b64encode(buf.getvalue()).decode(),
            base_version_id=base_version,
        ),
        ctx,
    )
    version = c.execute(
        "SELECT artwork_id FROM studio_version WHERE id = %s", (saved["version_id"],)
    ).fetchone()
    assert version is not None  # noqa: S101
    out = {
        "design_id": design_id,
        "layered_doc_id": saved["id"],
        "version_id": saved["version_id"],
        "print_artwork_id": version[0],
        "mark": {"asset": mark["id"], "name": mark["name"], "version": mark["official_version"]},
        "checks": check,
        "layers": [o["layerName"] for o in objects],
        "studio_link": f"/studio?design={design_id}&layered={saved['id']}",
    }
    _audit(ctx, actor, "brand.layout", brand_id, {k: out[k] for k in ("checks", "layers")}
           | {"print_artwork": str(version[0]), "design": str(design_id)})  # fmt: skip
    return out
