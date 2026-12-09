"""V-01 end to end in the database: valid items become ideas, failures are recorded only."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest

from idea_factory.generation.ingest import ingest_batch
from idea_factory.generation.schema import parse_batch
from idea_factory.knowledge.ideas import Lane, Origin
from tests.integration.helpers import ENV, make_business
from tests.unit.test_generation_schema import GOOD, _item

pytestmark = pytest.mark.integration

ORIGIN = Origin(created_by="generator", model="test-model", prompt_version="raw-discovery-v1")


def _ingest(conn: psycopg.Connection, biz: UUID, structured: object, text: str | None = None):  # type: ignore[no-untyped-def]
    return ingest_batch(
        conn,
        parse_batch(structured, text),
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        origin=ORIGIN,
        workflow="raw_discovery",
        attempt=1,
    )


def _count(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    assert row is not None
    return int(row[0])


def test_mixed_batch(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    other = _item(
        title="Church anniversary donor wall plaque",
        summary="Engraved plaque listing donors for a church anniversary.",
        product_type="signage",
        audiences=["churches"],
    )
    result = _ingest(conn, biz, {"ideas": [GOOD, _item(product_type="spaceship"), other]})
    assert len(result.created) == 2
    assert result.failures == 1
    assert _count(conn, "idea") == 2
    assert _count(conn, "generation_failure") == 1
    facets = conn.execute(
        "SELECT facet, value FROM idea_facet WHERE idea_id = %s ORDER BY facet",
        (result.created[0],),
    ).fetchall()
    assert ("product_type", "home_decor") in facets
    assert ("occasion", "anniversary") in facets


def test_fatal_output_stores_no_idea(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    result = _ingest(conn, biz, None, "Sorry, I cannot help with that.")
    assert result.failures == 1
    assert _count(conn, "idea") == 0
    row = conn.execute("SELECT errors->0->>'type' FROM generation_failure").fetchone()
    assert row == ("invalid_json",)


def test_exact_repeat_is_kept_and_linked(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    first = _ingest(conn, biz, {"ideas": [GOOD]})
    second = _ingest(conn, biz, {"ideas": [_item(title="ENGRAVED anniversary  cutting board")]})
    assert len(second.exact_duplicates) == 1
    row = conn.execute(
        "SELECT status, duplicate_of FROM idea WHERE id = %s", (second.exact_duplicates[0],)
    ).fetchone()
    assert row == ("duplicate", first.created[0])


def test_store_step_is_idempotent_per_operation(conn: psycopg.Connection) -> None:
    from decimal import Decimal

    from idea_factory.generation.workflow import DiscoveryRequest, handle_result
    from idea_factory.ops.ledger import arm, reserve, settle
    from tests.integration.helpers import make_budget, setup_env, spec

    setup_env(conn)
    biz = make_business(conn)
    op = reserve(conn, spec([make_budget(conn, "1.00")], "0.01")).operation_id
    arm(conn, op)
    settle(conn, op, Decimal("0.01"), succeeded=True)
    req = DiscoveryRequest(
        business_id=str(biz),
        environment=ENV,
        lane="established",
        count=2,
        business_profile="x",
        backend="mock",
        model="m",
        category="metered_api",
        budget_ids=[],
        estimate_usd="0",
        idempotency_key="k",
    )
    result = {"structured_output": {"ideas": [GOOD]}, "model": "m"}
    first = handle_result(conn, req, str(op), result, 1)
    again = handle_result(conn, req, str(op), result, 1)
    assert first["distinct"] == 1
    assert again["replayed"] is True
    assert _count(conn, "idea") == 1


def test_every_stored_idea_gets_a_theme(conn: psycopg.Connection) -> None:
    from idea_factory.knowledge.themes import unsorted_ideas

    biz = make_business(conn)
    result = _ingest(
        conn,
        biz,
        {
            "ideas": [
                GOOD,
                _item(
                    title="Memorial slate ornament",
                    summary="Slate ornament with names.",
                    suggested_themes=["Memorial gifts"],
                ),
            ]
        },
    )
    assert len(result.created) == 2
    assert unsorted_ideas(conn, biz) == []
    assert _count(conn, "theme") == 2
