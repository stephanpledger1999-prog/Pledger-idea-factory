"""Owned backup and a measured restore check (ADR 0003, acceptance F-01).

`backup` writes one self-contained folder:

- `database.dump`: `pg_dump --format=custom` of the whole factory database;
- `assets/`: a copy of every file the `asset` table points at (artwork masters, thumbnails,
  product files), at the same relative path;
- `manifest.json`: when, from which database, the applied migrations, and for every table
  its row count and a content digest (md5 over the rows in a fixed order), plus the size
  and sha256 of every copied file.

`verify` restores the dump into a new, empty database on the same server, then compares
the restored copy with the manifest: same migrations, same row count and the same content
digest in every table (so memberships, lineage, settings, notification history and read
state are compared row for row, not sampled), every foreign key present and validated,
and every asset row's file present in the backup with the sha256 the row records. It
returns the measured results and drops the scratch database unless asked to keep it.

Nothing here leaves the computer: where the backup folder lives (for example a synced
folder) is the person's choice. Storage in a separate account is still an open item
(dependency A-08).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

import psycopg
from psycopg import sql

MANIFEST = "manifest.json"
DUMP = "database.dump"
ASSETS = "assets"
FORMAT = "idea-factory-backup/1"


class BackupError(RuntimeError):
    """The backup or the check could not be done."""


def _tool(name: str, server_major: int | None = None) -> str:
    """pg_dump/pg_restore from FACTORY_PG_BIN (a PostgreSQL bin folder), else the copy
    installed for the server's major version, else PATH.

    A newer client writes settings an older server rejects (pg_dump 17 emits
    `transaction_timeout`, unknown to PostgreSQL 16), so the server's own version wins."""
    folders = [os.environ.get("FACTORY_PG_BIN", "")]
    if server_major:
        folders += [
            f"/usr/lib/postgresql/{server_major}/bin",
            f"C:/Program Files/PostgreSQL/{server_major}/bin",
        ]
    for folder in filter(None, folders):
        for candidate in (Path(folder) / name, Path(folder) / f"{name}.exe"):
            if candidate.exists():
                return str(candidate)
    found = shutil.which(name)
    if not found:
        raise BackupError(
            f"{name} not found: install the PostgreSQL client tools or set FACTORY_PG_BIN "
            "to PostgreSQL's bin folder"
        )
    return found


def _server_major(conn: psycopg.Connection) -> int:
    return conn.info.server_version // 10000


def _check_version(tool: str, server_major: int) -> None:
    out = subprocess.run(  # noqa: S603  # fixed argument list, no shell
        [tool, "--version"], capture_output=True, text=True
    ).stdout
    digits = "".join(ch if ch.isdigit() or ch == "." else " " for ch in out).split()
    major = int(digits[0].split(".")[0]) if digits else 0
    if major != server_major:
        raise BackupError(
            f"{tool} is PostgreSQL {major}, the server is {server_major}: set FACTORY_PG_BIN "
            f"to the PostgreSQL {server_major} bin folder"
        )


DOCKER_ENV = "FACTORY_PG_DOCKER"


def _docker() -> str | None:
    """FACTORY_PG_DOCKER names the container that runs PostgreSQL (for example
    `idea-factory-db`). Its own pg_dump/pg_restore are used, so the tools always match the
    server and nothing has to be installed on the computer."""
    name = os.environ.get(DOCKER_ENV, "").strip()
    if not name:
        return None
    if not name.replace("-", "").replace("_", "").replace(".", "").isalnum():
        raise BackupError(f"{DOCKER_ENV} must be a container name")
    if not shutil.which("docker"):
        raise BackupError(f"{DOCKER_ENV} is set but docker is not on PATH")
    return name


def _password(url: str) -> str | None:
    """The URL's password, percent-decoded (`p%40ss` is the password `p@ss`)."""
    password = urlsplit(url).password
    return unquote(password) if password else None


def _dbname(url: str) -> str:
    return unquote(urlsplit(url).path.lstrip("/"))


def _in_container(container: str, url: str, tool: str) -> list[str]:
    """`docker exec` of `tool` inside the container, connecting over its local socket
    as the URL's user (password passed through the environment, never the command line)."""
    user = urlsplit(url).username
    cmd = ["docker", "exec", "-i"]
    if _password(url):
        cmd += ["-e", "PGPASSWORD"]
    return [*cmd, container, tool, "--username", unquote(user) if user else "postgres"]


def _pg_env(url: str) -> dict[str, str]:
    env = dict(os.environ)
    password = _password(url)
    if password:
        env["PGPASSWORD"] = password
    return env


