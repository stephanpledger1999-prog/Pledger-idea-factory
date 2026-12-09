"""Idea records with versions and provenance claims (V-02)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import psycopg
import pytest

from idea_factory.knowledge.ideas import (
    ClaimInput,
    IdeaContent,
    IdeaError,
    Lane,
    Layer,
    Origin,
    Provenance,
    add_version,
    content_hash,
    create_idea,
    load_idea,
    mark_duplicate,
    move_layer,
    record_feedback,
)
from tests.integration.helpers import ENV, make_business

pytestmark = pytest.mark.integration

MODEL = Origin(created_by="generator", model="claude-sonnet-5-5", prompt_version="gen-v1")


def _content(title: str = "Engraved anniversary cutting board", **kw: object) -> IdeaContent:
    claims = kw.pop(
        "claims",
        (
            ClaimInput("price", "Couples would pay about $45", Provenance.ASSUMPTION, value=45),
            ClaimInput("trend", "Could become a memorial category", Provenance.SPECULATION),
        ),
    )
    return IdeaContent(
        title=title,
        summary="Walnut board with the couple's names and wedding date.",
        body={"materials": ["walnut"], "personalization": "names, date"},
        claims=claims,  # type: ignore[arg-type]
    )


@pytest.fixture
def biz(conn: psycopg.Connection) -> UUID:
    return make_business(conn)


def test_create_and_load_with_claims(conn: psycopg.Connection, biz: UUID) -> None:
    idea_id = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(),
        origin=MODEL,
    )
    rec = load_idea(conn, idea_id)
    assert rec.version == 1
    assert rec.layer is Layer.RAW
    assert rec.status == "active"
    assert [c.provenance for c in rec.claims] == [Provenance.ASSUMPTION, Provenance.SPECULATION]
    assert all(c.model == "claude-sonnet-5-5" for c in rec.claims)
    events = conn.execute(
        "SELECT from_layer, to_layer FROM idea_layer_event WHERE idea_id = %s", (idea_id,)
    ).fetchall()
    assert events == [(None, "raw")]


def test_versions_are_append_only_and_history_is_kept(conn: psycopg.Connection, biz: UUID) -> None:
    idea_id = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ADJACENT,
        content=_content(),
        origin=MODEL,
    )
    v2 = add_version(conn, idea_id, _content("Engraved walnut anniversary board"), MODEL)
    assert v2 == 2
    assert load_idea(conn, idea_id).title == "Engraved walnut anniversary board"
    assert load_idea(conn, idea_id, 1).title == "Engraved anniversary cutting board"
    with pytest.raises(psycopg.errors.CheckViolation, match="append-only"):
        conn.execute("UPDATE idea_version SET title = 'x' WHERE idea_id = %s", (idea_id,))
    with pytest.raises(psycopg.errors.CheckViolation, match="append-only"):
        conn.execute("DELETE FROM claim WHERE idea_id = %s", (idea_id,))


@pytest.mark.parametrize(
    ("claim", "message"),
    [
        (
            ClaimInput(
                "cost",
                "Blank costs $6.40",
                Provenance.VERIFIED,
                verified_by="Stephan",
                verified_at=datetime.now(UTC),
            ),
            "model cannot produce a verified claim",
        ),
        (ClaimInput("demand", "Search interest rises", Provenance.SOURCED), "source link"),
        (ClaimInput("time", "14 minutes", Provenance.ESTIMATE), "inputs"),
        (ClaimInput("x", "y", Provenance.ASSUMPTION, confidence=1.5), "between 0 and 1"),
    ],
)
def test_provenance_rules_enforced_in_code(
    conn: psycopg.Connection, biz: UUID, claim: ClaimInput, message: str
) -> None:
    with pytest.raises(IdeaError, match=message):
        create_idea(
            conn,
            business_id=biz,
            environment=ENV,
            lane=Lane.EXPERIMENTAL,
            content=_content(claims=(claim,)),
            origin=MODEL,
        )
    assert conn.execute("SELECT count(*) FROM idea").fetchone() == (0,)


def test_provenance_rules_enforced_in_database(conn: psycopg.Connection, biz: UUID) -> None:
    idea_id = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(),
        origin=MODEL,
    )
    base = "INSERT INTO claim (idea_id, business_id, version, field, statement, provenance"
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            base + ", model) VALUES (%s, %s, 1, 'f', 's', 'verified', 'm')", (idea_id, biz)
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(base + ") VALUES (%s, %s, 1, 'f', 's', 'sourced')", (idea_id, biz))


def test_person_can_verify_a_claim(conn: psycopg.Connection, biz: UUID) -> None:
    person = Origin(created_by="Stephan")
    verified = ClaimInput(
        "cost",
        "Blank costs $6.40 on the current invoice",
        Provenance.VERIFIED,
        value=6.40,
        verified_by="Stephan",
        verified_at=datetime.now(UTC),
    )
    idea_id = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(claims=(verified,)),
        origin=person,
    )
    assert load_idea(conn, idea_id).claims[0].provenance is Provenance.VERIFIED


def test_child_rows_cannot_cross_businesses(conn: psycopg.Connection, biz: UUID) -> None:
    other = make_business(conn, "other")
    idea_id = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(),
        origin=MODEL,
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            "INSERT INTO idea_feedback (idea_id, business_id, rating, actor) "
            "VALUES (%s, %s, 5, 'x')",
            (idea_id, other),
        )


def test_layers_feedback_and_duplicates(conn: psycopg.Connection, biz: UUID) -> None:
    a = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(),
        origin=MODEL,
    )
    b = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=_content(),
        origin=MODEL,
    )
    move_layer(conn, a, Layer.QUALIFIED, reason="passed gates", actor="qualifier")
    with pytest.raises(IdeaError, match="production"):
        move_layer(conn, a, Layer.PRODUCTION, reason="x", actor="x")
    record_feedback(conn, a, actor="Stephan", rating=4)
    mark_duplicate(conn, b, a, score=1.0, actor="dedup")
    assert load_idea(conn, a).layer is Layer.QUALIFIED
    assert load_idea(conn, b).duplicate_of == a
    # Feedback is never a claim.
    assert conn.execute("SELECT count(*) FROM claim WHERE idea_id = %s", (a,)).fetchone() == (2,)


def test_content_hash_ignores_case_and_spacing() -> None:
    assert content_hash(_content("Engraved  Anniversary board")) == content_hash(
        _content("engraved anniversary board ")
    )
