"""Creative modes: independent switches and caps, art-only preset (ADR 0018)."""

from __future__ import annotations

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_art_only_preset_blocks_ideas_and_caps_apply(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    listing = _cli(db_url, fake_cli, "modes").stdout
    assert "fine_art" in listing
    assert "ideas" in listing
    assert _cli(db_url, fake_cli, "mode-preset", "art-only", "--by", "Stephan").returncode == 0

    blocked = _cli(db_url, fake_cli, "generate", "--ideas", "5")
    assert blocked.returncode == EXIT_INCOMPLETE
    assert "'ideas' is switched off" in blocked.stdout

    capped = ("set-mode", "fine_art", "--daily-limit", "1", "--by", "Stephan")
    assert _cli(db_url, fake_cli, *capped).returncode == 0
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "3")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "allows 1 of 3" in out.stdout
    again = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1")
    assert again.returncode == EXIT_INCOMPLETE
    assert "1/1 today" in again.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        n = c.execute("SELECT count(*) FROM artwork").fetchone()
        assert n is not None
        assert n[0] == 1
        enabled = dict(
            c.execute("SELECT kind, bool_or(enabled) FROM creative_mode GROUP BY kind").fetchall()
        )
    assert enabled == {
        "ideas": False,
        "brand": False,
        "artwork": True,
        "universe": True,
        "adaptation": True,
    }
    off = _cli(db_url, fake_cli, "set-mode", "fine_art", "--off", "--by", "Stephan")
    assert off.returncode == 0
    row = next(
        line
        for line in _cli(db_url, fake_cli, "modes").stdout.splitlines()
        if line.startswith("fine_art ")
    )
    assert row.split()[2] == "no"
    unknown = _cli(db_url, fake_cli, "set-mode", "nonsense", "--on", "--by", "Stephan")
    assert unknown.returncode != 0


def test_ideas_cap_limits_the_last_batch(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    cap = ("set-mode", "ideas", "--daily-limit", "7", "--by", "Stephan")
    assert _cli(db_url, fake_cli, *cap).returncode == 0
    out = _cli(db_url, fake_cli, "generate", "--ideas", "10", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "allows 7 of 10" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        n = c.execute("SELECT count(*) FROM idea").fetchone()
    assert n is not None
    assert n[0] == 7
