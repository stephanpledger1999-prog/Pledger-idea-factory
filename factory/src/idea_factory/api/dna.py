"""Artwork DNA (ADR 0035): analysis, editing, blending, comparison, search, Generate Using
Artwork DNA, project/brand DNA and preferences."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from idea_factory.api.context import DB, Ctx
from idea_factory.api.models import Acting, Job, JobRequest
from idea_factory.generation.creative import dna
from idea_factory.knowledge import dna_aggregate as dagg
from idea_factory.knowledge import dna_store as ds

router = APIRouter(prefix="/api/dna")

GROUPS = (*dna.INHERIT_GROUPS, *dna.CHANGE_ONLY)
Fidelity = Literal["close", "balanced", "experimental"]


# --- views ---------------------------------------------------------------------------------


class Meta(BaseModel):
    version: str
    distributions: list[dict[str, Any]]
    intensities: list[dict[str, Any]]
    measured: list[dict[str, Any]]
    groups: list[dict[str, Any]]
    change_only: list[dict[str, Any]]
    fidelity: list[dict[str, Any]]
    default_keep: list[str]
    default_change: list[str]


class Observed(BaseModel):
    id: UUID
    profile: dict[str, Any]
    measured: dict[str, Any]
    brief_text: str
    requested: bool
    backend: str
    model: str | None
    created_by: str
    created_at: datetime


class ProfileView(BaseModel):
    id: UUID
    name: str
    description: str
    kind: str
    artwork_id: UUID | None
    project_id: UUID | None
    brand_id: UUID | None
    person: str | None
    source_dna_id: UUID | None
    parent_id: UUID | None
    sources: list[Any]
    profile: dict[str, Any]
    conflicts: list[Any]
    signature: bool
    revision: int
    status: str
    created_by: str
    created_at: datetime
    updated_by: str
    updated_at: datetime


class ArtworkDna(BaseModel):
    artwork_id: UUID
    title: str
    image: UUID | None
    ip_basis: str
    observed: Observed | None
    edited: ProfileView | None
    effective: dict[str, Any] | None
    effective_source: str | None
    history: list[dict[str, Any]]
    lineage: dict[str, Any]
    revisions: list[dict[str, Any]]


def _profile_view(p: dict[str, Any] | None) -> ProfileView | None:
    return ProfileView(**p) if p else None


def _artwork(ctx: Ctx, artwork_id: UUID) -> tuple[str, UUID | None, str, str]:
    r = ctx.conn.execute(
        """SELECT title, coalesce(thumbnail_asset_id, master_asset_id), ip_basis, status
           FROM artwork WHERE id = %s AND business_id = %s""",
        (artwork_id, ctx.business_id),
    ).fetchone()
    if r is None:
        raise HTTPException(404, "no such artwork")
    return str(r[0]), r[1], str(r[2]), str(r[3])


def artwork_view(ctx: Ctx, artwork_id: UUID) -> ArtworkDna:
    title, image, ip, _ = _artwork(ctx, artwork_id)
    obs = ds.latest_dna(ctx.conn, ctx.business_id, artwork_id)
    edited = ds.artwork_profile(ctx.conn, ctx.business_id, artwork_id)
    eff = ds.effective(ctx.conn, ctx.business_id, artwork_id)
    return ArtworkDna(
        artwork_id=artwork_id,
        title=title,
        image=image,
        ip_basis=ip,
        observed=Observed(**{k: v for k, v in obs.items() if k in Observed.model_fields})
        if obs
        else None,
        edited=_profile_view(edited),
        effective=eff["profile"],
        effective_source=eff["source"],
        history=ds.dna_history(ctx.conn, ctx.business_id, artwork_id),
        lineage=ds.lineage(ctx.conn, ctx.business_id, artwork_id),
        revisions=ds.revisions(ctx.conn, ctx.business_id, edited["id"]) if edited else [],
    )


@router.get("/meta")
def meta() -> Meta:
    return Meta(
        version=dna.DNA_VERSION,
        distributions=[
            {"key": k, "label": v[0], "beginner": v[1], "hint": v[2]}
            for k, v in dna.DISTRIBUTIONS.items()
        ],
        intensities=[{"key": k, "label": v[0], "hint": v[1]} for k, v in dna.INTENSITIES.items()],
        measured=[{"key": k, "label": v[0], "hint": v[1]} for k, v in dna.MEASURED_LABELS.items()],
        groups=[
            {"key": k, "label": v[0], "categories": v[1], "intensities": v[2]}
            for k, v in dna.INHERIT_GROUPS.items()
        ],
        change_only=[{"key": k, "label": v} for k, v in dna.CHANGE_ONLY.items()],
        fidelity=[{"key": k, "label": v[0], "hint": v[1]} for k, v in dna.FIDELITY.items()],
        default_keep=dna.DEFAULT_KEEP,
        default_change=dna.DEFAULT_CHANGE,
    )


@router.get("/artwork/{artwork_id}")
def get_artwork_dna(artwork_id: UUID, ctx: DB) -> ArtworkDna:
    return artwork_view(ctx, artwork_id)


# --- analysis jobs -------------------------------------------------------------------------


class DnaAnalyzeRequest(Acting):
    artwork_ids: list[UUID] = Field(default_factory=list, max_length=24)
    missing: int = Field(default=0, ge=0, le=24)  # up to N never-analysed artworks
    project_id: UUID | None = None
    again: bool = False


@router.post("/analyze")
def analyze(body: DnaAnalyzeRequest, ctx: DB) -> Job:
    """Analyse one or more artworks (one image-reading call each, within the factory's
    subscription limits; the job waits out a usage pause)."""
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    if not (body.artwork_ids or body.missing or body.project_id):
        raise HTTPException(422, "choose artwork to analyse")
    for a in body.artwork_ids:
        _artwork(ctx, a)
    count = len(body.artwork_ids) or body.missing or 24
    return start_job(
        JobRequest(
            actor=actor,
            kind="analyze_dna",
            count=count,
            member_ids=body.artwork_ids,
            project_id=body.project_id,
            again=body.again,
        ),
        ctx,
    )


@router.post("/assets/{asset_id}/analyze")
def analyze_asset(asset_id: UUID, body: Acting, ctx: DB) -> Job:
    """Analyse an uploaded reference image."""
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    if (
        ctx.conn.execute(
            "SELECT 1 FROM asset WHERE id = %s AND business_id = %s", (asset_id, ctx.business_id)
        ).fetchone()
        is None
    ):
        raise HTTPException(404, "no such image")
    return start_job(JobRequest(actor=actor, kind="analyze_dna", count=1, asset_id=asset_id), ctx)


@router.get("/assets/{asset_id}")
def get_asset_dna(asset_id: UUID, ctx: DB) -> Observed | None:
    r = ctx.conn.execute(
        f"""SELECT {ds.DNA_COLS} FROM artwork_dna WHERE business_id = %s AND asset_id = %s
            ORDER BY created_at DESC LIMIT 1""",  # noqa: S608 - constant columns, values are parameters
        (ctx.business_id, asset_id),
    ).fetchone()
    if r is None:
        return None
    row = dict(zip([c.strip() for c in ds.DNA_COLS.split(",")], r, strict=True))
    return Observed(**{k: v for k, v in row.items() if k in Observed.model_fields})


# --- editing -------------------------------------------------------------------------------


class EditDna(Acting):
    profile: dict[str, Any]
    expected_revision: int | None = None
    note: str = Field(default="edited", max_length=300)


@router.post("/artwork/{artwork_id}/edit")
def edit_artwork_dna(artwork_id: UUID, body: EditDna, ctx: DB) -> ArtworkDna:
    """Save the person's adjustment of an artwork's DNA. The observed analysis is never
    changed; the first save creates the adjusted profile, later saves are revisions."""
    actor = ctx.actor(body.actor)
    title, _, _, _ = _artwork(ctx, artwork_id)
    obs = ds.latest_dna(ctx.conn, ctx.business_id, artwork_id)
    if obs is None:
        raise HTTPException(409, "analyse this artwork's DNA first")
    edited = ds.artwork_profile(ctx.conn, ctx.business_id, artwork_id)
    try:
        if edited is None:
            pid = ds.create_profile(
                ctx.conn,
                ctx.business_id,
                name=f"{title[:60]} DNA",
                kind="artwork",
                profile=body.profile,
                by=actor,
                artwork_id=artwork_id,
                person=actor,
                source_dna_id=obs["id"],
                note=body.note,
            )
        else:
            if body.expected_revision is None:
                # The editor opened before any adjustment existed; someone has saved one
                # since, so this save would overwrite it.
                raise ValueError(
                    "someone adjusted this DNA after you opened it; reload to see their changes"
                )
            pid = edited["id"]
            ds.save_profile(
                ctx.conn,
                ctx.business_id,
                pid,
                profile=body.profile,
                by=actor,
                note=body.note,
                expected_revision=body.expected_revision,
            )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "dna.edit", str(artwork_id), {"profile_id": str(pid)})
    return artwork_view(ctx, artwork_id)


@router.post("/artwork/{artwork_id}/reset")
def reset_artwork_dna(artwork_id: UUID, body: Acting, ctx: DB) -> ArtworkDna:
    """Restore the original analysed DNA (as a new revision; earlier edits stay in the
    history)."""
    actor = ctx.actor(body.actor)
    obs = ds.latest_dna(ctx.conn, ctx.business_id, artwork_id)
    edited = ds.artwork_profile(ctx.conn, ctx.business_id, artwork_id)
    if obs is None or edited is None:
        return artwork_view(ctx, artwork_id)
    ds.save_profile(
        ctx.conn,
        ctx.business_id,
        edited["id"],
        profile=obs["profile"],
        by=actor,
        note="restored the original analysis",
    )
    ctx.audit(actor, "dna.reset", str(artwork_id), {})
    return artwork_view(ctx, artwork_id)


class Randomize(BaseModel):
    profile: dict[str, Any]
    category: str = Field(max_length=40)
    seed: int | None = None


@router.post("/randomize")
def randomize(body: Randomize) -> dict[str, Any]:
    return dna.randomize(body.profile, body.category, seed=body.seed)


class Normalize(BaseModel):
    profile: dict[str, Any]


@router.post("/normalize")
def normalize(body: Normalize) -> dict[str, Any]:
    return dna.clean_profile(body.profile)


# --- profiles ------------------------------------------------------------------------------


@router.get("/profiles")
def list_profiles(
    ctx: DB,
    kind: str | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
    include_archived: bool = False,
) -> list[ProfileView]:
    rows = ds.list_profiles(
        ctx.conn,
        ctx.business_id,
        kind=kind,
        project_id=project_id,
        brand_id=brand_id,
        include_archived=include_archived,
    )
    return [ProfileView(**r) for r in rows]


class ProfileDetail(BaseModel):
    profile: ProfileView
    revisions: list[dict[str, Any]]
    observed: Observed | None


def _profile(ctx: Ctx, profile_id: UUID) -> dict[str, Any]:
    p = ds.get_profile(ctx.conn, ctx.business_id, profile_id)
    if p is None:
        raise HTTPException(404, "no such DNA profile")
    return p


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: UUID, ctx: DB) -> ProfileDetail:
    p = _profile(ctx, profile_id)
    obs = ds.get_dna(ctx.conn, ctx.business_id, p["source_dna_id"]) if p["source_dna_id"] else None
    return ProfileDetail(
        profile=ProfileView(**p),
        revisions=ds.revisions(ctx.conn, ctx.business_id, profile_id),
        observed=Observed(**{k: v for k, v in obs.items() if k in Observed.model_fields})
        if obs
        else None,
    )


class SaveProfile(Acting):
    profile: dict[str, Any]
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=600)
    expected_revision: int | None = None
    note: str = Field(default="edited", max_length=300)


@router.put("/profiles/{profile_id}")
def save_profile(profile_id: UUID, body: SaveProfile, ctx: DB) -> ProfileDetail:
    actor = ctx.actor(body.actor)
    _profile(ctx, profile_id)
    try:
        ds.save_profile(
            ctx.conn,
            ctx.business_id,
            profile_id,
            profile=body.profile,
            by=actor,
            name=body.name,
            description=body.description,
            note=body.note,
            expected_revision=body.expected_revision,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "dna.profile_save", str(profile_id), {})
    return get_profile(profile_id, ctx)


class Restore(Acting):
    revision: int = Field(ge=1)


@router.post("/profiles/{profile_id}/restore")
def restore_revision(profile_id: UUID, body: Restore, ctx: DB) -> ProfileDetail:
    actor = ctx.actor(body.actor)
    _profile(ctx, profile_id)
    old = ds.revision_profile(ctx.conn, ctx.business_id, profile_id, body.revision)
    if old is None:
        raise HTTPException(404, "no such revision")
    ds.save_profile(
        ctx.conn,
        ctx.business_id,
        profile_id,
        profile=old,
        by=actor,
        note=f"restored revision {body.revision}",
    )
    return get_profile(profile_id, ctx)


class Archive(Acting):
    archived: bool = True


@router.post("/profiles/{profile_id}/archive")
def archive(profile_id: UUID, body: Archive, ctx: DB) -> ProfileDetail:
    actor = ctx.actor(body.actor)
    _profile(ctx, profile_id)
    ds.set_status(
        ctx.conn, ctx.business_id, profile_id, "archived" if body.archived else "active", actor
    )
    return get_profile(profile_id, ctx)


# --- sources (artwork or profile) ----------------------------------------------------------


class SourceRef(BaseModel):
    artwork_id: UUID | None = None
    profile_id: UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> SourceRef:
        if (self.artwork_id is None) == (self.profile_id is None):
            raise ValueError("give an artwork_id or a profile_id")
        return self


def _source(ctx: Ctx, ref: SourceRef) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """(display name, profile, provenance ids) of an artwork's effective DNA or a profile."""
    if ref.artwork_id is not None:
        title, _, _, _ = _artwork(ctx, ref.artwork_id)
        eff = ds.effective(ctx.conn, ctx.business_id, ref.artwork_id)
        if eff["profile"] is None:
            raise HTTPException(409, f"“{title}” has no DNA yet: analyse it first")
        return (
            title,
            dict(eff["profile"]),
            {
                "artwork_id": str(ref.artwork_id),
                "dna_id": str(eff["dna_id"] or ""),
                "profile_id": str(eff["profile_id"] or ""),
            },
        )
    if ref.profile_id is None:
        raise HTTPException(422, "give an artwork_id or a profile_id")
    p = _profile(ctx, ref.profile_id)
    ids = {"profile_id": str(p["id"])}
    if p.get("artwork_id"):
        ids["artwork_id"] = str(p["artwork_id"])
    return str(p["name"]), dict(p["profile"]), ids


