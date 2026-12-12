"""The Creative Intelligence Engine end to end (ADR 0030), against simulated CLIs."""

from __future__ import annotations

import json

import psycopg
import pytest

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_high_quality_develops_concepts_reviews_and_refines(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "gym_apparel", "--count", "2",
        "--quality", "high_quality", "--direction", "gym tees with clever slogans",
        "--engine", "v1",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "2 made" in out.stdout
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    reviews = [c for c in calls if c["stdin"].startswith("VISUAL QUALITY REVIEW")]
    # Two pieces, each refined once (whole-image fix suggested by a 6/10 review).
    assert len(renders) == 4
    assert len(reviews) == 4
    fixes = [c for c in renders if "Keep everything else exactly as it is" in c["stdin"]]
    assert len(fixes) == 2
    with psycopg.connect(db_url, autocommit=True) as c:
        written, selected, niche = c.execute(
            "SELECT count(*), count(*) FILTER (WHERE selected), min(niche) FROM creative_concept"
        ).fetchone()  # type: ignore[misc]
        assert written == 8
        assert selected == 2
        assert niche == "gym"
        # The critic dropped ref 1: it is never selected.
        assert c.execute("SELECT selected FROM creative_concept WHERE ref = 1").fetchone() == (
            False,
        )
        arts = c.execute(
            """SELECT id, brief, parent_artwork_id, relation_to_parent FROM artwork
               ORDER BY created_at"""
        ).fetchall()
        originals = [a for a in arts if a[2] is None]
        revisions = [a for a in arts if a[2] is not None]
        assert len(originals) == 2
        assert len(revisions) == 2
        assert {r[3] for r in revisions} == {"revision"}
        for _id, brief, *_ in originals:
            assert brief["concept_id"]
            assert brief["fingerprint"]["subject"]
            assert brief["template"].startswith(("apparel_graphic@", "typography_graphic@"))
            assert brief["prompt_version"].startswith("creative-engine-v1/")
            # The concept's own words survive art direction (the director tried to change them).
            assert brief["typography"]["text"] in ("", "CHALK TALKS")
        linked = c.execute(
            "SELECT count(*) FROM creative_concept WHERE artwork_id IS NOT NULL"
        ).fetchone()
        assert linked == (2,)
        kinds = dict(
            c.execute("SELECT kind, count(*) FROM artwork_evaluation GROUP BY kind").fetchall()
        )
        # Each refinement gets its own technical check, like the originals.
        assert kinds == {"visual_quality": 4, "technical": 4}
        rv = c.execute(
            "SELECT scores FROM artwork_evaluation WHERE kind = 'visual_quality' LIMIT 1"
        ).fetchone()
        assert rv is not None
        assert rv[0]["suggested_edits"][0]["scope"] == "whole"
        assert c.execute(
            "SELECT status FROM creative_strategy WHERE name = 'ritual_objects'"
        ).fetchone() == ("proposed",)
    # Lettering is ruled exactly in the render instruction, or excluded.
    first = [c for c in renders if "Keep everything else" not in c["stdin"]]
    assert all(
        'The only text in the image is: "CHALK TALKS"' in c["stdin"] or "No text" in c["stdin"]
        for c in first
    )
    assert all("plain flat background" in c["stdin"] for c in first)
    assert not any("black shirt" in c["stdin"] for c in renders)


def test_quick_mode_keeps_one_call_briefs(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1", "--quality", "quick"
    )
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    assert [c["stdin"].startswith("$imagegen") for c in calls] == [True]
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM creative_concept").fetchone() == (0,)
        brief = c.execute("SELECT brief FROM artwork").fetchone()[0]  # type: ignore[index]
        assert brief["prompt_version"].startswith("art-brief-v2/standalone_art@")
        assert c.execute(
            "SELECT count(*) FROM artwork_evaluation WHERE kind = 'technical'"
        ).fetchone() == (1,)


def test_uncurated_niche_gets_a_stored_map(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "nature", "--count", "1",
        "--direction", "birdwatchers who keep life lists",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        row = c.execute("SELECT key, source, angles FROM creative_niche").fetchone()
        assert row is not None
        assert row[1] == "model"
        assert len(row[2]) == 3


def test_creative_dna_steers_concepts_but_keeps_exploration(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    from uuid import UUID

    from idea_factory.knowledge import taste

    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    assert _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        art, business = c.execute("SELECT id, business_id FROM artwork LIMIT 1").fetchone()  # type: ignore[misc]
        for aspect, verdict in (("style", "like"), ("composition", "like"), ("subject", "dislike")):
            taste.record(
                c, UUID(str(business)), art, actor="Stephan", aspect=aspect, verdict=verdict
            )
        p = taste.profile(c, UUID(str(business)), actor="Stephan")
        assert p["signals"] == 3
        assert set(p["aspects"]) == {"style", "composition", "subject"}
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "3", "--taste-of", "Stephan"
    )
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            """SELECT ref, concept->>'core_idea', selection FROM creative_concept
               WHERE selected AND batch_key = (SELECT batch_key FROM creative_concept
                                               ORDER BY created_at DESC LIMIT 1)
               ORDER BY ref"""
        ).fetchall()
    # The concept call carried the taste note, and at least one pick is an exploration
    # concept (written free of taste).
    assert rows
    assert all("(taste-aware)" in r[1] for r in rows)
    assert any(r[2]["exploration"] for r in rows)


def test_benchmark_runs_both_arms_and_reports(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "benchmark", "create", "--baseline", "legacy",
        "--categories", "gym_apparel", "--per-arm", "1", "--by", "Stephan",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    bid = out.stdout.split()[1].rstrip(":")
    out = _cli(db_url, fake_cli, "benchmark", "run", bid)
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    assert len(renders) == 2  # the same image allowance: one per arm
    with psycopg.connect(db_url, autocommit=True) as c:
        arms = c.execute(
            """SELECT i.arm, w.brief->>'prompt_version' FROM creative_benchmark_item i
               JOIN artwork w ON w.id = i.artwork_id ORDER BY i.arm"""
        ).fetchall()
        assert [a[0] for a in arms] == ["baseline", "engine"]
        assert arms[0][1] == "art-brief-v1"
        assert arms[1][1].startswith("creative-engine-v1/")
        # Both arms were judged by the same review.
        assert c.execute(
            """SELECT count(DISTINCT e.artwork_id) FROM artwork_evaluation e
               JOIN creative_benchmark_item i ON i.artwork_id = e.artwork_id
               WHERE e.kind = 'visual_quality'"""
        ).fetchone() == (2,)
        # A legacy comparison stays on scored v1 reviews whatever the engine setting.
        assert c.execute(
            """SELECT count(*) FROM artwork_evaluation e
               JOIN creative_benchmark_item i ON i.artwork_id = e.artwork_id
               WHERE e.kind = 'visual_quality' AND e.evaluator LIKE 'critique-v2%%'"""
        ).fetchone() == (0,)
        # Every attempt's calls are kept, even an attempt that made nothing.
        assert c.execute(
            "SELECT arm, made FROM creative_benchmark_attempt ORDER BY arm"
        ).fetchall() == [("baseline", 1), ("engine", 1)]
    rep = json.loads(_cli(db_url, fake_cli, "benchmark", "report", bid).stdout)
    for arm in ("baseline", "engine"):
        assert rep["overall"][arm]["pieces"] == 1
        assert rep["overall"][arm]["reviewed"] == 1
        assert rep["overall"][arm]["overall"] is not None
    assert (
        rep["overall"]["engine"]["calls_per_piece"] > rep["overall"]["baseline"]["calls_per_piece"]
    )
