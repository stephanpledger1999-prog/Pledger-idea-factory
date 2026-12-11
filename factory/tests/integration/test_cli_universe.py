"""Persistent original universes: cast with reference sheets reused by later art (ADR 0018)."""

from __future__ import annotations

import json

import psycopg
import pytest

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_universe_cast_sheets_and_consistent_art(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "create-universe", "--by", "Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        uni = c.execute("SELECT id, name FROM universe").fetchall()
        assert [u[1] for u in uni] == ["The Glowtide Coast"]
        cast = c.execute(
            """SELECT c.name, a.kind FROM character c JOIN asset a
               ON a.id = c.reference_asset_id ORDER BY c.name"""
        ).fetchall()
        # The duplicate name the model repeated is dropped, not stored twice.
        assert cast == [("Mara Venn", "character_sheet"), ("Oren Salt", "character_sheet")]
    sheets = json.loads(record.read_text())
    assert len(sheets) == 2
    assert all("Character reference sheet" in s["stdin"] for s in sheets)

    uid = str(uni[0][0])
    # A universe cap counts new universes; it must not block art inside an existing one.
    cap = ("set-mode", "universe", "--daily-limit", "1", "--by", "Stephan")
    assert _cli(db_url, fake_cli, *cap).returncode == 0
    art = _cli(
        db_url, fake_cli, "make-art", "--mode", "speculative", "--count", "2", "--universe", uid
    )
    assert art.returncode == 0, art.stdout + art.stderr
    calls = json.loads(record.read_text())[2:]
    # The piece that shows Mara gets her sheet as a reference image; the other gets none.
    # (Quality reviews also attach the finished image; only renders count here.)
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    with_refs = [c for c in renders if "-i" in c["argv"]]
    assert len(with_refs) == 1
    assert "character reference sheets" in with_refs[0]["stdin"]
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            """SELECT w.universe_id::text, w.ip_basis,
                      (SELECT array_agg(ch.name) FROM artwork_character ac
                       JOIN character ch ON ch.id = ac.character_id
                       WHERE ac.artwork_id = w.id)
               FROM artwork w ORDER BY w.title"""
        ).fetchall()
    assert [(r[0], r[1]) for r in rows] == [(uid, "original")] * 2
    assert sorted(str(r[2]) for r in rows) == ["None", "['Mara Venn']"]
    shown = _cli(db_url, fake_cli, "universes", uid).stdout
    assert "Mara Venn (lighthouse keeper)" in shown
    assert shown.count("art: ") == 2


def test_universe_without_sheets_is_not_done(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    from idea_factory.cli import EXIT_INCOMPLETE

    _ready(db_url, fake_cli)
    _codex(fake_cli, "noimage")
    out = _cli(db_url, fake_cli, "create-universe", "--by", "Stephan")
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    assert '"status": "no_images"' in out.stdout