def _usable_artwork(ctx: Ctx, ids: dict[str, Any]) -> tuple[str, str] | None:
    """(ip basis, status) of the artwork behind a source, refusing quarantined artwork
    whether it is picked directly or through its adjusted profile."""
    if not ids.get("artwork_id"):
        return None
    _, _, ip, status = _artwork(ctx, UUID(ids["artwork_id"]))
    if status == "quarantined":
        raise HTTPException(409, "this artwork is quarantined; release it first")
    return ip, status


# --- blending ------------------------------------------------------------------------------


class BlendSource(SourceRef):
    weight: int = Field(default=50, ge=0, le=100)
    only: list[str] = Field(default_factory=list, max_length=40)


class BlendRequest(BaseModel):
    sources: list[BlendSource] = Field(min_length=1, max_length=8)
    choices: dict[str, str] = Field(default_factory=dict)  # conflict key -> option


class DnaBlendPreview(BaseModel):
    profile: dict[str, Any]
    conflicts: list[dict[str, Any]]
    provenance: dict[str, list[str]]
    notes: list[str]


def _blend(ctx: Ctx, body: BlendRequest) -> tuple[DnaBlendPreview, list[dict[str, Any]]]:
    srcs = []
    used = []
    for s in body.sources:
        name, prof, ids = _source(ctx, s)
        _usable_artwork(ctx, ids)
        valid_only = [
            c
            for c in s.only
            if c in dna.DISTRIBUTIONS
            or c in dna.INTENSITIES
            or (c.startswith("i:") and c[2:] in dna.INTENSITIES)
        ]
        srcs.append({"profile": prof, "weight": s.weight, "only": valid_only, "name": name})
        used.append({**ids, "name": name, "weight": s.weight, "only": valid_only})
    out = dna.blend(srcs)
    prof, notes = dna.resolve(out["profile"], out["conflicts"], body.choices)
    return (
        DnaBlendPreview(
            profile=prof, conflicts=out["conflicts"], provenance=out["provenance"], notes=notes
        ),
        used,
    )


