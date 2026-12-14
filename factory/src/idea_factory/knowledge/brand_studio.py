"""Brand Studio (ADR 0037): brands a person builds and manages from their own artwork,
logos, references and creative direction.

What lives here (database functions, no model calls):

- Brand housekeeping: create by hand (with a duplicate-name check), duplicate, archive,
  trash, restore, permanent delete (hidden for good; files are kept).
- Identity sections (name, slogan, story, palette, typography, ...): every edit adds a
  version (append-only), a person can make any version current again, and a locked section
  can't be changed by the AI. Changing one section never touches another.
- Brand assets (primary logo, wordmark, neck label, reference image, ...): every replace,
  edit or regeneration adds a version; the official version is chosen by a person only, so
  an approved logo is never overwritten automatically.
- The brand workspace: the brand's artwork lives as members of its workspace project, so an
  artwork can belong to any number of brands and projects, and removing it from a brand
  never deletes the original. A member's reference role is its creative-memory role
  (primary inspiration, style only, composition only, ... excluded).
- Approval status + lock for anything a person approves (artwork, brand assets, designs).
- A recoverable trash for brands, brand assets, project/collection members and collections.
- The brand guidance: the text and reference images generation follows for this brand.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.knowledge import projects as pj

# ---- identity sections ----------------------------------------------------------------------


@dataclass(frozen=True)
class Section:
    key: str
    label: str
    kind: str  # text | longtext | list | palette | fonts
    help: str
    group: str  # identity | story | visual | business


SECTIONS: tuple[Section, ...] = (
    Section(
        "name", "Brand name", "text", "The working name. Never registered by the app.", "identity"
    ),
    Section("slogan", "Slogan", "text", "The line that goes with the name.", "identity"),
    Section("philosophy", "Brand philosophy", "longtext", "What the brand believes.", "story"),
    Section("story", "Brand story", "longtext", "Where it comes from and why it exists.", "story"),
    Section("audience", "Target audience", "longtext", "Who it is for.", "story"),
    Section(
        "customer",
        "Customer identity",
        "longtext",
        "Who the customer is when they wear it.",
        "story",
    ),
    Section("voice", "Voice and tone", "longtext", "How the brand speaks.", "story"),
    Section(
        "themes",
        "Story themes",
        "list",
        "The emotions and chapters designs are built around, one per line.",
        "story",
    ),
    Section(
        "direction",
        "Creative direction",
        "longtext",
        "The visual world: subjects, rendering, mood.",
        "visual",
    ),
    Section("palette", "Colour palette", "palette", "Named colours with their roles.", "visual"),
    Section(
        "typography",
        "Typography",
        "fonts",
        "Typefaces or lettering styles and where each is used.",
        "visual",
    ),
    Section(
        "signature",
        "Signature design elements",
        "list",
        "The recurring marks that make a design this brand's, one per line.",
        "visual",
    ),
    Section(
        "rules",
        "Design rules (do and don't)",
        "list",
        "Rules a designer can follow, one per line.",
        "visual",
    ),
    Section("products", "Product line", "list", "Garments and products, one per line.", "business"),
    Section("packaging", "Packaging", "longtext", "Packaging and unboxing concepts.", "business"),
    Section("marketing", "Marketing direction", "longtext", "How the brand shows up.", "business"),
    Section("future", "Future collections", "list", "Collection ideas, one per line.", "business"),
)
SECTION = {s.key: s for s in SECTIONS}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class BrandError(ValueError):
    """A request that can't be done as asked (422)."""


class LockedError(BrandError):
    """The item is locked against AI changes (409)."""


class DuplicateBrandError(BrandError):
    """A brand with this name already exists (409)."""

    def __init__(self, existing: UUID, name: str) -> None:
        super().__init__(f"a brand named {name!r} already exists")
        self.existing = existing


