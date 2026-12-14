"""Artwork records: an independent entity in the knowledge base (ADR 0018).

An artwork needs no idea, product, brand or collection. Its master file is stored once in
the asset store; categories, styles and characters are tags, so one artwork can sit in
many categories without copying the file. A thumbnail and a measured color palette are
derived from the master. The master is never modified: product adaptations are new files.

Intellectual property: every artwork records its basis (original, fan art, public domain,
licensed, reference-inspired) and the works and owners it draws on. Commercial status is
never set to cleared by a workflow; the database refuses it for the application role and
requires a named person and a stated basis in all cases.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from PIL import Image
from psycopg.types.json import Jsonb

from idea_factory.knowledge.assets import AssetLineage, StoredFile, record_asset, store_file

THUMB_PX = 384


def derive_thumbnail(master: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(master) as src:
        # Keep transparency: flattening RGBA to RGB would show hidden colours (a black logo
        # on transparent black would become an all-black square).
        im = (
            src.convert("RGBA")
            if src.mode in ("RGBA", "LA", "PA") or "transparency" in src.info
            else src.convert("RGB")
        )
    im.thumbnail((THUMB_PX, THUMB_PX))
    target = out_dir / f"thumb-{master.stem}.png"
    im.save(target, "PNG", optimize=True)
    return target


def measure_palette(path: Path, colors: int = 6) -> list[dict[str, Any]]:
    """Dominant colors with their share of the image, as hex."""
    with Image.open(path) as im:
        small = im.convert("RGBA").resize((96, 96))
    # Only visible pixels count: hidden colours of transparent areas are not the palette.
    visible = [
        px[:3] for px in small.get_flattened_data() if isinstance(px, tuple) and px[3] >= 128
    ]
    if not visible:
        return []
    sample = Image.new("RGB", (len(visible), 1))
    sample.putdata(visible)
    quant = sample.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    pal = quant.getpalette() or []
    counts: Counter[int] = Counter(quant.tobytes())
    total = sum(counts.values()) or 1
    out = []
    for idx, n in counts.most_common(colors):
        r, g, b = pal[idx * 3 : idx * 3 + 3]
        out.append({"hex": f"#{r:02x}{g:02x}{b:02x}", "share": round(n / total, 3)})
    return out


def aspect_label(width: int | None, height: int | None) -> str | None:
    if not width or not height:
        return None
    r = width / height
    if abs(r - 1) < 0.05:
        return "1:1"
    for name, val in (
        ("2:3", 2 / 3),
        ("3:4", 3 / 4),
        ("3:2", 3 / 2),
        ("4:3", 4 / 3),
        ("16:9", 16 / 9),
        ("9:16", 9 / 16),
    ):
        if abs(r - val) < 0.04:
            return name
    return f"{width}:{height}"


DEFAULT_COMMERCIAL_STATUS = {
    "original": "needs_rights_review",
    "public_domain": "needs_rights_review",
    "licensed": "needs_rights_review",
    "reference_inspired": "needs_rights_review",
    "fan_art": "exploration_only",
}


@dataclass(frozen=True)
class ArtworkInput:
    business_id: UUID
    title: str
    description: str
    mode: str
    style: str
    subject: str
    prompt: str
    brief: dict[str, Any]
    provider: str
    ip_basis: str
    created_by: str
    mood: str | None = None
    model: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    ip_references: list[dict[str, Any]] = field(default_factory=list)
    product_applications: list[str] = field(default_factory=list)
    tags: dict[str, list[str]] = field(default_factory=dict)  # kind -> values
    parent_artwork_id: UUID | None = None
    relation_to_parent: str | None = None
    universe_id: UUID | None = None
    brand_id: UUID | None = None
    character_ids: list[UUID] = field(default_factory=list)
    operation_id: UUID | None = None
    provider_ref: str | None = None
    license_terms: str = ""
    commercial_status: str | None = None  # e.g. inherited by a version; never 'cleared'
    # False when every call is a new piece of work even with the same pixels (hand-made
    # layered saves have no operation id to tell a retry from a deliberate new save).
    dedupe: bool = True


def record_artwork(
    conn: psycopg.Connection, root: Path, master: StoredFile, art: ArtworkInput
) -> UUID:
    """Store an artwork row for an already-stored master file. Idempotent per operation+file.

    One transaction: the artwork, its assets, tags and characters appear together or not at
    all, so a retry after a crash never finds a half-recorded artwork."""
    with conn.transaction():
        return _record_artwork(conn, root, master, art)


def _record_artwork(
    conn: psycopg.Connection, root: Path, master: StoredFile, art: ArtworkInput
) -> UUID:
    existing = (
        conn.execute(
            """SELECT w.id FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE a.sha256 = %s AND a.operation_id IS NOT DISTINCT FROM %s
                 AND w.parent_artwork_id IS NOT DISTINCT FROM %s AND w.business_id = %s""",
            (master.sha256, art.operation_id, art.parent_artwork_id, art.business_id),
        ).fetchone()
        if art.dedupe
        else None
    )
    if existing is not None:
        return existing[0]  # type: ignore[no-any-return]
    lineage = AssetLineage(
        business_id=art.business_id,
        kind="artwork",
        brief=art.description,
        prompt=art.prompt,
        prompt_version=str(art.brief.get("prompt_version", "")),
        provider=art.provider,
        license_terms=art.license_terms,
        created_by=art.created_by,
        brand_id=art.brand_id,
        model=art.model,
        operation_id=art.operation_id,
        provider_ref=art.provider_ref,
    )
    master_id = record_asset(conn, master, lineage)
    master_path = root / master.relpath
    thumb = store_file(root, derive_thumbnail(master_path, root / "_tmp"))
    thumb_id = record_asset(
        conn,
        thumb,
        AssetLineage(
            business_id=art.business_id,
            kind="thumbnail",
            brief=f"thumbnail of {art.title}",
            prompt="derived: downscaled master",
            prompt_version="thumbnail-v1",
            provider="local",
            license_terms=art.license_terms,
            created_by="artwork",
            parent_id=master_id,
            operation_id=art.operation_id,
        ),
    )
    palette = measure_palette(master_path)
    status = DEFAULT_COMMERCIAL_STATUS[art.ip_basis]
    if art.commercial_status in ("blocked", "exploration_only", "needs_rights_review"):
        status = art.commercial_status  # inherited from a parent; never 'cleared'
    row = conn.execute(
        """INSERT INTO artwork (business_id, title, description, mode, style, subject, mood,
               palette, master_asset_id, thumbnail_asset_id, width, height, aspect_ratio,
               prompt, brief, provider, model, parameters, product_applications,
               parent_artwork_id, relation_to_parent, universe_id, brand_id, ip_basis,
               ip_references, commercial_status, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            art.business_id,
            art.title,
            art.description,
            art.mode,
            art.style,
            art.subject,
            art.mood,
            Jsonb(palette),
            master_id,
            thumb_id,
            master.width,
            master.height,
            aspect_label(master.width, master.height),
            art.prompt,
            Jsonb(art.brief),
            art.provider,
            art.model,
            Jsonb(art.parameters),
            Jsonb(art.product_applications),
            art.parent_artwork_id,
            art.relation_to_parent,
            art.universe_id,
            art.brand_id,
            art.ip_basis,
            Jsonb(art.ip_references),
            status,
            art.created_by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    artwork_id: UUID = row[0]
    tags = dict(art.tags)
    tags.setdefault("style", []).append(art.style)
    tags.setdefault("subject", []).append(art.subject)
    tags.setdefault("color", []).extend(p["hex"] for p in palette[:3])
    for kind, values in tags.items():
        for value in dict.fromkeys(v.strip().lower() for v in values if v and v.strip()):
            conn.execute(
                """INSERT INTO artwork_tag (artwork_id, business_id, kind, value, assigned_by)
                   VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (artwork_id, art.business_id, kind, value[:80], art.created_by),
            )
    for cid in art.character_ids:
        conn.execute(
            "INSERT INTO artwork_character (artwork_id, character_id) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING",
            (artwork_id, cid),
        )
    return artwork_id


def clear_for_commercial_use(
    conn: psycopg.Connection, artwork_id: UUID, *, by: str, basis: str
) -> None:
    """A person's decision. Runs as the owner role; the application role is refused."""
    conn.execute(
        """UPDATE artwork SET commercial_status = 'cleared', cleared_by = %s,
               clearance_basis = %s, cleared_at = now() WHERE id = %s""",
        (by, basis, artwork_id),
    )


def overused_styles(conn: psycopg.Connection, business_id: UUID, top: int = 6) -> list[str]:
    rows = conn.execute(
        """SELECT value, count(*) FROM artwork_tag WHERE business_id = %s AND kind = 'style'
           GROUP BY value ORDER BY count(*) DESC LIMIT %s""",
        (business_id, top),
    ).fetchall()
    total = conn.execute(
        "SELECT count(*) FROM artwork WHERE business_id = %s", (business_id,)
    ).fetchone()
    n = int(total[0]) if total else 0
    return [v for v, c in rows if n >= 10 and c / n >= 0.1]
