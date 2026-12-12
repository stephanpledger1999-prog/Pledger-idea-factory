"""Front + Back product showcase (ADR 0027).

One oversized drop-shoulder tee in washed black, charcoal or gray, with its own front
layout (a small emblem or chest graphic) and back layout (a large illustration, optional
headline text). Art layers are saved artworks used as they are: never redrawn, so their
lettering, colours and proportions stay exact. Text layers are typed lettering.

The browser renders, from exactly what the person arranged:
  * a transparent 300 dpi print file for each side that has something on it,
  * the combined showcase picture (front upper left, back overlapping lower right), where
    the print follows the shirt's folds, light and fabric texture.
The server checks the files, stores them as assets, records them as production and
mockup adaptations (counted under the adaptation mode) and keeps the layers so the
showcase can be reopened and changed.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from idea_factory.api import models as m
from idea_factory.api.context import DB, Ctx
from idea_factory.api.routes import asset_root
from idea_factory.api.studio_edit import (
    DPI,
    FONTS,
    MAX_B64,
    _decode_png,
    _rights_art,
    _tmp_png,
    m_json,
)
from idea_factory.knowledge.art_color import ART_COLORS, ArtColor, check_print

router = APIRouter(prefix="/api/studio")

Side = Literal["front", "back"]
Color = Literal["washed_black", "charcoal", "gray"]

GARMENT = {
    "key": "oversized_drop_shoulder_tee",
    "name": "Oversized drop-shoulder tee",
    "note": "Boxy heavyweight cut, dropped shoulders, wide short sleeves, thick rib collar.",
}
COLORS: dict[str, dict[str, str]] = {
    "washed_black": {"name": "Washed black", "hex": "#2a2a2a"},
    "charcoal": {"name": "Charcoal", "hex": "#45474a"},
    "gray": {"name": "Gray", "hex": "#8b8b89"},
}
# Print areas in inches; the garment maps in interface/public/garments/garments.json use
# the same numbers (a test keeps them in step).
AREAS: dict[str, dict[str, float]] = {
    "front": {"width_in": 12.0, "height_in": 14.0},
    "back": {"width_in": 12.0, "height_in": 16.0},
}
AREA_NOTE = (
    "Common oversized-tee print areas (estimate): front 12 x 14 in starting about 2.5 in "
    "below the collar, back 12 x 16 in starting about 3 in below the collar. Check your "
    "blank and your press: a 16 in tall back print is larger than some heat presses."
)
SHOWCASE_MIN, SHOWCASE_MAX = 600, 4000


class ShowLayer(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    kind: Literal["art", "text"]
    artwork_id: UUID | None = None
    # Centre of the layer, in inches from the side's print area top-left corner.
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


class SideSave(BaseModel):
    layers: list[ShowLayer] = Field(default_factory=list, max_length=20)
    placement: str = Field(default="", max_length=40)
    # Artwork Color for everything on this side (ADR 0029); the print file must match it.
    ink: ArtColor = "original"
    # Black/White Ink on shaded art: put the ink on the other tone.
    ink_swap: bool = False
    print_png: str | None = Field(default=None, max_length=MAX_B64)


class ShowcaseSave(m.Acting):
    name: str = Field(min_length=1, max_length=120)
    color: Color
    print_look: Literal["clean", "soft_wash"] = "soft_wash"
    front: SideSave
    back: SideSave
    warnings: list[str] = Field(default_factory=list, max_length=40)
    # The project the try-on was made for (ADR 0031); listed on the project's page.
    project_id: UUID | None = None
    showcase_png: str = Field(min_length=20, max_length=MAX_B64)


# ---- reading --------------------------------------------------------------------------------


@router.get("/showcase/options")
def options() -> dict[str, Any]:
    return {
        "garment": GARMENT,
        "colors": [{"key": k, **v} for k, v in COLORS.items()],
        "areas": AREAS,
        "area_note": AREA_NOTE,
        "fonts": list(FONTS),
        "dpi": DPI,
        "art_colors": [{"key": k, "name": v} for k, v in ART_COLORS.items()],
    }


_USABLE = """a.business_id = %s
    AND a.status NOT IN ('archived', 'rejected', 'quarantined')
    AND NOT EXISTS (SELECT 1 FROM studio_version v
                    WHERE v.artwork_id = a.id AND v.state <> 'accepted')"""


@router.get("/showcase/artworks")
def artworks(
    ctx: DB,
    q: str = "",
    limit: int = Query(default=60, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Saved artwork that can go on the shirt: Studio leads first, then the library.
    Edits waiting for a decision, and held, archived or turned-down art are left out."""
    params: list[Any] = [ctx.business_id]
    where = _USABLE
    if q.strip():
        where += " AND (a.title ILIKE %s OR a.subject ILIKE %s)"
        params += [f"%{q.strip()}%"] * 2
    params.append(limit)
    rows = ctx.conn.execute(
        f"""SELECT a.id, a.title, a.master_asset_id, coalesce(a.thumbnail_asset_id,
                   a.master_asset_id), a.width, a.height, a.ip_basis, a.commercial_status,
                   d.title, v.number, (d.lead_version_id = v.id)
            FROM artwork a
            LEFT JOIN studio_version v ON v.artwork_id = a.id
            LEFT JOIN studio_design d ON d.id = v.design_id
            WHERE {where}
            ORDER BY (d.lead_version_id = v.id) IS TRUE DESC, (v.id IS NOT NULL) DESC,
                     a.created_at DESC
            LIMIT %s""",  # noqa: S608 - fixed SQL, values are parameters
        params,
    ).fetchall()
    seen: set[UUID] = set()
    out = []
    for r in rows:
        if r[0] in seen:
            continue
        seen.add(r[0])
        out.append(
            {
                "artwork_id": r[0],
                "title": r[1],
                "image": r[2],
                "thumbnail": r[3],
                "width": r[4],
                "height": r[5],
                "ip_basis": r[6],
                "commercial_status": r[7],
                "design_title": r[8],
                "version_number": r[9],
                "is_lead": bool(r[10]),
            }
        )
    return out