def clean_content(section: str, content: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise a section's content for its kind."""
    spec = SECTION.get(section)
    if spec is None:
        raise BrandError(f"unknown section {section!r}")
    if spec.kind in ("text", "longtext"):
        text = str(content.get("text") or "").strip()
        limit = 120 if spec.kind == "text" else 6000
        if len(text) > limit:
            raise BrandError(f"{spec.label}: at most {limit} characters")
        if section == "name" and len(text) < 2:
            raise BrandError("a brand needs a name of at least 2 characters")
        return {"text": text}
    if spec.kind == "list":
        raw = content.get("items")
        if isinstance(raw, str):
            raw = raw.splitlines()
        items = [str(i).strip() for i in (raw or []) if str(i).strip()]
        if len(items) > 40 or any(len(i) > 500 for i in items):
            raise BrandError(f"{spec.label}: at most 40 lines of 500 characters")
        return {"items": items}
    if spec.kind == "palette":
        out = []
        for s in content.get("swatches") or []:
            hx = str(s.get("hex") or "").strip()
            if not HEX.match(hx):
                raise BrandError(f"palette: {hx!r} is not a #rrggbb colour")
            out.append(
                {
                    "hex": hx.lower(),
                    "name": str(s.get("name") or "").strip()[:40],
                    "role": str(s.get("role") or "").strip()[:80],
                }
            )
        if len(out) > 16:
            raise BrandError("palette: at most 16 colours")
        return {"swatches": out}
    fonts = []
    for f in content.get("fonts") or []:
        family = str(f.get("family") or "").strip()[:80]
        notes = str(f.get("notes") or "").strip()[:500]
        if family or notes:
            fonts.append(
                {"role": str(f.get("role") or "").strip()[:60], "family": family, "notes": notes}
            )
    if len(fonts) > 12:
        raise BrandError("typography: at most 12 entries")
    return {"fonts": fonts}


def is_empty(content: dict[str, Any]) -> bool:
    return not any(content.get(k) for k in ("text", "items", "swatches", "fonts"))


def _brand_row(conn: psycopg.Connection, business: UUID, brand: UUID) -> tuple[Any, ...]:
    row = conn.execute(
        "SELECT id, name, status, lifecycle_stage FROM brand WHERE id = %s AND business_id = %s",
        (brand, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such brand")
    return tuple(row)


def section_locked(conn: psycopg.Connection, brand: UUID, section: str) -> bool:
    row = conn.execute(
        "SELECT locked FROM brand_section WHERE brand_id = %s AND section = %s",
        (brand, section),
    ).fetchone()
    return bool(row and row[0])


def save_section(
    conn: psycopg.Connection,
    business: UUID,
    brand: UUID,
    section: str,
    content: dict[str, Any],
    *,
    source: str,
    by: str,
    note: str = "",
    operation_id: UUID | None = None,
    make_current: bool = True,
) -> int:
    """Add a version of one section and make it current. Only this section changes.
    The AI (source 'ai') may not change a locked section; a person may. An AI draft can be
    kept as a version without becoming current, for the person to choose."""
    clean = clean_content(section, content)
    if source == "ai" and section_locked(conn, brand, section):
        raise LockedError(f"{SECTION[section].label} is locked against AI changes")
    if section == "name" and make_current:
        _check_rename(conn, business, brand, str(clean.get("text") or ""))
    # One writer at a time per brand, so a person's save and an AI draft finishing together
    # both keep their own version number.
    conn.execute("SELECT 1 FROM brand WHERE id = %s FOR UPDATE", (brand,))
    row = conn.execute(
        """SELECT coalesce(max(version), 0) + 1 FROM brand_section_version
           WHERE brand_id = %s AND section = %s""",
        (brand, section),
    ).fetchone()
    version = int(row[0]) if row else 1
    conn.execute(
        """INSERT INTO brand_section_version (business_id, brand_id, section, version, content,
               source, note, operation_id, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (business, brand, section, version, Jsonb(clean), source, note[:500], operation_id, by),
    )
    if make_current:
        _make_current(conn, business, brand, section, version)
    return version


def lock_brand_names(conn: psycopg.Connection, business: UUID) -> None:
    """One name check at a time per business, until the transaction ends: two people
    creating (or renaming to) the same name at once cannot both pass the duplicate check."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"brand-names:{business}",))


def _check_rename(conn: psycopg.Connection, business: UUID, brand: UUID, name: str) -> None:
    """A rename must not take another live brand's name (name-based imports would become
    ambiguous). The brand's own current name is always fine (a deliberate duplicate)."""
    lock_brand_names(conn, business)
    key = _norm(name)
    own = conn.execute("SELECT name FROM brand WHERE id = %s", (brand,)).fetchone()
    if not key or (own is not None and _norm(str(own[0])) == key):
        return
    for (bname,) in conn.execute(
        "SELECT name FROM brand WHERE business_id = %s AND status <> 'deleted' AND id <> %s",
        (business, brand),
    ).fetchall():
        if _norm(str(bname)) == key:
            raise BrandError(f"another brand is already called {bname!r}; choose a different name")


def _make_current(
    conn: psycopg.Connection, business: UUID, brand: UUID, section: str, version: int
) -> None:
    conn.execute(
        """INSERT INTO brand_section (brand_id, business_id, section, current_version)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (brand_id, section) DO UPDATE SET current_version = EXCLUDED.current_version,
               updated_at = now()""",
        (brand, business, section, version),
    )
    if section == "name":
        got = conn.execute(
            """SELECT content->>'text' FROM brand_section_version
               WHERE brand_id = %s AND section = 'name' AND version = %s""",
            (brand, version),
        ).fetchone()
        if got and got[0]:
            conn.execute(
                "UPDATE brand SET name = %s, updated_at = now() WHERE id = %s", (got[0], brand)
            )
    conn.execute("UPDATE brand SET updated_at = now() WHERE id = %s", (brand,))


def restore_section(
    conn: psycopg.Connection, business: UUID, brand: UUID, section: str, version: int
) -> None:
    """Make an earlier version current again (a person's choice; nothing is deleted)."""
    if section not in SECTION:
        raise BrandError(f"unknown section {section!r}")
    found = conn.execute(
        "SELECT 1 FROM brand_section_version WHERE brand_id = %s AND section = %s AND version = %s",
        (brand, section, version),
    ).fetchone()
    if found is None:
        raise LookupError("no such version")
    if section == "name":
        got = conn.execute(
            """SELECT content->>'text' FROM brand_section_version
               WHERE brand_id = %s AND section = 'name' AND version = %s""",
            (brand, version),
        ).fetchone()
        _check_rename(conn, business, brand, str(got[0] or "") if got else "")
    _make_current(conn, business, brand, section, version)


def lock_section(
    conn: psycopg.Connection, business: UUID, brand: UUID, section: str, locked: bool, by: str
) -> None:
    if section not in SECTION:
        raise BrandError(f"unknown section {section!r}")
    updated = conn.execute(
        """UPDATE brand_section SET locked = %s, locked_by = %s,
               locked_at = CASE WHEN %s THEN now() END
           WHERE brand_id = %s AND section = %s""",
        (locked, by if locked else None, locked, brand, section),
    ).rowcount
    if not updated:
        raise BrandError("write the section before locking it")


def seed_from_concept(conn: psycopg.Connection, business: UUID, brand: UUID) -> int:
    """Fill empty sections from the brand's newest incubator concept (and its name), so a
    brand the incubator made opens with its identity already in place. Only sections that
    have never been written are filled; returns how many."""
    row = conn.execute(
        """SELECT b.name, c.concept FROM brand b
           LEFT JOIN LATERAL (SELECT concept FROM brand_concept WHERE brand_id = b.id
                              ORDER BY version DESC LIMIT 1) c ON true
           WHERE b.id = %s AND b.business_id = %s""",
        (brand, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such brand")
    name, concept = row[0], dict(row[1] or {})
    have = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT section FROM brand_section_version WHERE brand_id = %s", (brand,)
        ).fetchall()
    }

    def lines(*keys: str) -> list[str]:
        out: list[str] = []
        for k in keys:
            v = concept.get(k)
            if isinstance(v, list):
                out += [
                    str(x)
                    if not isinstance(x, dict)
                    else ": ".join(str(x.get(f)) for f in ("name", "meaning") if x.get(f))
                    for x in v
                ]
            elif v:
                out.append(str(v))
        return [o for o in out if o.strip()]

    seeds: dict[str, dict[str, Any]] = {
        "name": {"text": name},
        "slogan": {"text": concept.get("tagline") or ""},
        "philosophy": {"text": concept.get("philosophy") or concept.get("mission") or ""},
        "story": {"text": concept.get("story") or concept.get("insight") or ""},
        "audience": {"text": concept.get("audience") or ""},
        "voice": {"text": concept.get("voice") or ""},
        "direction": {"text": concept.get("visual_direction") or ""},
        "palette": {
            "swatches": [
                s
                for s in concept.get("palette") or []
                if isinstance(s, dict) and HEX.match(str(s.get("hex", "")))
            ]
        },
        "typography": {
            "fonts": [{"role": "direction", "family": "", "notes": concept["typography"]}]
            if concept.get("typography")
            else []
        },
        "rules": {"items": lines("visual_guidelines")},
        "products": {"items": lines("clothing_collection", "headwear_designs")},
        "packaging": {"text": "\n".join(lines("packaging_concepts"))},
        "marketing": {"text": "\n".join(lines("marketing_concepts"))},
        "future": {"items": lines("future_collections")},
    }
    made = 0
    for key, content in seeds.items():
        if key in have:
            continue
        try:
            clean = clean_content(key, content)
        except BrandError:
            continue
        if is_empty(clean):
            continue
        save_section(
            conn,
            business,
            brand,
            key,
            clean,
            source="imported",
            by="factory",
            note="from the incubator concept" if key != "name" else "",
        )
        made += 1
    return made


def sections_view(conn: psycopg.Connection, brand: UUID) -> list[dict[str, Any]]:
    current = {
        r[0]: {"version": r[1], "locked": r[2], "locked_by": r[3]}
        for r in conn.execute(
            "SELECT section, current_version, locked, locked_by FROM brand_section "
            "WHERE brand_id = %s",
            (brand,),
        ).fetchall()
    }
    versions: dict[str, list[dict[str, Any]]] = {}
    for r in conn.execute(
        """SELECT section, version, content, source, note, created_by, created_at
           FROM brand_section_version WHERE brand_id = %s ORDER BY section, version DESC""",
        (brand,),
    ).fetchall():
        versions.setdefault(r[0], []).append(
            {
                "version": r[1],
                "content": r[2],
                "source": r[3],
                "note": r[4],
                "by": r[5],
                "at": r[6],
            }
        )
    out = []
    for s in SECTIONS:
        cur = current.get(s.key)
        vs = versions.get(s.key, [])
        content = next((v["content"] for v in vs if cur and v["version"] == cur["version"]), None)
        out.append(
            {
                "key": s.key,
                "label": s.label,
                "kind": s.kind,
                "help": s.help,
                "group": s.group,
                "version": cur["version"] if cur else None,
                "content": content,
                "locked": bool(cur and cur["locked"]),
                "locked_by": cur["locked_by"] if cur else None,
                "versions": vs[:30],
            }
        )
    return out


def current_sections(conn: psycopg.Connection, brand: UUID) -> dict[str, dict[str, Any]]:
    return {
        r[0]: dict(r[1])
        for r in conn.execute(
            """SELECT s.section, v.content FROM brand_section s
               JOIN brand_section_version v ON v.brand_id = s.brand_id
                AND v.section = s.section AND v.version = s.current_version
               WHERE s.brand_id = %s""",
            (brand,),
        ).fetchall()
    }


# ---- brands -----------------------------------------------------------------------------------


def _norm(name: str) -> str:
    """A name's comparison key: letters and digits of any script, case-folded, so
    "Shredded Empire" = "shredded-empire" and "大阪" stays distinct from "東京"."""
    key = "".join(ch for ch in unicodedata.normalize("NFKC", name).casefold() if ch.isalnum())
    return key or " ".join(name.split()).casefold()  # no letters at all: compare as typed


def find_brand_by_name(conn: psycopg.Connection, business: UUID, name: str) -> UUID | None:
    """An existing brand (not permanently deleted) whose name matches, ignoring case,
    spaces and punctuation ("Shredded Empire" = "shredded-empire")."""
    key = _norm(name)
    for bid, bname in conn.execute(
        "SELECT id, name FROM brand WHERE business_id = %s AND status <> 'deleted' "
        "ORDER BY created_at",
        (business,),
    ).fetchall():
        if _norm(str(bname)) == key:
            return UUID(str(bid))
    return None


def create_brand(
    conn: psycopg.Connection,
    business: UUID,
    *,
    name: str,
    by: str,
    slogan: str = "",
    direction: str = "",
    allow_duplicate: bool = False,
) -> UUID:
    clean = " ".join(name.split())
    if not 2 <= len(clean) <= 80:
        raise BrandError("a brand needs a name of 2 to 80 characters")
    lock_brand_names(conn, business)
    existing = find_brand_by_name(conn, business, clean)
    if existing is not None and not allow_duplicate:
        raise DuplicateBrandError(existing, clean)
    ws = conn.execute("SELECT workspace_id FROM business WHERE id = %s", (business,)).fetchone()
    if ws is None:
        raise LookupError("no such business")
    row = conn.execute(
        """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage, created_by)
           VALUES (%s, %s, %s, 'concept', %s) RETURNING id""",
        (ws[0], business, clean, by),
    ).fetchone()
    assert row is not None  # noqa: S101
    brand = UUID(str(row[0]))
    save_section(conn, business, brand, "name", {"text": clean}, source="person", by=by)
    if slogan.strip():
        save_section(conn, business, brand, "slogan", {"text": slogan}, source="person", by=by)
    if direction.strip():
        save_section(
            conn, business, brand, "direction", {"text": direction}, source="person", by=by
        )
    ensure_workspace(conn, business, brand, by)
    return brand


def ensure_workspace(conn: psycopg.Connection, business: UUID, brand: UUID, by: str) -> UUID:
    """The brand's workspace project (made if missing). Artwork the brand already owns or
    was developed from joins it, so nothing the incubator made is left out."""
    row = conn.execute(
        """SELECT id FROM collection WHERE brand_id = %s AND business_id = %s AND kind = 'project'
           AND parent_collection_id IS NULL AND status <> 'trashed'
           ORDER BY created_at LIMIT 1""",
        (brand, business),
    ).fetchone()
    if row is not None:
        ws = UUID(str(row[0]))
    else:
        name = _brand_row(conn, business, brand)[1]
        ws = pj.create_project(
            conn,
            business,
            name=f"{name} workspace",
            by=by,
            folder="Brands",
            brand_id=brand,
            intake="auto",
        )
        pj.add_members(conn, business, ws, [("brand", brand)], by=by)
    missing = [
        UUID(str(r[0]))
        for r in conn.execute(
            """SELECT w.id FROM artwork w WHERE w.business_id = %s AND w.status <> 'quarantined'
                 AND (w.brand_id = %s OR w.id IN (SELECT artwork_id FROM brand_source
                                                  WHERE brand_id = %s AND artwork_id IS NOT NULL))
                 AND NOT EXISTS (SELECT 1 FROM collection_member m
                                 WHERE m.collection_id = %s AND m.artwork_id = w.id)
                 AND NOT EXISTS (SELECT 1 FROM brand_asset_version v
                                 JOIN brand_asset ba ON ba.id = v.brand_asset_id
                                 WHERE v.artwork_id = w.id AND ba.brand_id = %s)
                 AND NOT EXISTS (SELECT 1 FROM trash_item t WHERE t.kind = 'member'
                                 AND t.container_id = %s AND t.restored_at IS NULL
                                 AND t.payload->>'artwork_id' = w.id::text)
               ORDER BY w.created_at""",
            (business, brand, brand, ws, brand, ws),
        ).fetchall()
    ]
    if missing:
        pj.add_members(conn, business, ws, [("artwork", a) for a in missing], by="factory")
    return ws


def workspace_id(conn: psycopg.Connection, business: UUID, brand: UUID) -> UUID | None:
    row = conn.execute(
        """SELECT id FROM collection WHERE brand_id = %s AND business_id = %s AND kind = 'project'
           AND parent_collection_id IS NULL AND status <> 'trashed'
           ORDER BY created_at LIMIT 1""",
        (brand, business),
    ).fetchone()
    return UUID(str(row[0])) if row else None


def set_brand_status(
    conn: psycopg.Connection, business: UUID, brand: UUID, status: str, by: str
) -> str:
    """active | archived. Trash and delete go through trash_brand / purge."""
    if status not in ("active", "archived"):
        raise BrandError("status is active or archived")
    old = _brand_row(conn, business, brand)[2]
    if old in ("trashed", "deleted"):
        raise BrandError("restore the brand from the trash first")
    conn.execute(
        """UPDATE brand SET status = %s, status_changed_at = now(), status_changed_by = %s,
               updated_at = now() WHERE id = %s""",
        (status, by, brand),
    )
    return str(old)


def duplicate_brand(
    conn: psycopg.Connection, business: UUID, brand: UUID, *, name: str, by: str
) -> UUID:
    """A new brand with the same identity (current section versions), assets (official or
    newest version of each), workspace artwork with its memory roles, and collections with
    their members. Nothing is copied on disk: the new brand points at the same files."""
    _brand_row(conn, business, brand)
    new = create_brand(conn, business, name=name, by=by)
    conn.execute("UPDATE brand SET duplicated_from = %s WHERE id = %s", (brand, new))
    for key, content in current_sections(conn, brand).items():
        if key != "name":
            save_section(
                conn,
                business,
                new,
                key,
                content,
                source="person",
                by=by,
                note="copied when the brand was duplicated",
            )
    for a in conn.execute(
        """SELECT id, role, name, notes, preserve, position FROM brand_asset
           WHERE brand_id = %s AND state = 'active' ORDER BY position""",
        (brand,),
    ).fetchall():
        v = conn.execute(
            """SELECT asset_id, artwork_id, data FROM brand_asset_version
               WHERE brand_asset_id = %s
               ORDER BY (version = (SELECT official_version FROM brand_asset WHERE id = %s))
                        DESC NULLS LAST, version DESC LIMIT 1""",
            (a[0], a[0]),
        ).fetchone()
        nid = create_asset(
            conn, business, new, role=a[1], name=a[2], by=by, notes=a[3], preserve=a[4]
        )
        if v is not None:
            add_asset_version(
                conn,
                business,
                nid,
                asset_id=v[0],
                artwork_id=v[1],
                data=dict(v[2] or {}),
                source="imported",
                by=by,
                note="copied when the brand was duplicated",
            )
    old_ws = workspace_id(conn, business, brand)
    new_ws = ensure_workspace(conn, business, new, by)
    if old_ws is not None:
        _copy_members(conn, business, old_ws, new_ws, by, skip_brand=brand)
    # The whole collection tree, parents before children, with parent ids remapped.
    mapped: dict[str, UUID] = {str(old_ws): new_ws} if old_ws is not None else {}
    pending = [
        (str(r[0]), r[1], r[2], r[3], str(r[4]) if r[4] else None)
        for r in conn.execute(
            """SELECT id, name, description, kind, parent_collection_id FROM collection
               WHERE brand_id = %s AND business_id = %s AND id IS DISTINCT FROM %s
                 AND status <> 'trashed' ORDER BY created_at""",
            (brand, business, old_ws),
        ).fetchall()
    ]
    while pending:
        ready = [c for c in pending if c[4] is None or c[4] in mapped]
        if not ready:  # a parent is trashed or outside the brand: keep them at the top
            ready = pending[:1]
        for c in ready:
            pending.remove(c)
            cid = pj.create_project(
                conn,
                business,
                name=c[1],
                by=by,
                kind=c[3],
                description=c[2] or "",
                brand_id=new,
                intake="auto",
                parent_id=mapped.get(c[4]) if c[4] and c[4] != str(old_ws) else None,
            )
            mapped[c[0]] = cid
            _copy_members(conn, business, UUID(c[0]), cid, by, skip_brand=brand)
    return new


def _copy_members(
    conn: psycopg.Connection, business: UUID, src: UUID, dst: UUID, by: str, *, skip_brand: UUID
) -> int:
    return copy_members(conn, business, src, dst, by, skip_brand=skip_brand)


def copy_members(
    conn: psycopg.Connection,
    business: UUID,
    src: UUID,
    dst: UUID,
    by: str,
    *,
    member_ids: list[UUID] | None = None,
    skip_brand: UUID | None = None,
) -> int:
    """Copy members (all of them, or the chosen ones): artwork, assets, ideas, characters,
    universes, product files and written creative directions, with their reference settings.
    A brand membership equal to `skip_brand` is left out (a duplicate belongs to the new
    brand). An item already in the target keeps the target's settings."""
    cols = ", ".join(pj.COLUMN[k] for k in pj.MEMBER_KINDS)
    pick = " AND id = ANY(%s)" if member_ids is not None else ""
    args: tuple[Any, ...] = (src, member_ids) if member_ids is not None else (src,)
    rows = conn.execute(
        f"""SELECT {cols}, note, reference_role, reference_strength, featured, member_note
           FROM collection_member WHERE collection_id = %s AND state = 'member'{pick}
           ORDER BY position""",  # noqa: S608
        args,
    ).fetchall()
    n = 0
    k = len(pj.MEMBER_KINDS)
    for r in rows:
        note, role, strength, featured, member_note = r[k:]
        if note is not None:
            nid = pj.add_note(conn, business, dst, str(note), by=by, role=role)
            conn.execute(
                "UPDATE collection_member SET reference_strength = %s WHERE id = %s",
                (strength, nid),
            )
            n += 1
            continue
        kind, item = next(
            ((kd, v) for kd, v in zip(pj.MEMBER_KINDS, r[:k], strict=True) if v), (None, None)
        )
        if kind is None or (
            kind == "brand" and skip_brand is not None and str(item) == str(skip_brand)
        ):
            continue
        got = pj.add_members(
            conn,
            business,
            dst,
            [(kind, UUID(str(item)))],
            by=by,
            role=role,
            strength=float(strength),
        )
        if got["added"] and (featured or member_note):
            conn.execute(
                f"UPDATE collection_member SET featured = %s, member_note = %s "  # noqa: S608
                f"WHERE collection_id = %s AND {pj.COLUMN[kind]} = %s",
                (featured, member_note, dst, item),
            )
        n += 1
    return n


# ---- brand assets ----------------------------------------------------------------------------

ASSET_ROLES: dict[str, str] = {
    "primary_logo": "Primary logo",
    "secondary_logo": "Secondary logo",
    "wordmark": "Wordmark",
    "emblem": "Symbol and emblem",
    "monogram": "Monogram",
    "sleeve_graphic": "Sleeve graphics",
    "neck_label": "Neck labels",
    "pattern": "Signature patterns",
    "typography": "Typography",
    "palette": "Colour palettes",
    "packaging": "Packaging graphics",
    "hero_artwork": "Signature artwork",
    "reference": "Reference images",
    "other": "Other assets",
}
LOGO_ROLES = frozenset({"primary_logo", "secondary_logo", "wordmark", "emblem", "monogram"})


def create_asset(
    conn: psycopg.Connection,
    business: UUID,
    brand: UUID,
    *,
    role: str,
    name: str,
    by: str,
    notes: str = "",
    preserve: str = "",
) -> UUID:
    if role not in ASSET_ROLES:
        raise BrandError(f"unknown asset role {role!r}")
    _brand_row(conn, business, brand)
    pos = conn.execute(
        "SELECT coalesce(max(position), -1) + 1 FROM brand_asset WHERE brand_id = %s AND role = %s",
        (brand, role),
    ).fetchone()
    row = conn.execute(
        """INSERT INTO brand_asset (business_id, brand_id, role, name, notes, preserve, position,
               created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            brand,
            role,
            " ".join(name.split())[:120] or ASSET_ROLES[role],
            notes[:2000],
            preserve[:1000],
            int(pos[0]) if pos else 0,
            by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def asset_locked(conn: psycopg.Connection, asset: UUID) -> bool:
    row = conn.execute(
        "SELECT locked FROM approval_state WHERE subject_kind = 'brand_asset' AND subject_id = %s",
        (asset,),
    ).fetchone()
    return bool(row and row[0])


def add_asset_version(
    conn: psycopg.Connection,
    business: UUID,
    asset: UUID,
    *,
    by: str,
    source: str,
    asset_id: UUID | None = None,
    artwork_id: UUID | None = None,
    data: dict[str, Any] | None = None,
    note: str = "",
) -> int:
    """Add a version. The original and every earlier version stay. The first version a
    person adds becomes official; a generated version never becomes official by itself,
    and a locked asset takes no generated versions at all."""
    row = conn.execute(
        "SELECT official_version, state FROM brand_asset WHERE id = %s AND business_id = %s",
        (asset, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such brand asset")
    if row[1] != "active":
        raise BrandError("restore the asset from the trash first")
    if source == "generated" and asset_locked(conn, asset):
        raise LockedError("this asset is locked against AI changes")
    if artwork_id is not None and asset_id is None:
        got = conn.execute(
            "SELECT master_asset_id FROM artwork WHERE id = %s AND business_id = %s",
            (artwork_id, business),
        ).fetchone()
        if got is None:
            raise LookupError("no such artwork")
        asset_id = UUID(str(got[0]))
    # One writer at a time per asset, so overlapping replacements get distinct versions.
    conn.execute("SELECT 1 FROM brand_asset WHERE id = %s FOR UPDATE", (asset,))
    nxt = conn.execute(
        "SELECT coalesce(max(version), 0) + 1 FROM brand_asset_version WHERE brand_asset_id = %s",
        (asset,),
    ).fetchone()
    version = int(nxt[0]) if nxt else 1
    conn.execute(
        """INSERT INTO brand_asset_version (business_id, brand_asset_id, version, asset_id,
               artwork_id, data, source, note, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (business, asset, version, asset_id, artwork_id, Jsonb(data or {}), source, note[:500], by),
    )
    if row[0] is None and source != "generated":
        conn.execute(
            "UPDATE brand_asset SET official_version = %s, updated_at = now() WHERE id = %s",
            (version, asset),
        )
    else:
        conn.execute("UPDATE brand_asset SET updated_at = now() WHERE id = %s", (asset,))
    return version


def set_official(conn: psycopg.Connection, business: UUID, asset: UUID, version: int) -> None:
    """A person designates the official version (also how an older version is restored)."""
    found = conn.execute(
        """SELECT 1 FROM brand_asset_version v JOIN brand_asset a ON a.id = v.brand_asset_id
           WHERE v.brand_asset_id = %s AND v.version = %s AND a.business_id = %s""",
        (asset, version, business),
    ).fetchone()
    if found is None:
        raise LookupError("no such version")
    conn.execute(
        "UPDATE brand_asset SET official_version = %s, updated_at = now() WHERE id = %s",
        (version, asset),
    )


def assets_view(conn: psycopg.Connection, brand: UUID) -> list[dict[str, Any]]:
    versions: dict[UUID, list[dict[str, Any]]] = {}
    for r in conn.execute(
        """SELECT v.brand_asset_id, v.version, coalesce(v.asset_id, w.master_asset_id),
                  v.artwork_id, v.data, v.source,
                  v.note, v.created_by, v.created_at, s.width, s.height, s.mime
           FROM brand_asset_version v JOIN brand_asset a ON a.id = v.brand_asset_id
           LEFT JOIN artwork w ON w.id = v.artwork_id
           LEFT JOIN asset s ON s.id = coalesce(v.asset_id, w.master_asset_id)
           WHERE a.brand_id = %s ORDER BY v.brand_asset_id, v.version DESC""",
        (brand,),
    ).fetchall():
        versions.setdefault(UUID(str(r[0])), []).append(
            {
                "version": r[1],
                "asset_id": r[2],
                "artwork_id": r[3],
                "data": r[4],
                "source": r[5],
                "note": r[6],
                "by": r[7],
                "at": r[8],
                "width": r[9],
                "height": r[10],
                "mime": r[11],
            }
        )
    out = []
    for r in conn.execute(
        """SELECT a.id, a.role, a.name, a.notes, a.preserve, a.official_version, a.position,
                  a.created_at, ap.status, coalesce(ap.locked, false)
           FROM brand_asset a
           LEFT JOIN approval_state ap ON ap.subject_kind = 'brand_asset' AND ap.subject_id = a.id
           WHERE a.brand_id = %s AND a.state = 'active'
           ORDER BY a.role, a.position, a.created_at""",
        (brand,),
    ).fetchall():
        vs = versions.get(UUID(str(r[0])), [])
        official = next((v for v in vs if v["version"] == r[5]), None)
        out.append(
            {
                "id": r[0],
                "role": r[1],
                "role_label": ASSET_ROLES.get(r[1], r[1]),
                "name": r[2],
                "notes": r[3],
                "preserve": r[4],
                "official_version": r[5],
                "position": r[6],
                "created_at": r[7],
                "status": r[8],
                "locked": bool(r[9]),
                "official": official,
                "versions": vs,
            }
        )
    return out


# ---- approval ---------------------------------------------------------------------------------

APPROVAL = (
    "concept",
    "draft",
    "needs_revision",
    "shortlisted",
    "approved",
    "official",
    "production_ready",
    "archived",
    "rejected",
)
APPROVAL_KINDS = ("artwork", "brand_asset", "studio_design", "layout", "showcase")
_KIND_TABLE = {
    "artwork": "artwork",
    "brand_asset": "brand_asset",
    "studio_design": "studio_design",
    "layout": "studio_layout",
    "showcase": "studio_showcase",
}


def set_approval(
    conn: psycopg.Connection,
    business: UUID,
    kind: str,
    subject: UUID,
    *,
    by: str,
    status: str | None = None,
    locked: bool | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Set an item's approval status and/or lock. Recorded as an event every time."""
    if kind not in APPROVAL_KINDS:
        raise BrandError(f"unknown kind {kind!r}")
    if status is not None and status not in APPROVAL:
        raise BrandError(f"unknown status {status!r}")
    found = conn.execute(
        f"SELECT 1 FROM {_KIND_TABLE[kind]} WHERE id = %s AND business_id = %s",  # noqa: S608
        (subject, business),
    ).fetchone()
    if found is None:
        raise LookupError(f"no such {kind}")
    old = conn.execute(
        "SELECT status, locked FROM approval_state WHERE subject_kind = %s AND subject_id = %s",
        (kind, subject),
    ).fetchone()
    new_status = status or (old[0] if old else "draft")
    new_locked = locked if locked is not None else bool(old and old[1])
    conn.execute(
        """INSERT INTO approval_state (business_id, subject_kind, subject_id, status, locked,
               note, set_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (subject_kind, subject_id) DO UPDATE SET status = EXCLUDED.status,
               locked = EXCLUDED.locked, note = EXCLUDED.note, set_by = EXCLUDED.set_by,
               set_at = now()""",
        (business, kind, subject, new_status, new_locked, note[:500], by),
    )
    conn.execute(
        """INSERT INTO approval_event (business_id, subject_kind, subject_id, status, locked,
               note, set_by) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (business, kind, subject, new_status, new_locked, note[:500], by),
    )
    return {"status": new_status, "locked": new_locked}


def approvals(conn: psycopg.Connection, kind: str, ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    if not ids:
        return {}
    return {
        UUID(str(r[0])): {"status": r[1], "locked": bool(r[2])}
        for r in conn.execute(
            """SELECT subject_id, status, locked FROM approval_state
               WHERE subject_kind = %s AND subject_id = ANY(%s)""",
            (kind, ids),
        ).fetchall()
    }


def is_locked(conn: psycopg.Connection, kind: str, subject: UUID) -> bool:
    row = conn.execute(
        "SELECT locked FROM approval_state WHERE subject_kind = %s AND subject_id = %s",
        (kind, subject),
    ).fetchone()
    return bool(row and row[0])


def ensure_ai_may_change(conn: psycopg.Connection, kind: str, subject: UUID) -> None:
    """Raise LockedError when a person has locked the item against AI changes."""
    if is_locked(conn, kind, subject):
        raise LockedError(
            f"this {kind.replace('_', ' ')} is locked: unlock it to let the AI change it"
        )


# ---- trash -----------------------------------------------------------------------------------


def _trash(
    conn: psycopg.Connection,
    business: UUID,
    kind: str,
    subject: UUID,
    by: str,
    *,
    label: str = "",
    container: UUID | None = None,
    brand: UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> UUID:
    row = conn.execute(
        """INSERT INTO trash_item (business_id, kind, subject_id, container_id, brand_id, label,
               payload, removed_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (business, kind, subject, container, brand, label[:200], Jsonb(payload or {}), by),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def trash_brand(conn: psycopg.Connection, business: UUID, brand: UUID, by: str) -> UUID:
    _, name, status, _ = _brand_row(conn, business, brand)
    if status in ("trashed", "deleted"):
        raise BrandError("the brand is already in the trash")
    conn.execute(
        """UPDATE brand SET status = 'trashed', status_changed_at = now(),
               status_changed_by = %s WHERE id = %s""",
        (by, brand),
    )
    return _trash(
        conn,
        business,
        "brand",
        brand,
        by,
        label=str(name),
        brand=brand,
        payload={"previous_status": status},
    )


def trash_asset(conn: psycopg.Connection, business: UUID, asset: UUID, by: str) -> UUID:
    row = conn.execute(
        "SELECT name, brand_id, state FROM brand_asset WHERE id = %s AND business_id = %s",
        (asset, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such brand asset")
    if row[2] != "active":
        raise BrandError("the asset is already in the trash")
    conn.execute("UPDATE brand_asset SET state = 'trashed' WHERE id = %s", (asset,))
    return _trash(
        conn, business, "brand_asset", asset, by, label=str(row[0]), brand=UUID(str(row[1]))
    )


def remove_member(
    conn: psycopg.Connection, business: UUID, project: UUID, member: UUID, by: str
) -> UUID:
    """Take one item out of a project, collection or brand. The artwork, idea or file itself
    is untouched; the membership (role, strength, position, featured) goes to the trash and
    comes back as it was on restore."""
    row = conn.execute(
        """SELECT to_jsonb(m), coalesce(w.title, a.brief, ''), c.brand_id
           FROM collection_member m JOIN collection c ON c.id = m.collection_id
           LEFT JOIN artwork w ON w.id = m.artwork_id LEFT JOIN asset a ON a.id = m.asset_id
           WHERE m.id = %s AND m.collection_id = %s AND c.business_id = %s""",
        (member, project, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such member")
    payload = dict(row[0])
    conn.execute(
        "UPDATE collection SET cover_artwork_id = NULL WHERE id = %s AND cover_artwork_id = %s",
        (project, payload.get("artwork_id")),
    )
    conn.execute("DELETE FROM collection_member WHERE id = %s", (member,))
    return _trash(
        conn,
        business,
        "member",
        member,
        by,
        label=str(row[1])[:200],
        container=project,
        brand=row[2],
        payload=payload,
    )


def trash_collection(conn: psycopg.Connection, business: UUID, collection: UUID, by: str) -> UUID:
    row = conn.execute(
        "SELECT name, status, brand_id FROM collection WHERE id = %s AND business_id = %s",
        (collection, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such project or collection")
    if row[1] == "trashed":
        raise BrandError("already in the trash")
    conn.execute(
        "UPDATE collection SET status = 'trashed', updated_at = now() WHERE id = %s", (collection,)
    )
    return _trash(
        conn,
        business,
        "collection",
        collection,
        by,
        label=str(row[0]),
        brand=row[2],
        payload={"previous_status": row[1]},
    )


def _open_item(conn: psycopg.Connection, business: UUID, item: UUID) -> tuple[Any, ...]:
    row = conn.execute(
        """SELECT kind, subject_id, container_id, payload FROM trash_item
           WHERE id = %s AND business_id = %s AND restored_at IS NULL AND purged_at IS NULL""",
        (item, business),
    ).fetchone()
    if row is None:
        raise LookupError("nothing to restore: not in the trash")
    return tuple(row)


def restore(conn: psycopg.Connection, business: UUID, item: UUID, by: str) -> dict[str, Any]:
    kind, subject, container, payload = _open_item(conn, business, item)
    payload = dict(payload or {})
    if kind == "brand":
        prev = payload.get("previous_status") or "active"
        conn.execute(
            """UPDATE brand SET status = %s, status_changed_at = now(), status_changed_by = %s
               WHERE id = %s""",
            (prev if prev in ("active", "archived") else "active", by, subject),
        )
    elif kind == "brand_asset":
        conn.execute("UPDATE brand_asset SET state = 'active' WHERE id = %s", (subject,))
    elif kind == "collection":
        prev = payload.get("previous_status") or "active"
        conn.execute(
            "UPDATE collection SET status = %s, updated_at = now() WHERE id = %s",
            (prev if prev in ("active", "archived") else "active", subject),
        )
    else:
        alive = conn.execute(
            "SELECT 1 FROM collection WHERE id = %s AND status <> 'trashed'", (container,)
        ).fetchone()
        if alive is None:
            raise BrandError("restore the project or collection it was in first")
        conn.execute(
            """INSERT INTO collection_member SELECT * FROM
               jsonb_populate_record(NULL::collection_member, %s) ON CONFLICT DO NOTHING""",
            (Jsonb(payload),),
        )
    conn.execute(
        "UPDATE trash_item SET restored_at = now(), restored_by = %s WHERE id = %s", (by, item)
    )
    return {"kind": kind, "subject_id": subject}


def purge(conn: psycopg.Connection, business: UUID, item: UUID, by: str) -> dict[str, Any]:
    """Permanent delete, after a person confirmed it. The item is gone from the app for good
    (a brand becomes 'deleted'); image files stay in the content-addressed asset store,
    where other items and backups may still use them."""
    kind, subject, _, _ = _open_item(conn, business, item)
    if kind == "brand":
        conn.execute(
            """UPDATE brand SET status = 'deleted', status_changed_at = now(),
                   status_changed_by = %s WHERE id = %s""",
            (by, subject),
        )
    conn.execute(
        "UPDATE trash_item SET purged_at = now(), purged_by = %s WHERE id = %s", (by, item)
    )
    return {"kind": kind, "subject_id": subject}


def trash_view(
    conn: psycopg.Connection, business: UUID, brand: UUID | None = None
) -> list[dict[str, Any]]:
    return [
        {
            "id": r[0],
            "kind": r[1],
            "subject_id": r[2],
            "container_id": r[3],
            "brand_id": r[4],
            "label": r[5],
            "removed_by": r[6],
            "removed_at": r[7],
            "artwork_id": (r[8] or {}).get("artwork_id"),
        }
        for r in conn.execute(
            """SELECT id, kind, subject_id, container_id, brand_id, label, removed_by,
                      removed_at, payload FROM trash_item
               WHERE business_id = %s AND restored_at IS NULL AND purged_at IS NULL
                 AND (%s::uuid IS NULL OR brand_id = %s::uuid)
               ORDER BY removed_at DESC LIMIT 300""",
            (business, brand, brand),
        ).fetchall()
    ]


# ---- guidance ---------------------------------------------------------------------------------

MEMORY_ROLES: dict[str, str] = {
    "primary": "Primary inspiration",
    "composition": "Composition only",
    "style": "Artistic style only",
    "color": "Colour palette only",
    "character": "Character only",
    "typography": "Typography only",
    "subject": "Subject only",
    "supporting": "General reference",
    "excluded": "Excluded from inspiration",
}
ROLE_GUIDE = {
    "primary": "the brand's overall look: follow it closely",
    "composition": "its composition and framing only",
    "style": "its artistic style, rendering and surface only (not its subject)",
    "color": "its colour palette only",
    "character": "the character's appearance only",
    "typography": "its lettering and typography only",
    "subject": "its subject matter only",
    "supporting": "its general mood",
}


def brand_guidance(conn: psycopg.Connection, business: UUID, brand: UUID) -> dict[str, Any]:
    """What generation follows for this brand: identity text, locked and official assets to
    preserve, and the creative-memory references (excluded and removed artwork never
    appear). Shown to the person as-is, so they can see exactly what the AI is told."""
    name = _brand_row(conn, business, brand)[1]
    cur = current_sections(conn, brand)
    lines = [f"BRAND: {name}. Every new design is another chapter of the same brand."]

    def text(key: str) -> str:
        return str(cur.get(key, {}).get("text") or "").strip()

    def items(key: str) -> list[str]:
        return [str(i) for i in cur.get(key, {}).get("items") or []]

    for key, label in (
        ("slogan", "Slogan"),
        ("philosophy", "Philosophy"),
        ("customer", "Customer"),
        ("direction", "Creative direction"),
    ):
        if text(key):
            lines.append(f"{label}: {text(key)}")
    if items("themes"):
        lines.append("Story themes (each design expresses one): " + "; ".join(items("themes")))
    sw = cur.get("palette", {}).get("swatches") or []
    if sw:
        lines.append(
            "Palette: "
            + ", ".join(
                f"{s['name'] or s['hex']} {s['hex']}" + (f" ({s['role']})" if s.get("role") else "")
                for s in sw
            )
        )
    fonts = cur.get("typography", {}).get("fonts") or []
    if fonts:
        lines.append(
            "Typography: "
            + "; ".join(
                " ".join(
                    x
                    for x in (f.get("role", "") + ":", f.get("family", ""), f.get("notes", ""))
                    if x and x != ":"
                )
                for f in fonts
            )
        )
    if items("signature"):
        lines.append("Signature elements: " + "; ".join(items("signature")))
    if items("rules"):
        lines.append("Rules: " + "; ".join(items("rules")))
    preserve = []
    images: list[dict[str, Any]] = []
    for a in assets_view(conn, brand):
        off = a["official"]
        if a["preserve"]:
            preserve.append(f"{a['name']}: {a['preserve']}")
        if off and off.get("asset_id") and a["role"] in LOGO_ROLES | {"hero_artwork"}:
            images.append(
                {
                    "kind": "brand_asset",
                    "id": a["id"],
                    "asset_id": off["asset_id"],
                    "role": a["role"],
                    "name": a["name"],
                    "use": "reproduce exactly where it appears; never redraw it"
                    if a["role"] in LOGO_ROLES
                    else "the brand's signature artwork",
                }
            )
    if preserve:
        lines.append("Preserve exactly: " + "; ".join(preserve))
    ws = workspace_id(conn, business, brand)
    refs: list[dict[str, Any]] = []
    if ws is not None:
        for r in conn.execute(
            """SELECT m.id, m.artwork_id, m.asset_id, m.reference_role, m.reference_strength,
                      coalesce(w.title, a.brief, 'image'), coalesce(w.master_asset_id, a.id),
                      m.featured, m.member_note
               FROM collection_member m LEFT JOIN artwork w ON w.id = m.artwork_id
               LEFT JOIN asset a ON a.id = m.asset_id
               WHERE m.collection_id = %s AND m.state = 'member'
                 AND m.reference_role <> 'excluded'
                 AND (m.artwork_id IS NOT NULL OR m.asset_id IS NOT NULL)
                 AND (w.id IS NULL OR w.status NOT IN ('quarantined', 'rejected'))
               ORDER BY (m.reference_role = 'primary') DESC, m.featured DESC,
                        m.reference_strength DESC, m.position""",
            (ws,),
        ).fetchall():
            refs.append(
                {
                    "member_id": r[0],
                    "artwork_id": r[1],
                    "asset_id": r[6],
                    "role": r[3],
                    "strength": float(r[4]),
                    "title": r[5],
                    "featured": bool(r[7]),
                    "note": str(r[8] or ""),
                }
            )
        guided = [x for x in refs if x["role"] != "supporting"][:8]
        if guided:
            lines.append(
                "Creative memory: "
                + "; ".join(
                    f"“{x['title']}” for {ROLE_GUIDE.get(x['role'], 'its mood')}" for x in guided
                )
            )
    return {"text": "\n".join(lines), "images": images, "references": refs[:24]}


# ---- developing artwork for a brand (Studio passes with the brand's rules) ------------------

NO_LETTERING = (
    "BRAND LETTERING: draw no words, letters, logo, wordmark, monogram or emblem anywhere. "
    "The brand's original lettering is placed afterwards as its own layer and is never "
    "redrawn."
)

# Creative-memory role → the Studio reference role that carries it into an image call.
STUDIO_ROLE = {
    "primary": "style",
    "style": "style",
    "composition": "composition",
    "color": "palette",
    "character": "subject",
    "subject": "subject",
    # A general reference: sent as a gentle style reference (weaker than the named roles).
    "supporting": "style",
}
# A reference goes to Studio at its saved strength (0-1 → percent); a general reference is
# weighted down so it never outweighs the references a person gave a purpose.
STUDIO_WEIGHT = {"supporting": 0.7}
MEMORY_RANK = {
    "primary": 0,
    "style": 1,
    "composition": 2,
    "character": 3,
    "subject": 3,
    "color": 4,
    "supporting": 9,
}
CHOSEN_NOTE = "chosen for this piece"


def studio_strength(memory_role: str, saved: float) -> int:
    return max(5, min(100, round(float(saved) * 100 * STUDIO_WEIGHT.get(memory_role, 1.0))))


# What stays locked by default when developing a piece (START-HERE: name, logo file,
# garment, palette and placement); each can be unlocked explicitly.
KEEP_DEFAULTS: dict[str, str] = {
    "name": "The brand name and its spelling",
    "logo": "The official logo file (placed as its own layer, never redrawn)",
    "palette": "The brand palette",
    "garment": "The garment (applies when the design goes on a product)",
    "placement": "Where the art, lettering, emblem and sleeve graphics sit on the garment",
}

DEVELOP: dict[str, dict[str, Any]] = {
    "next_scene": {
        "label": "Next scene",
        "action": "generate",
        "help": "A new moment in the same story: same world, stone and light, a new scene.",
        "keep": "the figure's material and surface exactly as in the source, the rendering, "
        "the light and the framing language",
        "change": "the moment in the story: {explore}",
        "default": "what happens next, as a new composition",
    },
    "change_pose": {
        "label": "Change pose",
        "action": "refine",
        "help": "The same figure in a new pose; everything else stays.",
        "keep": "the figure's identity, material and rendering, the props, the framing and "
        "the background",
        "change": "only the pose: {explore}",
        "default": "a different pose that tells the same moment",
    },
    "try_finish": {
        "label": "Try a finish",
        "action": "refine",
        "help": "The same layout in a different finish (graphite, stippling, engraving...).",
        "keep": "the layout, every element's position and size, the pose and the silhouette",
        "change": "only the rendering finish: {explore}",
        "default": "a graphite pencil finish",
    },
    "redo": {
        "label": "Redo with changes",
        "action": "refine",
        "help": "Change what you describe and keep the rest.",
        "keep": "everything not named under Change",
        "change": "{explore}",
        "default": "",
    },
    "variations": {
        "label": "Variations",
        "action": "variation",
        "help": "Several takes on this piece within the brand's rules.",
        "keep": "the subject and the brand's look",
        "change": "{explore}",
        "default": "",
    },
}


UNLOCK_LINES = {"palette": ("Palette:",)}  # a lifted lock drops its mandatory brand rule


def studio_block(
    conn: psycopg.Connection, business: UUID, brand: UUID, unlocked: set[str] | None = None
) -> str:
    """The brand rules added to every Studio image call for a brand design, minus the rules
    whose lock the person lifted for this pass."""
    g = brand_guidance(conn, business, brand)
    skip: tuple[str, ...] = ("Creative memory:", "Customer:", "Slogan:")
    for u in unlocked or set():
        skip += UNLOCK_LINES.get(u, ())
    lines = [ln for ln in g["text"].splitlines() if not ln.startswith(skip)]
    return "BRAND RULES (follow all of them):\n" + "\n".join(lines) + "\n" + NO_LETTERING


def studio_refs(
    conn: psycopg.Connection,
    business: UUID,
    brand: UUID,
    *,
    skip: UUID | None,
    limit: int = 3,
    exclude: set[str] | None = None,
) -> list[dict[str, Any]]:
    """The brand's creative memory as Studio references, one per purpose first (primary,
    style, composition, ...), general pieces last. ``exclude`` holds pieces already chosen
    for this design by hand."""
    out: list[dict[str, Any]] = []
    memory = brand_guidance(conn, business, brand)["references"]
    taken = {str(x) for x in (exclude or ())}
    cands = []
    for r in memory:
        role = STUDIO_ROLE.get(r["role"])
        ident = str(r["artwork_id"] or r["asset_id"])
        if role is None or (skip is not None and str(r["artwork_id"]) == str(skip)):
            continue
        if ident in taken:
            continue
        cands.append(
            {
                "artwork_id": r["artwork_id"],
                "asset_id": r["asset_id"],
                "role": role,
                "memory_role": r["role"],
                "strength": studio_strength(r["role"], r["strength"]),
                "title": r["title"],
                "note": r.get("note", ""),
            }
        )
    # Every purpose the person gave gets a seat before any role gets a second one, and a
    # general (supporting) piece only fills what is left: two primary pieces must not
    # crowd out the texture or pose the brand named.
    cands.sort(key=lambda c: MEMORY_RANK.get(c["memory_role"], 5))
    for pick_round in (1, 2, limit):
        for c in cands:
            if len(out) >= limit:
                break
            if c in out or (c["memory_role"] == "supporting" and pick_round < limit):
                continue
            if sum(o["memory_role"] == c["memory_role"] for o in out) < pick_round:
                out.append(c)
    out.sort(key=lambda c: MEMORY_RANK.get(c["memory_role"], 5))
    # Images added under References (brand assets with the reference role) are creative
    # memory too: their official version (else the newest) goes in as a gentle style
    # reference. Removed assets are not listed; a person's excluded artwork stays out.
    seen = {str(r["artwork_id"] or r["asset_id"]) for r in out} | taken
    ws = workspace_id(conn, business, brand)
    excluded = {
        str(r[0])
        for r in conn.execute(
            """SELECT m.artwork_id FROM collection_member m WHERE m.collection_id = %s
                 AND m.reference_role = 'excluded' AND m.artwork_id IS NOT NULL
               UNION SELECT id FROM artwork WHERE business_id = %s
                 AND status IN ('quarantined', 'rejected')""",
            (ws, business),
        ).fetchall()
    }
    for a in assets_view(conn, brand):
        if len(out) >= limit:
            break
        v = a["official"] or (a["versions"][0] if a["versions"] else None)
        if a["role"] != "reference" or v is None or not v.get("asset_id"):
            continue
        ident = str(v["artwork_id"] or v["asset_id"])
        if ident in seen or ident in excluded or (skip is not None and ident == str(skip)):
            continue
        seen.add(ident)
        out.append(
            {
                "artwork_id": v["artwork_id"],
                "asset_id": v["asset_id"],
                "role": "style",
                "memory_role": "reference",
                "strength": 45,
                "title": a["name"],
                "note": a["notes"] or "",
            }
        )
    return out


def _ref_note(r: dict[str, Any]) -> str:
    """The Studio note of a brand-memory reference: its role, plus the person's own words
    about it (for example "use the reclining figure, not the background")."""
    label = MEMORY_ROLES.get(r["memory_role"], ASSET_ROLES.get(r["memory_role"], ""))
    said = " ".join(str(r.get("note") or "").split())
    return (f"brand memory: {label}" + (f"; {said}" if said else ""))[:300]


def sync_brand_refs(
    conn: psycopg.Connection,
    business: UUID,
    design: UUID,
    brand: UUID,
    skip: UUID | None,
    by: str,
) -> None:
    """Make a brand design's brand-memory references match the brand's current roles, so a
    piece excluded or removed since no longer reaches the model. Unchanged sets are left
    alone; the person's own references (not brand memory) are never touched."""
    from idea_factory.knowledge.studio_db import MAX_REFS

    # A piece chosen earlier that was since excluded, removed or held stops reaching the model.
    picks = chosen_ids(conn, design)
    if picks:
        live = live_pieces(conn, business, brand, picks)
        gone = [p for p in picks if p not in live]
        if gone:
            conn.execute(
                """UPDATE studio_reference SET active = false WHERE design_id = %s AND active
                     AND note LIKE %s AND artwork_id = ANY(%s::uuid[])""",
                (design, CHOSEN_NOTE + "%", gone),
            )
    own = conn.execute(
        """SELECT artwork_id, asset_id, note FROM studio_reference WHERE design_id = %s
             AND active AND note NOT LIKE 'brand memory:%%'""",
        (design,),
    ).fetchall()
    chosen = {str(r[0] or r[1]) for r in own if str(r[2] or "").startswith(CHOSEN_NOTE)}
    # The Studio sends at most MAX_REFS images, the person's own first: brand memory only
    # fills the seats they left, so a chosen source is never the one cut off.
    room = max(0, min(3, MAX_REFS - len(own)))
    want = studio_refs(conn, business, brand, skip=skip, exclude=chosen, limit=room)
    have = conn.execute(
        """SELECT artwork_id, asset_id, role, strength, note FROM studio_reference
           WHERE design_id = %s AND active AND note LIKE 'brand memory:%%'
           ORDER BY created_at, id""",
        (design,),
    ).fetchall()
    # The asset is part of the key (a plain uploaded reference has no artwork id, and a
    # replaced one must not keep sending the old image), and so is the person's note.
    key = [
        (str(r["artwork_id"]), str(r["asset_id"]), r["role"], int(r["strength"]), _ref_note(r))
        for r in want
    ]
    if sorted(key) == sorted((str(h[0]), str(h[1]), h[2], int(h[3]), h[4]) for h in have):
        return
    conn.execute(
        """UPDATE studio_reference SET active = false WHERE design_id = %s AND active
             AND note LIKE 'brand memory:%%'""",
        (design,),
    )
    for r in want:
        conn.execute(
            """INSERT INTO studio_reference (business_id, design_id, asset_id, artwork_id,
                   role, strength, note, created_by, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, clock_timestamp())""",
            (
                business,
                design,
                r["asset_id"],
                r["artwork_id"],
                r["role"],
                r["strength"],
                _ref_note(r),
                by,
            ),
        )


def live_pieces(
    conn: psycopg.Connection, business: UUID, brand: UUID, artwork_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Which of these artworks are live, non-excluded pieces of the brand right now, with
    their creative-memory role, strength and note (the whole membership, not a summary)."""
    ws = workspace_id(conn, business, brand)
    if ws is None or not artwork_ids:
        return {}
    rows = conn.execute(
        """SELECT m.artwork_id, m.reference_role, m.reference_strength, w.title,
                  w.master_asset_id, m.member_note
           FROM collection_member m JOIN artwork w ON w.id = m.artwork_id
           WHERE m.collection_id = %s AND m.state = 'member'
             AND m.reference_role <> 'excluded' AND w.business_id = %s
             AND w.status NOT IN ('quarantined', 'rejected')
             AND m.artwork_id = ANY(%s::uuid[])""",
        (ws, business, artwork_ids),
    ).fetchall()
    return {
        str(r[0]): {
            "artwork_id": r[0],
            "role": r[1],
            "strength": float(r[2]),
            "title": r[3],
            "asset_id": r[4],
            "note": str(r[5] or ""),
        }
        for r in rows
    }


def chosen_ids(conn: psycopg.Connection, design: UUID) -> list[str]:
    """The pieces chosen by hand for this design, in order."""
    return [
        str(r[0])
        for r in conn.execute(
            """SELECT artwork_id FROM studio_reference WHERE design_id = %s AND active
                 AND note LIKE %s AND artwork_id IS NOT NULL ORDER BY created_at, id""",
            (design, CHOSEN_NOTE + "%"),
        ).fetchall()
    ]


def choose_refs(
    conn: psycopg.Connection,
    business: UUID,
    design: UUID,
    brand: UUID,
    artwork_ids: list[UUID],
    by: str,
) -> list[dict[str, Any]]:
    """Use these brand pieces as this design's references (a brief naming its sources,
    such as "02 and 03 in 01's stone"). Each keeps its creative-memory purpose and
    strength; earlier picks for the design are replaced, brand memory fills the rest.
    Only the brand's own live, non-excluded pieces can be chosen."""
    by_id = live_pieces(conn, business, brand, [str(x) for x in artwork_ids])
    picked: list[dict[str, Any]] = []
    for a in dict.fromkeys(str(x) for x in artwork_ids):
        r = by_id.get(a)
        if r is None:
            raise BrandError(
                "a chosen reference is not one of this brand's pieces (or it is excluded)"
            )
        picked.append(r)
    conn.execute(
        """UPDATE studio_reference SET active = false WHERE design_id = %s AND active
             AND note LIKE %s""",
        (design, CHOSEN_NOTE + "%"),
    )
    out = []
    for r in picked:
        role = STUDIO_ROLE.get(r["role"], "style")
        label = MEMORY_ROLES.get(r["role"], "")
        said = " ".join(str(r.get("note") or "").split())
        note = (f"{CHOSEN_NOTE}: {label}" + (f"; {said}" if said else ""))[:300]
        strength = studio_strength(r["role"], r["strength"])
        conn.execute(
            """INSERT INTO studio_reference (business_id, design_id, asset_id, artwork_id,
                   role, strength, note, created_by, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, clock_timestamp())""",
            (business, design, r["asset_id"], r["artwork_id"], role, strength, note, by),
        )
        out.append({"title": r["title"], "role": role, "strength": strength})
    return out


def develop_controls(
    kind: str, explore: str, unlocked: set[str], palette_hex: list[str]
) -> dict[str, Any]:
    """Studio controls for a develop preset, with the brand locks applied."""
    if kind not in DEVELOP:
        raise BrandError(f"unknown kind {kind!r}")
    p = DEVELOP[kind]
    explore = " ".join(explore.split())[:400] or p["default"]
    if kind == "redo" and not explore:
        raise BrandError("say what to change")
    keep = [p["keep"]]
    if "palette" not in unlocked and palette_hex:
        keep.append("the brand palette " + ", ".join(palette_hex))
    c: dict[str, Any] = {
        "brand_unlock": sorted(unlocked),
        "keep": "; ".join(keep)[:600],
        "change": p["change"].format(explore=explore)[:600] if explore else "",
        "background": "keep",
    }
    if kind == "try_finish":
        c["texture"] = explore[:600]
    return c
