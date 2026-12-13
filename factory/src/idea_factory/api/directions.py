"""Saved creative directions, results with quick actions, slogans and quick feedback
(ADR 0031)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from idea_factory.api.context import DB, Ctx
from idea_factory.api.models import Acting, Job, JobRequest
from idea_factory.generation import runs as gr
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import directions as dr
from idea_factory.knowledge import style_library as sl
from idea_factory.knowledge import taste

router = APIRouter(prefix="/api")

GarmentKey = Literal["oversized_tee", "tee", "hoodie", "crewneck", "tank", "long_sleeve", "hat"]
Placement = Literal[
    "front_emblem_back_print", "front_only", "back_only", "full_front", "artwork_only"
]
SLUG = r"^[a-z0-9][a-z0-9_]{0,63}$"


def _words(v: list[str], n: int = 60) -> list[str]:
    out: list[str] = []
    for s in v:
        s = " ".join(str(s).split())[:n]
        if s and s.lower() not in (x.lower() for x in out):
            out.append(s)
    return out


class ReferenceTraitIn(BaseModel):
    """What the person likes about one reference image (ADR 0033)."""

    kind: Literal["artwork", "upload"]
    id: UUID
    aspects: list[adm.Aspect] = Field(default_factory=list, max_length=14)
    guidance: str = Field(default="", max_length=900)

    @field_validator("aspects")
    @classmethod
    def _once(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class ReferenceTraitView(ReferenceTraitIn):
    title: str
    image: UUID | None


class DirectionIn(Acting):
    name: str = Field(min_length=2, max_length=80)
    art_styles: list[str] = Field(default_factory=list, max_length=8)
    slogan_tone: str = Field(default="", max_length=300)
    garments: list[GarmentKey] = Field(default_factory=list, max_length=7)
    placement: Placement = "front_emblem_back_print"
    lettering: Literal["separate", "in_art", "none"] = "separate"
    palette: list[str] = Field(default_factory=list, max_length=8)
    reference_artwork_ids: list[UUID] = Field(default_factory=list, max_length=12)
    reference_notes: str = Field(default="", max_length=600)
    avoid: list[str] = Field(default_factory=list, max_length=20)
    avoid_areas: list[str] = Field(default_factory=list, max_length=40)
    include_areas: list[str] = Field(default_factory=list, max_length=20)
    equipment_preset_id: UUID | None = None
    notes: str = Field(default="", max_length=600)
    variety: Literal["close", "balanced", "explore"] = "balanced"
    quantity: int = Field(default=4, ge=1, le=12)
    # Art direction settings (ADR 0033).
    controls: adm.ArtControls = Field(default_factory=adm.ArtControls)
    interpretations: list[adm.Interpretation] = Field(default_factory=list, max_length=9)
    audience: str = Field(default="", max_length=300)
    subject_matter: str = Field(default="", max_length=300)
    meaning: str = Field(default="", max_length=300)
    avoid_look: list[str] = Field(default_factory=list, max_length=20)
    reference_traits: list[ReferenceTraitIn] = Field(default_factory=list, max_length=12)
    reference_guidance: str = Field(default="", max_length=1500)
    type_layout: Literal["above", "behind"] = "above"
    # The Visual Style Studio blend (ADR 0034).
    style_blend: vs.StyleBlend = Field(default_factory=vs.StyleBlend)

    @field_validator("art_styles", "palette", "avoid")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _words(v)

    @field_validator("avoid_look")
    @classmethod
    def _looks(cls, v: list[str]) -> list[str]:
        return _words(v, 80)

    @field_validator("interpretations")
    @classmethod
    def _methods(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @field_validator("avoid_areas", "include_areas")
    @classmethod
    def _slugs(cls, v: list[str]) -> list[str]:
        import re

        bad = [s for s in v if not re.match(SLUG, s)]
        if bad:
            raise ValueError(f"not an area: {bad[0]}")
        return list(dict.fromkeys(v))


class DirectionView(BaseModel):
    id: UUID
    name: str
    art_styles: list[str]
    slogan_tone: str
    garments: list[str]
    placement: str
    lettering: str
    palette: list[str]
    reference_artwork_ids: list[UUID]
    reference_notes: str
    avoid: list[str]
    avoid_areas: list[str]
    include_areas: list[str]
    equipment_preset_id: UUID | None
    equipment_name: str | None
    notes: str
    variety: str
    quantity: int
    status: str
    summary: str
    created_by: str
    updated_by: str
    updated_at: datetime
    projects: int
    controls: adm.ArtControls
    interpretations: list[str]
    audience: str
    subject_matter: str
    meaning: str
    avoid_look: list[str]
    reference_traits: list[ReferenceTraitView]
    reference_guidance: str
    type_layout: str
    look: str
    style_blend: dict[str, Any] = Field(default_factory=dict)


_VIEW = """
SELECT d.id, d.name, d.art_styles, d.slogan_tone, d.garments, d.placement, d.lettering,
       d.palette, d.reference_artwork_ids, d.reference_notes, d.avoid, d.avoid_areas,
       d.include_areas, d.equipment_preset_id, p.name, d.notes, d.variety, d.quantity,
       d.status, d.created_by, d.updated_by, d.updated_at,
       (SELECT count(*) FROM collection c WHERE c.creative_direction_id = d.id),
       d.controls, d.interpretations, d.audience, d.subject_matter, d.meaning, d.avoid_look,
       d.reference_traits, d.reference_guidance, d.type_layout, d.style_blend