def _row(ctx: Ctx, showcase_id: UUID) -> dict[str, Any]:
    r = ctx.conn.execute(
        """SELECT id, name, garment, color, print_look, front, back, warnings, front_asset_id,
                  back_asset_id, showcase_asset_id, created_by, created_at, updated_by,
                  updated_at, project_id
           FROM studio_showcase WHERE id = %s AND business_id = %s""",
        (showcase_id, ctx.business_id),
    ).fetchone()
    if r is None:
        raise HTTPException(404, "no such showcase")
    keys = (
        "id",
        "name",
        "garment",
        "color",
        "print_look",
        "front",
        "back",
        "warnings",
        "front_asset_id",
        "back_asset_id",
        "showcase_asset_id",
        "created_by",
        "created_at",
        "updated_by",
        "updated_at",
        "project_id",
    )
    out = dict(zip(keys, r, strict=True))
    arts = {
        la["artwork_id"]
        for side in ("front", "back")
        for la in out[side].get("layers", [])
        if la.get("kind") == "art" and la.get("artwork_id")
    }
    rows = ctx.conn.execute(
        """SELECT id, title, master_asset_id, width, height, status FROM artwork
           WHERE id = ANY(%s::uuid[])""",
        (list(arts),),
    ).fetchall()
    out["artworks"] = {
        str(a[0]): {"title": a[1], "image": a[2], "width": a[3], "height": a[4], "status": a[5]}
        for a in rows
    }
    return out