@router.post("/blend/preview")
def blend_preview(body: BlendRequest, ctx: DB) -> DnaBlendPreview:
    return _blend(ctx, body)[0]


class SaveBlend(Acting, BlendRequest):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=600)


@router.post("/blend")
def save_blend(body: SaveBlend, ctx: DB) -> ProfileDetail:
    actor = ctx.actor(body.actor)
    preview, used = _blend(ctx, body)
    pid = ds.create_profile(
        ctx.conn,
        ctx.business_id,
        name=body.name,
        description=body.description,
        kind="blend",
        profile=preview.profile,
        by=actor,
        person=actor,
        sources=used,
        conflicts=preview.conflicts,
        note="blended",
    )
    ctx.audit(actor, "dna.blend", str(pid), {"sources": len(used)})
    return get_profile(pid, ctx)


class CopyFrom(Acting):
    """Copy one category from another artwork's (or profile's) DNA into this one."""

    source: SourceRef
    category: str = Field(max_length=40)
    profile: dict[str, Any]


@router.post("/copy-category")
def copy_category(body: CopyFrom, ctx: DB) -> dict[str, Any]:
    ctx.actor(body.actor)
    _, prof, _ = _source(ctx, body.source)
    return dna.copy_category(body.profile, prof, body.category)


# --- compare and search --------------------------------------------------------------------


