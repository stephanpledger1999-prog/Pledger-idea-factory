"""V-03: automatic themes, change log, undo and taxonomy reconstruction."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

import psycopg
import pytest

from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea
from idea_factory.knowledge.themes import (
    ThemeError,
    assign_themes,
    find_theme,
    merge_themes,
    rename_theme,
    taxonomy_at,
    undo_change,
    unsorted_ideas,
)
from tests.integration.helpers import ENV, make_business

pytestmark = pytest.mark.integration


def _idea(conn: psycopg.Connection, biz: UUID, title: str) -> UUID:
    return create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=IdeaContent(title=title, summary=f"{title} summary", body={}),
        origin=Origin(created_by="test"),
    )


def _now(conn: psycopg.Connection) -> datetime:
    row = conn.execute("SELECT clock_timestamp()").fetchone()
    assert row is not None
    return row[0]  # type: ignore[no-any-return]


@pytest.fixture
def biz(conn: psycopg.Connection) -> UUID:
    return make_business(conn)


def test_themes_created_automatically_and_matched_by_name(
    conn: psycopg.Connection, biz: UUID
) -> None:
    a, b, c = (_idea(conn, biz, t) for t in ("Board", "Plaque", "Mug"))
    t1 = assign_themes(conn, a, ["Anniversary keepsakes"], actor="gen")
    t2 = assign_themes(conn, b, ["  anniversary   KEEPSAKES "], actor="gen")
    assert t1 == t2
    assert unsorted_ideas(conn, biz) == [c]
    kinds = conn.execute("SELECT kind FROM theme_change").fetchall()
    assert kinds == [("create",)]


def test_rename_keeps_alias_and_undo_restores(conn: psycopg.Connection, biz: UUID) -> None:
    idea = _idea(conn, biz, "Board")
    (theme,) = assign_themes(conn, idea, ["Church gifts"], actor="gen")
    change = rename_theme(conn, theme, "Congregation gifts", actor="curator", reason="clearer")
    assert find_theme(conn, biz, "church gifts") == theme  # old name still resolves
    undo_change(conn, change, actor="Stephan", reason="prefer old")
    row = conn.execute("SELECT name FROM theme WHERE id = %s", (theme,)).fetchone()
    assert row == ("Church gifts",)
    with pytest.raises(ThemeError, match="already undone"):
        undo_change(conn, change, actor="x", reason="x")


def test_merge_moves_members_and_undo_moves_them_back(conn: psycopg.Connection, biz: UUID) -> None:
    a, b = _idea(conn, biz, "Board"), _idea(conn, biz, "Plaque")
    (wedding,) = assign_themes(conn, a, ["Wedding gifts"], actor="gen")
    (bridal,) = assign_themes(conn, b, ["Bridal gifts"], actor="gen")
    before = _now(conn)
    change = merge_themes(conn, bridal, wedding, actor="curator", reason="same concept")
    merged = _now(conn)
    assert find_theme(conn, biz, "Bridal gifts") == wedding  # merged name follows the merge
    assert assign_themes(conn, _idea(conn, biz, "Sign"), ["bridal gifts"], actor="gen") == [wedding]
    undo_change(conn, change, actor="Stephan", reason="keep separate")

    # Taxonomy before the merge, right after it, and now.
    past = {t.name: t.ideas for t in taxonomy_at(conn, biz, before)}
    assert past == {"Bridal gifts": {b}, "Wedding gifts": {a}}
    mid = {t.name: (t.status, t.ideas) for t in taxonomy_at(conn, biz, merged)}
    assert mid["Bridal gifts"] == ("merged", frozenset())
    assert mid["Wedding gifts"][1] == {a, b}
    now = {t.name: t.ideas for t in taxonomy_at(conn, biz, _now(conn))}
    assert b in now["Bridal gifts"]
    assert b not in now["Wedding gifts"]


def test_merge_rules(conn: psycopg.Connection, biz: UUID) -> None:
    idea = _idea(conn, biz, "Board")
    (t,) = assign_themes(conn, idea, ["X"], actor="gen")
    with pytest.raises(ThemeError, match="itself"):
        merge_themes(conn, t, t, actor="a", reason="r")
    other_biz = make_business(conn, "other")
    (u,) = assign_themes(conn, _idea(conn, other_biz, "Mug"), ["Y"], actor="gen")
    with pytest.raises(ThemeError, match="different businesses"):
        merge_themes(conn, t, u, actor="a", reason="r")


def test_change_log_is_append_only(conn: psycopg.Connection, biz: UUID) -> None:
    assign_themes(conn, _idea(conn, biz, "Board"), ["X"], actor="gen")
    with pytest.raises(psycopg.errors.CheckViolation, match="append-only"):
        conn.execute("DELETE FROM theme_change")