def _dump(url: str, snapshot: str, dest: Path, server_major: int) -> None:
    done: subprocess.CompletedProcess[Any]
    container = _docker()
    if container:
        db = _dbname(url)
        with dest.open("wb") as f:
            done = subprocess.run(  # noqa: S603  # fixed argument list, no shell
                [*_in_container(container, url, "pg_dump"), "--format=custom",
                 f"--snapshot={snapshot}", "--dbname", db],
                stdout=f, stderr=subprocess.PIPE, env=_pg_env(url),
            )  # fmt: skip
        err = done.stderr.decode(errors="replace")
    else:
        pg_dump = _tool("pg_dump", server_major)
        _check_version(pg_dump, server_major)
        done = subprocess.run(  # noqa: S603  # fixed argument list, no shell
            [pg_dump, "--format=custom", f"--snapshot={snapshot}",
             "--file", str(dest), "--dbname", url],
            capture_output=True, text=True,
        )  # fmt: skip
        err = done.stderr
    if done.returncode != 0:
        raise BackupError(f"pg_dump failed: {err.strip()[:500]}")


def _restore(target: str, dump: Path, server_major: int) -> None:
    done: subprocess.CompletedProcess[Any]
    container = _docker()
    if container:
        db = _dbname(target)
        with dump.open("rb") as f:
            done = subprocess.run(  # noqa: S603  # fixed argument list, no shell
                [*_in_container(container, target, "pg_restore"), "--exit-on-error",
                 "--dbname", db],
                stdin=f, capture_output=True, env=_pg_env(target),
            )  # fmt: skip
        err = done.stderr.decode(errors="replace")
    else:
        pg_restore = _tool("pg_restore", server_major)
        _check_version(pg_restore, server_major)
        done = subprocess.run(  # noqa: S603  # fixed argument list, no shell
            [pg_restore, "--exit-on-error", "--dbname", target, str(dump)],
            capture_output=True, text=True,
        )  # fmt: skip
        err = done.stderr
    if done.returncode != 0:
        raise BackupError(f"pg_restore failed: {err.strip()[:500]}")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _inside(base: Path, rel: str) -> Path | None:
    """`base/rel` if it stays inside `base`, else None. Paths come from the database or a
    manifest file, so `..` or an absolute path must never reach outside the folder."""
    root = base.resolve()
    candidate = (root / rel).resolve()
    return candidate if candidate.is_relative_to(root) and candidate != root else None


