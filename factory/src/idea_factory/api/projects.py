"""Creative Projects: groups of existing work used as references for new work (ADR 0020).

A project is a `collection` row; its members point at artwork, ideas, images, brands,
characters, universes or product versions, so the same file can be in many projects and
is never copied. Removing a member removes only the membership. Generated work can arrive
as pending members (the project's review queue) when the project's intake is `review`.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import tempfile
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb

from idea_factory.api import models_creative as mc
from idea_factory.api.context import DB, Ctx
from idea_factory.api.home import project_layouts
from idea_factory.api.routes import asset_root
from idea_factory.knowledge import projects as pj

router = APIRouter(prefix="/api")

UPLOAD_SUFFIX = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}

_SUMMARY = """
SELECT c.id, c.name, c.kind, c.description, c.folder, c.status, c.intake,
       coalesce((c.autonomy->>'enabled')::boolean, false), c.brand_id, b.name,
       c.parent_collection_id,
       (SELECT count(*) FROM collection_member m WHERE m.collection_id = c.id
          AND m.state = 'member'),
       (SELECT count(*) FROM collection_member m WHERE m.collection_id = c.id
          AND m.state = 'pending'),
       array(SELECT coalesce(w.thumbnail_asset_id, w.master_asset_id)
             FROM collection_member m JOIN artwork w ON w.id = m.artwork_id
             WHERE m.collection_id = c.id AND m.state = 'member'
             ORDER BY (w.id = c.cover_artwork_id) DESC, m.position LIMIT 4),
       c.updated_at, c.created_at, c.autonomy, c.cover_artwork_id,
       (SELECT coalesce(r.failure_reason, 'The run that made it ended ' || r.status || '.')
          FROM generation_run r
          WHERE c.created_by = 'run ' || r.id::text
            AND r.status IN ('failed', 'stopped', 'partial', 'blocked') LIMIT 1)