@router.get("/showcases")
def list_showcases(ctx: DB) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT id, name, color, showcase_asset_id, updated_at, updated_by
           FROM studio_showcase WHERE business_id = %s ORDER BY updated_at DESC LIMIT 200""",
        (ctx.business_id,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "name": r[1],
            "color": r[2],
            "showcase_asset_id": r[3],
            "updated_at": r[4],
            "updated_by": r[5],
        }
        for r in rows
    ]


@router.get("/showcases/{showcase_id}")
def get_showcase(showcase_id: UUID, ctx: DB) -> dict[str, Any]:
    return _row(ctx, showcase_id)


# ---- saving ---------------------------------------------------------------------------------


def _check_side(ctx: Ctx, side: str, body: SideSave) -> list[UUID]:
    from idea_factory.generation.guard import Blocked, check_source

    arts: list[UUID] = []
    for layer in body.layers:
        if layer.kind == "art":
            if layer.artwork_id is None:
                raise HTTPException(422, f"an art layer on the {side} needs its artwork")
            row = ctx.conn.execute(
                """SELECT a.status,
                          EXISTS (SELECT 1 FROM studio_version v
                                  WHERE v.artwork_id = a.id AND v.state <> 'accepted')
                   FROM artwork a WHERE a.id = %s AND a.business_id = %s""",
                (layer.artwork_id, ctx.business_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, f"an artwork on the {side} was not found")
            if row[0] == "quarantined":
                raise HTTPException(409, f"an artwork on the {side} is held by an exclusion")
            if row[0] in ("rejected", "archived"):
                raise HTTPException(409, f"an artwork on the {side} was turned down or archived")
            if row[1]:
                raise HTTPException(409, "accept the edit before placing it on a product")
            try:
                check_source(
                    ctx.conn,
                    "artwork",
                    layer.artwork_id,
                    action="place it on a product",
                    mode="adaptation",
                )
            except Blocked as e:
                raise HTTPException(409, f"Not saving: {e}") from e
            arts.append(layer.artwork_id)
        else:
            if not layer.text.strip():
                raise HTTPException(422, "a text layer needs some text")
            if layer.font not in FONTS:
                raise HTTPException(422, f"font must be one of {', '.join(FONTS)}")
    if body.layers and not body.print_png:
        raise HTTPException(422, f"the {side} print file is missing")
    if not body.layers and body.print_png:
        raise HTTPException(422, f"the {side} has no layers but a print file was sent")
    return arts


def _store(
    ctx: Ctx, body: ShowcaseSave, actor: str, arts: dict[str, list[UUID]]
) -> tuple[dict[str, UUID | None], list[str]]:
    from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file

    notes: list[str] = []
    files: list[tuple[str, Any, str]] = []
    for side in ("front", "back"):
        sb: SideSave = getattr(body, side)
        if not sb.print_png:
            continue
        im = _decode_png(sb.print_png, f"{side} print file")
        want = (round(AREAS[side]["width_in"] * DPI), round(AREAS[side]["height_in"] * DPI))
        if abs(im.size[0] - want[0]) > 2 or abs(im.size[1] - want[1]) > 2:
            raise HTTPException(
                422,
                f"the {side} print file is {im.size[0]}x{im.size[1]} px; at {DPI} dpi the "
                f"{side} print area needs {want[0]}x{want[1]}",
            )
        if im.mode != "RGBA":
            notes.append(f"{side} print file has no transparency")
        wrong = check_print(im, sb.ink)
        if wrong:
            raise HTTPException(422, f"Not saving: {wrong} ({side}).")
        files.append((side, im, "production_file"))
    show = _decode_png(body.showcase_png, "showcase picture")
    if not (
        SHOWCASE_MIN <= show.size[0] <= SHOWCASE_MAX
        and SHOWCASE_MIN <= show.size[1] <= SHOWCASE_MAX
    ):
        raise HTTPException(422, "the showcase picture must be 600 to 4000 px on each side")
    files.append(("showcase", show, "mockup"))

    def master(art_ids: list[UUID]) -> UUID | None:
        if not art_ids:
            return None
        r = ctx.conn.execute(
            "SELECT master_asset_id FROM artwork WHERE id = %s", (art_ids[0],)
        ).fetchone()
        return r[0] if r else None

    # Each file descends from the art on it; a lettering-only side has no source image.
    parents = {
        "front": master(arts["front"]),
        "back": master(arts["back"]),
        "showcase": master(arts["front"] + arts["back"]),
    }
    root = asset_root(ctx)
    ids: dict[str, UUID | None] = {"front": None, "back": None, "showcase": None}
    color = COLORS[body.color]["name"].lower()
    for key, im, kind in files:
        label = f"{key} print file" if key != "showcase" else "front + back showcase"
        path = _tmp_png(ctx, im, "showcase", DPI if kind == "production_file" else None)
        try:
            stored = store_file(root, path)
        finally:
            path.unlink(missing_ok=True)
        ids[key] = record_asset(
            ctx.conn,
            stored,
            AssetLineage(
                business_id=ctx.business_id,
                kind=kind,
                brief=f"{body.name}: {label} ({color} {GARMENT['name'].lower()})",
                prompt="arranged by hand in the Studio showcase: "
                + "; ".join(
                    f"{s}: " + ", ".join(f"{la.kind} {la.id}" for la in getattr(body, s).layers)
                    for s in ("front", "back")
                ),
                prompt_version="studio-showcase-v1",
                provider="local",
                license_terms="Arranged in the Studio from saved artwork, used unchanged.",
                created_by=actor,
                parent_id=parents[key],
            ),
        )
    return ids, notes


def _adaptations(
    ctx: Ctx,
    showcase: UUID,
    arts: dict[str, list[UUID]],
    ids: dict[str, UUID | None],
    actor: str,
    inks: dict[str, str],
) -> None:
    """Each print file is a production adaptation and the picture a mockup adaptation of
    the art on it (the most restrictive rights win), so they show with the art and count
    under the adaptation mode. A side emptied since the last save is marked rejected."""
    want: dict[str, tuple[str, str, UUID, list[UUID]]] = {}
    everything = arts["front"] + arts["back"]
    for side in ("front", "back"):
        asset = ids[side]
        if asset is not None:
            # A lettering-only side is still a print file: it is recorded against the
            # showcase's artwork so it shows with it and counts under the caps.
            want[side] = ("production", f"{side} print", asset, arts[side] or everything)
    pic = ids["showcase"]
    if everything and pic is not None:
        want["both"] = ("mockup", "front and back showcase", pic, everything)
    existing = {
        r[1]: r[0]
        for r in ctx.conn.execute(
            "SELECT id, showcase_side FROM product_adaptation WHERE showcase_id = %s",
            (showcase,),
        ).fetchall()
    }
    for side, (purpose, placement, asset, art_ids) in want.items():
        art = _rights_art(ctx, art_ids)
        ops = [
            {
                "op": "showcase",
                "side": side,
                "artworks": [str(a) for a in art_ids],
                "lettering_only": side in ("front", "back") and not arts[side],
                "art_color": inks.get(side, inks),
            }
        ]
        if side in existing:
            ctx.conn.execute(
                """UPDATE product_adaptation SET asset_id = %s, artwork_id = %s,
                       operations = %s, status = 'draft' WHERE id = %s""",
                (asset, art, m_json(ops), existing[side]),
            )
        else:
            ctx.conn.execute(
                """INSERT INTO product_adaptation (business_id, artwork_id, product_kind,
                       placement, method, purpose, asset_id, operations, created_by,
                       showcase_id, showcase_side)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    ctx.business_id,
                    art,
                    "oversized t-shirt",
                    placement,
                    "arranged in the Studio showcase",
                    purpose,
                    asset,
                    m_json(ops),
                    actor,
                    showcase,
                    side,
                ),
            )
    for side, aid in existing.items():
        if side not in want:
            ctx.conn.execute(
                "UPDATE product_adaptation SET status = 'rejected' WHERE id = %s", (aid,)
            )