FROM creative_direction d LEFT JOIN equipment_preset p ON p.id = d.equipment_preset_id
"""


def _controls(raw: Any) -> adm.ArtControls:
    try:
        return adm.ArtControls.model_validate(
            {k: v for k, v in dict(raw or {}).items() if k in adm.ArtControls.model_fields}
        )
    except ValueError:
        return adm.ArtControls()


def _trait_views(ctx: Ctx | None, raw: Any) -> list[ReferenceTraitView]:
    """The stored reference traits with a title and image to show."""
    items = [t for t in (raw or []) if isinstance(t, dict) and t.get("id")]
    if not items:
        return []
    shown: dict[str, tuple[str, Any]] = {}
    if ctx is not None:
        ids = [str(t["id"]) for t in items]
        for i, title, image in ctx.conn.execute(
            """SELECT w.id::text, w.title, coalesce(w.thumbnail_asset_id, w.master_asset_id)
               FROM artwork w WHERE w.id::text = ANY(%s) AND w.business_id = %s
               UNION ALL
               SELECT a.id::text, coalesce(nullif(a.brief, ''), 'Uploaded reference'), a.id
               FROM asset a WHERE a.id::text = ANY(%s) AND a.business_id = %s""",
            (ids, ctx.business_id, ids, ctx.business_id),
        ).fetchall():
            shown[i] = (title, image)
    out = []
    for t in items:
        title, image = shown.get(str(t["id"]), ("(missing)", None))
        try:
            out.append(
                ReferenceTraitView(
                    kind=t.get("kind", "artwork"),
                    id=t["id"],
                    aspects=[a for a in t.get("aspects") or [] if a in adm.ASPECTS],
                    guidance=str(t.get("guidance") or "")[:900],
                    title=str(title)[:200],
                    image=image,
                )
            )
        except ValueError:
            continue
    return out


def _view(r: Any, ctx: Ctx | None = None) -> DirectionView:
    d = dr.Direction(
        id=r[0],
        name=r[1],
        art_styles=list(r[2] or []),
        slogan_tone=r[3],
        garments=list(r[4] or []),
        placement=r[5],
        lettering=r[6],
        palette=list(r[7] or []),
        reference_artwork_ids=[str(x) for x in r[8] or []],
        reference_notes=r[9],
        avoid=list(r[10] or []),
        avoid_areas=list(r[11] or []),
        include_areas=list(r[12] or []),
        equipment_preset_id=r[13],
        notes=r[15],
        variety=r[16],
        quantity=r[17],
        controls=_controls(r[23]).model_dump(),
        interpretations=list(r[24] or []),
        audience=r[25],
        subject_matter=r[26],
        meaning=r[27],
        avoid_look=list(r[28] or []),
        reference_traits=dr.with_artwork_traits(r[29], [str(x) for x in r[8] or []]),
        reference_guidance=r[30],
        type_layout=r[31],
        style_blend=dict(r[32] or {}),
    )
    return DirectionView(
        id=r[0],
        name=r[1],
        art_styles=d.art_styles,
        slogan_tone=r[3],
        garments=d.garments,
        placement=r[5],
        lettering=r[6],
        palette=d.palette,
        reference_artwork_ids=[UUID(x) for x in d.reference_artwork_ids],
        reference_notes=r[9],
        avoid=d.avoid,
        avoid_areas=d.avoid_areas,
        include_areas=d.include_areas,
        equipment_preset_id=r[13],
        equipment_name=r[14],
        notes=r[15],
        variety=r[16],
        quantity=r[17],
        status=r[18],
        summary=dr.summary(d, dr.Brief(start="surprise", equipment_name=r[14] or "")),
        created_by=r[19],
        updated_by=r[20],
        updated_at=r[21],
        projects=int(r[22]),
        controls=_controls(r[23]),
        interpretations=d.interpretations,
        audience=d.audience,
        subject_matter=d.subject_matter,
        meaning=d.meaning,
        avoid_look=d.avoid_look,
        reference_traits=_trait_views(ctx, d.reference_traits),
        reference_guidance=d.reference_guidance,
        type_layout=d.type_layout,
        look=dr.short_look(dr.art_direction(d, dr.Brief()), styles=True),
        style_blend=vs.parse_blend(d.style_blend).model_dump(mode="json"),
    )


def direction_view(ctx: Ctx, direction_id: UUID) -> DirectionView:
    r = ctx.conn.execute(
        _VIEW + " WHERE d.id = %s AND d.business_id = %s", (direction_id, ctx.business_id)
    ).fetchone()
    if r is None:
        raise HTTPException(404, "no such creative direction")
    return _view(r, ctx)


@router.get("/creative-directions")
def list_directions(ctx: DB, archived: bool = False) -> list[DirectionView]:
    rows = ctx.conn.execute(
        _VIEW + " WHERE d.business_id = %s AND (d.status = 'active' OR %s) "
        "ORDER BY d.updated_at DESC",
        (ctx.business_id, archived),
    ).fetchall()
    return [_view(r, ctx) for r in rows]


@router.get("/creative-directions/{direction_id}")
def get_direction(direction_id: UUID, ctx: DB) -> DirectionView:
    return direction_view(ctx, direction_id)


def _check_refs(ctx: Ctx, body: DirectionIn) -> None:
    if (
        body.equipment_preset_id
        and not ctx.conn.execute(
            "SELECT 1 FROM equipment_preset WHERE id = %s AND business_id = %s",
            (body.equipment_preset_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such equipment preset")
    if body.reference_artwork_ids:
        n = ctx.conn.execute(
            "SELECT count(*) FROM artwork WHERE id = ANY(%s) AND business_id = %s",
            (body.reference_artwork_ids, ctx.business_id),
        ).fetchone()
        if not n or n[0] != len(set(body.reference_artwork_ids)):
            raise HTTPException(404, "a reference artwork was not found")
    uploads = [t.id for t in body.reference_traits if t.kind == "upload"]
    if uploads:
        from idea_factory.knowledge import projects as pj

        n = ctx.conn.execute(
            "SELECT count(*) FROM asset WHERE id = ANY(%s) AND business_id = %s AND provider = %s",
            (uploads, ctx.business_id, pj.UPLOAD_PROVIDER),
        ).fetchone()
        if not n or n[0] != len(set(uploads)):
            raise HTTPException(404, "an uploaded reference was not found")
    slugs = [*body.avoid_areas, *body.include_areas]
    if slugs:
        from idea_factory.knowledge import taxonomy as taxo

        taxo.ensure_seed(ctx.conn, ctx.business_id)
    if set(body.avoid_areas) & set(body.include_areas):
        raise HTTPException(422, "an area can't be both included and avoided")
    if slugs:
        found = {
            r[0]
            for r in ctx.conn.execute(
                "SELECT slug FROM creative_area WHERE business_id = %s AND slug = ANY(%s)",
                (ctx.business_id, slugs),
            ).fetchall()
        }
        missing = [s for s in slugs if s not in found]
        if missing:
            raise HTTPException(422, f"no creative area named {missing[0]}")


def _traits(body: DirectionIn) -> list[dict[str, Any]]:
    """Traits of the direction's own references only: an artwork trait whose artwork is no
    longer a reference is dropped; uploads are references by themselves."""
    refs = {str(x) for x in body.reference_artwork_ids}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for t in body.reference_traits:
        if str(t.id) in seen or (t.kind == "artwork" and str(t.id) not in refs):
            continue
        seen.add(str(t.id))
        out.append(
            {"kind": t.kind, "id": str(t.id), "aspects": list(t.aspects),
             "guidance": " ".join(t.guidance.split())}
        )  # fmt: skip
    # Every artwork reference gets its (empty) trait entry, also when a client sent none.
    return dr.with_artwork_traits(out, [str(x) for x in body.reference_artwork_ids])


def _values(body: DirectionIn, ctx: Ctx) -> tuple[Any, ...]:
    blend = _blend(ctx, body.style_blend)
    return (
        " ".join(body.name.split()),
        Jsonb(body.art_styles),
        body.slogan_tone.strip(),
        Jsonb(list(dict.fromkeys(body.garments))),
        body.placement,
        body.lettering,
        Jsonb(body.palette),
        Jsonb([str(x) for x in dict.fromkeys(body.reference_artwork_ids)]),
        body.reference_notes.strip(),
        Jsonb(body.avoid),
        Jsonb(body.avoid_areas),
        Jsonb(body.include_areas),
        body.equipment_preset_id,
        body.notes.strip(),
        body.variety,
        body.quantity,
        Jsonb(body.controls.model_dump(exclude_none=True)),
        Jsonb(list(body.interpretations)),
        " ".join(body.audience.split()),
        " ".join(body.subject_matter.split()),
        " ".join(body.meaning.split()),
        Jsonb(body.avoid_look),
        Jsonb(_traits(body)),
        body.reference_guidance.strip(),
        body.type_layout,
        Jsonb(blend.model_dump(mode="json")),
    )


def _blend(ctx: Ctx, blend: vs.StyleBlend) -> vs.StyleBlend:
    """A blend checked against the library, carrying its custom styles' definitions."""
    lib = sl.full_library(blend, sl.load_library(ctx.conn, ctx.business_id))
    unknown = [p.key for p in blend.picks if p.key not in lib]
    if unknown:
        raise HTTPException(422, f"no visual style named {unknown[0]}")
    return sl.with_custom(blend, lib)