class CompareRequest(BaseModel):
    items: list[SourceRef] = Field(min_length=2, max_length=6)


@router.post("/compare")
def compare(body: CompareRequest, ctx: DB) -> dict[str, Any]:
    named = []
    for ref in body.items:
        name, prof, ids = _source(ctx, ref)
        named.append((name, dna.clean_profile(prof), ids))
    out = dna.compare([(n, p) for n, p, _ in named])
    out["refs"] = [ids for _, _, ids in named]
    out["summaries"] = [p.get("summary", "") for _, p, _ in named]
    return out


class SearchTerm(BaseModel):
    category: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, max_length=60)
    text: str | None = Field(default=None, max_length=60)
    min_share: int | None = Field(default=None, ge=0, le=100)
    intensity: str | None = Field(default=None, max_length=40)
    min: int | None = Field(default=None, ge=0, le=100)
    max: int | None = Field(default=None, ge=0, le=100)


class SearchRequest(BaseModel):
    terms: list[SearchTerm] = Field(min_length=1, max_length=10)


@router.post("/search")
def search(body: SearchRequest, ctx: DB) -> dict[str, Any]:
    terms = [t.model_dump(exclude_none=True) for t in body.terms]
    hits = ds.search(ctx.conn, ctx.business_id, terms)
    analysed = ctx.conn.execute(
        "SELECT count(DISTINCT artwork_id) FROM artwork_dna WHERE business_id = %s",
        (ctx.business_id,),
    ).fetchone()
    return {"hits": hits, "analysed": int(analysed[0]) if analysed else 0}