FROM collection c LEFT JOIN brand b ON b.id = c.brand_id
"""


def _summary(r: tuple[Any, ...]) -> mc.ProjectSummary:
    return mc.ProjectSummary(
        id=r[0],
        name=r[1],
        kind=r[2],
        description=r[3],
        folder=r[4],
        status=r[5],
        intake=r[6],
        autonomy_enabled=bool(r[7]),
        brand_id=r[8],
        brand_name=r[9],
        parent_id=r[10],
        member_count=int(r[11]),
        pending_count=int(r[12]),
        preview_asset_ids=[x for x in (r[13] or []) if x],
        updated_at=r[14],
        created_at=r[15],
        generation_failed=(
            f"Generation failed: no pieces were made. {r[18]}"
            if r[18] and int(r[11]) == 0 and int(r[12]) == 0
            else None
        ),
    )


def _project_row(ctx: Ctx, project_id: UUID) -> tuple[Any, ...]:
    row = ctx.conn.execute(
        f"{_SUMMARY} WHERE c.id = %s AND c.business_id = %s",
        (project_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such project")
    return tuple(row)


@router.get("/projects")
def list_projects(
    ctx: DB,
    kind: str = "",
    status: Annotated[str, Query(pattern=r"^(active|archived|all)$")] = "active",
    q: str = "",
    containing: UUID | None = None,
) -> list[mc.ProjectSummary]:
    where = ["c.business_id = %s", "c.kind <> 'collection' OR c.parent_collection_id IS NULL"]
    params: list[object] = [ctx.business_id]
    where[1] = f"({where[1]})"
    if kind:
        where.append("c.kind = %s")
        params.append(kind)
    if status != "all":
        where.append("c.status = %s")
        params.append(status)
    else:
        where.append("c.status <> 'trashed'")  # see the trash (ADR 0037)
    if q.strip():
        where.append("(c.name ILIKE %s OR c.description ILIKE %s OR c.folder ILIKE %s)")
        params += [f"%{q.strip()}%"] * 3
    if containing is not None:
        where.append(
            "EXISTS (SELECT 1 FROM collection_member m WHERE m.collection_id = c.id AND "
            "%s IN (m.artwork_id, m.idea_id, m.asset_id, m.brand_id))"
        )
        params.append(containing)
    rows = ctx.conn.execute(
        f"{_SUMMARY} WHERE {' AND '.join(where)} ORDER BY c.updated_at DESC LIMIT 300",
        params,
    ).fetchall()
    return [_summary(tuple(r)) for r in rows]


_MEMBERS = """
SELECT m.id,
       CASE WHEN m.artwork_id IS NOT NULL THEN 'artwork' WHEN m.idea_id IS NOT NULL THEN 'idea'
            WHEN m.asset_id IS NOT NULL THEN 'asset' WHEN m.brand_id IS NOT NULL THEN 'brand'
            WHEN m.character_id IS NOT NULL THEN 'character'
            WHEN m.universe_id IS NOT NULL THEN 'universe'
            WHEN m.adaptation_id IS NOT NULL THEN 'adaptation' ELSE 'note' END,
       coalesce(m.artwork_id, m.idea_id, m.asset_id, m.brand_id, m.character_id, m.universe_id,
                m.adaptation_id),
       coalesce(w.title, v.title, CASE WHEN a.provider = 'person_upload'
                THEN 'Uploaded reference' ELSE a.kind || ' image' END, b.name, ch.name, u.name,
                pa.product_kind || ' ' || pa.placement, 'Creative direction'),
       coalesce(w.subject, v.summary, a.brief, u.logline, m.note, ''),
       coalesce(w.thumbnail_asset_id, w.master_asset_id, a.id, ch.reference_asset_id,
                pa.asset_id),
       m.reference_role, m.reference_strength, m.state, m.position, m.note,
       w.ip_basis, w.commercial_status, coalesce(w.status, i.status::text),
       m.added_by, m.added_at, m.source_run_id,
       (SELECT count(DISTINCT o.collection_id) FROM collection_member o
          WHERE o.collection_id <> m.collection_id AND o.state = 'member'
            AND coalesce(o.artwork_id, o.idea_id, o.asset_id, o.brand_id) =
                coalesce(m.artwork_id, m.idea_id, m.asset_id, m.brand_id))