def _name_taken(ctx: Ctx, name: str, other: UUID | None) -> None:
    if ctx.conn.execute(
        """SELECT 1 FROM creative_direction WHERE business_id = %s AND status = 'active'
           AND lower(name) = lower(%s) AND id IS DISTINCT FROM %s""",
        (ctx.business_id, " ".join(name.split()), other),
    ).fetchone():
        raise HTTPException(409, "a creative direction with that name already exists")


@router.post("/creative-directions")
def create_direction(body: DirectionIn, ctx: DB) -> DirectionView:
    actor = ctx.actor(body.actor)
    _check_refs(ctx, body)
    _name_taken(ctx, body.name, None)
    row = ctx.conn.execute(
        """INSERT INTO creative_direction (business_id, name, art_styles, slogan_tone, garments,
               placement, lettering, palette, reference_artwork_ids, reference_notes, avoid,
               avoid_areas, include_areas, equipment_preset_id, notes, variety, quantity,
               controls, interpretations, audience, subject_matter, meaning, avoid_look,
               reference_traits, reference_guidance, type_layout, style_blend, created_by,
               updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id""",
        (ctx.business_id, *_values(body, ctx), actor, actor),
    ).fetchone()
    assert row is not None  # noqa: S101
    ctx.audit(actor, "direction.create", str(row[0]), {"name": body.name})
    return direction_view(ctx, row[0])


@router.put("/creative-directions/{direction_id}")
def update_direction(direction_id: UUID, body: DirectionIn, ctx: DB) -> DirectionView:
    actor = ctx.actor(body.actor)
    direction_view(ctx, direction_id)
    _check_refs(ctx, body)
    _name_taken(ctx, body.name, direction_id)
    ctx.conn.execute(
        """UPDATE creative_direction SET name = %s, art_styles = %s, slogan_tone = %s,
               garments = %s, placement = %s, lettering = %s, palette = %s,
               reference_artwork_ids = %s, reference_notes = %s, avoid = %s, avoid_areas = %s,
               include_areas = %s, equipment_preset_id = %s, notes = %s, variety = %s,
               quantity = %s, controls = %s, interpretations = %s, audience = %s,
               subject_matter = %s, meaning = %s, avoid_look = %s, reference_traits = %s,
               reference_guidance = %s, type_layout = %s, style_blend = %s, updated_by = %s,
               updated_at = now()
           WHERE id = %s AND business_id = %s""",
        (*_values(body, ctx), actor, direction_id, ctx.business_id),
    )
    ctx.audit(actor, "direction.update", str(direction_id), {"name": body.name})
    return direction_view(ctx, direction_id)


class ArchiveDirection(Acting):
    archived: bool = True


@router.post("/creative-directions/{direction_id}/archive")
def archive_direction(direction_id: UUID, body: ArchiveDirection, ctx: DB) -> DirectionView:
    """Archived directions leave the list; projects and runs keep their link to them."""
    actor = ctx.actor(body.actor)
    v = direction_view(ctx, direction_id)
    if not body.archived:
        _name_taken(ctx, v.name, direction_id)
    ctx.conn.execute(
        "UPDATE creative_direction SET status = %s, updated_by = %s, updated_at = now() "
        "WHERE id = %s",
        ("archived" if body.archived else "active", actor, direction_id),
    )
    ctx.audit(actor, "direction.archive", str(direction_id), {"archived": body.archived})
    return direction_view(ctx, direction_id)


class Starter(BaseModel):
    key: str
    name: str
    description: str
    direction: dict[str, Any]


@router.get("/creative-directions-starters")
def starters(ctx: DB) -> list[Starter]:
    """Ready-made directions a person can save as they are or change first."""
    from idea_factory.knowledge import taxonomy as taxo

    taxo.ensure_seed(ctx.conn, ctx.business_id)
    areas = {
        r[0]
        for r in ctx.conn.execute(
            "SELECT slug FROM creative_area WHERE business_id = %s AND status = 'active'",
            (ctx.business_id,),
        ).fetchall()
    }
    preset = ctx.conn.execute(
        """SELECT id FROM equipment_preset WHERE business_id = %s AND name ILIKE '%%O1%%'
           ORDER BY (name ILIKE '%%planned%%') DESC, updated_at DESC LIMIT 1""",
        (ctx.business_id,),
    ).fetchone()
    return [
        Starter(**ANIME_GYM_STREETWEAR, direction=anime_gym_direction(areas, preset)),
        Starter(**TACTICAL_STREETWEAR, direction=tactical_direction(areas, preset)),
    ]


# The Anime Gym Streetwear starter (ADR 0031, updated by ADR 0033): mature seinen-inspired
# dark fantasy ink, symbolic rather than literal, restrained palette, premium Japanese
# streetwear. Other styles stay available in any direction that chooses them.
ANIME_GYM_STREETWEAR: dict[str, str] = {
    "key": "anime_gym_streetwear",
    "name": "Anime Gym Streetwear",
    "description": "Oversized tees and hoodies with mature, seinen-inspired dark fantasy ink "
    "illustration: symbolic rather than literal, restrained palette, a small front emblem "
    "and a bold back print.",
}
ANIME_GYM_LOOK: dict[str, Any] = {
    "art_styles": [
        "mature seinen-inspired dark fantasy manga ink illustration",
        "detailed black ink with intricate engraved linework",
        "gothic and medieval influences",
        "distressed vintage screen-print texture",
    ],
    "slogan_tone": "short, serious lifting language with dry humour; never generic motivational",
    "palette": ["bone white", "ink black", "aged gold", "muted oxblood"],
    "notes": "Premium Japanese streetwear: dramatic shadows, expressive silhouettes, mature "
    "anatomical proportions, strong negative space, visually powerful compositions. The "
    "link to lifting comes through symbolism and the slogan, not by drawing a gym.",
    "controls": {
        "interpretation": "symbolic",
        "maturity": "mature",
        "intensity": "bold",
        "detail": "intricate",
        "gym_imagery": "subtle",
        "anime_influence": "recognizable",
    },
    "interpretations": [],
    "audience": "People who train seriously (lifters, powerlifters, early-morning regulars) "
    "and love manga and dark fantasy.",
    "subject_matter": "Fallen and wandering knights, armoured figures, dragons and mythic "
    "beasts, chains, blades, ruined cathedrals, burdens carried, abstract forms of endurance; "
    "original characters only.",
    "meaning": "Perseverance, discipline, the solitude of the grind, carrying weight, rising "
    "after defeat.",
    "avoid_look": [
        "chibi characters",
        "cute mascots",
        "cartoon gym equipment",
        "oversized expressive eyes",
        "childish proportions",
        "generic cel shading",
        "sticker-style artwork",
        "generic motivational gym graphics",
        "excessively literal interpretations",
        "unnecessary gym equipment",
        "generic AI fantasy artwork",
    ],
    "type_layout": "behind",
}


# The starter's visual style blend (ADR 0034): seinen leads, drawn in heavy ink with
# engraved shading, gothic seasoning and a distressed print surface, in a limited palette.
ANIME_GYM_STYLES: dict[str, Any] = {
    "picks": [
        {"key": "seinen", "influence": 80}, {"key": "ink_drawing", "influence": 60},
        {"key": "engraving", "influence": 45}, {"key": "gothic", "influence": 35},
        {"key": "distressed", "influence": 30}, {"key": "limited_palette", "influence": 70},
    ],
    "primary": "seinen",
    "palette": ["bone white", "ink black", "aged gold", "muted oxblood"],
}  # fmt: skip


