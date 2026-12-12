"""Standalone artwork end to end (ADR 0018), against simulated Claude Code and Codex CLIs."""

from __future__ import annotations

import json

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _ready(db_url: str, bindir) -> None:  # type: ignore[no-untyped-def]
    assert _cli(db_url, bindir, "setup").returncode == 0
    assert _cli(db_url, bindir, "authorize-subscription", "--by", "Stephan").returncode == 0
    assert _cli(db_url, bindir, "authorize-codex", "--by", "Stephan").returncode == 0


def test_make_art_records_independent_artwork(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "2")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "2 made" in out.stdout
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    assert len(renders) == 2
    assert all("Portrait orientation" in c["stdin"] for c in renders)
    # Balanced mode looks at every finished image (pipeline v2's critique, ADR 0032).
    assert sum(c["stdin"].startswith("ART CRITIQUE.") for c in calls) == 2
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            """SELECT w.idea_id IS NULL, w.mode, w.ip_basis, w.commercial_status,
                      jsonb_array_length(w.palette), t.kind, w.aspect_ratio
               FROM (SELECT a.*, NULL::uuid AS idea_id FROM artwork a) w
               JOIN asset t ON t.id = w.thumbnail_asset_id"""
        ).fetchall()
        assert len(rows) == 2
        assert all(r[0] and r[1] == "fine_art" and r[2] == "original" for r in rows)
        assert all(
            r[3] == "needs_rights_review" and r[4] >= 1 and r[5] == "thumbnail" for r in rows
        )
        tags = c.execute("SELECT DISTINCT kind FROM artwork_tag ORDER BY kind").fetchall()
        assert {t[0] for t in tags} >= {"category", "style", "subject", "color"}
    listing = _cli(db_url, fake_cli, "artworks").stdout
    assert listing.count("fine_art") == 2


def test_fan_art_is_never_cleared_by_the_factory(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fan_art", "--count", "2")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            "SELECT id, ip_basis, commercial_status, ip_references, business_id FROM artwork"
        ).fetchall()
        assert {(r[1], r[2]) for r in rows} == {("fan_art", "exploration_only")}
        assert rows[0][3][0]["owner"] == "Example Studio"
        art_id = rows[0][0]
        # The application role (every workflow) is refused, even as the owning business.
        c.execute("SET ROLE factory_app")
        c.execute("SELECT set_config('app.business_id', %s, false)", (str(rows[0][4]),))
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                "UPDATE artwork SET commercial_status = 'cleared', cleared_by = 'bot', "
                "clearance_basis = 'because I said so', cleared_at = now() WHERE id = %s",
                (art_id,),
            )
        c.execute("RESET ROLE")
        # Without a stated basis even the owner role is refused.
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "UPDATE artwork SET commercial_status = 'cleared', cleared_by = 'Stephan', "
                "cleared_at = now() WHERE id = %s",
                (art_id,),
            )
    out = _cli(
        db_url,
        fake_cli,
        "clear-artwork",
        str(art_id),
        "--by",
        "Stephan",
        "--basis",
        "License agreement EX-2027-04 with Example Studio",
    )
    assert out.returncode == 0, out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute(
            "SELECT commercial_status, cleared_by FROM artwork WHERE id = %s", (art_id,)
        ).fetchone() == ("cleared", "Stephan")


def test_art_run_stops_at_an_image_limit(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "limit")
    out = _cli(db_url, fake_cli, "make-art", "--count", "2")
    assert out.returncode == EXIT_INCOMPLETE
    assert "render_deferred" in out.stdout, out.stdout
    assert len(json.loads(record.read_text())) == 1


def test_adapt_makes_production_files_and_keeps_the_master(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    assert _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        art_id, master_sha = c.execute(
            "SELECT w.id, a.sha256 FROM artwork w JOIN asset a ON a.id = w.master_asset_id"
        ).fetchone()  # type: ignore[misc]
    args = (
        "adapt",
        str(art_id),
        "--product",
        "hat:front",
        "wood_panel:engraved",
        "tshirt:front",
        "tshirt:back",  # same print area as the front: one file, two adaptations
    )
    out = _cli(db_url, fake_cli, *args)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "needs_rights_review" in out.stdout  # production file is not a clearance
    again = _cli(db_url, fake_cli, *args)  # idempotent: no duplicate rows
    assert again.returncode == 0, again.stdout + again.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            """SELECT p.purpose, p.product_kind, p.method, a.kind, a.parent_id = w.master_asset_id,
                      jsonb_array_length(p.operations)
               FROM product_adaptation p JOIN asset a ON a.id = p.asset_id
               JOIN artwork w ON w.id = p.artwork_id ORDER BY p.product_kind"""
        ).fetchall()
        assert sorted((r[0], r[1], r[2], r[3], r[4]) for r in rows) == [
            ("production", "hat", "embroidery", "production_file", True),
            ("production", "tshirt", "dtf_transfer", "production_file", True),
            ("production", "tshirt", "dtf_transfer", "production_file", True),
            ("production", "wood_panel", "laser_engraving", "production_file", True),
        ]
        assert all(r[5] >= 3 for r in rows)
        sha_now = c.execute(
            "SELECT a.sha256 FROM artwork w JOIN asset a ON a.id = w.master_asset_id"
        ).fetchone()
        assert sha_now is not None
        assert sha_now[0] == master_sha
    listing = _cli(db_url, fake_cli, "adaptations", str(art_id)).stdout
    assert sum(line.startswith("production ") for line in listing.splitlines()) == 4
    # Mockups count against the adaptation cap too: 4 rows exist, a cap of 5 leaves 1 row,
    # and a product with --mockup needs 2, so nothing runs (and nothing reaches Codex).
    cap = ("set-mode", "adaptation", "--daily-limit", "5", "--by", "Stephan")
    assert _cli(db_url, fake_cli, *cap).returncode == 0
    capped = _cli(db_url, fake_cli, "adapt", str(art_id), "--product", "poster:full", "--mockup")
    assert capped.returncode == EXIT_INCOMPLETE
    assert "each product needs 2" in capped.stdout
    bad = _cli(db_url, fake_cli, "adapt", str(art_id), "--product", "spaceship:hull")
    assert bad.returncode != 0
    assert "unknown product" in bad.stderr


def test_art_render_uses_its_own_route_timeout(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    import time

    _ready(db_url, fake_cli)
    _codex(fake_cli, "slow")  # would take 60 s
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE execution_route SET timeout_s = 2 WHERE workflow = 'art_render'")
    started = time.monotonic()
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1")
    assert time.monotonic() - started < 40, "the visual_concept timeout was used instead"
    assert out.returncode != 0
    assert "not rendered" in out.stdout
