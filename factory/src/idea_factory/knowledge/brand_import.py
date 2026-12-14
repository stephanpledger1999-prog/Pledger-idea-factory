"""Import a brand's own design folder (ADR 0037): a `references.json` manifest plus images.

Repeatable: every file is checked (inside the folder, a PNG/JPEG/WebP that decodes, under the
size limit, and with the SHA-256 the manifest states), stored unchanged in the content-
addressed asset store, and recorded once per business (same bytes → same artwork). A second
import adds nothing new and never changes what a person has edited since: memory roles,
asset names and official versions set by hand stay as they are.

The manifest is a list of entries::

    {"path": "references/06-wordmark.png", "original": "Gothic Emblem.png",
     "role": "wordmark", "sha256": "46ea…"}

Each entry's free-text `role` becomes a target: a brand asset role, a creative-memory role,
or both, from keywords or from an explicit map (``wordmark=asset:primary_logo``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg

from idea_factory.knowledge import brand_studio as bs
from idea_factory.knowledge import projects as pj

MAX_BYTES = 25_000_000
FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
MIN_SIDE = 64


class ImportError_(ValueError):
    """The folder or one of its files cannot be imported; nothing is recorded."""


@dataclass(frozen=True)
class Target:
    asset_role: str | None = None
    memory_role: str | None = "supporting"
    preserve: str = ""
    skip: bool = False  # checked but not imported (a person said not to use it)


# Keyword → target, first match wins (exclusions first, so "avoid texture" is never used as
# a texture). Explicit maps override these.
KEYWORDS: list[tuple[tuple[str, ...], Target]] = [
    (("avoid", "exclude"), Target(None, "excluded")),
    (("wordmark", "logo"), Target("primary_logo", None, "the lettering, spelling and emblem")),
    (("monogram", "crown"), Target("monogram", None, "the monogram and crown")),
    (("garment", "mockup", "layout", "tee"), Target("reference", "composition")),
    (("palette", "colour", "color"), Target(None, "color")),
    (("texture", "stone", "strain", "finish"), Target(None, "style")),
    (("pose", "rise", "stance"), Target(None, "composition")),
    (("type", "lettering", "font"), Target(None, "typography")),
    (("hero", "character", "figure"), Target(None, "character")),
]


def parse_map(items: list[str]) -> dict[str, Target]:
    """``role=asset:primary_logo,memory:primary,preserve:the lettering`` → Target, or
    ``role=skip`` for a file that must not be used."""
    out: dict[str, Target] = {}
    for item in items:
        role, _, spec = item.partition("=")
        if spec.strip() == "skip":
            out[role.strip().lower()] = Target(None, None, skip=True)
            continue
        if not role or not spec:
            raise ImportError_(f"map {item!r}: use role=asset:<role>,memory:<role>")
        asset: str | None = None
        memory: str | None = None
        preserve = ""
        for part in spec.split(","):
            k, _, v = part.partition(":")
            k, v = k.strip(), v.strip()
            if k == "asset":
                if v not in bs.ASSET_ROLES:
                    raise ImportError_(f"map {item!r}: unknown asset role {v!r}")
                asset = v
            elif k == "memory":
                if v not in bs.MEMORY_ROLES:
                    raise ImportError_(f"map {item!r}: unknown memory role {v!r}")
                memory = v
            elif k == "preserve":
                preserve = v
            else:
                raise ImportError_(f"map {item!r}: unknown key {k!r}")
        out[role.strip().lower()] = Target(asset, memory, preserve)
    return out


def target_for(role: str, explicit: dict[str, Target]) -> Target:
    key = role.strip().lower()
    if key in explicit:
        return explicit[key]
    for words, t in KEYWORDS:
        if any(w in key for w in words):
            return t
    return Target()


@dataclass
class Checked:
    path: Path
    rel: str
    title: str
    role: str
    sha256: str
    fmt: str
    size: tuple[int, int]
    target: Target
    note: str = ""


@dataclass
class Report:
    brand_id: UUID
    workspace_id: UUID
    files: list[dict[str, Any]] = field(default_factory=list)

    @property
    def new_artworks(self) -> int:
        return sum(1 for f in self.files if f.get("artwork_new"))


def check_folder(folder: Path, explicit: dict[str, Target] | None = None) -> list[Checked]:
    """Validate the whole folder before anything is recorded."""
    from PIL import Image, UnidentifiedImageError

    root = folder.resolve()
    manifest = root / "references.json"
    if not manifest.is_file():
        raise ImportError_(f"{root} has no references.json")
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ImportError_(f"references.json is not valid JSON: {exc}") from exc
    if not isinstance(entries, list) or not entries:
        raise ImportError_("references.json must be a non-empty list")
    out: list[Checked] = []
    seen: set[str] = set()
    for i, e in enumerate(entries, start=1):
        if not isinstance(e, dict) or not isinstance(e.get("path"), str):
            raise ImportError_(f"entry {i}: needs a path")
        rel = e["path"]
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or p.is_symlink() or not p.is_file():
            raise ImportError_(f"{rel}: not a file inside the folder")
        if rel in seen:
            raise ImportError_(f"{rel}: listed twice")
        seen.add(rel)
        raw = p.read_bytes()
        if len(raw) > MAX_BYTES:
            raise ImportError_(f"{rel}: larger than 25 MB")
        digest = hashlib.sha256(raw).hexdigest()
        want = str(e.get("sha256") or "").lower()
        if want and want != digest:
            raise ImportError_(f"{rel}: SHA-256 is {digest}, the manifest says {want}")
        try:
            with Image.open(p) as im:
                fmt, size = im.format or "", im.size
                im.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise ImportError_(f"{rel}: not a readable image") from exc
        if fmt not in FORMATS:
            raise ImportError_(f"{rel}: {fmt or 'unknown'} is not PNG, JPEG or WebP")
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ImportError_(f"{rel}: the file name does not end in an image extension")
        if min(size) < MIN_SIDE:
            raise ImportError_(f"{rel}: smaller than {MIN_SIDE} px")
        role = str(e.get("role") or "").strip()[:60]
        original = str(e.get("original") or p.name)
        out.append(
            Checked(
                path=p,
                rel=rel,
                title=Path(original).stem[:120] or p.stem,
                role=role,
                sha256=digest,
                fmt=fmt,
                size=size,
                target=target_for(role, explicit or {}),
                note=str(e.get("note") or "")[:500],
            )
        )
    return out


def import_folder(
    conn: psycopg.Connection,
    business: UUID,
    asset_root: Path,
    brand: UUID,
    folder: Path,
    *,
    by: str,
    owned: bool,
    explicit: dict[str, Target] | None = None,
) -> Report:
    """Check, then record everything in one transaction."""
    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
    from idea_factory.knowledge.assets import store_file

    files = check_folder(folder, explicit)
    with conn.transaction():
        row = conn.execute(
            "SELECT status FROM brand WHERE id = %s AND business_id = %s", (brand, business)
        ).fetchone()
        if row is None or row[0] in ("trashed", "deleted"):
            raise ImportError_("no such brand (or it is in the trash)")
        ws = bs.ensure_workspace(conn, business, brand, by)
        report = Report(brand_id=brand, workspace_id=ws)
        for f in files:
            if f.target.skip:
                report.files.append(
                    {"path": f.rel, "role": f.role, "sha256": f.sha256, "skipped": True}
                )
                continue
            known = conn.execute(
                """SELECT w.id FROM artwork w JOIN asset a ON a.id = w.master_asset_id
                   WHERE a.sha256 = %s AND w.business_id = %s
                   ORDER BY w.created_at LIMIT 1""",
                (f.sha256, business),
            ).fetchone()
            if known is not None:
                art: UUID = known[0]
                new = False
            else:
                stored = store_file(asset_root, f.path)
                if stored.sha256 != f.sha256:  # the store must keep the bytes exactly
                    raise ImportError_(f"{f.rel}: stored copy differs from the original")
                art = record_artwork(
                    conn,
                    asset_root,
                    stored,
                    ArtworkInput(
                        business_id=business,
                        title=f.title,
                        description=f"Imported by {by} from {f.rel} (role: {f.role or 'none'})",
                        mode="imported",
                        style="as imported",
                        subject=f.title,
                        prompt="",
                        brief={
                            "imported": {
                                "path": f.rel,
                                "role": f.role,
                                "sha256": f.sha256,
                                "by": by,
                                "owned": owned,
                            },
                            "prompt_version": "brand-import-v1",
                        },
                        provider=pj.UPLOAD_PROVIDER,
                        ip_basis="original" if owned else "reference_inspired",
                        ip_references=[]
                        if owned
                        else [{"work": f.title, "owner": "unknown", "elements": "imported"}],
                        brand_id=brand,
                        created_by=by,
                        license_terms=(
                            f"Imported by {by}, who stated they own it."
                            if owned
                            else f"Imported by {by}; ownership not stated, needs a rights review."
                        ),
                    ),
                )
                new = True
            entry: dict[str, Any] = {
                "path": f.rel,
                "role": f.role,
                "sha256": f.sha256,
                "artwork_id": str(art),
                "artwork_new": new,
                "size": list(f.size),
                "asset": None,
                "memory_role": None,
            }
            t = f.target
            if t.memory_role:
                r = pj.add_members(
                    conn, business, ws, [("artwork", art)], by=by, role=t.memory_role
                )
                entry["memory_role"] = t.memory_role if r.get("added") else "unchanged"
                if f.note:
                    # The manifest's note goes with the reference to Studio; a note a person
                    # wrote since is never replaced.
                    conn.execute(
                        """UPDATE collection_member SET member_note = %s
                           WHERE collection_id = %s AND artwork_id = %s AND member_note = ''""",
                        (f.note[:500], ws, art),
                    )
            if t.asset_role:
                entry["asset"] = _asset(conn, business, brand, f, art, t, by)
            report.files.append(entry)
        return report


def _asset(
    conn: psycopg.Connection,
    business: UUID,
    brand: UUID,
    f: Checked,
    art: UUID,
    t: Target,
    by: str,
) -> dict[str, Any]:
    """A brand asset for the file, once per asset role: an existing asset of this role with
    this artwork is reused (the same image may serve as two different assets)."""
    assert t.asset_role is not None  # noqa: S101
    had = conn.execute(
        """SELECT a.id, v.version FROM brand_asset a
           JOIN brand_asset_version v ON v.brand_asset_id = a.id
           WHERE a.brand_id = %s AND a.state = 'active' AND v.artwork_id = %s
             AND a.role = %s
           ORDER BY v.version LIMIT 1""",
        (brand, art, t.asset_role),
    ).fetchone()
    if had is not None:
        return {"id": str(had[0]), "role": t.asset_role, "version": had[1], "new": False}
    aid = bs.create_asset(
        conn,
        business,
        brand,
        role=t.asset_role,
        name=f.title,
        by=by,
        notes=f"Imported from {f.rel}" + (f". {f.note}" if f.note else ""),
        preserve=t.preserve,
    )
    v = bs.add_asset_version(
        conn, business, aid, by=by, source="imported", artwork_id=art, note=f"sha256 {f.sha256}"
    )
    return {"id": str(aid), "role": t.asset_role, "version": v, "new": True}