def anime_gym_direction(areas: set[str], preset: Any) -> dict[str, Any]:
    return {
        "name": ANIME_GYM_STREETWEAR["name"],
        **ANIME_GYM_LOOK,
        "style_blend": ANIME_GYM_STYLES,
        "garments": ["oversized_tee", "hoodie"],
        "placement": "front_emblem_back_print",
        "lettering": "separate",
        "reference_artwork_ids": [],
        "reference_notes": "",
        "avoid": [
            "existing anime characters or franchises",
            "copyrighted logos",
            "generic stock gym clip art",
        ],
        "avoid_areas": [a for a in ("anime_fan_art",) if a in areas],
        "include_areas": [a for a in ("original_anime", "gym_apparel", "streetwear") if a in areas],
        "equipment_preset_id": str(preset[0]) if preset else None,
        "variety": "balanced",
        "quantity": 4,
        "reference_traits": [],
        "reference_guidance": "",
    }


# The Tactical Faith Streetwear starter (ADR 0036): the design language of premium
# faith, warrior and strength apparel graphics (large monochrome back prints, distressed
# ink, engraved / woodcut / tattoo-flash linework, emblems with ring text, bold uppercase,
# stencil and blackletter lettering) as an original look. Brands in this genre are a
# reference for the *kind* of design only: no artwork, slogan, logo or identity of any brand
# is named, copied or imitated.
TACTICAL_STREETWEAR: dict[str, str] = {
    "key": "tactical_faith_streetwear",
    "name": "Tactical Faith Streetwear",
    "description": "Premium faith, warrior and strength apparel graphics: large monochrome "
    "back prints, emblems with ring text, engraved and woodcut linework, distressed ink and "
    "bold uppercase, stencil or blackletter lettering, all original.",
}
TACTICAL_LOOK: dict[str, Any] = {
    "art_styles": [
        "monochrome engraved and woodcut illustration",
        "tattoo flash and blackwork linework",
        "emblem and crest layouts with ring text",
        "distressed screen-print ink texture",
    ],
    "slogan_tone": "short, weighty and declarative: faith, duty, discipline, sacrifice, "
    "brotherhood; scripture-like or creed-like, never cheesy or generic motivational",
    "palette": ["ink black", "bone white"],
    "notes": "Professional apparel graphics, not illustrations with text added: the image "
    "and the lettering are one locked-up composition (central illustration, words on a ring, "
    "banner or headline band), printable in one ink, with balanced negative space. Make an "
    "original piece with the feel of the genre; never copy a brand's artwork, slogans, logos "
    "or identity.",
    "controls": {
        "interpretation": "symbolic",
        "maturity": "mature",
        "intensity": "bold",
        "detail": "intricate",
        "gym_imagery": "subtle",
        "anime_influence": None,
    },
    "interpretations": [],
    "audience": "Men and women who train, serve or lead: lifters, veterans and first "
    "responders, people of faith who see discipline as a spiritual practice.",
    "subject_matter": "Armoured warriors and crusader knights, lions, eagles and wolves, "
    "crosses, crowns of thorns, swords and shields, helmets, broken chains, skulls as "
    "memento mori, mountains and storms, iron and stone; original symbols only.",
    "meaning": "Faith, purpose, sacrifice, strength, discipline, spiritual warfare, "
    "resilience, courage, accountability, brotherhood, ambition.",
    "avoid_look": [
        "copied brand artwork, slogans or logos",
        "generic AI illustration polish",
        "cartoon or cute characters",
        "clip-art crosses and flags",
        "full-colour rendering",
        "text placed beside the picture instead of designed with it",
        "thin hairlines that vanish when printed",
        "gore or glorified violence",
        "cheesy motivational poster type",
    ],
    "type_layout": "above",
}
TACTICAL_STYLES: dict[str, Any] = {
    "picks": [
        {"key": "engraving", "influence": 75}, {"key": "woodcut", "influence": 45},
        {"key": "tattoo_flash", "influence": 40}, {"key": "religious_iconography", "influence": 40},
        {"key": "tactical", "influence": 35}, {"key": "circular_emblem", "influence": 60},
        {"key": "bold_uppercase", "influence": 60}, {"key": "arched_type", "influence": 45},
        {"key": "distressed", "influence": 55}, {"key": "pure_bw", "influence": 85},
    ],
    "primary": "engraving",
    "palette": ["ink black", "bone white"],
}  # fmt: skip


def tactical_direction(areas: set[str], preset: Any) -> dict[str, Any]:
    return {
        "name": TACTICAL_STREETWEAR["name"],
        **TACTICAL_LOOK,
        "style_blend": TACTICAL_STYLES,
        "garments": ["oversized_tee", "hoodie", "hat"],
        "placement": "front_emblem_back_print",
        "lettering": "in_art",
        "reference_artwork_ids": [],
        "reference_notes": "",
        "avoid": [
            "existing brands' artwork, slogans, logos or identities",
            "real military unit insignia",
            "hate symbols or extremist imagery",
        ],
        "avoid_areas": [a for a in ("anime_fan_art",) if a in areas],
        "include_areas": [
            a
            for a in ("christian_art", "military_inspired", "gym_apparel", "streetwear")
            if a in areas
        ],
        "equipment_preset_id": str(preset[0]) if preset else None,
        "variety": "balanced",
        "quantity": 4,
        "reference_traits": [],
        "reference_guidance": "",
    }


STARTER_LOOKS: dict[str, dict[str, Any]] = {
    "anime_gym_streetwear": ANIME_GYM_LOOK,
    "tactical_faith_streetwear": TACTICAL_LOOK,
}
STARTER_BLENDS: dict[str, dict[str, Any]] = {
    "anime_gym_streetwear": ANIME_GYM_STYLES,
    "tactical_faith_streetwear": TACTICAL_STYLES,
}


# Composing a brief -----------------------------------------------------------------------


class CombinePick(BaseModel):
    artwork_id: UUID
    elements: list[Literal["subject", "style", "composition", "palette", "slogan", "mood"]] = Field(
        min_length=1, max_length=6
    )


class ComposeRequest(BaseModel):
    direction_id: UUID
    start: dr.Start = "surprise"
    idea: str = Field(default="", max_length=800)
    reference_ids: list[UUID] = Field(default_factory=list, max_length=12)
    artwork_id: UUID | None = None  # keep_slogan / collection: the result it starts from
    slogan: str = Field(default="", max_length=80)
    combine: list[CombinePick] = Field(default_factory=list, max_length=4)
    variety: Literal["close", "balanced", "explore"] | None = None
    quantity: int | None = Field(default=None, ge=1, le=12)
    project_id: UUID | None = None
    # The six settings for this batch (they start from the direction's), ADR 0033.
    controls: adm.ArtControls | None = None
    interpretations: list[adm.Interpretation] | None = Field(default=None, max_length=9)
    # The style blend for this batch (ADR 0034); None = the direction's own, else the one
    # remembered for the project, the brand or the person.
    styles: vs.StyleBlend | None = None
    brand_id: UUID | None = None
    # Whose quick feedback to show as learned (the person composing).
    actor: str | None = Field(default=None, max_length=80)


class LearnedItem(BaseModel):
    tag: str
    label: str
    count: int
    scopes: list[str]
    guidance: str
    artwork_id: str | None = None


class Composed(BaseModel):
    summary: str
    config: dict[str, Any]
    direction: DirectionView
    # What the person's quick feedback will change in this batch (ADR 0033).
    learned: list[LearnedItem] = Field(default_factory=list)
    # The batch's style blend and where it came from (ADR 0034): request, direction,
    # project, collection, brand, person or none.
    styles: dict[str, Any] = Field(default_factory=dict)
    styles_source: str = "none"


