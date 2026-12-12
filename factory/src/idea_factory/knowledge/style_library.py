"""The Visual Style Studio's stored parts (ADR 0034, migration 0028): custom styles,
sample thumbnails, favourites, named presets with revisions, and the blend remembered per
person, project, collection and brand. The built-in library and the blending engine are in
generation/creative/visual_styles.py.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import visual_styles as vs

MEMORY_SCOPES = ("person", "project", "collection", "brand")


def custom_rows(conn: psycopg.Connection, business: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT key, category, name, description, look, aspects, tags, swatch, chroma, source,
                  source_asset_id, created_by, created_at
           FROM visual_style WHERE business_id = %s AND status = 'active' ORDER BY name""",
        (business,),
    ).fetchall()
    cols = ("key", "category", "name", "description", "look", "aspects", "tags", "swatch",
            "chroma", "source", "source_asset_id", "created_by", "created_at")  # fmt: skip
    return [dict(zip(cols, r, strict=True)) for r in rows]


def load_library(conn: psycopg.Connection, business: UUID) -> dict[str, vs.Style]:
    return vs.library([vs.custom_style(r) for r in custom_rows(conn, business)])


def thumbnails(conn: psycopg.Connection, business: UUID) -> dict[str, str]:
    rows = conn.execute(
        "SELECT style_key, asset_id FROM visual_style_thumbnail WHERE business_id = %s",
        (business,),
    ).fetchall()
    return {r[0]: str(r[1]) for r in rows}


def favorites(conn: psycopg.Connection, business: UUID, person: str) -> list[str]:
    rows = conn.execute(
        "SELECT style_key FROM visual_style_favorite WHERE business_id = %s AND person = %s "
        "ORDER BY created_at",
        (business, person),
    ).fetchall()
    return [r[0] for r in rows]


def set_favorite(conn: psycopg.Connection, business: UUID, person: str, key: str, on: bool) -> None:
    if on:
        conn.execute(
            """INSERT INTO visual_style_favorite (business_id, person, style_key)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            (business, person, key),
        )
    else:
        conn.execute(
            "DELETE FROM visual_style_favorite WHERE business_id = %s AND person = %s "
            "AND style_key = %s",
            (business, person, key),
        )


def add_custom(
    conn: psycopg.Connection,
    business: UUID,
    data: dict[str, Any],
    by: str,
    source: str = "person",
    source_asset_id: UUID | None = None,
) -> str:
    """Store a custom style; its key gets a number when the name is taken."""
    base = str(data["key"])
    key = base
    n = 2
    while (
        key in vs.SEED_KEYS
        or conn.execute(
            "SELECT 1 FROM visual_style WHERE business_id = %s AND key = %s", (business, key)
        ).fetchone()
    ):
        key = f"{base[:58]}_{n}"
        n += 1
    conn.execute(
        """INSERT INTO visual_style (business_id, key, category, name, description, look,
               aspects, tags, swatch, chroma, source, source_asset_id, created_by, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            business, key, data["category"], data["name"], data.get("description", "")[:400],
            data.get("look", "")[:400], Jsonb(data.get("aspects") or {}),
            Jsonb(list(data.get("tags") or [])), Jsonb(data.get("swatch") or {}),
            data.get("chroma"), source, source_asset_id, by, by,
        ),
    )  # fmt: skip
    return key


def retire_custom(conn: psycopg.Connection, business: UUID, key: str, by: str) -> bool:
    cur = conn.execute(
        """UPDATE visual_style SET status = 'retired', updated_by = %s, updated_at = now()
           WHERE business_id = %s AND key = %s AND status = 'active'""",
        (by, business, key),
    )
    return cur.rowcount > 0


def full_library(blend: vs.StyleBlend, lib: dict[str, vs.Style]) -> dict[str, vs.Style]:
    """The library plus the custom styles a saved blend carries with it, so retiring a
    custom style never breaks a preset, direction or run that already uses it."""
    return {**vs.lib_for(blend), **lib}


def with_custom(blend: vs.StyleBlend, lib: dict[str, vs.Style]) -> vs.StyleBlend:
    """The blend with the definitions of the custom styles it uses, so it can travel in a
    run's configuration and be read without the database. Unknown keys are dropped."""
    lib = full_library(blend, lib)
    picks = [p for p in blend.picks if p.key in lib]
    custom = []
    for p in picks:
        s = lib[p.key]
        if s.custom:
            custom.append({
                "key": s.key, "name": s.name, "category": s.category,
                "description": s.description, "look": s.look, "aspects": dict(s.aspects),
                "tags": list(s.tags),
                "swatch": {"pattern": s.swatch[0], "colors": list(s.swatch[1])},
                "chroma": s.chroma, "source": s.source,
            })  # fmt: skip
    primary = blend.primary if any(p.key == blend.primary for p in picks) else ""
    return blend.model_copy(update={"picks": picks, "custom": custom, "primary": primary})


# ---- presets --------------------------------------------------------------------------------

PRESET_COLS = ("id", "name", "description", "blend", "intensities", "guidelines",
               "cover_artwork_id", "reference_asset_ids", "scope", "scope_id", "origin",
               "revision", "created_by", "created_at", "updated_by", "updated_at")  # fmt: skip


def presets(conn: psycopg.Connection, business: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"SELECT {', '.join(PRESET_COLS)} FROM style_preset "  # noqa: S608 - fixed names
        "WHERE business_id = %s AND status = 'active' ORDER BY lower(name)",
        (business,),
    ).fetchall()
    return [dict(zip(PRESET_COLS, r, strict=True)) for r in rows]