@router.get("/analysed")
def analysed(ctx: DB, q: str = "", limit: int = 60) -> list[dict[str, Any]]:
    """Analysed artwork for the compare, blend and copy-from pickers."""
    return ds.analysed(ctx.conn, ctx.business_id, q[:60], max(1, min(limit, 200)))


# --- project / brand DNA -------------------------------------------------------------------


class GroupDna(BaseModel):
    report: dict[str, Any]
    working: ProfileView | None
    signature: ProfileView | None


def _group(ctx: Ctx, project_id: UUID | None, brand_id: UUID | None) -> GroupDna:
    kind = "project" if project_id else "brand"
    rep = dagg.report(ctx.conn, ctx.business_id, project_id=project_id, brand_id=brand_id)
    profiles = ds.list_profiles(
        ctx.conn, ctx.business_id, kind=kind, project_id=project_id, brand_id=brand_id
    )
    working = next((p for p in profiles if not p["signature"]), None)
    sig = next((p for p in profiles if p["signature"]), None)
    return GroupDna(report=rep, working=_profile_view(working), signature=_profile_view(sig))


@router.get("/project/{project_id}")
def project_dna(project_id: UUID, ctx: DB) -> GroupDna:
    return _group(ctx, project_id, None)


@router.get("/brand/{brand_id}")
def brand_dna(brand_id: UUID, ctx: DB) -> GroupDna:
    return _group(ctx, None, brand_id)


class BuildGroup(Acting):
    signature: bool = False


@router.post("/project/{project_id}/build")
def build_project(project_id: UUID, body: BuildGroup, ctx: DB) -> GroupDna:
    actor = ctx.actor(body.actor)
    try:
        dagg.build(
            ctx.conn,
            ctx.business_id,
            project_id=project_id,
            brand_id=None,
            by=actor,
            signature=body.signature,
        )
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "dna.project_build", str(project_id), {"signature": body.signature})
    return _group(ctx, project_id, None)


