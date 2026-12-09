"""Row-level security and brand moves (ADR 0015): T-01, T-02, T-03."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import psycopg
import pytest

from idea_factory.tenancy.brands import move_brand

pytestmark = pytest.mark.integration


def _one(conn: psycopg.Connection, sql: str, params: tuple[object, ...] = ()) -> UUID:
    row = conn.execute(sql, params).fetchone()
    assert row is not None
    return row[0]  # type: ignore[no-any-return]


@pytest.fixture
def world(conn: psycopg.Connection) -> dict[str, UUID]:
    ws = _one(
        conn, "INSERT INTO workspace (name, environment) VALUES ('w', 'development') RETURNING id"
    )
    ids = {"workspace": ws}
    for name, kind in (
        ("pledger", "operating"),
        ("incubator", "incubator"),
        ("other", "operating"),
    ):
        ids[name] = _one(
            conn,
            "INSERT INTO business (workspace_id, name, kind) VALUES (%s, %s, %s) RETURNING id",
            (ws, name, kind),
        )
    ids["brand"] = _one(
        conn,
        "INSERT INTO brand (workspace_id, business_id, name) VALUES (%s, %s, 'Ember') RETURNING id",
        (ws, ids["incubator"]),
    )
    return ids


@pytest.fixture
def app(db_url: str) -> Iterator[psycopg.Connection]:
    """A connection acting as the RLS-restricted application role."""
    with psycopg.connect(db_url) as c:  # explicit transactions
        c.execute("SET ROLE factory_app")
        c.commit()  # keep the role across the rollbacks in these tests
        yield c


def visible_brands(app: psycopg.Connection, business: UUID) -> list[str]:
    app.execute("SELECT set_config('app.business_id', %s, true)", (str(business),))
    names = [r[0] for r in app.execute("SELECT name FROM brand ORDER BY name")]
    app.rollback()
    return names


def grant(conn: psycopg.Connection, src: UUID, dst: UUID, cats: list[str]) -> int:
    row = conn.execute(
        """INSERT INTO sharing_grant (source_business_id, target_business_id, categories,
                                      authorized_by, reason)
           VALUES (%s, %s, %s, 'stephan', 'test') RETURNING id""",
        (src, dst, cats),
    ).fetchone()
    assert row is not None
    return int(row[0])


# T-01
def test_business_cannot_read_another_business_rows(
    world: dict[str, UUID], app: psycopg.Connection
) -> None:
    assert visible_brands(app, world["incubator"]) == ["Ember"]
    assert visible_brands(app, world["pledger"]) == []
    # No business selected: nothing visible.
    assert [r for r in app.execute("SELECT name FROM brand")] == []
    app.rollback()


def test_app_cannot_insert_rows_for_another_business(
    world: dict[str, UUID], app: psycopg.Connection
) -> None:
    app.execute("SELECT set_config('app.business_id', %s, true)", (str(world["pledger"]),))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute(
            "INSERT INTO brand (workspace_id, business_id, name) VALUES (%s, %s, 'X')",
            (world["workspace"], world["incubator"]),
        )
    app.rollback()


def test_app_cannot_create_sharing_grants(world: dict[str, UUID], app: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute(
            """INSERT INTO sharing_grant (source_business_id, target_business_id, categories,
                                          authorized_by, reason)
               VALUES (%s, %s, '{brands}', 'x', 'x')""",
            (world["incubator"], world["pledger"]),
        )
    app.rollback()


# T-02
def test_grant_exposes_only_named_categories_and_can_be_revoked(
    conn: psycopg.Connection, world: dict[str, UUID], app: psycopg.Connection
) -> None:
    gid = grant(conn, world["incubator"], world["pledger"], ["research"])
    assert visible_brands(app, world["pledger"]) == []  # research grant does not expose brands
    gid2 = grant(conn, world["incubator"], world["pledger"], ["brands"])
    assert visible_brands(app, world["pledger"]) == ["Ember"]
    assert visible_brands(app, world["other"]) == []  # grant is target-specific
    conn.execute(
        "UPDATE sharing_grant SET revoked_at = now(), revoked_by = 'stephan' WHERE id = %s", (gid2,)
    )
    assert visible_brands(app, world["pledger"]) == []
    row = conn.execute("SELECT authorized_by FROM sharing_grant WHERE id = %s", (gid,)).fetchone()
    assert row == ("stephan",)


def test_grant_with_unknown_category_rejected(
    conn: psycopg.Connection, world: dict[str, UUID]
) -> None:
    with pytest.raises(psycopg.errors.RaiseException):
        grant(conn, world["incubator"], world["pledger"], ["everything"])


# T-03 (partial: brand-level records; child tables arrive with the brand engine)
def test_brand_move_is_recorded_and_keeps_identity(
    conn: psycopg.Connection, world: dict[str, UUID], app: psycopg.Connection
) -> None:
    move_id = move_brand(
        conn, world["brand"], world["pledger"], actor="stephan", reason="launch approved"
    )
    row = conn.execute(
        "SELECT id, business_id FROM brand WHERE id = %s", (world["brand"],)
    ).fetchone()
    assert row == (world["brand"], world["pledger"])
    count = conn.execute("SELECT count(*) FROM brand").fetchone()
    assert count == (1,)  # moved, not copied
    move = conn.execute(
        "SELECT from_business_id, to_business_id, moved_by FROM brand_move WHERE id = %s",
        (move_id,),
    ).fetchone()
    assert move == (world["incubator"], world["pledger"], "stephan")
    assert visible_brands(app, world["pledger"]) == ["Ember"]
    assert visible_brands(app, world["incubator"]) == []
    audit = conn.execute("SELECT action FROM audit_log").fetchall()
    assert audit == [("brand.move",)]


def test_brand_move_to_other_workspace_rejected(
    conn: psycopg.Connection, world: dict[str, UUID]
) -> None:
    ws2 = _one(
        conn, "INSERT INTO workspace (name, environment) VALUES ('w2', 'development') RETURNING id"
    )
    foreign = _one(
        conn,
        "INSERT INTO business (workspace_id, name, kind) "
        "VALUES (%s, 'f', 'operating') RETURNING id",
        (ws2,),
    )
    with pytest.raises(ValueError, match="same workspace"):
        move_brand(conn, world["brand"], foreign, actor="stephan", reason="x")
