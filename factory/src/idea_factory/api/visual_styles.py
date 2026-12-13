"""Visual Style Studio API (ADR 0034): the style library, blend previews with conflicts and
suggestions, Surprise me, AI recommend, custom styles, favourites, presets, remembered
blends, style extraction from an uploaded image and sample thumbnails."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from idea_factory.api.context import DB, Ctx
from idea_factory.api.models import Acting, Job, JobRequest
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import style_library as sl

router = APIRouter(prefix="/api")


class StyleSwatch(BaseModel):
    pattern: str
    colors: list[str]


class StyleView(BaseModel):
    key: str
    name: str
    category: str
    description: str
    look: str
    aspects: dict[str, str]
    strengths: list[str]
    tags: list[str]
    swatch: StyleSwatch
    custom: bool
    source: str
    thumbnail: UUID | None = None
    favorite: bool = False
    pairs_with: list[str] = Field(default_factory=list)


class CategoryView(BaseModel):
    key: str
    label: str
    hint: str


class QuickTransform(BaseModel):
    key: str
    label: str
    blend: vs.StyleBlend


class Library(BaseModel):
    categories: list[CategoryView]
    aspects: dict[str, str]
    styles: list[StyleView]
    quick_transforms: list[QuickTransform]
    thumbnails_made: int


def _views(ctx: Ctx, person: str | None) -> tuple[dict[str, vs.Style], list[StyleView]]:
    lib = sl.load_library(ctx.conn, ctx.business_id)
    thumbs = sl.thumbnails(ctx.conn, ctx.business_id)
    favs = set(sl.favorites(ctx.conn, ctx.business_id, person)) if person else set()
    pairs: dict[str, list[str]] = {}
    for a, b, _ in vs.PAIRS:
        pairs.setdefault(a, []).append(b)
        pairs.setdefault(b, []).append(a)
    out = []
    for s in lib.values():
        v = s.view()
        out.append(
            StyleView(
                **v,
                thumbnail=UUID(thumbs[s.key]) if s.key in thumbs else None,
                favorite=s.key in favs,
                pairs_with=[k for k in pairs.get(s.key, []) if k in lib],
            )
        )
    return lib, out


@router.get("/visual-styles")
def library(ctx: DB, person: str | None = None) -> Library:
    """Every style with its description, what it shapes, its sample image (when made) and
    whether this person marked it a favourite."""
    lib, views = _views(ctx, person)
    cats = [CategoryView(key=k, label=v[0], hint=v[1]) for k, v in vs.CATEGORIES.items()]
    have = {s.category for s in lib.values()}
    cats = [c for c in cats if c.key in have or c.key == "custom"]
    for extra in sorted(have - set(vs.CATEGORIES)):
        cats.append(CategoryView(key=extra, label=extra.replace("_", " ").title(), hint=""))
    return Library(
        categories=cats,
        aspects=vs.ASPECTS,
        styles=views,
        quick_transforms=[
            QuickTransform(key=k, label=v[0], blend=vs.quick_blend(k))
            for k, v in vs.QUICK_TRANSFORMS.items()
        ],
        thumbnails_made=sum(1 for v in views if v.thumbnail),
    )


class AspectPlanView(BaseModel):
    aspect: str
    label: str
    owner: str
    owner_name: str
    phrase: str
    support: list[str]


class Conflict(BaseModel):
    keys: list[str]
    names: list[str]
    severity: Literal["clash", "tension", "overlap"]
    advice: str


class StyleSuggestion(BaseModel):
    key: str
    name: str
    why: str
    kind: Literal["pairs_well", "swap", "remove"]
    replaces: str | None = None
    with_: str | None = Field(default=None, alias="with")


class BlendPreview(BaseModel):
    blend: vs.StyleBlend
    primary: str
    short: str
    plan: list[AspectPlanView]
    conflicts: list[Conflict]
    suggestions: list[StyleSuggestion]
    settings: str
    render: str
    critique: list[str]
    avoid: list[str]
    unknown: list[str]


def _check(lib: dict[str, vs.Style], blend: vs.StyleBlend) -> None:
    unknown = [p.key for p in blend.picks if p.key not in lib]
    if unknown:
        raise HTTPException(422, f"no visual style named {unknown[0]}")


def preview_of(lib: dict[str, vs.Style], blend: vs.StyleBlend) -> BlendPreview:
    lib = sl.full_library(blend, lib)
    r = vs.plan(blend, lib)
    g = vs.compile_style_guidance(blend, lib)
    return BlendPreview(
        blend=blend,
        primary=r.primary,
        short=g["short"],
        plan=[
            AspectPlanView(
                aspect=a.aspect,
                label=vs.ASPECTS[a.aspect],
                owner=a.owner,
                owner_name=lib[a.owner].name,
                phrase=a.phrase,
                support=[f"{ph} ({lib[k].name})" for k, ph in a.support],
            )
            for a in r.aspects
        ],
        conflicts=[Conflict(**c) for c in g["conflicts"]],
        suggestions=[StyleSuggestion.model_validate(x) for x in g["suggestions"]],
        settings=g["settings"],
        render=g["render"],
        critique=g["critique"],
        avoid=g["avoid"],
        unknown=r.unknown,
    )


class BlendIn(BaseModel):
    blend: vs.StyleBlend


@router.post("/visual-styles/preview")
def preview(body: BlendIn, ctx: DB) -> BlendPreview:
    """How a combination will be blended: which style shapes which aspect, conflicts with
    how to resolve them, compatible additions, and the exact words every stage reads."""
    lib = sl.full_library(body.blend, sl.load_library(ctx.conn, ctx.business_id))
    _check(lib, body.blend)
    return preview_of(lib, sl.with_custom(body.blend, lib))


class SurpriseIn(BaseModel):
    blend: vs.StyleBlend = Field(default_factory=vs.StyleBlend)
    seed: int | None = None


@router.post("/visual-styles/surprise")
def surprise(body: SurpriseIn, ctx: DB) -> BlendPreview:
    """A random compatible combination; locked styles stay."""
    lib = sl.full_library(body.blend, sl.load_library(ctx.conn, ctx.business_id))
    _check(lib, body.blend)
    return preview_of(lib, sl.with_custom(vs.surprise(body.blend, lib, body.seed), lib))


class RecommendIn(BaseModel):
    blend: vs.StyleBlend = Field(default_factory=vs.StyleBlend)  # its locked picks stay
    direction_id: UUID | None = None
    artwork_id: UUID | None = None
    text: str = Field(default="", max_length=1500)
    controls: adm.ArtControls | None = None
    garments: list[str] = Field(default_factory=list, max_length=8)
    placement: str = Field(default="", max_length=40)
    person: str | None = Field(default=None, max_length=80)


class Recommendation(BlendPreview):
    reasons: list[str]
    method: str


@router.post("/visual-styles/recommend")
def recommend(body: RecommendIn, ctx: DB) -> Recommendation:
    """A recommended blend for the current design, audience, garment and creative
    direction, with the reason for each pick. Rule-based (reads the words and settings);
    it calls no model."""
    lib = sl.full_library(body.blend, sl.load_library(ctx.conn, ctx.business_id))
    _check(lib, body.blend)
    text = [body.text]
    controls = body.controls.model_dump(exclude_none=True) if body.controls else {}
    garments, placement = list(body.garments), body.placement
    if body.direction_id is not None:
        from idea_factory.knowledge import directions as dr

        d = dr.load(ctx.conn, ctx.business_id, body.direction_id)
        if d is None:
            raise HTTPException(404, "no such creative direction")
        text += [d.name, *d.art_styles, d.audience, d.subject_matter, d.meaning, d.notes]
        controls = {**d.controls, **controls}
        garments = garments or d.garments
        placement = placement or d.placement
    if body.artwork_id is not None:
        row = ctx.conn.execute(
            "SELECT title, style, subject, mood FROM artwork WHERE id = %s AND business_id = %s",
            (body.artwork_id, ctx.business_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "no such artwork")
        text += [str(x or "") for x in row]
    liked = sl.favorites(ctx.conn, ctx.business_id, body.person) if body.person else []
    blend, reasons = vs.recommend(
        lib, text=" ".join(text), controls=controls, garments=garments, placement=placement,
        locked=[p for p in body.blend.picks if p.locked], liked=liked,
        palette=body.blend.palette,
    )  # fmt: skip
    p = preview_of(lib, sl.with_custom(blend, lib))
    return Recommendation(
        **p.model_dump(by_alias=True),
        reasons=reasons,
        method="Rule-based: matched your brief's words, settings, garment and favourites "
        "against the style library; no model was called.",
    )


class CustomStyleIn(Acting):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=8, max_length=400)
    category: (
        Literal["style", "medium", "tattoo", "texture", "color", "layout", "lettering", "custom"]
        | None
    ) = None


@router.post("/visual-styles/custom")
def add_custom(body: CustomStyleIn, ctx: DB) -> StyleView:
    """Add a style in your own words ("rusted Soviet propaganda poster with halftone")."""
    actor = ctx.actor(body.actor)
    lib = sl.load_library(ctx.conn, ctx.business_id)
    spec = vs.style_from_words(body.name, body.description, lib)
    if body.category:
        spec["category"] = body.category
    key = sl.add_custom(ctx.conn, ctx.business_id, spec, actor)
    ctx.audit(actor, "styles.custom_added", key, {"name": spec["name"]})
    _, views = _views(ctx, actor)
    return next(v for v in views if v.key == key)


@router.post("/visual-styles/custom/{key}/retire")
def retire_custom(key: str, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if not sl.retire_custom(ctx.conn, ctx.business_id, key, actor):
        raise HTTPException(404, "no such custom style")
    ctx.audit(actor, "styles.custom_retired", key, {})
    return {"retired": key}


class FavoriteIn(Acting):
    favorite: bool = True


@router.put("/visual-styles/{key}/favorite")
def favorite(key: str, body: FavoriteIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if key not in sl.load_library(ctx.conn, ctx.business_id):
        raise HTTPException(404, "no such visual style")
    sl.set_favorite(ctx.conn, ctx.business_id, actor, key, body.favorite)
    return {"key": key, "favorite": body.favorite,
            "favorites": sl.favorites(ctx.conn, ctx.business_id, actor)}  # fmt: skip


# ---- presets --------------------------------------------------------------------------------


class StylePresetIn(Acting):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=600)
    blend: vs.StyleBlend
    intensities: dict[str, int] = Field(default_factory=dict)
    guidelines: dict[str, str] = Field(default_factory=dict)
    cover_artwork_id: UUID | None = None
    reference_asset_ids: list[UUID] = Field(default_factory=list, max_length=12)
    scope: Literal["person", "project", "brand", "direction", "collection"] = "person"
    scope_id: str = Field(default="", max_length=80)


class PresetView(BaseModel):
    id: UUID
    name: str
    description: str
    blend: dict[str, Any]
    short: str
    intensities: dict[str, Any]
    guidelines: dict[str, Any]
    cover_artwork_id: UUID | None
    reference_asset_ids: list[str]
    scope: str
    scope_id: str
    origin: str
    revision: int
    created_by: str
    updated_by: str
    updated_at: datetime


def _preset_view(lib: dict[str, vs.Style], r: dict[str, Any]) -> PresetView:
    blend = vs.parse_blend(r["blend"])
    return PresetView(
        **{k: r[k] for k in PresetView.model_fields if k in r and k not in ("short", "blend")},
        blend=blend.model_dump(mode="json"),
        short=vs.short_text(blend, {**lib, **vs.lib_for(blend)}),
    )


@router.get("/style-presets")
def list_presets(ctx: DB) -> list[PresetView]:
    lib = sl.load_library(ctx.conn, ctx.business_id)
    return [_preset_view(lib, r) for r in sl.presets(ctx.conn, ctx.business_id)]


def _save(ctx: Ctx, body: StylePresetIn, preset_id: UUID | None) -> PresetView:
    actor = ctx.actor(body.actor)
    lib = sl.full_library(body.blend, sl.load_library(ctx.conn, ctx.business_id))
    _check(lib, body.blend)
    if body.blend.empty():
        raise HTTPException(422, "choose at least one style for the preset")
    if (
        body.cover_artwork_id
        and not ctx.conn.execute(
            "SELECT 1 FROM artwork WHERE id = %s AND business_id = %s",
            (body.cover_artwork_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such artwork")
    data = body.model_dump(exclude={"actor"})
    data["name"] = " ".join(body.name.split())
    data["blend"] = sl.with_custom(body.blend, lib).model_dump(mode="json")
    try:
        pid = sl.save_preset(ctx.conn, ctx.business_id, data, actor, preset_id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    ctx.audit(actor, "styles.preset_saved", str(pid), {"name": data["name"]})
    r = sl.preset(ctx.conn, ctx.business_id, pid)
    assert r is not None  # noqa: S101
    return _preset_view(lib, r)


@router.post("/style-presets")
def create_preset(body: StylePresetIn, ctx: DB) -> PresetView:
    """Save a named style combination."""
    return _save(ctx, body, None)


@router.put("/style-presets/{preset_id}")
def update_preset(preset_id: UUID, body: StylePresetIn, ctx: DB) -> PresetView:
    """Save a new revision of a preset (every revision is kept)."""
    return _save(ctx, body, preset_id)


@router.post("/style-presets/{preset_id}/archive")
def archive_preset(preset_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    if not sl.archive_preset(ctx.conn, ctx.business_id, preset_id, actor):
        raise HTTPException(404, "no such style preset")
    ctx.audit(actor, "styles.preset_archived", str(preset_id), {})
    return {"archived": str(preset_id)}


@router.get("/style-presets/{preset_id}/revisions")
def preset_revisions(preset_id: UUID, ctx: DB) -> list[dict[str, Any]]:
    if sl.preset(ctx.conn, ctx.business_id, preset_id) is None:
        raise HTTPException(404, "no such style preset")
    return sl.revisions(ctx.conn, ctx.business_id, preset_id)


# ---- remembered blends ----------------------------------------------------------------------


class Remembered(BaseModel):
    blend: dict[str, Any]
    source: str


@router.get("/visual-styles/remembered")
def remembered(
    ctx: DB,
    direction_id: UUID | None = None,
    project_id: UUID | None = None,
    collection_id: UUID | None = None,
    brand_id: UUID | None = None,
    person: str | None = None,
) -> Remembered:
    """The blend that applies here: the direction's own, then the project's, the
    collection's, the brand's, then the person's last used."""
    got = sl.recall(
        ctx.conn, ctx.business_id, direction_id=direction_id, project_id=project_id,
        collection_id=collection_id, brand_id=brand_id, person=person,
    )  # fmt: skip
    return Remembered(**got)


