"""The concept board end to end (ADR 0039), against simulated CLIs.

A Deep run with "show me concepts first" writes twelve candidates across the ten
interpretation lenses and stops before drawing: the strongest six are shown, the rest wait
under More. The person refines one in their own words (the reading is stored and a lasting
preference is remembered for later work), explores another, combines two, then draws the
ones they chose: renders happen only then, from the stored concepts, with no new concept
writing."""

from __future__ import annotations

import json
from uuid import UUID

import psycopg
import pytest

from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_creative_projects import _codex, _create, _last_run, _ready

pytestmark = pytest.mark.integration

BOARD_CFG = {
    "output_types": ["artwork"],
    # Six pieces would not fit the default 40-call limit if rendered; a board renders
    # nothing, so it is admitted.
    "quantity": 6,
    "quality_mode": "deep_exploration",
    "direction": "Back print for people who train after heartbreak, gym culture.",
    "concept_board": True,
}


def _board(c: psycopg.Connection) -> tuple[UUID, list[tuple]]:
    bid = c.execute("SELECT id FROM creative_board ORDER BY created_at DESC LIMIT 1").fetchone()
    assert bid is not None
    rows = c.execute(
        "SELECT id, board_state, board_rank, concept, origin, artwork_id FROM creative_concept"
        " WHERE board_id = %s ORDER BY board_rank",
        (bid[0],),
    ).fetchall()
    return bid[0], rows


def test_board_refine_explore_combine_draw(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    record = _codex(fake_cli, "ok")
    out = _create(db_url, fake_cli, BOARD_CFG)
    assert out.returncode == 0, out.stdout + out.stderr
    assert not record.exists() or not [
        c for c in json.loads(record.read_text()) if c["stdin"].startswith("$imagegen")
    ], "nothing is drawn before the person chooses"
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, _, _, summary = _last_run(c)
        # The run is finished; its one slice stopped at the board.
        assert status == "done", summary
        assert [s["status"] for s in summary["slices"]] == ["board_ready"]
        board_id, rows = _board(c)
        assert str(board_id) == summary["board_id"]
        assert c.execute("SELECT count(*) FROM artwork").fetchone() == (0,)
        states = [r[1] for r in rows]
        assert states.count("shown") == 6
        assert states.count("more") == len(rows) - 6 >= 6
        # Every candidate carries its lens; twelve candidates cover all ten lenses.
        lenses = {r[3].get("lens") for r in rows}
        assert len(lenses - {""}) == 10
        shown = [r for r in rows if r[1] == "shown"]
        assert all(r[3].get("human_experience") for r in shown)
        first, second, third = (str(r[0]) for r in shown[:3])
        board = c.execute(
            "SELECT run_id, study FROM creative_board WHERE id = %s", (board_id,)
        ).fetchone()
        assert board[0] == run_id
        assert board[1]["audience"] == "gym"

        # The person chose the first before refining it: the choice moves to the rewrite.
        c.execute("UPDATE creative_concept SET board_state = 'chosen' WHERE id = %s", (first,))

    # Refine in the person's own words: one call reads it, one judges the rewrite.
    out = _cli(
        db_url, fake_cli, "board-act", "--board", str(board_id), "--action", "refine",
        "--concept", first, "--note", "Sexier and more feminine, less literal", "--by",
        "Stephan",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Understood: softer, more feminine, less literal" in out.stdout
    assert "Remembered" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        _, rows = _board(c)
        by_id = {str(r[0]): r for r in rows}
        assert by_id[first][1] == "more"  # the original waits under More
        refined = [r for r in rows if r[4].get("kind") == "refine"]
        assert len(refined) == 1
        assert refined[0][1] == "chosen"  # the choice moved to the rewrite
        assert refined[0][4]["from"] == [first]
        assert refined[0][4]["reading"]["preserve"] == ["subject", "composition", "words"]
        prefs = c.execute("SELECT scope, statement, active FROM creative_preference").fetchall()
        # No brand on this board: the brand-scoped preference falls back to the audience.
        assert prefs == [
            ("audience", "Prefer feminine strength read from posture over props", True)
        ]

    # Explore one further: four new concepts on other lenses, each judged and placed.
    out = _cli(
        db_url, fake_cli, "board-act", "--board", str(board_id), "--action", "explore",
        "--concept", second, "--by", "Stephan",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, rows = _board(c)
        explored = [r for r in rows if r[4].get("kind") == "explore"]
        assert len(explored) == 4
        src_lens = next(r[3].get("lens") for r in rows if str(r[0]) == second)
        assert all(r[3].get("lens") and r[3]["lens"] != src_lens for r in explored)
        # The remembered preference reaches the next concepts written for this audience.
        assert all("(remembered)" in r[3]["core_idea"] for r in explored)

    # Combine two: one new concept.
    out = _cli(
        db_url, fake_cli, "board-act", "--board", str(board_id), "--action", "combine",
        "--concept", second, "--concept", third, "--by", "Stephan",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, rows = _board(c)
        combined = [r for r in rows if r[4].get("kind") == "combine"]
        assert len(combined) == 1
        assert combined[0][4]["from"] == [second, third]
        chosen = [str(refined[0][0]), str(combined[0][0])]
        before = c.execute("SELECT count(*) FROM creative_concept").fetchone()[0]

    # Draw the two chosen: renders now, from the stored concepts, nothing new written.
    record = _codex(fake_cli, "ok")
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["artwork"],
            "quantity": 2,
            "quality_mode": "deep_exploration",
            "direction": BOARD_CFG["direction"],
            "chosen_concepts": chosen,
        },
    )
    assert out.returncode == 0, out.stdout + out.stderr
    renders = [c for c in json.loads(record.read_text()) if c["stdin"].startswith("$imagegen")]
    assert len(renders) >= 2
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, _, _, summary = _last_run(c)
        assert status == "done", summary
        assert c.execute("SELECT count(*) FROM creative_concept").fetchone()[0] == before
        linked = c.execute(
            "SELECT id FROM creative_concept WHERE artwork_id IS NOT NULL AND id = ANY(%s)",
            ([UUID(x) for x in chosen],),
        ).fetchall()
        assert len(linked) == 2

    # Drawing the same concepts again (as a resumed run would) draws nothing twice.
    record = _codex(fake_cli, "ok")
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["artwork"],
            "quantity": 2,
            "quality_mode": "deep_exploration",
            "direction": BOARD_CFG["direction"],
            "chosen_concepts": chosen,
        },
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Run" in out.stdout
    assert "done" in out.stdout
    assert not record.exists() or not [
        c for c in json.loads(record.read_text()) if c["stdin"].startswith("$imagegen")
    ], out.stdout