def preset(conn: psycopg.Connection, business: UUID, preset_id: UUID) -> dict[str, Any] | None:
    row = conn.execute(
        f"SELECT {', '.join(PRESET_COLS)} FROM style_preset "  # noqa: S608 - fixed names
        "WHERE business_id = %s AND id = %s AND status = 'active'",
        (business, preset_id),
    ).fetchone()
    return dict(zip(PRESET_COLS, row, strict=True)) if row else None


def _revision(conn: psycopg.Connection, business: UUID, preset_id: UUID, by: str) -> None:
    conn.execute(
        """INSERT INTO style_preset_revision (preset_id, business_id, revision, name, blend,
               intensities, guidelines, made_by)
           SELECT id, business_id, revision, name, blend, intensities, guidelines, %s
           FROM style_preset WHERE id = %s AND business_id = %s""",
        (by, preset_id, business),
    )


def save_preset(
    conn: psycopg.Connection,
    business: UUID,
    data: dict[str, Any],
    by: str,
    preset_id: UUID | None = None,
) -> UUID:
    """Create a preset, or save a new revision of one. Raises ValueError on a taken name."""
    clash = conn.execute(
        """SELECT id FROM style_preset WHERE business_id = %s AND lower(name) = lower(%s)
           AND status = 'active' AND id IS DISTINCT FROM %s""",
        (business, data["name"], preset_id),
    ).fetchone()
    if clash:
        raise ValueError("a style preset with this name already exists")
    vals = (
        data["name"], data.get("description", ""), Jsonb(data["blend"]),
        Jsonb(data.get("intensities") or {}), Jsonb(data.get("guidelines") or {}),
        data.get("cover_artwork_id"),
        Jsonb([str(x) for x in data.get("reference_asset_ids") or []]),
        data.get("scope", "person"), data.get("scope_id", ""), data.get("origin", "preset"),
    )  # fmt: skip
    if preset_id is None:
        row = conn.execute(
            """INSERT INTO style_preset (business_id, name, description, blend, intensities,
                   guidelines, cover_artwork_id, reference_asset_ids, scope, scope_id, origin,
                   created_by, updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (business, *vals, by, by),
        ).fetchone()
        assert row is not None  # noqa: S101
        new_id = UUID(str(row[0]))
    else:
        cur = conn.execute(
            """UPDATE style_preset SET name = %s, description = %s, blend = %s,
                   intensities = %s, guidelines = %s, cover_artwork_id = %s,
                   reference_asset_ids = %s, scope = %s, scope_id = %s, origin = %s,
                   revision = revision + 1, updated_by = %s, updated_at = now()
               WHERE id = %s AND business_id = %s AND status = 'active'""",
            (*vals, by, preset_id, business),
        )
        if cur.rowcount == 0:
            raise LookupError("no such style preset")
        new_id = preset_id
    _revision(conn, business, new_id, by)
    return new_id


def archive_preset(conn: psycopg.Connection, business: UUID, preset_id: UUID, by: str) -> bool:
    cur = conn.execute(
        """UPDATE style_preset SET status = 'archived', updated_by = %s, updated_at = now()
           WHERE id = %s AND business_id = %s AND status = 'active'""",
        (by, preset_id, business),
    )
    return cur.rowcount > 0


def revisions(conn: psycopg.Connection, business: UUID, preset_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT revision, name, blend, made_by, made_at FROM style_preset_revision
           WHERE preset_id = %s AND business_id = %s ORDER BY revision DESC""",
        (preset_id, business),
    ).fetchall()
    return [
        {"revision": r[0], "name": r[1], "blend": r[2], "made_by": r[3], "made_at": r[4]}
        for r in rows
    ]


# ---- remembered blends ----------------------------------------------------------------------


def remember(
    conn: psycopg.Connection,
    business: UUID,
    scope: str,
    scope_id: str,
    blend: dict[str, Any],
    by: str,
) -> None:
    if scope not in MEMORY_SCOPES:
        raise ValueError(f"scope must be one of {', '.join(MEMORY_SCOPES)}")
    if not vs.parse_blend(blend).picks:
        conn.execute(
            "DELETE FROM style_memory WHERE business_id = %s AND scope = %s AND scope_id = %s",
            (business, scope, scope_id),
        )
        return
    conn.execute(
        """INSERT INTO style_memory (business_id, scope, scope_id, blend, updated_by)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (business_id, scope, scope_id)
           DO UPDATE SET blend = EXCLUDED.blend, updated_by = EXCLUDED.updated_by,
                         updated_at = now()""",
        (business, scope, scope_id, Jsonb(blend), by),
    )


def recall(
    conn: psycopg.Connection,
    business: UUID,
    *,
    direction_id: UUID | None = None,
    project_id: UUID | None = None,
    collection_id: UUID | None = None,
    brand_id: UUID | None = None,
    person: str | None = None,
) -> dict[str, Any]:
    """The blend that applies here, most specific first: the saved direction's own, then the
    project's, the collection's, the brand's, and finally the person's last used. Returns
    {"blend": {...}, "source": "direction"|"project"|...|"none"}."""
    if direction_id is not None:
        row = conn.execute(
            "SELECT style_blend FROM creative_direction WHERE id = %s AND business_id = %s",
            (direction_id, business),
        ).fetchone()
        if row and vs.parse_blend(row[0]).picks:
            return {"blend": row[0], "source": "direction"}
    for scope, sid in (
        ("project", project_id),
        ("collection", collection_id),
        ("brand", brand_id),
        ("person", person),
    ):
        if not sid:
            continue
        row = conn.execute(
            "SELECT blend FROM style_memory WHERE business_id = %s AND scope = %s "
            "AND scope_id = %s",
            (business, scope, str(sid)),
        ).fetchone()
        if row and vs.parse_blend(row[0]).picks:
            return {"blend": row[0], "source": scope}
    return {"blend": {}, "source": "none"}
