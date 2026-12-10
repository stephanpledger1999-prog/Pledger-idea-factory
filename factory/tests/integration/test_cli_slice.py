"""The slice command line end to end, against the simulated Claude Code CLI."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.unit.test_generation_schema import GOOD, _item

pytestmark = pytest.mark.integration
FAKE = Path(__file__).parent.parent / "fixtures" / "claude_cli" / "fake_claude.py"


def _cli(db_url: str, bindir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_")}
    env |= {
        "DATABASE_URL": db_url,
        "FACTORY_ENV": "development",
        "PATH": f"{bindir}{os.pathsep}{env.get('PATH', '')}",
    }
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "idea_factory.cli", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


@pytest.fixture
def fake_cli(tmp_path: Path) -> Path:
    batch = tmp_path / "batch.json"
    others = [
        (
            "Slate memorial ornament",
            "Hanging slate disc with a name and dates.",
            "Remembrance ornament for families marking a first holiday after a loss.",
        ),
        (
            "Acrylic church welcome sign",
            "Lobby sign with service times and a verse.",
            "Freestanding entry signage for congregations, refreshed each season.",
        ),
        (
            "Leather luggage tag set",
            "Stamped leather tags with initials.",
            "Travel accessory bundle for honeymooners and frequent flyers.",
        ),
        (
            "Glass teacher apple award",
            "Etched glass apple with a class message.",
            "End-of-year thank-you keepsake that students sign together.",
        ),
    ]
    ideas = [GOOD] + [
        _item(title=t, summary=s, description=d + " " + d, suggested_themes=[t.split()[0]])
        for t, s, d in others
    ]
    batch.write_text(json.dumps({"ideas": ideas}))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    claude = bindir / "claude"
    claude.write_text(
        f'#!/bin/sh\nexec {sys.executable} {FAKE} idea_batch:{batch} {tmp_path / "rec.json"} "$@"\n'
    )
    claude.chmod(claude.stat().st_mode | stat.S_IEXEC)
    return bindir


def test_setup_authorize_generate_report_stop(db_url: str, fake_cli: Path) -> None:
    out = _cli(
        db_url,
        fake_cli,
        "generate",
        "--ideas",
        "5",
        "--per-call",
        "5",
        "--log-dir",
        str(fake_cli.parent / "logs"),
    )
    assert out.returncode != 0  # nothing set up yet
    assert _cli(db_url, fake_cli, "setup").returncode == 0

    # Not authorized: the work waits instead of running anywhere else.
    out = _cli(
        db_url,
        fake_cli,
        "generate",
        "--ideas",
        "5",
        "--per-call",
        "5",
        "--log-dir",
        str(fake_cli.parent / "logs"),
    )
    assert out.returncode == EXIT_INCOMPLETE, out.stderr  # stopped early, not done
    assert "Waiting" in out.stdout

    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    out = _cli(
        db_url,
        fake_cli,
        "generate",
        "--ideas",
        "10",
        "--per-call",
        "5",
        "--log-dir",
        str(fake_cli.parent / "logs"),
    )
    assert out.returncode == 0, out.stderr
    assert "Stored 10 ideas" in out.stdout  # second batch repeats the first: exact duplicates

    report = _cli(db_url, fake_cli, "report", "--hours", "1")
    # Generation labels structure afterwards (active ideas only: 5 are exact repeats).
    assert "| Ideas with a structure label | 5 of 10 |" in report.stdout, report.stdout
    assert "| Structural repeats (5+ earlier ideas share the full structure) | 0 |" in (
        report.stdout
    )
    assert "| Generated ideas | 10 |" in report.stdout
    assert "| Distinct ideas | 5 |" in report.stdout
    hits = _cli(db_url, fake_cli, "search", "anniversary cutting board")
    assert "Engraved anniversary cutting board" in hits.stdout.splitlines()[0]

    stop = _cli(db_url, fake_cli, "stop", "--by", "Stephan", "--reason", "test", "--emergency")
    assert stop.returncode == 0, stop.stderr
    out = _cli(
        db_url,
        fake_cli,
        "generate",
        "--ideas",
        "5",
        "--per-call",
        "5",
        "--log-dir",
        str(fake_cli.parent / "logs"),
    )
    assert out.returncode != 0
    assert "resume" in out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        states = c.execute("SELECT DISTINCT state FROM external_operation").fetchall()
        assert states == [("succeeded",)]


def test_qualify_promotes_the_best_of_each_lane(db_url: str, fake_cli: Path) -> None:
    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    out = _cli(db_url, fake_cli, "generate", "--ideas", "5", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stderr
    out = _cli(db_url, fake_cli, "qualify", "--share", "0.5")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Scored 5 ideas" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        layers = dict(c.execute("SELECT layer::text, count(*) FROM idea GROUP BY layer").fetchall())
        assert layers.get("qualified", 0) >= 1
        events = c.execute(
            "SELECT reason FROM idea_layer_event WHERE to_layer = 'qualified'"
        ).fetchall()
        assert all("qualify-v1 overall 5" in r[0] for r in events)
    # Running again promotes nothing new: the share is of everything scored.
    again = _cli(db_url, fake_cli, "qualify", "--share", "0.5")
    assert "promoted 0 to qualified" in again.stdout, again.stdout


def test_develop_then_review_within_capacity(db_url: str, fake_cli: Path) -> None:
    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    out = _cli(db_url, fake_cli, "generate", "--ideas", "10", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stderr
    assert _cli(db_url, fake_cli, "qualify", "--share", "0.5").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        qualified = c.execute("SELECT count(*) FROM idea WHERE layer = 'qualified'").fetchone()
        assert qualified is not None
        assert qualified[0] >= 2
        c.execute(
            """INSERT INTO setting (environment, key, value, updated_by)
               VALUES ('development', 'review.capacity_per_week', '1', 'test')
               ON CONFLICT (environment, key) DO UPDATE SET value = '1'"""
        )
    out = _cli(db_url, fake_cli, "develop", "--limit", "2")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Developed 2 ideas." in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        packets = c.execute(
            "SELECT packet->'price_hypothesis_usd', packet->'provenance' FROM idea_development"
        ).fetchall()
        assert len(packets) == 2
        assert packets[0][0] == [65, 95]  # sorted low, high
        assert packets[0][1]["price_hypothesis_usd"] == "speculation"
    out_dir = fake_cli.parent / "packets"
    review = _cli(db_url, fake_cli, "send-to-review", "--out", str(out_dir))
    assert review.returncode == 0, review.stdout + review.stderr
    assert "Sent 1 (capacity 1/week)" in review.stdout
    packet = next(out_dir.glob("review-packet-*.md")).read_text()
    assert "price (speculation)" in packet
    assert "not a production authorization" in packet
    full = _cli(db_url, fake_cli, "send-to-review")
    assert "weekly capacity 1 used" in full.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        layers = dict(c.execute("SELECT layer::text, count(*) FROM idea GROUP BY layer").fetchall())
    assert layers["human_review"] == 1
    assert layers["developed"] == 1

    # The reviewer sends the idea back; it waits for a revised packet instead of returning.
    from idea_factory.knowledge.ideas import Layer, move_layer

    with psycopg.connect(db_url, autocommit=True) as c:
        idea_id, biz = c.execute(
            "SELECT id, business_id FROM idea WHERE layer = 'human_review'"
        ).fetchone()  # type: ignore[misc]
        c.execute(
            """INSERT INTO review_decision (idea_id, business_id, decision, note, actor)
               VALUES (%s, %s, 'return', 'Price looks too high for the audience', 'Stephan')""",
            (idea_id, biz),
        )
        move_layer(c, idea_id, Layer.DEVELOPED, reason="returned from review", actor="Stephan")
        c.execute("UPDATE setting SET value = '5' WHERE key = 'review.capacity_per_week'")
    again = _cli(db_url, fake_cli, "send-to-review", "--out", str(out_dir))
    assert "Sent 1 " in again.stdout, again.stdout  # only the other developed idea
    with psycopg.connect(db_url, autocommit=True) as c:
        layer = c.execute("SELECT layer::text FROM idea WHERE id = %s", (idea_id,)).fetchone()
        assert layer == ("developed",)
    revised = _cli(db_url, fake_cli, "develop", "--limit", "5")
    assert "Developed 1 ideas." in revised.stdout, revised.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        versions = c.execute(
            "SELECT max(version) FROM idea_development WHERE idea_id = %s", (idea_id,)
        ).fetchone()
        assert versions == (2,)
    last = _cli(db_url, fake_cli, "send-to-review", "--out", str(out_dir))
    assert "Sent 1 " in last.stdout, last.stdout


def test_structural_repeats_do_not_fill_the_scoring_limit(
    db_url: str, fake_cli: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uuid import UUID

    from idea_factory.generation.qualification import eligible
    from idea_factory.knowledge import structure

    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    out = _cli(db_url, fake_cli, "generate", "--ideas", "5", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stderr
    # With a repeat threshold of 1, ideas 2 to 5 (one shared structure) are repeats of idea 1.
    # Ideas 4 and 5 then get structures of their own, so only 2 and 3 stay repeats.
    monkeypatch.setattr(structure, "REPEAT_AFTER", 1)
    with psycopg.connect(db_url, autocommit=True) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM idea ORDER BY created_at, id")]
        for n, idea_id in enumerate(ids[3:]):
            c.execute(
                "UPDATE idea_structure SET signature = %s WHERE idea_id = %s",
                (f"unique_{n}|x|one|broad|utility|other", idea_id),
            )
        biz = c.execute("SELECT business_id FROM idea LIMIT 1").fetchone()
        assert biz is not None
        picked = {UUID(it["idea_id"]) for it in eligible(c, biz[0], 2)}
    # Before the fix the limit took ideas 1 and 2, then dropped 2, returning only idea 1.
    assert picked == {ids[0], ids[3]}


def test_same_idea_under_another_strategy_is_an_exact_duplicate(
    db_url: str, fake_cli: Path
) -> None:
    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    # The simulated model returns the same 5 ideas each call; the strategy rotates per call.
    out = _cli(db_url, fake_cli, "generate", "--ideas", "10", "--per-call", "5", "--no-curate")
    assert out.returncode == 0, out.stdout + out.stderr
    assert '"exact_duplicates": 5' in out.stdout, out.stdout
