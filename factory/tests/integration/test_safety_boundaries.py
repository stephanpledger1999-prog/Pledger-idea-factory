"""G-03 (no send without a committed arm) and G-10 (environment separation)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import psycopg
import pytest

from idea_factory.ops import dispatch
from idea_factory.ops.environment import (
    EnvironmentViolation,
    assert_database_matches,
    assert_process_safe,
    mark_database,
)
from idea_factory.ops.ledger import release, reserve
from tests.integration.helpers import make_budget, setup_env, spec

pytestmark = pytest.mark.integration


@pytest.fixture
def spy() -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def provider(payload: dict[str, Any]) -> tuple[dict[str, Any], Decimal]:
        calls.append(payload)
        return {"ok": True}, Decimal("0.01")

    dispatch.register_provider("mock", provider)
    return calls


# G-03
def test_database_unreachable_sends_nothing(
    conn: psycopg.Connection, spy: list[dict[str, Any]]
) -> None:
    setup_env(conn)
    op = reserve(conn, spec([make_budget(conn, "1.00")], "0.10")).operation_id
    with pytest.raises(psycopg.OperationalError):
        dispatch.call_provider_impl(
            "postgresql://factory@127.0.0.1:1/nowhere?connect_timeout=2", str(op), {"p": 1}
        )
    assert spy == []


def test_cancelled_operation_is_never_sent(
    db_url: str, conn: psycopg.Connection, spy: list[dict[str, Any]]
) -> None:
    setup_env(conn)
    op = reserve(conn, spec([make_budget(conn, "1.00")], "0.10")).operation_id
    release(conn, op, "test")
    assert dispatch.call_provider_impl(db_url, str(op), {})["status"] == "cancelled"
    assert spy == []


def test_reserved_operation_is_armed_then_sent_once(
    db_url: str, conn: psycopg.Connection, spy: list[dict[str, Any]]
) -> None:
    setup_env(conn)
    op = reserve(conn, spec([make_budget(conn, "1.00")], "0.10")).operation_id
    assert dispatch.call_provider_impl(db_url, str(op), {"p": 1})["status"] == "succeeded"
    assert dispatch.call_provider_impl(db_url, str(op), {"p": 1})["status"] == "succeeded"
    assert spy == [{"p": 1}]  # second call returned the stored result


# G-10
def test_development_process_refuses_visible_production_variables() -> None:
    with pytest.raises(EnvironmentViolation, match="FACTORY_PROD_ANTHROPIC_KEY"):
        assert_process_safe({"FACTORY_ENV": "development", "FACTORY_PROD_ANTHROPIC_KEY": "x"})
    assert assert_process_safe({"FACTORY_ENV": "development"}) == "development"
    assert assert_process_safe({"FACTORY_ENV": "production", "FACTORY_PROD_X": "x"}) == "production"
    with pytest.raises(EnvironmentViolation):
        assert_process_safe({"FACTORY_ENV": "staging"})


def test_process_refuses_database_of_other_environment(conn: psycopg.Connection) -> None:
    with pytest.raises(EnvironmentViolation, match="no environment mark"):
        assert_database_matches(conn, "development")
    mark_database(conn, "production", actor="stephan")
    with pytest.raises(EnvironmentViolation, match="development process refused"):
        assert_database_matches(conn, "development")
    with pytest.raises(EnvironmentViolation, match="already marked"):
        mark_database(conn, "development", actor="someone")
    assert_database_matches(conn, "production")