@router.post("/brand/{brand_id}/build")
def build_brand(brand_id: UUID, body: BuildGroup, ctx: DB) -> GroupDna:
    actor = ctx.actor(body.actor)
    try:
        dagg.build(
            ctx.conn,
            ctx.business_id,
            project_id=None,
            brand_id=brand_id,
            by=actor,
            signature=body.signature,
        )
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "dna.brand_build", str(brand_id), {"signature": body.signature})
    return _group(ctx, None, brand_id)


class ApplyTo(Acting):
    """Apply an artwork's DNA or a profile to a project or brand as its DNA (optionally its
    signature identity)."""

    source: SourceRef
    project_id: UUID | None = None
    brand_id: UUID | None = None
    signature: bool = True

    @model_validator(mode="after")
    def _one(self) -> ApplyTo:
        if (self.project_id is None) == (self.brand_id is None):
            raise ValueError("give a project_id or a brand_id")
        return self


@router.post("/apply")
def apply_to(body: ApplyTo, ctx: DB) -> GroupDna:
    actor = ctx.actor(body.actor)
    name, prof, ids = _source(ctx, body.source)
    kind = "project" if body.project_id else "brand"
    if (
        body.project_id
        and ctx.conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
            (body.project_id, ctx.business_id),
        ).fetchone()
        is None
    ):
        raise HTTPException(404, "no such project")
    if (
        body.brand_id
        and ctx.conn.execute(
            "SELECT 1 FROM brand WHERE id = %s AND business_id = %s",
            (body.brand_id, ctx.business_id),
        ).fetchone()
        is None
    ):
        raise HTTPException(404, "no such brand")
    pid = ds.create_profile(
        ctx.conn,
        ctx.business_id,
        name=f"{name[:60]} ({kind} DNA)"[:80],
        kind=kind,
        profile=prof,
        by=actor,
        project_id=body.project_id,
        brand_id=body.brand_id,
        parent_id=UUID(ids["profile_id"]) if ids.get("profile_id") else None,
        source_dna_id=UUID(ids["dna_id"]) if ids.get("dna_id") else None,
        sources=[ids],
        signature=body.signature,
        note=f"applied from {name[:80]}",
    )
    ctx.audit(actor, f"dna.apply_{kind}", str(pid), ids)
    return _group(ctx, body.project_id, body.brand_id)


@router.post("/profiles/{profile_id}/signature")
def make_signature(profile_id: UUID, body: Acting, ctx: DB) -> ProfileDetail:
    actor = ctx.actor(body.actor)
    try:
        pid = dagg.make_signature(ctx.conn, ctx.business_id, profile_id, by=actor)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return get_profile(pid, ctx)


# --- preferences ---------------------------------------------------------------------------


@router.get("/preferences")
def preferences(
    ctx: DB,
    person: str | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
) -> dict[str, Any]:
    return ds.preference_report(
        ctx.conn, ctx.business_id, person=person, project_id=project_id, brand_id=brand_id
    )


# --- Generate Using Artwork DNA ------------------------------------------------------------


class GenerateRequest(Acting):
    source: SourceRef
    profile: dict[str, Any] | None = None  # an unsaved adjustment to use instead
    keep: list[str] = Field(default_factory=lambda: list(dna.DEFAULT_KEEP), max_length=16)
    change: list[str] = Field(default_factory=lambda: list(dna.DEFAULT_CHANGE), max_length=16)
    fidelity: Fidelity = "balanced"
    subject: str = Field(default="", max_length=1500)
    quantity: int = Field(default=2, ge=1, le=8)
    project_id: UUID | None = None
    brand_id: UUID | None = None
    quality_mode: Literal[
        "quick", "balanced", "high_quality", "deep_exploration", "brand_consistent"
    ] = "balanced"
    analyze_results: bool = True
    start: bool = True

    @model_validator(mode="after")
    def _apart(self) -> GenerateRequest:
        known = set(GROUPS)
        bad = [g for g in [*self.keep, *self.change] if g not in known]
        if bad:
            raise ValueError("unknown characteristics: " + ", ".join(bad))
        if set(self.keep) & set(dna.CHANGE_ONLY):
            raise ValueError("subject, characters and slogan are always new; they cannot be kept")
        both = set(self.keep) & set(self.change)
        if both:
            raise ValueError("keep and change overlap: " + ", ".join(sorted(both)))
        if not self.keep:
            raise ValueError("choose at least one characteristic to keep")
        return self


class GenerateResult(BaseModel):
    generation_id: UUID
    guidance: str
    render_hint: str
    run: Any
    job: Job | None
    message: str
    notes: list[str]


