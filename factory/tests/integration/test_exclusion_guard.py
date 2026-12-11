"""Every generation entry point enforces exclusions (ADR 0023).

Regression tests for the audit of 2026-12-10: the legacy `generate` command stored text
ideas without any exclusion check, and `adapt`/`versions`/`edit-asset` would build on held
artwork. Also the policy for exclusions changed while a run is under way (tighten only).
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_creative_projects import _global_exclude, _ready

pytestmark = pytest.mark.integration


def _generate(db_url: str, bindir: Path, n: int = 5) -> object:
    return _cli(
        db_url,
        bindir,
        "generate",
        "--ideas",
        str(n),
        "--per-call",
        "5",
        "--no-label",
        "--no-curate",
        "--log-dir",
        str(bindir.parent / "logs"),
    )


def _business(c: psycopg.Connection) -> UUID:
    row = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
    assert row is not None
    return UUID(row[0])


def test_legacy_generate_holds_ideas_matching_a_global_keyword_exclusion(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, keyword="slate")
    out = _generate(db_url, fake_cli)
    assert out.returncode == 0, out.stdout + out.stderr  # type: ignore[attr-defined]
    assert "held by exclusions" in out.stdout  # type: ignore[attr-defined]
    with psycopg.connect(db_url, autocommit=True) as c:
        rows = c.execute(
            """SELECT v.title, i.status FROM idea i JOIN idea_version v ON v.idea_id = i.id
               AND v.version = i.current_version"""
        ).fetchall()
        status = {t: s for t, s in rows}
        slate = [t for t in status if "slate" in t.lower()]
        assert slate
        assert all(status[t] == "quarantined" for t in slate)
        assert any(s == "active" for t, s in rows if "slate" not in t.lower())
        run = c.execute(
            "SELECT id, status, origin, requested_by, config->'output_types' FROM generation_run"
        ).fetchone()
        assert run is not None
        assert run[1:] == ("done", "manual", "command line", ["ideas"])
        assert (
            c.execute(
                "SELECT count(*) FROM exclusion_violation WHERE run_id = %s AND stage = 'keyword' "
                "AND rule->>'rule' = 'slate'",
                (run[0],),
            ).fetchone()[0]
            >= 1
        )  # type: ignore[index]
        # Every stored idea is linked to the run (lineage), held or not.
        assert c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s", (run[0],)
        ).fetchone()[0] == len(rows)  # type: ignore[index]


def test_legacy_generate_semantic_check_catches_meaning_not_words(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    batch = fake_cli.parent / "batch.json"
    data = json.loads(batch.read_text())
    data["ideas"][1]["description"] += " A lone ship on the black sea at midnight."
    batch.write_text(json.dumps(data))
    _global_exclude(db_url, "horror")
    out = _generate(db_url, fake_cli)
    assert out.returncode == 0, out.stdout + out.stderr  # type: ignore[attr-defined]
    with psycopg.connect(db_url, autocommit=True) as c:
        held = c.execute(
            """SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id
               AND v.version = i.current_version WHERE i.status = 'quarantined'"""
        ).fetchall()
        assert [h[0] for h in held] == [data["ideas"][1]["title"]]
        assert c.execute(
            "SELECT stage FROM exclusion_violation WHERE rule->>'rule' = 'horror'"
        ).fetchone() == ("semantic",)


def test_legacy_generate_without_exclusions_records_no_run(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    out = _generate(db_url, fake_cli)
    assert out.returncode == 0, out.stdout + out.stderr  # type: ignore[attr-defined]
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM generation_run").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM idea WHERE status = 'active'").fetchone()[0] > 0  # type: ignore[index]


def test_adapt_and_versions_refuse_held_artwork(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    arts = _ready(db_url, fake_cli, art=1)
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (arts[0],))
    for cmd in (
        ["adapt", str(arts[0]), "--product", "sticker:die_cut"],
        ["versions", str(arts[0])],
    ):
        out = _cli(db_url, fake_cli, *cmd)
        assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
        assert "held by an exclusion" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM product_adaptation").fetchone() == (0,)


def test_derived_work_refuses_artwork_matching_an_exclusion_added_later(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    arts = _ready(db_url, fake_cli, art=1)
    with psycopg.connect(db_url, autocommit=True) as c:
        title = c.execute("SELECT title FROM artwork WHERE id = %s", (arts[0],)).fetchone()[0]  # type: ignore[index]
    word = max(title.split(), key=len).strip(".,:;!?\"'").lower()
    _global_exclude(db_url, keyword=word)
    out = _cli(db_url, fake_cli, "versions", str(arts[0]))
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    assert "strict exclusion" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute(
            "SELECT action, stage FROM exclusion_violation WHERE artwork_id = %s", (arts[0],)
        ).fetchone() == ("blocked_run", "keyword")


def test_exclusion_added_during_a_run_applies_and_lifting_it_does_not_relax_the_run(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation.runs import GenerationConfig, create_run, run_constraints

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        business = _business(c)
        # A stored configuration that includes horror explicitly, with an exception.
        cfg = GenerationConfig.model_validate(
            {
                "output_types": ["artwork"],
                "areas": [{"area": "horror", "state": "include", "exception": True}],
            }
        )
        prep = create_run(c, business, cfg, requested_by="test")
        assert prep.status == "queued"
        _, eff = run_constraints(c, prep.run_id)
        assert "horror" not in eff.excluded
    # The person excludes horror while the run is under way.
    _global_exclude(db_url, "horror")
    with psycopg.connect(db_url, autocommit=True) as c:
        _, eff = run_constraints(c, prep.run_id)
        assert eff.strength("horror") == "strict"  # the run's own exception cannot lift it
        added = c.execute(
            "SELECT resolved->'added_during_run' FROM generation_run WHERE id = %s",
            (prep.run_id,),
        ).fetchone()[0]  # type: ignore[index]
        assert [a["rule"] for a in added] == ["horror"]
        # Lifting the exclusion now does not relax the run already under way...
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        c.execute("DELETE FROM area_rule")
        _, eff = run_constraints(c, prep.run_id)
        assert eff.strength("horror") == "strict"
        # ...but a new run no longer has it.
        fresh = create_run(c, business, cfg, requested_by="test")
        _, eff = run_constraints(c, fresh.run_id)
        assert "horror" not in eff.excluded


def test_guard_records_a_run_when_the_first_exclusion_appears_mid_command(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation.guard import CommandGuard

    arts = _ready(db_url, fake_cli, art=1)
    with psycopg.connect(db_url, autocommit=True) as c:
        business = _business(c)
        g = CommandGuard.start(c, business, "artwork", 1, "fine_art")
        assert g.run_id is None
        assert g.refresh() is False
        assert g.hold_late("artwork", [(arts[0], "t", "x")]) == []  # nothing excluded yet
    _global_exclude(db_url, keyword="zzzunrelated")
    with psycopg.connect(db_url, autocommit=True) as c:
        # A strict exclusion appeared after the command's only call: its outputs never had
        # the semantic and visual checks, so they are held (fail closed).
        g.conn = c
        held = g.hold_late("artwork", [(arts[0], "a title", "plain text")])
        assert held == [arts[0]]
        assert g.late
        assert c.execute("SELECT status FROM artwork WHERE id = %s", (arts[0],)).fetchone() == (
            "quarantined",
        )
        row = c.execute(
            "SELECT action, rule->>'late' FROM exclusion_violation WHERE artwork_id = %s",
            (arts[0],),
        ).fetchone()
        assert row == ("quarantined", "true")
        assert c.execute(
            "SELECT status, origin FROM generation_run WHERE id = %s", (UUID(g.run_id or ""),)
        ).fetchone() == ("failed", "manual")
        # A guard that starts now records its run up front.
        g2 = CommandGuard.start(c, business, "artwork", 1, "fine_art")
        assert g2.run_id is not None
        assert g2.visual


def test_adapt_refuses_artwork_matching_an_exclusion_scoped_to_its_mode(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """An exclusion that applies only in the adaptation mode stops `adapt` and `versions`."""
    arts = _ready(db_url, fake_cli, art=1)
    with psycopg.connect(db_url, autocommit=True) as c:
        title = c.execute("SELECT title FROM artwork WHERE id = %s", (arts[0],)).fetchone()[0]  # type: ignore[index]
        word = max(title.split(), key=len).strip(".,:;!?\"'").lower()
        biz = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert biz is not None
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        c.execute(
            """INSERT INTO area_rule (business_id, scope, scope_ref, effect, keyword, strength,
                   created_by, created_by_kind, updated_by)
               VALUES (%s, 'mode', 'adaptation', 'exclude', %s, 'strict', 'Stephan',
                       'person', 'Stephan')""",
            (UUID(biz[0]), word),
        )
    out = _cli(db_url, fake_cli, "adapt", str(arts[0]), "--product", "sticker:die_cut")
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    assert "strict exclusion" in out.stdout


def test_strict_exclusion_added_to_a_soft_run_holds_its_unchecked_outputs(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """A command that started with only soft exclusions skipped the visual check; a strict
    exclusion added before it finishes holds its outputs (Codex follow-up on PR 17)."""
    from idea_factory.generation.guard import CommandGuard

    arts = _ready(db_url, fake_cli, art=1)
    _global_exclude(db_url, keyword="zzzsoft", strength="soft")
    with psycopg.connect(db_url, autocommit=True) as c:
        g = CommandGuard.start(c, _business(c), "artwork", 1, "fine_art")
        assert g.run_id is not None
        assert not g.visual
    _global_exclude(db_url, keyword="zzzstrict")
    with psycopg.connect(db_url, autocommit=True) as c:
        g.conn = c
        held = g.finish({"status": "done"}, "artwork", [(arts[0], "a title", "plain text")])
        assert held == [arts[0]]
        assert c.execute("SELECT status FROM artwork WHERE id = %s", (arts[0],)).fetchone() == (
            "quarantined",
        )