class RememberIn(Acting):
    scope: Literal["person", "project", "collection", "brand"]
    scope_id: str | None = Field(default=None, max_length=80)  # the person: the actor
    blend: vs.StyleBlend


_SCOPE_TABLE = {
    "project": "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
    "collection": "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
    "brand": "SELECT 1 FROM brand WHERE id = %s AND business_id = %s",
}


@router.put("/visual-styles/remembered")
def remember(body: RememberIn, ctx: DB) -> Remembered:
    """Keep a blend for a project, collection, brand or yourself (an empty blend forgets)."""
    actor = ctx.actor(body.actor)
    lib = sl.full_library(body.blend, sl.load_library(ctx.conn, ctx.business_id))
    _check(lib, body.blend)
    sid = actor if body.scope == "person" else (body.scope_id or "")
    if body.scope != "person":
        try:
            UUID(sid)
        except ValueError:
            raise HTTPException(422, f"choose the {body.scope}") from None
        if not ctx.conn.execute(_SCOPE_TABLE[body.scope], (sid, ctx.business_id)).fetchone():
            raise HTTPException(404, f"no such {body.scope}")
    blend = sl.with_custom(body.blend, lib).model_dump(mode="json")
    sl.remember(ctx.conn, ctx.business_id, body.scope, sid, blend, actor)
    return Remembered(blend=blend if body.blend.picks else {}, source=body.scope)


