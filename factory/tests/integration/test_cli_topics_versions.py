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
        cats = [
            r[0]
            for r in c.execute(
                """SELECT t.category FROM artwork w
                   JOIN art_topic t ON t.name = w.brief->>'topic'"""
            )
        ]
    assert len(rows) == 2
    assert len(set(cats)) == 2  # one topic from each of two categories
    assert all(r[1] == "original" and r[2] == "gym_apparel" for r in rows)
    # Round-robin across categories: two different categories, both marked used once.
    assert sum(used.values()) == 2
    assert {r[0] for r in rows} == {n for n, u in used.items() if u == 1}
    # Used topics sink: the next pick starts with topics not used yet.
    first = _cli(db_url, fake_cli, "topics").stdout.splitlines()[0]
    assert not any(r[0] in first for r in rows)

    # The fan-art route gives exploration-only fan art that names its source.
    fan = _cli(
        db_url,
        fake_cli,
        "make-art",
        "--mode",
        "gym_apparel",
        "--topics",
        "gym_apparel",
        "--route",
        "fan_art",
        "--count",
        "1",
    )
    assert fan.returncode == 0, fan.stdout + fan.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        f = c.execute(
            """SELECT ip_basis, commercial_status, ip_references FROM artwork
               WHERE brief->>'topic' = 'Gravity Chamber Training'
               ORDER BY created_at DESC LIMIT 1"""
        ).fetchall()
        assert [(r[0], r[1]) for r in f] == [("fan_art", "exploration_only")]
        assert f[0][2][0]["owner"] == "Example Studio"
        # Names that differ only in case and punctuation are the same topic.
        biz = c.execute("SELECT business_id FROM art_topic LIMIT 1").fetchone()
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(
                """INSERT INTO art_topic (business_id, niche, name, category, spec, ip_basis,
                       resonance) VALUES (%s, 'gym_apparel', 'the twelve-labours!',
                       'mythology_legend', '{}', 'original', 3)""",
                (biz[0],),  # type: ignore[index]
            )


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
    assert len(list(previews.glob("*.png"))) == 7  # every kind, incl. cutout
    assert _cli(db_url, fake_cli, *args).returncode == 0  # idempotent
    redraw = _cli(
        db_url, fake_cli, "versions", str(art_id), "--kinds", "bw", "--redraw", "dark_tee"
    )
    assert redraw.returncode == 0, redraw.stdout + redraw.stderr
    assert "redraw dark_tee" in redraw.stdout
    calls = json.loads(record.read_text())
    argv = calls[-1]["argv"]
    with psycopg.connect(db_url, autocommit=True) as c:
        (master_rel,) = c.execute(  # type: ignore[misc]
            """SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE w.id = %s""",
            (art_id,),
        ).fetchone()
    sent = argv[argv.index("-i") + 1]
    assert sent.replace("\\", "/").endswith(master_rel)  # the master went to the model
    assert "black T-shirt" in calls[-1]["stdin"]
    with psycopg.connect(db_url, autocommit=True) as c:
        kids = c.execute(
            """SELECT relation_to_parent, ip_basis, commercial_status, provider
               FROM artwork WHERE parent_artwork_id = %s""",
            (art_id,),
        ).fetchall()
    assert len(kids) == 8  # 7 local versions + 1 redraw
    assert {k[0] for k in kids} == {"colorway"}
    assert {(k[1], k[2]) for k in kids} == {("fan_art", "exploration_only")}
    assert sorted(k[3] for k in kids).count("codex_cli") == 1
    # Asking again does not pay for a second redraw.
    again = _cli(db_url, fake_cli, "versions", str(art_id), "--kinds", "bw", "--redraw", "dark_tee")
    assert "exists" in again.stdout
    assert len(json.loads(record.read_text())) == len(calls)
    # A blocked master gives blocked versions.
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE artwork SET commercial_status = 'blocked' WHERE id = %s", (art_id,))
    blocked = _cli(
        db_url,
        fake_cli,
        "versions",
        str(art_id),
        "--kinds",
        "one_color_white",
        "--edges",
        "threshold",
        "--colors",
        "#000000",
        "#ffffff",
    )
    assert blocked.returncode == 0, blocked.stdout + blocked.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        newest = c.execute(
            """SELECT commercial_status FROM artwork WHERE parent_artwork_id = %s
               ORDER BY created_at DESC LIMIT 1""",
            (art_id,),
        ).fetchone()
    assert newest == ("blocked",)


def test_versions_redraw_only(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    assert _cli(db_url, fake_cli, "make-art", "--mode", "fan_art", "--count", "1").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        (art_id,) = c.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    nothing = _cli(db_url, fake_cli, "versions", str(art_id), "--kinds", "none")
    assert nothing.returncode != 0
    assert "without --redraw" in nothing.stdout + nothing.stderr
    out = _cli(
        db_url, fake_cli, "versions", "--kinds", "none", "--redraw", "one_color_white", "--",
        str(art_id),
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        kids = c.execute(
            "SELECT provider FROM artwork WHERE parent_artwork_id = %s", (art_id,)
        ).fetchall()
    assert kids == [("codex_cli",)]  # the redraw only, no local versions
