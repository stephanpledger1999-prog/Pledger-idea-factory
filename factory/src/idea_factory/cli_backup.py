"""Command line for owned backups (ADR 0003, acceptance F-01): `backup` and
`restore-check`. Both run locally with the PostgreSQL client tools."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from idea_factory.cli import EXIT_INCOMPLETE, _asset_root, _conn
from idea_factory.ops import backup as bk


def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    return url


def cmd_backup(args: argparse.Namespace) -> None:
    with _conn() as conn:
        root = _asset_root(conn, args.assets)
    out = Path(args.out) / datetime.now(UTC).strftime("factory-backup-%Y%m%d-%H%M%SZ")
    try:
        r = bk.backup(_url(), root, out)
    except bk.BackupError as e:
        print(f"Backup failed: {e}")
        sys.exit(EXIT_INCOMPLETE)
    print(f"Backup written to {r.folder}")
    print(f"  {r.tables} tables, {r.rows} rows, dump {r.dump_bytes:,} bytes")
    print(f"  {r.files} asset files, {r.file_bytes:,} bytes, in {r.seconds} s")
    if r.missing_files:
        print(f"  {len(r.missing_files)} files the database points at were NOT found:")
        for p in r.missing_files[:20]:
            print(f"    {p}")
    if args.check:
        _check(r.folder, args.scratch, keep=False)


def _check(folder: Path, scratch: str, *, keep: bool, replace: bool = False) -> None:
    try:
        r = bk.verify(_url(), folder, scratch=scratch, keep=keep, replace=replace)
    except bk.BackupError as e:
        print(f"Restore check failed: {e}")
        sys.exit(EXIT_INCOMPLETE)
    print(json.dumps(r.as_dict(), indent=2))
    print("Restore check PASSED." if r.ok else "Restore check FAILED.")
    if not r.ok:
        sys.exit(EXIT_INCOMPLETE)


def cmd_restore_check(args: argparse.Namespace) -> None:
    _check(Path(args.folder), args.scratch, keep=args.keep, replace=args.replace)


def add_commands(sub: Any) -> None:
    s = sub.add_parser("backup", help="dump the database and copy every asset file")
    s.add_argument("--out", required=True, help="folder that receives the dated backup")
    s.add_argument("--assets", help="asset root (default: the shared setting)")
    s.add_argument("--check", action="store_true", help="restore-check it straight away")
    s.add_argument("--scratch", default="idea_factory_restore_check")
    s.set_defaults(func=cmd_backup)
    s = sub.add_parser(
        "restore-check", help="restore a backup into a scratch database and compare it"
    )
    s.add_argument("folder")
    s.add_argument("--scratch", default="idea_factory_restore_check")
    s.add_argument("--keep", action="store_true", help="keep the scratch database")
    s.add_argument("--replace", action="store_true", help="drop an existing scratch database first")
    s.set_defaults(func=cmd_restore_check)