def _tables(conn: psycopg.Connection) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
               ORDER BY c.relname"""
        ).fetchall()
    ]


def table_digests(conn: psycopg.Connection) -> dict[str, dict[str, Any]]:
    """Row count and an order-independent content digest for every public table.

    Read as the connecting role; run it as the database owner so row level security
    does not hide rows (the owner bypasses RLS on tables it owns unless forced)."""
    out: dict[str, dict[str, Any]] = {}
    for name in _tables(conn):
        row = conn.execute(
            sql.SQL(
                "SELECT count(*), md5(coalesce(string_agg(t::text, E'\\n' ORDER BY t::text), ''))"
                " FROM {} t"
            ).format(sql.Identifier(name))
        ).fetchone()
        if row is None:
            raise BackupError(f"could not read {name}")
        out[name] = {"rows": int(row[0]), "digest": row[1]}
    return out


def _migrations(conn: psycopg.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM schema_migration ORDER BY name")]


def _redact(url: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    user = f"{parts.username}@" if parts.username else ""
    return urlunsplit((parts.scheme, user + host, parts.path, "", ""))


@dataclass
class BackupResult:
    folder: Path
    tables: int
    rows: int
    files: int
    file_bytes: int
    dump_bytes: int
    missing_files: list[str] = field(default_factory=list)
    seconds: float = 0.0


def backup(url: str, asset_root: Path, out: Path) -> BackupResult:
    """Dump the database and copy every referenced asset file into `out` (must be new)."""
    started = time.monotonic()
    if out.exists() and any(out.iterdir()):
        raise BackupError(f"{out} is not empty; give a new folder")
    out.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(url, autocommit=True) as conn, conn.transaction():
        # pg_dump reads the same exported snapshot as the digests below, so work that
        # commits during the backup can't make the manifest and the dump disagree.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if not _docker():  # fail before any work when the tools are missing
            _check_version(_tool("pg_dump", _server_major(conn)), _server_major(conn))
        snap = conn.execute("SELECT pg_export_snapshot()").fetchone()
        if snap is None:
            raise BackupError("could not export a snapshot")
        digests = table_digests(conn)
        migrations = _migrations(conn)
        assets = conn.execute(
            "SELECT storage_path, sha256, bytes FROM asset ORDER BY storage_path"
        ).fetchall()
        _dump(url, snap[0], out / DUMP, _server_major(conn))
    files: list[dict[str, Any]] = []
    missing: list[str] = []
    seen: set[str] = set()
    for storage_path, digest, size in assets:
        if storage_path in seen:
            continue
        seen.add(storage_path)
        src = _inside(asset_root, storage_path)
        dest = _inside(out / ASSETS, storage_path)
        if src is None or dest is None or not src.is_file():
            missing.append(storage_path)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        files.append(
            {
                "path": storage_path,
                "bytes": dest.stat().st_size,
                "sha256": _sha256(dest),
                "recorded_sha256": digest,
                "recorded_bytes": size,
            }
        )
    manifest = {
        "format": FORMAT,
        "created_at": datetime.now(UTC).isoformat(),
        "database": _redact(url),
        "asset_root": str(asset_root),
        "migrations": migrations,
        "tables": digests,
        "files": files,
        "missing_files": missing,
    }
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return BackupResult(
        folder=out,
        tables=len(digests),
        rows=sum(t["rows"] for t in digests.values()),
        files=len(files),
        file_bytes=sum(f["bytes"] for f in files),
        dump_bytes=(out / DUMP).stat().st_size,
        missing_files=missing,
        seconds=round(time.monotonic() - started, 2),
    )


@dataclass
class VerifyResult:
    restored_into: str
    tables_checked: int = 0
    rows_checked: int = 0
    table_mismatches: list[str] = field(default_factory=list)
    migrations_match: bool = False
    foreign_keys: int = 0
    foreign_keys_not_validated: list[str] = field(default_factory=list)
    files_checked: int = 0
    file_problems: list[str] = field(default_factory=list)
    asset_rows_without_file: list[str] = field(default_factory=list)
    restore_seconds: float = 0.0
    kept: bool = False

    @property
    def ok(self) -> bool:
        return (
            self.migrations_match
            and not self.table_mismatches
            and not self.foreign_keys_not_validated
            and not self.file_problems
            and not self.asset_rows_without_file
        )

    def as_dict(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["ok"] = self.ok
        return d


def _with_db(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/" + name, parts.query, parts.fragment))


def verify(
    url: str,
    folder: Path,
    *,
    scratch: str = "idea_factory_restore_check",
    keep: bool = False,
    replace: bool = False,
) -> VerifyResult:
    """Restore `folder` into a new database `scratch` and compare it with the manifest.
    Refuses when `scratch` already exists, unless `replace` (it would be dropped)."""
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise BackupError(f"{folder} is not an Idea Factory backup")
    if not scratch.replace("_", "").isalnum():
        raise BackupError("the scratch database name may use letters, digits and _ only")
    source_db = _dbname(url)
    if scratch == source_db:
        raise BackupError("the scratch database must not be the live database")
    target = _with_db(url, scratch)
    result = VerifyResult(restored_into=scratch, kept=keep)
    with psycopg.connect(url, autocommit=True) as admin:
        major = _server_major(admin)
        if not _docker():
            _check_version(_tool("pg_restore", major), major)
        exists = admin.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (scratch,)
        ).fetchone()
        if exists and not replace:
            raise BackupError(
                f"database {scratch} already exists; choose another --scratch name, or "
                "--replace to drop it (only if it is a previous restore check)"
            )
        if exists:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(scratch)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(scratch)))
    try:
        started = time.monotonic()
        _restore(target, folder / DUMP, major)
        result.restore_seconds = round(time.monotonic() - started, 2)
        with psycopg.connect(target, autocommit=True) as conn:
            result.migrations_match = _migrations(conn) == manifest["migrations"]
            restored = table_digests(conn)
            for name, expected in manifest["tables"].items():
                got = restored.get(name)
                result.tables_checked += 1
                result.rows_checked += expected["rows"]
                if got != expected:
                    result.table_mismatches.append(
                        f"{name}: expected {expected['rows']} rows, restored "
                        f"{got['rows'] if got else 'no table'}"
                        + (
                            " (same count, different content)"
                            if got and got["rows"] == expected["rows"]
                            else ""
                        )
                    )
            for extra in sorted(set(restored) - set(manifest["tables"])):
                result.table_mismatches.append(f"{extra}: not in the backup manifest")
            fks = conn.execute(
                """SELECT conrelid::regclass::text || '.' || conname, convalidated
                   FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace
                   WHERE c.contype = 'f' AND n.nspname = 'public'"""
            ).fetchall()
            result.foreign_keys = len(fks)
            result.foreign_keys_not_validated = [name for name, valid in fks if not valid]
            rows = conn.execute("SELECT storage_path, sha256 FROM asset").fetchall()
        recorded = {f["path"]: f for f in manifest["files"]}
        for storage_path, digest in rows:
            entry = recorded.get(storage_path)
            if entry is None or entry["recorded_sha256"] != digest:
                result.asset_rows_without_file.append(storage_path)
        for entry in manifest["files"]:
            path = _inside(folder / ASSETS, str(entry["path"]))
            result.files_checked += 1
            if path is None:
                result.file_problems.append(f"{entry['path']}: path leaves the backup folder")
            elif not path.is_file():
                result.file_problems.append(f"{entry['path']}: missing from the backup")
            elif _sha256(path) != entry["sha256"]:
                result.file_problems.append(f"{entry['path']}: changed since the backup")
            elif entry["sha256"] != entry["recorded_sha256"]:
                result.file_problems.append(
                    f"{entry['path']}: file differs from the hash the database records"
                )
    finally:
        if not keep:
            with psycopg.connect(url, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(scratch)))
    return result
