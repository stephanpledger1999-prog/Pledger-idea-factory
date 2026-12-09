"""Theme curation plan: validation and application (V-03)."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest

from idea_factory.generation.curation import apply_plan, build_prompt, parse_plan, theme_overview
from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea
from idea_factory.knowledge.themes import assign_themes, undo_change, unsorted_ideas
from tests.integration.helpers import ENV, make_business

pytestmark = pytest.mark.integration


def _idea(conn: psycopg.Connection, biz: UUID, title: str, theme: str) -> UUID:
    i = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=IdeaContent(title=title, summary=f"{title}.", body={}),
        origin=Origin(created_by="t"),
    )
    assign_themes(conn, i, [theme], actor="t")
    return i


def test_plan_groups_poetic_themes(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    _idea(conn, biz, "Memorial lantern", "Glow of Remembrance")
    _idea(conn, biz, "Garden stone", "Forever in the Garden")
    _idea(conn, biz, "Ribbon cutting scissors", "Now Open")
    _idea(conn, biz, "Storefront sign", "Grand Opening")
    overview = theme_overview(conn, biz)
    assert len(overview) == 4
    assert "Memorial lantern" in build_prompt(overview, 2)

    plan = parse_plan(
        {
            "groups": [
                {
                    "name": "Memorial keepsakes",
                    "description": "Remembering loved ones.",
                    "members": ["Glow of Remembrance", "Forever in the Garden", "Made Up"],
                },
                {
                    "name": "Grand Opening",
                    "description": "Businesses opening their doors.",
                    "members": ["Now Open", "Grand Opening", "Glow of Remembrance"],
                },
            ]
        },
        None,
        {t["theme"] for t in overview},
    )
    assert plan.plan is not None
    assert any("Made Up" in e for e in plan.errors)
    assert any("twice" in e for e in plan.errors)

    result = apply_plan(conn, biz, plan.plan, operation_id="op-1")
    assert result["merges"] == 3
    assert result["created"] == 1
    names = {t["theme"]: t["ideas"] for t in theme_overview(conn, biz)}
    assert names == {"Memorial keepsakes": 2, "Grand Opening": 2}
    assert unsorted_ideas(conn, biz) == []
    assert apply_plan(conn, biz, plan.plan, operation_id="op-1")["replayed"] is True

    # Any merge can be undone.
    change = conn.execute(
        "SELECT id FROM theme_change WHERE kind = 'merge' ORDER BY id LIMIT 1"
    ).fetchone()
    assert change is not None
    undo_change(conn, change[0], actor="Stephan", reason="keep")
    assert len(theme_overview(conn, biz)) == 3


def test_unusable_plan(conn: psycopg.Connection) -> None:
    assert parse_plan(None, "not json", {"A"}).plan is None
    assert (
        parse_plan(
            {"groups": [{"name": "Xyz", "description": "only unknown members", "members": ["B"]}]},
            None,
            {"A"},
        ).plan
        is None
    )