def _prepare(ctx: Ctx, body: ShowcaseSave) -> dict[str, list[UUID]]:
    if (
        body.project_id is not None
        and not ctx.conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND business_id = %s",
            (body.project_id, ctx.business_id),
        ).fetchone()
    ):
        raise HTTPException(404, "no such project")
    arts = {
        "front": _check_side(ctx, "front", body.front),
        "back": _check_side(ctx, "back", body.back),
    }
    if not arts["front"] and not arts["back"]:
        raise HTTPException(422, "choose artwork for the front or the back first")
    return arts


def _inks(body: ShowcaseSave) -> dict[str, str]:
    def one(sb: SideSave) -> str:
        return f"{sb.ink} (swapped)" if sb.ink_swap and sb.ink.endswith("_ink") else sb.ink

    return {"front": one(body.front), "back": one(body.back)}


def _sides(body: ShowcaseSave) -> tuple[Any, Any]:
    return tuple(
        m_json(
            {
                "print_area": AREAS[s],
                "placement": getattr(body, s).placement,
                "ink": getattr(body, s).ink,
                "ink_swap": getattr(body, s).ink_swap,
                "layers": [la.model_dump(mode="json") for la in getattr(body, s).layers],
            }
        )
        for s in ("front", "back")
    )


@router.post("/showcases")
def save_showcase(body: ShowcaseSave, ctx: DB) -> dict[str, Any]:
    """Save a new front + back showcase: both layouts, their print files and the picture."""
    from idea_factory.knowledge.modes import allowance

    actor = ctx.actor(body.actor)
    arts = _prepare(ctx, body)
    need = 1 + sum(1 for s in ("front", "back") if getattr(body, s).layers)
    a = allowance(ctx.conn, ctx.env, "adaptation", ctx.business_id, need)
    if a.allowed < need:
        raise HTTPException(
            409, f"Not saving: this showcase needs room for {need} adaptations ({a.reason})"
        )
    ids, notes = _store(ctx, body, actor, arts)
    front, back = _sides(body)
    row = ctx.conn.execute(
        """INSERT INTO studio_showcase (business_id, name, color, print_look, front, back,
               warnings, front_asset_id, back_asset_id, showcase_asset_id, created_by,
               updated_by, project_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            ctx.business_id,
            body.name.strip(),
            body.color,
            body.print_look,
            front,
            back,
            m_json([*body.warnings, *notes]),
            ids["front"],
            ids["back"],
            ids["showcase"],
            actor,
            actor,
            body.project_id,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    _adaptations(ctx, row[0], arts, ids, actor, _inks(body))
    ctx.audit(
        actor,
        "studio.showcase_saved",
        str(row[0]),
        {
            "color": body.color,
            "front": len(body.front.layers),
            "back": len(body.back.layers),
            "front_ink": body.front.ink,
            "back_ink": body.back.ink,
        },
    )
    return _row(ctx, row[0])


@router.put("/showcases/{showcase_id}")
def update_showcase(showcase_id: UUID, body: ShowcaseSave, ctx: DB) -> dict[str, Any]:
    """Save changes to a showcase: new files, same showcase."""
    from idea_factory.knowledge.modes import allowance

    actor = ctx.actor(body.actor)
    _row(ctx, showcase_id)
    arts = _prepare(ctx, body)
    # Every existing row counts, rejected ones too: a side that was emptied and is now
    # back reuses its row, which already counts under the allowance.
    have = {
        r[0]
        for r in ctx.conn.execute(
            """SELECT showcase_side FROM product_adaptation WHERE showcase_id = %s""",
            (showcase_id,),
        ).fetchall()
    }
    new = sum(1 for s in ("front", "back") if getattr(body, s).layers and s not in have)
    new += 0 if "both" in have else 1
    if new:
        a = allowance(ctx.conn, ctx.env, "adaptation", ctx.business_id, new)
        if a.allowed < new:
            raise HTTPException(
                409, f"Not saving: the added side needs room for {new} adaptations ({a.reason})"
            )
    ids, notes = _store(ctx, body, actor, arts)
    front, back = _sides(body)
    ctx.conn.execute(
        """UPDATE studio_showcase SET name = %s, color = %s, print_look = %s, front = %s,
               back = %s, warnings = %s, front_asset_id = %s, back_asset_id = %s,
               showcase_asset_id = %s, updated_by = %s, updated_at = now(),
               project_id = coalesce(%s, project_id)
           WHERE id = %s""",
        (
            body.name.strip(),
            body.color,
            body.print_look,
            front,
            back,
            m_json([*body.warnings, *notes]),
            ids["front"],
            ids["back"],
            ids["showcase"],
            actor,
            body.project_id,
            showcase_id,
        ),
    )
    _adaptations(ctx, showcase_id, arts, ids, actor, _inks(body))
    ctx.audit(
        actor,
        "studio.showcase_updated",
        str(showcase_id),
        {
            "front": len(body.front.layers),
            "back": len(body.back.layers),
            "front_ink": body.front.ink,
            "back_ink": body.back.ink,
        },
    )
    return _row(ctx, showcase_id)


# ---- colorways (ADR 0029) ----------------------------------------------------------------


class ColorwaySave(m.Acting):
    name: str = Field(min_length=1, max_length=80)
    color: Color
    print_look: Literal["clean", "soft_wash"] = "soft_wash"
    front_ink: ArtColor = "original"
    back_ink: ArtColor = "original"
    front_ink_swap: bool = False
    back_ink_swap: bool = False


_CW_KEYS = (
    "id",
    "name",
    "color",
    "print_look",
    "front_ink",
    "back_ink",
    "front_ink_swap",
    "back_ink_swap",
    "created_by",
    "created_at",
)
_CW_COLS = ", ".join(_CW_KEYS)


@router.get("/colorways")
def list_colorways(ctx: DB) -> list[dict[str, Any]]:
    """Saved colorways (shirt colour, print look, each side's Artwork Color), newest first."""
    rows = ctx.conn.execute(
        f"""SELECT {_CW_COLS} FROM studio_colorway WHERE business_id = %s
            ORDER BY created_at DESC LIMIT 200""",  # noqa: S608 - fixed column list
        (ctx.business_id,),
    ).fetchall()
    return [dict(zip(_CW_KEYS, r, strict=True)) for r in rows]


@router.post("/colorways")
def save_colorway(body: ColorwaySave, ctx: DB) -> dict[str, Any]:
    """Save a reusable colorway. Saving the same name again replaces its settings."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        f"""INSERT INTO studio_colorway (business_id, name, color, print_look, front_ink,
                back_ink, front_ink_swap, back_ink_swap, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (business_id, lower(name)) DO UPDATE SET name = EXCLUDED.name,
                color = EXCLUDED.color, print_look = EXCLUDED.print_look,
                front_ink = EXCLUDED.front_ink, back_ink = EXCLUDED.back_ink,
                front_ink_swap = EXCLUDED.front_ink_swap, back_ink_swap = EXCLUDED.back_ink_swap,
                created_by = EXCLUDED.created_by, created_at = now()
            RETURNING {_CW_COLS}""",  # noqa: S608 - fixed column list
        (
            ctx.business_id,
            body.name.strip(),
            body.color,
            body.print_look,
            body.front_ink,
            body.back_ink,
            body.front_ink_swap,
            body.back_ink_swap,
            actor,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    ctx.audit(
        actor,
        "studio.colorway_saved",
        str(row[0]),
        {"color": body.color, "front_ink": body.front_ink, "back_ink": body.back_ink},
    )
    return dict(zip(_CW_KEYS, row, strict=True))
