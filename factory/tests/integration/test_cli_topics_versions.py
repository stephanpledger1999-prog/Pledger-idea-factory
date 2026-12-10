"""Topic discovery for gym art and colour versions of artwork (ADR 0019)."""

from __future__ import annotations

import json

import psycopg
import pytest

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_topics_are_discovered_picked_and_marked_used(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "discover-topics", "--count", "6")
    assert out.returncode == 0, out.stdout + out.stderr
    # 4 stored; fan art without an owner and a repeated name are refused.
    assert '"stored": 4' in out.stdout
    assert '"repeats": 2' in out.stdout
    again = _cli(db_url, fake_cli, "discover-topics", "--count", "6")
    assert '"stored": 0' in again.stdout  # the library already has them all

    listing = _cli(db_url, fake_cli, "topics").stdout
    assert "Gravity Chamber Training (Example Saga, Example Studio)" in listing
    assert "original route:" in listing

    art = _cli(
        db_url,
        fake_cli,
        "make-art",
        "--mode",
        "gym_apparel",
        "--topics",
        "gym_apparel",
        "--count",
        "2",
    )
    assert art.returncode == 0, art.stdout + art.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            "SELECT brief->>'topic', ip_basis, mode FROM artwork ORDER BY brief->>'topic'"
        ).fetchall()
        used = dict(c.execute("SELECT name, used_count FROM art_topic").fetchall())
    assert len(rows) == 2
    assert all(r[1] == "original" and r[2] == "gym_apparel" for r in rows)
    # Round-robin across categories: two different categories, both marked used once.
    assert sum(used.values()) == 2
    assert {r[0] for r in rows} == {n for n, u in used.items() if u == 1}
    # Used topics sink: the next pick starts with topics not used yet.
    first = _cli(db_url, fake_cli, "topics").stdout.splitlines()[0]
    assert not any(r[0] in first for r in rows)


def test_versions_are_child_artworks_with_inherited_rights(db_url: str, fake_cli, tmp_path) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    assert _cli(db_url, fake_cli, "make-art", "--mode", "fan_art", "--count", "1").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        (art_id,) = c.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    previews = tmp_path / "previews"
    args = ("versions", str(art_id), "--kinds", "all", "--preview-dir", str(previews))
    out = _cli(db_url, fake_cli, *args)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "exploration_only" in out.stdout
    assert len(list(previews.glob("*.png"))) == 6
    assert _cli(db_url, fake_cli, *args).returncode == 0  # idempotent
    redraw = _cli(
        db_url, fake_cli, "versions", str(art_id), "--kinds", "bw", "--redraw", "dark_tee"
    )
    assert redraw.returncode == 0, redraw.stdout + redraw.stderr
    assert "redraw dark_tee" in redraw.stdout
    calls = json.loads(record.read_text())
    assert "-i" in calls[-1]["argv"]  # the master went to the image model
    assert "black T-shirt" in calls[-1]["stdin"]
    with psycopg.connect(db_url, autocommit=True) as c:
        kids = c.execute(
            """SELECT relation_to_parent, ip_basis, commercial_status, provider
               FROM artwork WHERE parent_artwork_id = %s""",
            (art_id,),
        ).fetchall()
    assert len(kids) == 7  # 6 local versions + 1 redraw
    assert {k[0] for k in kids} == {"colorway"}
    assert {(k[1], k[2]) for k in kids} == {("fan_art", "exploration_only")}
    assert sorted(k[3] for k in kids).count("codex_cli") == 1
