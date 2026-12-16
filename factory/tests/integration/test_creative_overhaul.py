"""The creative overhaul end to end (ADR 0038), against simulated CLIs: competing
candidates are written in several calls, the concept critic sees only what the image
would show, the image critic scores the 100-point rubric without the concept's
explanation, and a piece the art director rejects for an ordinary subject is replaced by
the next concept instead of being polished."""

from __future__ import annotations

import json

import psycopg
import pytest

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_overhaul_candidates_blind_scoring_and_replacement(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "gym_apparel", "--count", "2",
        "--direction", "overhaul-test: dark fantasy for lifters",
        "--look", "ambition=statement",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    critiques = [c for c in calls if c["stdin"].startswith("ART CRITIQUE.")]
    # Two pieces asked for; the first was rejected (replace subject) and the next concept
    # was drawn in its place: three renders, three critiques.
    assert len(renders) == 3, out.stdout
    assert len(critiques) == 3
    # The critic scores blind: what was to be drawn, never why.
    for c in critiques:
        assert "100-point rubric" in c["stdin"]
        assert "explanation is withheld" in c["stdin"]
        assert "Effort is quiet." not in c["stdin"]  # the brief's message
        assert '"description"' not in c["stdin"]
    # The statement ambition reaches the render.
    assert all("premium statement illustration" in c["stdin"] for c in renders)
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            "SELECT concept, review, selected, version FROM creative_concept"
        ).fetchall()
        # Two pieces plus one spare: at least 8 candidates per piece, written in calls of
        # at most 12, every one with the emotion-first fields asked for.
        assert len(rows) >= 16
        assert {r[3] for r in rows} == {"concepts-v5"}
        assert sum(1 for r in rows if r[2]) == 3
        evals = [
            r[0]
            for r in c.execute(
                "SELECT scores FROM artwork_evaluation WHERE kind = 'visual_quality' "
                "ORDER BY created_at"
            ).fetchall()
        ]
        verdicts = [e["art_director"]["verdict"] for e in evals]
        assert verdicts.count("replace_subject") == 1
        assert verdicts.count("approve") == 2
        first = next(e for e in evals if e["art_director"]["verdict"] == "replace_subject")
        assert first["score"] == 46
        assert first["art_director"]["target"] == 80
        assert first["art_director"]["action"] == "replace"
        assert all(e["version"] == "critique-v3" for e in evals)
        # Every artwork is kept, the rejected one included, and it records its spare.
        assert c.execute("SELECT count(*) FROM artwork").fetchone() == (3,)
        assert c.execute("SELECT count(*) FROM artwork WHERE brief ? 'replaced_by'").fetchone() == (
            1,
        )
        # Calibration reads the scores against the person's ratings.
        arts = c.execute("SELECT id, business_id FROM artwork ORDER BY created_at").fetchall()
        for (aid, bid), stars in zip(arts, (2, 5, 4), strict=True):
            c.execute(
                "INSERT INTO artwork_feedback (artwork_id, business_id, actor, rating) "
                "VALUES (%s, %s, 'Stephan', %s)",
                (aid, bid, stars),
            )
    out = _cli(db_url, fake_cli, "rubric-calibrate", "--actor", "Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "3 rated pieces with a score" in out.stdout
    assert "6 or more needed" in out.stdout