FROM collection_member m
LEFT JOIN artwork w ON w.id = m.artwork_id
LEFT JOIN idea i ON i.id = m.idea_id
LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
LEFT JOIN asset a ON a.id = m.asset_id
LEFT JOIN brand b ON b.id = m.brand_id
LEFT JOIN character ch ON ch.id = m.character_id
LEFT JOIN universe u ON u.id = m.universe_id
LEFT JOIN product_adaptation pa ON pa.id = m.adaptation_id
WHERE m.collection_id = %s
ORDER BY (m.state = 'pending') DESC, m.position NULLS LAST, m.added_at
"""


def _members(ctx: Ctx, project_id: UUID) -> list[mc.Member]:
    return [
        mc.Member(
            id=r[0],
            kind=r[1],
            item_id=r[2],
            title=r[3] or "",
            detail=(r[4] or "")[:300],
            thumbnail_asset_id=r[5],
            role=r[6],
            strength=float(r[7]),
            state=r[8],
            position=r[9],
            note=r[10],
            ip_basis=r[11],
            commercial_status=r[12],
            item_status=r[13],
            added_by=r[14],
            added_at=r[15],
            source_run_id=r[16],
            other_projects=int(r[17] or 0),
        )
        for r in ctx.conn.execute(_MEMBERS, (project_id,)).fetchall()
    ]


def profile_view(ctx: Ctx, key: str) -> tuple[mc.Profile | None, int]:
    rows = ctx.conn.execute(
        """SELECT version, profile, source, visual, created_by, created_at, member_ids
           FROM creative_profile WHERE subject_key = %s AND business_id = %s
           ORDER BY version DESC""",
        (key, ctx.business_id),
    ).fetchall()
    if not rows:
        return None, 0
    r = rows[0]
    return (
        mc.Profile(
            version=r[0],
            profile=r[1],
            source=r[2],
            visual=r[3],
            created_by=r[4],
            created_at=r[5],
            member_ids=[str(x) for x in (r[6] or [])],
        ),
        len(rows),
    )


def run_summaries(ctx: Ctx, where: str, params: list[object]) -> list[mc.RunSummary]:
    rows = ctx.conn.execute(
        f"""SELECT r.id, r.status, r.action, r.config, r.project_id, r.preset_id, p.name,
                   r.requested_by, r.origin, r.job_id,
                   (SELECT count(*) FROM generation_output o WHERE o.run_id = r.id
                      AND o.state <> 'quarantined'),
                   (SELECT count(*) FROM generation_output o WHERE o.run_id = r.id
                      AND o.state = 'quarantined'),
                   jsonb_array_length(r.conflicts), r.created_at, r.finished_at,
                   r.failure_reason, r.heartbeat_at, r.summary -> 'waiting'
            FROM generation_run r LEFT JOIN generation_preset p ON p.id = r.preset_id
            WHERE r.business_id = %s AND {where}
            ORDER BY r.created_at DESC LIMIT 50""",  # noqa: S608 - fixed fragments
        [ctx.business_id, *params],
    ).fetchall()
    from idea_factory.api.jobs import JOBS

    busy = JOBS.busy_reason()

    def waiting(r: Any) -> str | None:
        # The reason now, not the one stored when it was queued (that job may have ended).
        if r[1] not in ("queued", "partial", "stopped") or not r[17]:
            return None
        return busy or "Starting shortly: the app starts waiting runs within a minute"

    return [
        mc.RunSummary(
            id=r[0],
            status=r[1],
            action=r[2],
            output_types=list(r[3].get("output_types", [])),
            quantity=int(r[3].get("quantity", 0)),
            exploration=str(r[3].get("exploration", "")),
            project_id=r[4],
            preset_id=r[5],
            preset_name=r[6],
            requested_by=r[7],
            origin=r[8],
            job_id=r[9],
            made=int(r[10]),
            quarantined=int(r[11]),
            conflicts=int(r[12]),
            created_at=r[13],
            finished_at=r[14],
            failure_reason=r[15],
            heartbeat_at=r[16],
            waiting=waiting(r),
        )
        for r in rows
    ]


def proposals(ctx: Ctx, project_id: UUID | None = None) -> list[mc.Proposal]:
    rows = ctx.conn.execute(
        """SELECT p.id, p.kind, p.collection_id, c.name, p.related_collection_id, p.title,
                  p.rationale, p.members, p.created_at
           FROM project_proposal p LEFT JOIN collection c ON c.id = p.collection_id
           WHERE p.business_id = %s AND p.status = 'pending'
             AND (%s::uuid IS NULL OR p.collection_id = %s::uuid
                  OR p.related_collection_id = %s::uuid)
           ORDER BY p.created_at DESC LIMIT 100""",
        (ctx.business_id, project_id, project_id, project_id),
    ).fetchall()
    return [
        mc.Proposal(
            id=r[0],
            kind=r[1],
            project_id=r[2],
            project_name=r[3],
            related_project_id=r[4],
            title=r[5],
            rationale=r[6],
            members=list(r[7] or []),
            created_at=r[8],
        )
        for r in rows
    ]


def _detail(ctx: Ctx, project_id: UUID) -> mc.ProjectDetail:
    from idea_factory.api.generation import rule_views

    row = _project_row(ctx, project_id)
    profile, versions = profile_view(ctx, pj.subject_key("project", project_id))
    related = ctx.conn.execute(
        f"""{_SUMMARY} WHERE c.business_id = %s AND c.id <> %s AND c.status = 'active'
            AND (EXISTS (SELECT 1 FROM collection_member a JOIN collection_member b
                        ON coalesce(a.artwork_id, a.idea_id, a.asset_id, a.brand_id) =
                           coalesce(b.artwork_id, b.idea_id, b.asset_id, b.brand_id)
                        WHERE a.collection_id = %s AND b.collection_id = c.id
                          AND a.note IS NULL AND b.note IS NULL)
                 -- or a person accepted a proposal relating the two
                 OR EXISTS (SELECT 1 FROM project_proposal pp
                            WHERE pp.business_id = c.business_id
                              AND pp.kind = 'related_projects' AND pp.status = 'accepted'
                              AND ((pp.collection_id = %s AND pp.related_collection_id = c.id)
                                OR (pp.related_collection_id = %s AND pp.collection_id = c.id))))
            ORDER BY c.updated_at DESC LIMIT 12""",  # noqa: S608 - fixed text
        (ctx.business_id, project_id, project_id, project_id, project_id),
    ).fetchall()
    children = ctx.conn.execute(
        f"{_SUMMARY} WHERE c.business_id = %s AND c.parent_collection_id = %s "
        "ORDER BY c.created_at",
        (ctx.business_id, project_id),
    ).fetchall()
    return mc.ProjectDetail(
        **_summary(row).model_dump(),
        autonomy=dict(row[16] or {}),
        cover_artwork_id=row[17],
        members=_members(ctx, project_id),
        profile=profile,
        profile_versions=versions,
        runs=run_summaries(ctx, "r.project_id = %s", [project_id]),
        rules=rule_views(ctx, "project", str(project_id)),
        proposals=proposals(ctx, project_id),
        related_projects=[_summary(tuple(r)) for r in related],
        children=[_summary(tuple(r)) for r in children],
        layouts=project_layouts(ctx, project_id),
    )


@router.get("/projects/{project_id}")
def get_project(project_id: UUID, ctx: DB) -> mc.ProjectDetail:
    return _detail(ctx, project_id)


def _owned(ctx: Ctx, kind: str, item: UUID) -> None:
    table = {"adaptation": "product_adaptation"}.get(kind, kind)
    found = ctx.conn.execute(
        f"SELECT 1 FROM {table} WHERE id = %s AND business_id = %s",  # noqa: S608 - fixed names
        (item, ctx.business_id),
    ).fetchone()
    if found is None:
        raise HTTPException(404, f"no such {kind}")


@router.post("/projects")
def create_project(body: mc.CreateProject, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    if body.brand_id is not None:
        _owned(ctx, "brand", body.brand_id)
    for it in body.items:
        _owned(ctx, it.kind, it.id)
    try:
        pid = pj.create_project(
            ctx.conn,
            ctx.business_id,
            name=body.name,
            by=actor,
            kind=body.kind,
            description=body.description,
            folder=(body.folder or "").strip() or None,
            intake=body.intake,
            brand_id=body.brand_id,
        )
        result = pj.add_members(
            ctx.conn, ctx.business_id, pid, [(i.kind, i.id) for i in body.items], by=actor
        )
    except pj.ProjectError as exc:
        raise HTTPException(422, str(exc)) from exc
    ctx.audit(actor, "project.create", str(pid), {"name": body.name, **result})
    return _detail(ctx, pid)


@router.put("/projects/{project_id}")
def update_project(project_id: UUID, body: mc.UpdateProject, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    sets: list[str] = []
    params: list[object] = []
    for col, value in (
        ("name", " ".join(body.name.split()) if body.name else None),
        ("description", body.description),
        ("kind", body.kind),
        ("intake", body.intake),
        ("status", body.status),
    ):
        if value is not None:
            sets.append(f"{col} = %s")
            params.append(value)
    if body.description is not None:
        sets.append("concept = %s")
        params.append(body.description or (body.name or ""))
    if body.clear_folder:
        sets.append("folder = NULL")
    elif body.folder is not None:
        sets.append("folder = %s")
        params.append(body.folder.strip() or None)
    if body.cover_artwork_id is not None:
        member = ctx.conn.execute(
            "SELECT 1 FROM collection_member WHERE collection_id = %s AND artwork_id = %s",
            (project_id, body.cover_artwork_id),
        ).fetchone()
        if member is None:
            raise HTTPException(422, "the cover must be artwork in this project")
        sets.append("cover_artwork_id = %s")
        params.append(body.cover_artwork_id)
    if body.autonomy is not None:
        sets.append("autonomy = %s")
        params.append(Jsonb(body.autonomy.model_dump() | {"set_by": actor}))
    if not sets:
        raise HTTPException(422, "nothing to change")
    sets.append("updated_at = now()")
    ctx.conn.execute(
        f"UPDATE collection SET {', '.join(sets)} WHERE id = %s",  # noqa: S608 - fixed columns
        [*params, project_id],
    )
    ctx.audit(
        actor,
        "project.update",
        str(project_id),
        body.model_dump(mode="json", exclude={"actor"}, exclude_none=True),
    )
    return _detail(ctx, project_id)


@router.post("/projects/{project_id}/members")
def add_members(project_id: UUID, body: mc.AddMembers, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    for it in body.items:
        _owned(ctx, it.kind, it.id)
    try:
        result = pj.add_members(
            ctx.conn,
            ctx.business_id,
            project_id,
            [(i.kind, i.id) for i in body.items],
            by=actor,
            role=body.role,
            strength=body.strength,
        )
    except pj.ProjectError as exc:
        raise HTTPException(422, str(exc)) from exc
    ctx.audit(actor, "project.add", str(project_id), result)
    return _detail(ctx, project_id)


@router.post("/projects/{project_id}/notes")
def add_note(project_id: UUID, body: mc.AddNote, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    pj.add_note(ctx.conn, ctx.business_id, project_id, body.text, by=actor, role=body.role)
    ctx.audit(actor, "project.note", str(project_id), {"role": body.role})
    return _detail(ctx, project_id)


def store_upload(ctx: Ctx, data_base64: str, label: str, actor: str) -> UUID:
    """A person's own reference image, checked and stored in the asset store
    (content-addressed) and marked as an uploaded reference: anything derived from it
    needs a rights review."""
    from PIL import Image, UnidentifiedImageError

    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    try:
        raw = base64.b64decode(data_base64.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "the file is not valid base64") from exc
    if len(raw) > 12_000_000:
        raise HTTPException(413, "images up to 12 MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            fmt = im.format or ""
            im.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(422, "not a readable image") from exc
    if fmt not in UPLOAD_SUFFIX:
        raise HTTPException(422, "upload a PNG, JPEG or WebP image")
    root = asset_root(ctx)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"upload{UPLOAD_SUFFIX[fmt]}"
        src.write_bytes(raw)
        stored = store_file(root, src)
    return record_asset(
        ctx.conn,
        stored,
        AssetLineage(
            business_id=ctx.business_id,
            kind="other",
            brief=label[:500],
            prompt="",
            prompt_version="upload-v1",
            provider=pj.UPLOAD_PROVIDER,
            license_terms="Uploaded by a person as a reference. Rights not verified: "
            "work derived from it needs a rights review.",
            created_by=actor,
        ),
    )


@router.post("/projects/{project_id}/uploads")
def upload_reference(project_id: UUID, body: mc.Upload, ctx: DB) -> mc.ProjectDetail:
    """A person's own reference image. Stored in the asset store (content-addressed) and
    marked as an uploaded reference: anything derived from it needs a rights review."""
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    asset_id = store_upload(ctx, body.data_base64, body.description or body.filename, actor)
    pj.add_members(
        ctx.conn,
        ctx.business_id,
        project_id,
        [("asset", asset_id)],
        by=actor,
        role=body.role,
        strength=0.6,
    )
    ctx.audit(actor, "project.upload", str(project_id), {"asset": str(asset_id)})
    return _detail(ctx, project_id)


def _member(ctx: Ctx, project_id: UUID, member_id: UUID) -> None:
    found = ctx.conn.execute(
        "SELECT 1 FROM collection_member WHERE id = %s AND collection_id = %s",
        (member_id, project_id),
    ).fetchone()
    if found is None:
        raise HTTPException(404, "no such member")


@router.put("/projects/{project_id}/members/{member_id}")
def update_member(
    project_id: UUID, member_id: UUID, body: mc.UpdateMember, ctx: DB
) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _member(ctx, project_id, member_id)
    sets: list[str] = []
    params: list[object] = []
    if body.role is not None:
        sets.append("reference_role = %s")
        params.append(body.role)
    if body.strength is not None:
        sets.append("reference_strength = %s")
        params.append(round(body.strength, 2))
    if body.state is not None:
        sets += ["state = %s", "added_by = %s"]
        params += [body.state, actor]
    if not sets:
        raise HTTPException(422, "nothing to change")
    ctx.conn.execute(
        f"UPDATE collection_member SET {', '.join(sets)} WHERE id = %s",  # noqa: S608
        [*params, member_id],
    )
    ctx.conn.execute("UPDATE collection SET updated_at = now() WHERE id = %s", (project_id,))
    ctx.audit(
        actor,
        "project.member",
        str(member_id),
        body.model_dump(mode="json", exclude={"actor"}, exclude_none=True),
    )
    return _detail(ctx, project_id)


@router.post("/projects/{project_id}/members/{member_id}/remove")
def remove_member(project_id: UUID, member_id: UUID, body: mc.Acting, ctx: DB) -> mc.ProjectDetail:
    """Takes the item out of this project only; the artwork, idea or file is untouched."""
    from idea_factory.knowledge import brand_studio as bs

    actor = ctx.actor(body.actor)
    _member(ctx, project_id, member_id)
    # The membership goes to the trash (ADR 0037) and can be restored as it was.
    item = bs.remove_member(ctx.conn, ctx.business_id, project_id, member_id, actor)
    ctx.audit(
        actor, "project.remove", str(project_id), {"member": str(member_id), "trash_id": str(item)}
    )
    return _detail(ctx, project_id)


@router.post("/projects/{project_id}/order")
def reorder(project_id: UUID, body: mc.Reorder, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    for pos, mid in enumerate(body.member_ids):
        ctx.conn.execute(
            "UPDATE collection_member SET position = %s WHERE id = %s AND collection_id = %s",
            (pos, mid, project_id),
        )
    ctx.audit(actor, "project.order", str(project_id), {"count": len(body.member_ids)})
    return _detail(ctx, project_id)


ANALYSIS_METADATA = ("measured", "visual_analysis")


def save_edited_profile(
    ctx: Ctx, kind: str, item: UUID, profile: dict[str, Any], actor: str
) -> None:
    from idea_factory.generation.analysis import Profile as ProfileSchema

    # What analysis measured is not editable: it is carried over from the latest version,
    # never taken from the request.
    editable = {k: v for k, v in profile.items() if k not in ANALYSIS_METADATA}
    try:
        clean = ProfileSchema.model_validate(editable).model_dump()
    except ValueError as exc:
        raise HTTPException(422, f"profile: {exc}") from exc
    latest, _ = profile_view(ctx, pj.subject_key(kind, item))
    if latest is not None:
        clean |= {k: latest.profile[k] for k in ANALYSIS_METADATA if k in latest.profile}
    pj.save_profile(
        ctx.conn,
        ctx.business_id,
        kind,
        item,
        clean,
        source="edited",
        visual=bool(latest and latest.visual),
        member_ids=list(latest.member_ids) if latest else [],
        operation_ids=[],
        by=actor,
    )
    ctx.audit(actor, "profile.edit", f"{kind}:{item}", {})


@router.put("/projects/{project_id}/profile")
def edit_profile(project_id: UUID, body: mc.EditProfile, ctx: DB) -> mc.ProjectDetail:
    actor = ctx.actor(body.actor)
    _project_row(ctx, project_id)
    save_edited_profile(ctx, "project", project_id, body.profile, actor)
    return _detail(ctx, project_id)


@router.get("/profiles/{kind}/{item_id}")
def get_profile(kind: str, item_id: UUID, ctx: DB) -> mc.SubjectProfile:
    if kind not in ("artwork", "idea", "brand", "project"):
        raise HTTPException(404, "no such kind")
    profile, versions = profile_view(ctx, pj.subject_key(kind, item_id))
    return mc.SubjectProfile(kind=kind, id=item_id, profile=profile, versions=versions)


@router.put("/profiles/{kind}/{item_id}")
def edit_subject_profile(
    kind: str, item_id: UUID, body: mc.EditProfile, ctx: DB
) -> mc.SubjectProfile:
    actor = ctx.actor(body.actor)
    if kind not in ("artwork", "idea", "brand"):
        raise HTTPException(404, "no such kind")
    _owned(ctx, kind, item_id)
    save_edited_profile(ctx, kind, item_id, body.profile, actor)
    return get_profile(kind, item_id, ctx)


@router.get("/projects/{project_id}/export")
def export_project(project_id: UUID, ctx: DB) -> JSONResponse:
    """The project as one JSON document: members (with lineage), profile and runs. Files are
    referenced by their asset ids and hashes, not embedded."""
    detail = _detail(ctx, project_id)
    hashes = {
        str(r[0]): r[1]
        for r in ctx.conn.execute(
            "SELECT id, sha256 FROM asset WHERE id = ANY(%s)",
            ([m.thumbnail_asset_id for m in detail.members if m.thumbnail_asset_id],),
        ).fetchall()
    }
    data = json.loads(detail.model_dump_json())
    data["asset_hashes"] = hashes
    # Header values must be Latin-1: an ASCII fallback name plus the full name encoded
    # per RFC 6266/5987 for names in any script.
    ascii_name = "".join(
        ch if ch.isascii() and ch.isalnum() else "-" for ch in detail.name.lower()
    ).strip("-")
    full = quote(f"project-{detail.name.lower()}.json", safe="")
    return JSONResponse(
        data,
        headers={
            "Content-Disposition": f'attachment; filename="project-{ascii_name or "x"}.json"; '
            f"filename*=UTF-8''{full}"
        },
    )


# ---- proposals (autonomous organization) ---------------------------------------------------


@router.get("/proposals")
def list_proposals(ctx: DB) -> list[mc.Proposal]:
    return proposals(ctx)


@router.post("/proposals/refresh")
def refresh_proposals(body: mc.Acting, ctx: DB) -> list[mc.Proposal]:
    """Group related work into proposals (local tag analysis, no model call)."""
    actor = ctx.actor(body.actor)
    made = pj.propose(ctx.conn, ctx.business_id)
    ctx.audit(actor, "proposals.refresh", "projects", made)
    return proposals(ctx)


@router.post("/proposals/{proposal_id}/{decision}")
def decide_proposal(
    proposal_id: UUID, decision: str, body: mc.Acting, ctx: DB
) -> list[mc.Proposal]:
    actor = ctx.actor(body.actor)
    if decision not in ("accept", "dismiss"):
        raise HTTPException(404, "accept or dismiss")
    row = ctx.conn.execute(
        """SELECT kind, collection_id, title, rationale, members FROM project_proposal
           WHERE id = %s AND business_id = %s AND status = 'pending'""",
        (proposal_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such open proposal")
    kind, collection_id, title, rationale, members = row
    if decision == "accept":
        items = [(str(x["kind"]), UUID(str(x["id"]))) for x in (members or [])]
        if kind == "new_project":
            collection_id = pj.create_project(
                ctx.conn, ctx.business_id, name=title, by=actor, description=rationale
            )
        if kind in ("new_project", "add_to_project") and collection_id is not None:
            pj.add_members(ctx.conn, ctx.business_id, collection_id, items, by=actor)
    ctx.conn.execute(
        """UPDATE project_proposal SET status = %s, decided_by = %s, decided_at = now()
           WHERE id = %s""",
        ("accepted" if decision == "accept" else "dismissed", actor, proposal_id),
    )
    ctx.audit(actor, f"proposal.{decision}", str(proposal_id), {"kind": kind})
    return proposals(ctx)