def _titles(ctx: Ctx, ids: list[UUID]) -> dict[str, str]:
    rows = ctx.conn.execute(
        "SELECT id, title FROM artwork WHERE id = ANY(%s) AND business_id = %s",
        (ids, ctx.business_id),
    ).fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


@router.post("/creative-directions/compose")
def compose(body: ComposeRequest, ctx: DB) -> Composed:
    """The short summary to show (and edit) before generating, and the configuration it
    stands for. Nothing is started."""
    v = direction_view(ctx, body.direction_id)
    d = dr.load(ctx.conn, ctx.business_id, body.direction_id)
    assert d is not None  # noqa: S101
    if (
        body.project_id
        and not ctx.conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
            (body.project_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such project")
    b = dr.Brief(
        start=body.start,
        idea=body.idea,
        variety=body.variety,
        quantity=body.quantity,
        equipment_name=v.equipment_name or "",
        # Explicit nulls stay: "Open" for one batch clears the direction's saved setting.
        controls=body.controls.model_dump(exclude_unset=True) if body.controls else None,
        interpretations=list(body.interpretations) if body.interpretations is not None else None,
    )
    if body.styles is not None:
        b.styles = _blend(ctx, body.styles).model_dump(mode="json")
        styles_source = "request"
    else:
        found = sl.recall(
            ctx.conn, ctx.business_id, direction_id=body.direction_id,
            # A project is a collection, so styles kept for it either way apply.
            project_id=body.project_id, collection_id=body.project_id,
            brand_id=body.brand_id, person=body.actor or None,
        )  # fmt: skip
        lib = sl.load_library(ctx.conn, ctx.business_id)
        b.styles = sl.with_custom(vs.parse_blend(found["blend"]), lib).model_dump(mode="json")
        styles_source = found["source"]
    refs = [str(x) for x in body.reference_ids]
    if body.start == "references":
        refs = refs or d.reference_artwork_ids
        if not refs:
            raise HTTPException(422, "choose at least one reference artwork")
    source: str | None = None
    if body.start in ("keep_slogan", "collection", "front_emblem"):
        if body.artwork_id is None:
            raise HTTPException(422, "choose the result to start from")
        t = _titles(ctx, [body.artwork_id])
        if not t:
            raise HTTPException(404, "no such artwork")
        source = str(body.artwork_id)
        b.artwork_title = t[source]
        b.design_feedback = dr.design_feedback(
            ctx.conn, body.artwork_id, body.project_id, body.direction_id
        )
        if body.start == "keep_slogan":
            b.slogan = (
                " ".join(body.slogan.split())
                or dr.chosen_slogan(ctx.conn, body.artwork_id, body.project_id)
                or dr.concept_slogan(ctx.conn, body.artwork_id)
            )
            if not b.slogan:
                raise HTTPException(422, "this result has no slogan yet: write or choose one first")
    if body.start == "combine":
        if len(body.combine) < 2:
            raise HTTPException(422, "choose elements from at least two results to combine")
        ids = [c.artwork_id for c in body.combine]
        t = _titles(ctx, ids)
        if len(t) != len(set(ids)):
            raise HTTPException(404, "a result to combine was not found")
        b.combine = [(t[str(c.artwork_id)], list(c.elements)) for c in body.combine]
        # A picked slogan is the line chosen for it (in this project), not just its name;
        # kept per pick, since two pieces may share a title.
        b.combine_slogans = [
            (
                dr.chosen_slogan(ctx.conn, c.artwork_id, body.project_id)
                or dr.concept_slogan(ctx.conn, c.artwork_id)
            )
            if "slogan" in c.elements
            else ""
            for c in body.combine
        ]
        refs = [str(x) for x in ids]
    if refs:
        t = _titles(ctx, [UUID(x) for x in refs])
        if len(t) != len(set(refs)):
            raise HTTPException(404, "a reference artwork was not found")
        b.reference_ids = refs
        b.reference_titles = [t[x] for x in refs]
    equipment = None
    if d.equipment_preset_id:
        row = ctx.conn.execute(
            "SELECT selection FROM equipment_preset WHERE id = %s", (d.equipment_preset_id,)
        ).fetchone()
        if row:
            equipment = {**dict(row[0]), "preset_id": str(d.equipment_preset_id)}
    text = dr.summary(d, b)
    cfg = dr.config(d, b, text, project_id=body.project_id, equipment=equipment, source_id=source)
    try:
        parsed = gr.GenerationConfig.model_validate(cfg)
    except ValueError as exc:
        raise HTTPException(422, f"this direction can't be used as it is: {exc}") from exc
    learned = taste.feedback_guidance(
        ctx.conn,
        ctx.business_id,
        actor=body.actor or None,
        direction_id=body.direction_id,
        project_id=body.project_id,
    )
    return Composed(
        summary=text,
        config=parsed.model_dump(mode="json"),
        direction=v,
        learned=[LearnedItem(**i) for i in learned],
        styles=b.styles or {},
        styles_source=styles_source,
    )


class ApplyStarter(Acting):
    starter: Literal["anime_gym_streetwear", "tactical_faith_streetwear"] = "anime_gym_streetwear"


_LOOK_FIELDS = {
    "art_styles", "slogan_tone", "palette", "notes", "controls", "interpretations", "audience",
    "subject_matter", "meaning", "avoid_look", "type_layout", "style_blend",
}  # fmt: skip


@router.post("/creative-directions/{direction_id}/apply-starter")
def apply_starter(direction_id: UUID, body: ApplyStarter, ctx: DB) -> DirectionView:
    """Bring a saved direction up to a starter's latest look (ADR 0033): styles, the
    visual style blend (ADR 0034/0036), slogan tone, palette, the six settings, audience,
    subject matter, meaning, looks to avoid and type layout; the starter's notes are added
    after the person's own. Its name, garments, placement, words, references, content
    exclusions, areas, equipment and batch defaults stay as they are; the previous values
    are kept in the audit log."""
    actor = ctx.actor(body.actor)
    before = direction_view(ctx, direction_id)
    look = STARTER_LOOKS[body.starter]
    blend = _blend(ctx, vs.parse_blend(STARTER_BLENDS[body.starter]))
    avoid_look = list(dict.fromkeys([*before.avoid_look, *look["avoid_look"]]))[:20]
    # The person's own notes stay, ahead of the starter's (applied once, not repeated).
    own = before.notes.replace(look["notes"], "").strip()
    notes = (f"{own}\n{look['notes']}" if own else look["notes"])[:600]
    ctx.conn.execute(
        """UPDATE creative_direction SET art_styles = %s, slogan_tone = %s, palette = %s,
               notes = %s, controls = %s, interpretations = %s, audience = %s,
               subject_matter = %s, meaning = %s, avoid_look = %s, type_layout = %s,
               style_blend = %s, updated_by = %s, updated_at = now()
           WHERE id = %s AND business_id = %s""",
        (Jsonb(look["art_styles"]), look["slogan_tone"], Jsonb(look["palette"]), notes,
         Jsonb(look["controls"]), Jsonb(look["interpretations"]), look["audience"],
         look["subject_matter"], look["meaning"], Jsonb(avoid_look), look["type_layout"],
         Jsonb(blend.model_dump(mode="json")), actor, direction_id, ctx.business_id),
    )  # fmt: skip
    ctx.audit(
        actor,
        "direction.apply_starter",
        str(direction_id),
        {"starter": body.starter, "before": before.model_dump(mode="json", include=_LOOK_FIELDS)},
    )
    return direction_view(ctx, direction_id)


class UploadedReference(BaseModel):
    kind: Literal["upload"] = "upload"
    id: UUID
    title: str
    image: UUID


class ReferenceUpload(Acting):
    filename: str = Field(min_length=1, max_length=200)
    data_base64: str = Field(min_length=8, max_length=16_000_000)
    description: str = Field(default="", max_length=500)


@router.post("/creative-directions/reference-uploads")
def upload_reference(body: ReferenceUpload, ctx: DB) -> UploadedReference:
    """A person's own reference image for a direction (ADR 0033). Stored like a project
    upload (rights not verified); add it to a direction's references to use it."""
    from idea_factory.api.projects import store_upload

    actor = ctx.actor(body.actor)
    label = " ".join((body.description or body.filename).split())[:200]
    asset = store_upload(ctx, body.data_base64, label, actor)
    ctx.audit(actor, "direction.reference_upload", str(asset), {"file": body.filename[:200]})
    return UploadedReference(id=asset, title=label, image=asset)


class StudyReferences(Acting):
    pass


@router.post("/creative-directions/{direction_id}/references/study")
def study_references(direction_id: UUID, body: StudyReferences, ctx: DB) -> Job:
    """Look at the direction's reference images and write reusable guidance for the traits
    the person chose on each (ADR 0033): one image-reading call by the critic."""
    from idea_factory.api.routes import start_job

    v = direction_view(ctx, direction_id)
    if not any(t.aspects for t in v.reference_traits):
        raise HTTPException(422, "choose what you like about at least one reference first")
    actor = ctx.actor(body.actor)
    return start_job(
        JobRequest(actor=actor, kind="study_references", count=1, direction_id=direction_id),
        ctx,
    )


# Results with their actions ---------------------------------------------------------------


class ResultCard(BaseModel):
    artwork_id: UUID
    title: str
    state: str
    image: UUID | None
    thumbnail: UUID | None
    width: int | None
    height: int | None
    slogan: str
    slogan_chosen: bool
    slogan_count: int
    tags: dict[str, str]  # tag -> scope (the asking person's)
    in_project: bool


class Results(BaseModel):
    run_id: UUID
    status: str
    failure_reason: str | None = None  # why a failed run made nothing, in its words
    direction_id: UUID | None
    project_id: UUID | None
    config: dict[str, Any]
    results: list[ResultCard]
    other_outputs: int
    note: str
    # A front-emblem batch made for a back piece: that piece's slogan (chosen for the
    # project, else its concept's), so a paired try-on keeps the back's headline.
    pair_slogan: str = ""
    pair_slogan_chosen: bool = False


def _tags(
    ctx: Ctx,
    artwork_ids: list[UUID],
    actor: str | None,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
) -> dict[str, dict[str, str]]:
    """The asking person's reactions as seen in one context: design and future ones, plus
    the given project's and direction's (never another project's or direction's)."""
    if not actor or not artwork_ids:
        return {}
    out: dict[str, dict[str, str]] = {}
    for a, tag, scope in ctx.conn.execute(
        """SELECT artwork_id, tag, scope FROM creative_feedback
           WHERE artwork_id = ANY(%s) AND actor = %s AND tag IS NOT NULL
             AND (scope <> 'project' OR project_id IS NOT DISTINCT FROM %s)
             AND (scope <> 'direction' OR direction_id IS NOT DISTINCT FROM %s)""",
        (artwork_ids, actor, project_id, direction_id),
    ).fetchall():
        out.setdefault(str(a), {})[tag] = scope
    return out


def _pair_slogan(ctx: Ctx, cfg: dict[str, Any], project: UUID | None) -> tuple[str, bool]:
    """The slogan of the back piece a front-emblem run was made for, if any."""
    look = cfg.get("art_direction")
    pair = look.get("pair_with") if isinstance(look, dict) else None
    if not pair:
        return "", False
    try:
        pair_id = UUID(str(pair))
    except ValueError:
        return "", False
    owned = ctx.conn.execute(
        "SELECT 1 FROM artwork WHERE id = %s AND business_id = %s", (pair_id, ctx.business_id)
    ).fetchone()
    if owned is None:
        return "", False
    chosen = dr.chosen_slogan(ctx.conn, pair_id, project)
    return (chosen or dr.concept_slogan(ctx.conn, pair_id)), bool(chosen)


@router.get("/creative-directions/runs/{run_id}/results")
def run_results(
    run_id: UUID, ctx: DB, actor: str | None = None, direction_id: UUID | None = None
) -> Results:
    """A run's artwork, each with its slogan (chosen or the concept's), the asking person's
    quick feedback and whether it is already in the run's project. The feedback is shown
    as seen from `direction_id` (the direction open on screen), else the run's direction."""
    row = ctx.conn.execute(
        """SELECT status, config, project_id, failure_reason FROM generation_run
           WHERE id = %s AND business_id = %s""",
        (run_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such run")
    status, cfg, project, failure = row
    rows = ctx.conn.execute(
        """SELECT o.artwork_id, w.title, o.state, w.master_asset_id,
                  coalesce(w.thumbnail_asset_id, w.master_asset_id), w.width, w.height,
                  (SELECT count(*) FROM design_slogan s WHERE s.artwork_id = w.id),
                  EXISTS (SELECT 1 FROM collection_member m WHERE m.collection_id = %s
                          AND m.artwork_id = w.id AND m.state = 'member')
           FROM generation_output o JOIN artwork w ON w.id = o.artwork_id
           WHERE o.run_id = %s ORDER BY o.id""",
        (project, run_id),
    ).fetchall()
    other = ctx.conn.execute(
        "SELECT count(*) FROM generation_output WHERE run_id = %s AND artwork_id IS NULL",
        (run_id,),
    ).fetchone()
    run_direction = (cfg or {}).get("direction_id")
    seen_from = direction_id or (UUID(run_direction) if run_direction else None)
    tags = _tags(ctx, [r[0] for r in rows], actor, project, seen_from)
    cards = []
    for r in rows:
        chosen = dr.chosen_slogan(ctx.conn, r[0], project)
        cards.append(
            ResultCard(
                artwork_id=r[0],
                title=r[1],
                state=r[2],
                image=r[3],
                thumbnail=r[4],
                width=r[5],
                height=r[6],
                slogan=chosen or dr.concept_slogan(ctx.conn, r[0]),
                slogan_chosen=bool(chosen),
                slogan_count=int(r[7]),
                tags=tags.get(str(r[0]), {}),
                in_project=bool(r[8]),
            )
        )
    pair_slogan, pair_chosen = _pair_slogan(ctx, cfg or {}, project)
    direction = (cfg or {}).get("direction_id")
    return Results(
        run_id=run_id,
        status=status,
        failure_reason=failure,
        direction_id=UUID(direction) if direction else None,
        project_id=project,
        config=cfg or {},
        results=cards,
        other_outputs=int(other[0]) if other else 0,
        pair_slogan=pair_slogan,
        pair_slogan_chosen=pair_chosen,
        note="Held pieces (quarantined by an exclusion) are listed with state 'quarantined' "
        "and stay out of projects until a person releases them.",
    )


# Slogans ---------------------------------------------------------------------------------


class SloganView(BaseModel):
    id: UUID
    text: str
    why: str
    source: str
    chosen: bool
    created_by: str
    created_at: datetime


class SloganList(BaseModel):
    artwork_id: UUID
    slogans: list[SloganView]
    chosen: str


def _art(ctx: Ctx, artwork_id: UUID) -> None:
    if not ctx.conn.execute(
        "SELECT 1 FROM artwork WHERE id = %s AND business_id = %s", (artwork_id, ctx.business_id)
    ).fetchone():
        raise HTTPException(404, "no such artwork")


def _project(ctx: Ctx, project_id: UUID | None) -> None:
    if (
        project_id
        and not ctx.conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
            (project_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such project")


def _slogan_list(ctx: Ctx, artwork_id: UUID, project_id: UUID | None) -> SloganList:
    return SloganList(
        artwork_id=artwork_id,
        slogans=[SloganView(**s) for s in dr.slogans(ctx.conn, artwork_id, project_id)],
        chosen=dr.chosen_slogan(ctx.conn, artwork_id, project_id),
    )


@router.get("/artwork/{artwork_id}/slogans")
def list_slogans(artwork_id: UUID, ctx: DB, project_id: UUID | None = None) -> SloganList:
    _art(ctx, artwork_id)
    # The concept's own line is the first option, so it can be chosen back after a change.
    dr.ensure_concept_slogan(ctx.conn, ctx.business_id, artwork_id, "factory")
    return _slogan_list(ctx, artwork_id, project_id)


class AddSlogan(Acting):
    text: str = Field(min_length=1, max_length=80)
    project_id: UUID | None = None
    choose: bool = True


@router.post("/artwork/{artwork_id}/slogans")
def add_slogan(artwork_id: UUID, body: AddSlogan, ctx: DB) -> SloganList:
    """A slogan a person typed (or the concept's, recorded on first use)."""
    actor = ctx.actor(body.actor)
    _art(ctx, artwork_id)
    _project(ctx, body.project_id)
    dr.ensure_concept_slogan(ctx.conn, ctx.business_id, artwork_id, actor)
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(422, "write the slogan first")
    ctx.conn.execute(
        """INSERT INTO design_slogan (business_id, artwork_id, text, source, project_id,
               created_by)
           VALUES (%s, %s, %s, 'person', %s, %s) ON CONFLICT DO NOTHING""",
        (ctx.business_id, artwork_id, text, body.project_id, actor),
    )
    if body.choose:
        sid = ctx.conn.execute(
            "SELECT id FROM design_slogan WHERE artwork_id = %s AND lower(btrim(text)) = lower(%s)",
            (artwork_id, text),
        ).fetchone()
        assert sid is not None  # noqa: S101
        dr.choose_slogan(ctx.conn, artwork_id, sid[0], body.project_id, actor)
    ctx.audit(actor, "slogan.add", str(artwork_id), {"text": text})
    return _slogan_list(ctx, artwork_id, body.project_id)


class ChooseSlogan(Acting):
    project_id: UUID | None = None


@router.post("/artwork/{artwork_id}/slogans/{slogan_id}/choose")
def choose_slogan(artwork_id: UUID, slogan_id: UUID, body: ChooseSlogan, ctx: DB) -> SloganList:
    actor = ctx.actor(body.actor)
    _art(ctx, artwork_id)
    _project(ctx, body.project_id)
    try:
        dr.choose_slogan(ctx.conn, artwork_id, slogan_id, body.project_id, actor)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    ctx.audit(actor, "slogan.choose", str(artwork_id), {"slogan": str(slogan_id)})
    return _slogan_list(ctx, artwork_id, body.project_id)


class WriteSlogans(Acting):
    count: int = Field(default=6, ge=1, le=12)
    direction_id: UUID | None = None
    project_id: UUID | None = None
    note: str = Field(default="", max_length=300)


@router.post("/artwork/{artwork_id}/slogans/write")
def write_slogans(artwork_id: UUID, body: WriteSlogans, ctx: DB) -> Job:
    """Keep the artwork, try new slogans: one text call on the Claude plan."""
    from idea_factory.api.routes import start_job

    _art(ctx, artwork_id)
    actor = ctx.actor(body.actor)
    dr.ensure_concept_slogan(ctx.conn, ctx.business_id, artwork_id, actor)
    note = " ".join(body.note.split())
    req = JobRequest(
        actor=actor,
        kind="write_slogans",
        count=body.count,
        artwork_id=artwork_id,
        direction_id=body.direction_id,
        project_id=body.project_id,
        instruction=note if len(note) >= 3 else None,
    )
    return start_job(req, ctx)


# Quick feedback ---------------------------------------------------------------------------

Tag = Literal[
    "favorite", "would_wear", "more_like_this", "too_literal", "too_cartoony", "too_generic",
    "too_childish", "too_cluttered", "too_simple", "too_much_gym", "needs_symbolism",
    "more_mature", "more_artistic", "wrong_style", "weak_slogan",
]  # fmt: skip
Scope = Literal["design", "project", "direction", "future"]
# "More like this" captures the piece as a whole: its style, composition and meaning.
WHOLE_PIECE = ("style", "composition", "meaning")


class Reaction(Acting):
    tag: Tag
    on: bool = True
    scope: Scope = "future"
    # The project the person is working in: stored with project-scoped feedback, and the
    # context in which a tag is shown, replaced or taken back.
    project_id: UUID | None = None
    # The saved direction the person is working in: stored with direction-scoped feedback,
    # and, like the project, the context in which a tag is shown, replaced or taken back
    # (another direction's reaction is left alone).
    direction_id: UUID | None = None


class Reactions(BaseModel):
    artwork_id: UUID
    tags: dict[str, str]
    labels: dict[str, str]


@router.post("/artwork/{artwork_id}/reactions")
def react(artwork_id: UUID, body: Reaction, ctx: DB) -> Reactions:
    """Favorite, Would wear this, Too generic, Too cluttered, Wrong style, Weak slogan,
    for this design only, this project, or future batches."""
    actor = ctx.actor(body.actor)
    _art(ctx, artwork_id)
    _project(ctx, body.project_id)
    if body.scope == "project" and body.project_id is None:
        raise HTTPException(422, "choose the project this feedback is for")
    if body.scope == "direction":
        if body.direction_id is None:
            raise HTTPException(422, "choose the creative direction this feedback is for")
        direction_view(ctx, body.direction_id)
    # One reaction per tag in this context: the person's own (design and future) plus the
    # current project's. Another project's reaction is left alone.
    ctx.conn.execute(
        """DELETE FROM creative_feedback WHERE artwork_id = %s AND actor = %s AND tag = %s
           AND (scope <> 'project' OR project_id IS NOT DISTINCT FROM %s)
           AND (scope <> 'direction' OR direction_id IS NOT DISTINCT FROM %s)""",
        (artwork_id, actor, body.tag, body.project_id, body.direction_id),
    )
    if body.on:
        label, aspect, verdict = dr.TAGS[body.tag]
        for asp in WHOLE_PIECE if body.tag == "more_like_this" else (aspect,):
            taste.record(
                ctx.conn,
                ctx.business_id,
                artwork_id,
                actor=actor,
                aspect=asp,
                verdict=verdict,
                note=label,
                project_id=body.project_id if body.scope == "project" else None,
                tag=body.tag,
                scope=body.scope,
                direction_id=body.direction_id if body.scope == "direction" else None,
                # The line on screen, which may be a newer one than the concept's.
                value=(
                    dr.chosen_slogan(ctx.conn, artwork_id, body.project_id)
                    or dr.concept_slogan(ctx.conn, artwork_id)
                    if body.tag == "weak_slogan"
                    else None
                ),
            )
    return Reactions(
        artwork_id=artwork_id,
        tags=_tags(ctx, [artwork_id], actor, body.project_id, body.direction_id).get(
            str(artwork_id), {}
        ),
        labels={k: v[0] for k, v in dr.TAGS.items()},
    )


class LearnedPreference(BaseModel):
    id: int
    artwork_id: UUID
    artwork_title: str
    aspect: str
    aspect_label: str
    verdict: str
    value: str
    tag: str | None
    tag_label: str | None
    scope: str
    project_id: UUID | None
    project_name: str | None
    direction_id: UUID | None = None
    direction_name: str | None = None
    created_at: datetime


class LearnedPreferences(BaseModel):
    items: list[LearnedPreference]
    note: str


@router.get("/creative/preferences")
def preferences(
    ctx: DB,
    actor: str | None = None,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
) -> LearnedPreferences:
    """Every learned preference behind a Creative DNA, to review or remove."""
    if not (actor or project_id or direction_id):
        raise HTTPException(400, "name a person, a project or a direction")
    where = ["f.business_id = %s"]
    params: list[object] = [ctx.business_id]
    if actor:
        where.append("f.actor = %s")
        params.append(actor)
    if project_id:
        where.append("f.project_id = %s")
        params.append(project_id)
    if direction_id:
        where.append("f.direction_id = %s")
        params.append(direction_id)
    rows = ctx.conn.execute(
        f"""SELECT f.id, f.artwork_id, w.title, f.aspect, f.verdict, f.value, f.tag, f.scope,
                   f.project_id, c.name, f.created_at, f.direction_id, d.name
            FROM creative_feedback f JOIN artwork w ON w.id = f.artwork_id
            LEFT JOIN collection c ON c.id = f.project_id
            LEFT JOIN creative_direction d ON d.id = f.direction_id
            WHERE {" AND ".join(where)} ORDER BY f.created_at DESC LIMIT 300""",  # noqa: S608
        params,
    ).fetchall()
    return LearnedPreferences(
        items=[
            LearnedPreference(
                id=r[0],
                artwork_id=r[1],
                artwork_title=r[2],
                aspect=r[3],
                aspect_label=taste.ASPECTS.get(str(r[3]), str(r[3])),
                verdict=r[4],
                value=r[5],
                tag=r[6],
                tag_label=dr.TAGS[r[6]][0] if r[6] in dr.TAGS else None,
                scope=r[7],
                project_id=r[8],
                project_name=r[9],
                direction_id=r[11],
                direction_name=r[12],
                created_at=r[10],
            )
            for r in rows
        ],
        note="Everything (global) feedback steers all your new concepts; direction feedback "
        "steers runs from that saved direction; project feedback steers only that project; "
        "design feedback is used only when refining that one design.",
    )


class ResetPreferences(Acting):
    ids: list[int] = Field(default_factory=list, max_length=300)
    scope: Literal["design", "project", "direction", "future", "all"] | None = None
    project_id: UUID | None = None
    direction_id: UUID | None = None


class ResetResult(BaseModel):
    removed: int


@router.post("/creative/preferences/reset")
def reset_preferences(body: ResetPreferences, ctx: DB) -> ResetResult:
    """Remove one's own learned preferences: chosen ones, one scope, a project's, or all."""
    actor = ctx.actor(body.actor)
    if not body.ids and body.scope is None:
        raise HTTPException(422, "choose what to remove")
    where = ["business_id = %s", "actor = %s"]
    params: list[object] = [ctx.business_id, actor]
    if body.ids:
        where.append("id = ANY(%s)")
        params.append(body.ids)
    if body.scope and body.scope != "all":
        where.append("scope = %s")
        params.append(body.scope)
    if body.project_id:
        where.append("project_id = %s")
        params.append(body.project_id)
    if body.direction_id:
        where.append("direction_id = %s")
        params.append(body.direction_id)
    cur = ctx.conn.execute(
        f"DELETE FROM creative_feedback WHERE {' AND '.join(where)}",  # noqa: S608
        params,
    )
    ctx.audit(
        actor,
        "taste.reset",
        actor,
        {
            "ids": len(body.ids),
            "scope": body.scope,
            "project": str(body.project_id or ""),
            "direction": str(body.direction_id or ""),
        },
    )
    return ResetResult(removed=cur.rowcount)


# Projects ---------------------------------------------------------------------------------


class ProjectDirection(Acting):
    direction_id: UUID | None


@router.put("/projects/{project_id}/direction")
def set_project_direction(project_id: UUID, body: ProjectDirection, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _project(ctx, project_id)
    if body.direction_id is not None:
        direction_view(ctx, body.direction_id)
    ctx.conn.execute(
        "UPDATE collection SET creative_direction_id = %s, updated_at = now() WHERE id = %s",
        (body.direction_id, project_id),
    )
    ctx.audit(actor, "project.direction", str(project_id), {"direction": str(body.direction_id)})
    return {"project_id": project_id, "direction_id": body.direction_id}


class ProjectSlogan(BaseModel):
    artwork_id: UUID
    artwork_title: str
    text: str
    chosen_by: str | None
    chosen_at: datetime | None


class ProjectShowcase(BaseModel):
    id: UUID
    name: str
    color: str
    showcase_asset_id: UUID | None
    updated_at: datetime


class ProjectCreative(BaseModel):
    direction: DirectionView | None
    slogans: list[ProjectSlogan]
    showcases: list[ProjectShowcase]
    last_run_id: UUID | None


def project_creative(ctx: Ctx, project_id: UUID) -> ProjectCreative:
    row = ctx.conn.execute(
        "SELECT creative_direction_id FROM collection WHERE id = %s", (project_id,)
    ).fetchone()
    direction = direction_view(ctx, row[0]) if row and row[0] else None
    slogans = [
        ProjectSlogan(
            artwork_id=r[0], artwork_title=r[1], text=r[2], chosen_by=r[3], chosen_at=r[4]
        )
        for r in ctx.conn.execute(
            """SELECT c.artwork_id, w.title, s.text, c.chosen_by, c.chosen_at
               FROM design_slogan_choice c JOIN design_slogan s ON s.id = c.slogan_id
               JOIN artwork w ON w.id = c.artwork_id
               WHERE c.project_id = %s ORDER BY c.chosen_at DESC""",
            (project_id,),
        ).fetchall()
    ]
    showcases = [
        ProjectShowcase(id=r[0], name=r[1], color=r[2], showcase_asset_id=r[3], updated_at=r[4])
        for r in ctx.conn.execute(
            """SELECT id, name, color, showcase_asset_id, updated_at FROM studio_showcase
               WHERE project_id = %s ORDER BY updated_at DESC LIMIT 60""",
            (project_id,),
        ).fetchall()
    ]
    last = ctx.conn.execute(
        """SELECT id FROM generation_run WHERE project_id = %s
           AND config->>'direction_id' IS NOT NULL ORDER BY created_at DESC LIMIT 1""",
        (project_id,),
    ).fetchone()
    return ProjectCreative(
        direction=direction,
        slogans=slogans,
        showcases=showcases,
        last_run_id=last[0] if last else None,
    )


@router.get("/projects/{project_id}/creative")
def get_project_creative(project_id: UUID, ctx: DB) -> ProjectCreative:
    """The project's creative direction and what was chosen in it: slogans and try-ons."""
    _project(ctx, project_id)
    return project_creative(ctx, project_id)