def compose(
    ctx: Ctx, body: GenerateRequest
) -> tuple[str, dict[str, Any], dict[str, Any], list[str]]:
    """(name, requested profile, provenance, notes) for a DNA generation request."""
    name, prof, ids = _source(ctx, body.source)
    notes: list[str] = []
    backing = _usable_artwork(ctx, ids)
    if backing is not None:
        ip = backing[0]
        if ip != "original":
            notes.append(
                f"The source is {ip.replace('_', ' ')}: only its artistic treatment is used; "
                "its characters, costumes, logos and lettering are never carried over, and "
                "new pieces get their own rights check."
            )
    if body.profile is not None:
        prof = body.profile
        notes.append("Used your unsaved adjustments to the DNA.")
    return name, dna.clean_profile(prof), ids, notes


@router.post("/generate/preview")
def generate_preview(body: GenerateRequest, ctx: DB) -> dict[str, Any]:
    name, prof, _, notes = compose(ctx, body)
    return {
        "guidance": dna.guidance(
            prof,
            keep=list(body.keep),
            change=list(body.change),
            fidelity=body.fidelity,
            name=name,
            subject=body.subject,
        ),
        "render_hint": dna.render_hint(prof, list(body.keep)),
        "notes": notes,
        "conflicts": dna.style_conflicts(
            prof.get("distributions") or {}, prof.get("intensities") or {}
        ),
    }


@router.post("/generate")
def generate(body: GenerateRequest, ctx: DB) -> GenerateResult:
    """Record the request, then a normal generation run that reads the DNA guidance (the
    same run machinery, exclusion rules, limits and rights checks as any run)."""
    from idea_factory.api import generation as gen
    from idea_factory.api import models_creative as mc
    from idea_factory.generation import runs as gr
    from idea_factory.generation.creative import settings as cset

    actor = ctx.actor(body.actor)
    if cset.engine_version(ctx.conn, ctx.env) != "v2":
        # Only the v2 pipeline reads art direction, which is where the DNA guidance goes.
        raise HTTPException(
            409,
            "Generating from Artwork DNA needs the v2 creative pipeline; switch it on in "
            "Settings > Creative pipeline",
        )
    name, prof, ids, notes = compose(ctx, body)
    keep, change = list(body.keep), list(body.change)
    guidance = dna.guidance(
        prof, keep=keep, change=change, fidelity=body.fidelity, name=name, subject=body.subject
    )
    hint = dna.render_hint(prof, keep)
    gid = ds.record_generation(
        ctx.conn,
        ctx.business_id,
        requested=prof,
        keep=keep,
        change=change,
        fidelity=body.fidelity,
        guidance=guidance,
        subject=body.subject,
        by=actor,
        profile_id=UUID(ids["profile_id"]) if ids.get("profile_id") else None,
        # The artwork behind the source, also when it was picked through its saved profile.
        source_artwork_id=UUID(ids["artwork_id"]) if ids.get("artwork_id") else None,
        source_dna_id=UUID(ids["dna_id"]) if ids.get("dna_id") else None,
        analyze_results=body.analyze_results,
    )
    direction = body.subject.strip() or (
        "New, original artwork in this style. Choose a fresh subject and composition."
    )
    cfg = gr.GenerationConfig.model_validate(
        {
            "output_types": ["artwork"],
            "quantity": body.quantity,
            "direction": direction[:1500],
            "project_id": body.project_id,
            "brand_id": body.brand_id,
            "add_to_brand": body.brand_id is not None,
            "quality_mode": body.quality_mode,
            "collection_name": f"From {name[:60]} DNA" if body.project_id is None else "",
            "art_direction": {
                "style_dna": guidance,
                "style_dna_hint": hint,
                # A named subject is drawn as asked (the default symbolic reading turned
                # "a lighthouse keeper" into an empty doorway in acceptance testing).
                **(
                    {
                        "subject": body.subject.strip()[:300],
                        "interpretations": ["literal", "narrative"],
                    }
                    if body.subject.strip()
                    else {}
                ),
            },
        }
    )
    started = gen.start_run(mc.StartRun(actor=actor, config=cfg, start=False), ctx)
    run_id = started.run.id
    ctx.conn.execute("UPDATE dna_generation SET run_id = %s WHERE id = %s", (run_id, gid))
    job, message = None, started.message
    if body.start and started.run.status != "blocked":
        job, message = gen._start_job(ctx, run_id, body.quantity, actor)
    ctx.audit(actor, "dna.generate", str(gid), {"run_id": str(run_id), **ids})
    return GenerateResult(
        generation_id=gid,
        guidance=guidance,
        render_hint=hint,
        run=gen.run_detail(ctx, run_id),
        job=job,
        message=message,
        notes=notes,
    )


