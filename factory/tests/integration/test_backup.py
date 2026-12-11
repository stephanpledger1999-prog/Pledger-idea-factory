"""Owned backup and restore check (ADR 0003, acceptance F-01): the restored copy matches
row for row and file for file, and the check notices damage instead of passing it."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import psycopg
import pytest
from PIL import Image

from idea_factory.knowledge.assets import AssetLineage, record_asset, store_file
from idea_factory.ops import backup as bk
from tests.integration.helpers import make_business, setup_env

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        shutil.which("pg_dump") is None or shutil.which("pg_restore") is None,
        reason="PostgreSQL client tools (pg_dump, pg_restore) are not installed",
    ),
]


def _seed(conn: psycopg.Connection, root: Path, tmp: Path) -> None:
    setup_env(conn)
    business = make_business(conn)
    for i, colour in enumerate([(200, 30, 30), (20, 20, 200)]):
        src = tmp / f"art{i}.png"
        Image.new("RGB", (64, 64), colour).save(src)
        stored = store_file(root, src)
        record_asset(
            conn,
            stored,
            AssetLineage(
                business_id=business, kind="concept", brief=f"art {i}", prompt="p",
                prompt_version="t", provider="test", license_terms="own", created_by="test",
            ),
        )  # fmt: skip
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by)
           VALUES ('development', 'backup.test', '{"kept": true}', 'test')
           ON CONFLICT DO NOTHING"""
    )


def test_backup_restores_row_for_row_and_file_for_file(
    db_url: str, conn: psycopg.Connection, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    scratch = f"if_restore_{uuid.uuid4().hex[:8]}"

    r = bk.backup(db_url, root, tmp_path / "b1")
    assert r.files == 2
    assert not r.missing_files
    assert r.rows > 0

    v = bk.verify(db_url, tmp_path / "b1", scratch=scratch)
    assert v.ok, v.as_dict()
    assert v.migrations_match
    assert v.files_checked == 2
    assert v.foreign_keys > 0
    assert v.tables_checked == r.tables
    assert v.rows_checked == r.rows
    with psycopg.connect(db_url, autocommit=True) as admin:
        gone = admin.execute(
            "SELECT count(*) FROM pg_database WHERE datname = %s", (scratch,)
        ).fetchone()
    assert gone == (0,), "the scratch database is dropped after the check"


def test_restore_check_notices_damage(
    db_url: str, conn: psycopg.Connection, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    folder = tmp_path / "b2"
    bk.backup(db_url, root, folder)

    # A damaged artwork file and a manifest that disagrees with the dump.
    manifest = json.loads((folder / bk.MANIFEST).read_text())
    first = folder / bk.ASSETS / manifest["files"][0]["path"]
    first.write_bytes(first.read_bytes() + b"x")
    manifest["tables"]["setting"]["rows"] += 1
    (folder / bk.MANIFEST).write_text(json.dumps(manifest))

    v = bk.verify(db_url, folder, scratch=f"if_restore_{uuid.uuid4().hex[:8]}")
    assert not v.ok
    assert any("changed since the backup" in p for p in v.file_problems)
    assert any(m.startswith("setting:") for m in v.table_mismatches)


def test_missing_asset_file_is_reported_not_hidden(
    db_url: str, conn: psycopg.Connection, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    path = conn.execute("SELECT storage_path FROM asset LIMIT 1").fetchone()
    assert path is not None
    (root / path[0]).unlink()

    r = bk.backup(db_url, root, tmp_path / "b3")
    assert r.missing_files == [path[0]]
    v = bk.verify(db_url, tmp_path / "b3", scratch=f"if_restore_{uuid.uuid4().hex[:8]}")
    assert not v.ok
    assert v.asset_rows_without_file == [path[0]]


def test_refuses_to_use_the_live_database_as_scratch(db_url: str, tmp_path: Path) -> None:
    folder = tmp_path / "b4"
    folder.mkdir()
    (folder / bk.MANIFEST).write_text(json.dumps({"format": bk.FORMAT}))
    live = db_url.rsplit("/", 1)[1]
    with pytest.raises(bk.BackupError):
        bk.verify(db_url, folder, scratch=live)


def test_manifest_paths_cannot_leave_the_backup(
    db_url: str, conn: psycopg.Connection, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    folder = tmp_path / "b5"
    bk.backup(db_url, root, folder)
    manifest = json.loads((folder / bk.MANIFEST).read_text())
    manifest["files"][0]["path"] = "../../outside.png"
    (folder / bk.MANIFEST).write_text(json.dumps(manifest))
    v = bk.verify(db_url, folder, scratch=f"if_restore_{uuid.uuid4().hex[:8]}")
    assert not v.ok
    assert any("leaves the backup folder" in p for p in v.file_problems)


def test_refuses_to_overwrite_an_existing_database(
    db_url: str, conn: psycopg.Connection, tmp_path: Path
) -> None:
    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    bk.backup(db_url, root, tmp_path / "b6")
    other = f"if_other_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(db_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{other}"')
    try:
        with pytest.raises(bk.BackupError, match="already exists"):
            bk.verify(db_url, tmp_path / "b6", scratch=other)
        with psycopg.connect(db_url, autocommit=True) as admin:
            still = admin.execute(
                "SELECT count(*) FROM pg_database WHERE datname = %s", (other,)
            ).fetchone()
        assert still == (1,)
        assert bk.verify(db_url, tmp_path / "b6", scratch=other, replace=True).ok
    finally:
        with psycopg.connect(db_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{other}"')


def test_backup_through_the_database_container(
    db_url: str, conn: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FACTORY_PG_DOCKER runs pg_dump/pg_restore inside the database container (the PC has
    no PostgreSQL client tools). A stand-in `docker` runs them here the same way: dump on
    stdout, restore from stdin, connecting as the URL's user."""
    from urllib.parse import urlsplit

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "docker"
    fake.write_text(
        "#!/bin/sh\n"
        '[ "$1" = exec ] || exit 2\n'
        "shift; shift\n"  # exec -i
        'if [ "$1" = -e ]; then shift; shift; fi\n'
        "shift\n"  # container
        'tool="$1"; shift\n'
        'pg16="/usr/lib/postgresql/16/bin/$tool"\n'
        'if [ -x "$pg16" ]; then tool="$pg16"; fi\n'
        'exec "$tool" "$@"\n'
    )
    fake.chmod(0o755)
    parts = urlsplit(db_url)
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("PGHOST", parts.hostname or "127.0.0.1")
    monkeypatch.setenv("PGPORT", str(parts.port or 5432))
    monkeypatch.setenv(bk.DOCKER_ENV, "idea-factory-db")

    root = tmp_path / "assets"
    _seed(conn, root, tmp_path)
    r = bk.backup(db_url, root, tmp_path / "b7")
    assert r.files == 2
    v = bk.verify(db_url, tmp_path / "b7", scratch=f"if_restore_{uuid.uuid4().hex[:8]}")
    assert v.ok, v.as_dict()
