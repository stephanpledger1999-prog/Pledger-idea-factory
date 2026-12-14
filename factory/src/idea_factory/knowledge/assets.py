"""Content-addressed asset store and asset records with lineage (V-07).

Files are copied into `<root>/<sha256[:2]>/<sha256><suffix>`; the same bytes are stored once.
The root is a plain folder, so assets stay portable and can be backed up with any tool.
"""

from __future__ import annotations

import hashlib
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


@dataclass(frozen=True)
class StoredFile:
    sha256: str
    relpath: str
    bytes: int
    mime: str
    width: int | None
    height: int | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "sha256": self.sha256,
            "relpath": self.relpath,
            "bytes": self.bytes,
            "mime": self.mime,
            "width": self.width,
            "height": self.height,
        }


def _png_size(head: bytes) -> tuple[int, int] | None:
    if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        w, h = struct.unpack(">II", head[16:24])
        return int(w), int(h)
    return None


def _decoded_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a JPEG or WebP (read from its header; the file is unchanged)."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception:  # noqa: BLE001 - an unreadable size is recorded as unknown
        return None


def store_file(root: Path, source: Path) -> StoredFile:
    suffix = source.suffix.lower()
    if suffix not in MIME:
        raise ValueError(f"unsupported image type {suffix!r}")
    digest = hashlib.sha256()
    with source.open("rb") as f:
        head = f.read(64)
        digest.update(head)
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    sha = digest.hexdigest()
    rel = f"{sha[:2]}/{sha}{suffix}"
    target = root / rel
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        shutil.copyfile(source, tmp)
        tmp.replace(target)
    size = _png_size(head) or _decoded_size(target)
    return StoredFile(
        sha,
        rel,
        target.stat().st_size,
        MIME[suffix],
        size[0] if size else None,
        size[1] if size else None,
    )


@dataclass(frozen=True)
class AssetLineage:
    business_id: UUID
    kind: str
    brief: str
    prompt: str
    prompt_version: str
    provider: str
    license_terms: str
    created_by: str
    idea_id: UUID | None = None
    brand_id: UUID | None = None
    parent_id: UUID | None = None
    model: str | None = None
    operation_id: UUID | None = None
    provider_ref: str | None = None


def record_asset(conn: psycopg.Connection, f: StoredFile, lin: AssetLineage) -> UUID:
    """Insert the asset row; repeat calls for the same operation and file return the same id."""
    row = conn.execute(
        """INSERT INTO asset (business_id, idea_id, brand_id, parent_id, kind, sha256,
               storage_path, mime, bytes, width, height, brief, prompt, prompt_version,
               provider, model, operation_id, provider_ref, license_terms, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s)
           ON CONFLICT (operation_id, sha256) DO NOTHING RETURNING id""",
        (
            lin.business_id,
            lin.idea_id,
            lin.brand_id,
            lin.parent_id,
            lin.kind,
            f.sha256,
            f.relpath,
            f.mime,
            f.bytes,
            f.width,
            f.height,
            lin.brief,
            lin.prompt,
            lin.prompt_version,
            lin.provider,
            lin.model,
            lin.operation_id,
            lin.provider_ref,
            lin.license_terms,
            lin.created_by,
        ),
    ).fetchone()
    if row is not None:
        return row[0]  # type: ignore[no-any-return]
    existing = conn.execute(
        "SELECT id FROM asset WHERE operation_id = %s AND sha256 = %s",
        (lin.operation_id, f.sha256),
    ).fetchone()
    if existing is None:
        raise RuntimeError("asset insert conflicted but no row found")
    return existing[0]  # type: ignore[no-any-return]


def asset_path(conn: psycopg.Connection, root: Path, asset_id: UUID) -> Path:
    row = conn.execute("SELECT storage_path FROM asset WHERE id = %s", (asset_id,)).fetchone()
    if row is None:
        raise ValueError(f"no asset {asset_id}")
    return root / str(row[0])