@router.get("/generations/{generation_id}")
def get_generation(generation_id: UUID, ctx: DB) -> dict[str, Any]:
    g = ctx.conn.execute(
        """SELECT g.id, g.run_id, g.source_artwork_id, g.profile_id, g.requested, g.keep,
                  g.change, g.fidelity, g.guidance, g.subject, g.created_by, g.created_at,
                  r.status
           FROM dna_generation g LEFT JOIN generation_run r ON r.id = g.run_id
           WHERE g.id = %s AND g.business_id = %s""",
        (generation_id, ctx.business_id),
    ).fetchone()
    if g is None:
        raise HTTPException(404, "no such DNA generation")
    keys = [
        "id",
        "run_id",
        "source_artwork_id",
        "profile_id",
        "requested",
        "keep",
        "change",
        "fidelity",
        "guidance",
        "subject",
        "created_by",
        "created_at",
        "run_status",
    ]
    out = dict(zip(keys, g, strict=True))
    results = ctx.conn.execute(
        """SELECT r.artwork_id, w.title, coalesce(w.thumbnail_asset_id, w.master_asset_id),
                  r.observed_dna_id, r.comparison
           FROM dna_result r JOIN artwork w ON w.id = r.artwork_id
           WHERE r.generation_id = %s ORDER BY r.created_at""",
        (generation_id,),
    ).fetchall()
    out["results"] = [
        {
            "artwork_id": r[0],
            "title": r[1],
            "image": r[2],
            "observed_dna_id": r[3],
            "comparison": r[4],
        }
        for r in results
    ]
    if out["run_id"]:
        made = ds.run_artworks(ctx.conn, ctx.business_id, out["run_id"])
        have = {str(r["artwork_id"]) for r in out["results"]}
        out["not_analysed"] = [str(a) for a in made if str(a) not in have]
    return out


# --- saved artistic styles -----------------------------------------------------------------


class SaveStyle(Acting):
    """Save an artwork's DNA, a profile or an unsaved adjustment as a reusable style (a
    Visual Style Studio preset with origin 'dna')."""

    source: SourceRef
    profile: dict[str, Any] | None = None
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=600)
    cover_artwork_id: UUID | None = None
    reference_asset_ids: list[UUID] = Field(default_factory=list, max_length=12)
    scope: Literal["person", "project", "brand", "direction", "collection"] = "person"
    scope_id: str = Field(default="", max_length=80)


class SavedStyle(BaseModel):
    preset_id: UUID
    dna_profile_id: UUID
    picks: int
    created_styles: list[str]


@router.post("/save-style")
def save_style(body: SaveStyle, ctx: DB) -> SavedStyle:
    from idea_factory.knowledge import dna_styles

    actor = ctx.actor(body.actor)
    name, prof, ids = _source(ctx, body.source)
    if body.profile is not None:
        prof = body.profile
    cover = body.cover_artwork_id or body.source.artwork_id
    pid = ds.create_profile(
        ctx.conn,
        ctx.business_id,
        name=body.name,
        description=body.description,
        kind="style",
        profile=prof,
        by=actor,
        person=actor,
        parent_id=UUID(ids["profile_id"]) if ids.get("profile_id") else None,
        source_dna_id=UUID(ids["dna_id"]) if ids.get("dna_id") else None,
        sources=[ids],
        note=f"saved as a style from {name[:80]}",
    )
    try:
        out = dna_styles.save_as_style(
            ctx.conn,
            ctx.business_id,
            profile=prof,
            name=body.name,
            by=actor,
            description=body.description,
            dna_profile_id=pid,
            cover_artwork_id=cover,
            reference_asset_ids=list(body.reference_asset_ids),
            scope=body.scope,
            scope_id=body.scope_id,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    ctx.audit(actor, "dna.save_style", out["preset_id"], {"dna_profile_id": str(pid), **ids})
    return SavedStyle(
        preset_id=UUID(out["preset_id"]),
        dna_profile_id=pid,
        picks=out["picks"],
        created_styles=out["created_styles"],
    )