# ---- extraction and thumbnails --------------------------------------------------------------


class ExtractIn(Acting):
    asset_id: UUID


@router.post("/visual-styles/extract")
def extract(body: ExtractIn, ctx: DB) -> Job:
    """Read the visual styles of an uploaded image (one image-reading call). Upload with
    POST /api/creative-directions/reference-uploads first."""
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    return start_job(JobRequest(actor=actor, kind="extract_styles", asset_id=body.asset_id), ctx)


class Extraction(BaseModel):
    id: UUID
    asset_id: UUID
    blend: dict[str, Any]
    preview: BlendPreview
    summary: str
    new_styles: list[str]
    made_by: str
    made_at: datetime


@router.get("/visual-styles/extractions")
def extractions(ctx: DB, asset_id: UUID) -> list[Extraction]:
    rows = ctx.conn.execute(
        """SELECT id, asset_id, blend, summary, new_styles, made_by, made_at
           FROM visual_style_extraction WHERE business_id = %s AND asset_id = %s
           ORDER BY made_at DESC LIMIT 5""",
        (ctx.business_id, asset_id),
    ).fetchall()
    lib = sl.load_library(ctx.conn, ctx.business_id)
    out = []
    for r in rows:
        blend = vs.parse_blend(r[2])
        blend = blend.model_copy(update={"picks": [p for p in blend.picks if p.key in lib]})
        out.append(
            Extraction(
                id=r[0], asset_id=r[1], blend=blend.model_dump(mode="json"),
                preview=preview_of(lib, blend), summary=r[3], new_styles=list(r[4] or []),
                made_by=r[5], made_at=r[6],
            )
        )  # fmt: skip
    return out


class ThumbnailsIn(Acting):
    count: int = Field(default=6, ge=1, le=24)
    style_keys: list[str] = Field(default_factory=list, max_length=24)


@router.post("/visual-styles/thumbnails")
def make_thumbnails(body: ThumbnailsIn, ctx: DB) -> Job:
    """Make sample images for styles that have none (or remake the ones named): one image
    call each, on the image subscription."""
    from idea_factory.api.routes import start_job

    actor = ctx.actor(body.actor)
    lib = sl.load_library(ctx.conn, ctx.business_id)
    bad = [k for k in body.style_keys if k not in lib]
    if bad:
        raise HTTPException(404, f"no visual style named {bad[0]}")
    return start_job(
        JobRequest(actor=actor, kind="style_thumbnails", count=body.count,
                   style_keys=body.style_keys),
        ctx,
    )  # fmt: skip
