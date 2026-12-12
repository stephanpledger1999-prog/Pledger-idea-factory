"""Execution routing (E-12) and the shared usage gate (E-11)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from idea_factory.adapters.claude_cli.events import RateLimitEvent, UsageWindow
from idea_factory.adapters.claude_cli.gate import GateState
from idea_factory.ops.routing import Route, authorize_backend, resolve, save_route
from idea_factory.ops.usage_gate import PgUsageGate

pytestmark = pytest.mark.integration
ENV = "development"
SUB, API, LOCAL = "claude_cli_subscription", "anthropic_api", "local"


def configure(conn: psycopg.Connection, *, allow_cross: bool = False) -> None:
    authorize_backend(conn, ENV, SUB, "subscription_usage", authorized_by="stephan", enabled=True)
    authorize_backend(conn, ENV, LOCAL, "infrastructure", authorized_by="stephan", enabled=True)
    authorize_backend(conn, ENV, API, "metered_api", authorized_by=None, enabled=False)
    save_route(
        conn,
        ENV,
        Route(
            workflow="discovery",
            primary_backend=SUB,
            model="sonnet",
            effort="low",
            fallbacks=(
                {"backend": API, "model": "claude-sonnet-5-5"},
                {"backend": LOCAL, "model": "qwen"},
            ),
            allow_automatic_fallback=allow_cross,
        ),
        updated_by="stephan",
    )


def test_primary_used_when_available(conn: psycopg.Connection) -> None:
    configure(conn)
    d = resolve(conn, ENV, "discovery")
    assert d.target is not None
    assert (d.target.backend, d.target.model, d.target.effort) == (SUB, "sonnet", "low")


def test_unauthorized_paid_backend_never_chosen_even_if_cross_fallback_allowed(
    conn: psycopg.Connection,
) -> None:
    configure(conn, allow_cross=True)
    d = resolve(conn, ENV, "discovery", gate_open=lambda b: b != SUB)
    assert d.target is not None
    assert d.target.backend == LOCAL  # API skipped: not authorized
    assert any("anthropic_api: not authorized" in s for s in d.skipped)


def test_cross_class_fallback_needs_explicit_permission(conn: psycopg.Connection) -> None:
    configure(conn, allow_cross=False)
    authorize_backend(conn, ENV, API, "metered_api", authorized_by="stephan", enabled=True)
    d = resolve(conn, ENV, "discovery", gate_open=lambda b: b != SUB)
    assert d.waiting  # API and local are other billing classes; not allowed automatically
    assert "work waits" in d.reason


def test_authorized_cross_fallback_used_when_allowed(conn: psycopg.Connection) -> None:
    configure(conn, allow_cross=True)
    authorize_backend(conn, ENV, API, "metered_api", authorized_by="stephan", enabled=True)
    d = resolve(conn, ENV, "discovery", gate_open=lambda b: b != SUB)
    assert d.target is not None
    assert d.target.backend == API


def test_missing_route_waits(conn: psycopg.Connection) -> None:
    assert resolve(conn, ENV, "nothing").waiting


def test_authorization_changes_are_audited(conn: psycopg.Connection) -> None:
    configure(conn)
    actions = [r[0] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")]
    assert actions.count("backend.authorization") == 3
    assert "route.save" in actions


# E-11
def test_gate_state_shared_between_connections(db_url: str) -> None:
    now = datetime(2026, 12, 9, 12, tzinfo=UTC)
    with (
        psycopg.connect(db_url, autocommit=True) as a,
        psycopg.connect(db_url, autocommit=True) as b,
    ):
        gate_a = PgUsageGate(a, ENV, SUB, clock=lambda: now)
        gate_b = PgUsageGate(b, ENV, SUB, clock=lambda: now)
        event = RateLimitEvent(
            "allowed",
            "five_hour",
            None,
            None,
            False,
            {},
            {"seven_day": UsageWindow(0.55, now + timedelta(days=2))},
        )
        gate_a.observe(event)
        decision = gate_b.check()
        assert decision.state is GateState.SUSPENDED_UNTIL
        assert decision.until == now + timedelta(days=2)
        history = b.execute("SELECT state, window_utilization FROM usage_gate_event").fetchall()
        assert history == [("suspended_until", {"seven_day": 0.55})]


def test_gate_survives_restart_and_reopens_at_reset(db_url: str) -> None:
    now = [datetime(2026, 12, 9, 12, tzinfo=UTC)]
    with psycopg.connect(db_url, autocommit=True) as c:
        PgUsageGate(c, ENV, SUB, clock=lambda: now[0]).observe_limit_error(
            now[0] + timedelta(hours=1)
        )
    with psycopg.connect(db_url, autocommit=True) as c:  # "restarted" worker
        gate = PgUsageGate(c, ENV, SUB, clock=lambda: now[0])
        assert not gate.check().allowed
        now[0] += timedelta(hours=1)
        assert gate.check().allowed
        assert c.execute("SELECT state FROM usage_gate").fetchone() == ("open",)


def test_manual_suspension_persists_until_person_resumes(conn: psycopg.Connection) -> None:
    gate = PgUsageGate(conn, ENV, SUB)
    gate.suspend_manual("paid overage")
    assert PgUsageGate(conn, ENV, SUB).check().state is GateState.SUSPENDED_MANUAL
    gate.resume_manual("stephan checked the account")
    assert PgUsageGate(conn, ENV, SUB).check().allowed


def test_routing_skips_backend_with_closed_shared_gate(conn: psycopg.Connection) -> None:
    configure(conn)
    PgUsageGate(conn, ENV, SUB).suspend_manual("test")
    d = resolve(
        conn, ENV, "discovery", gate_open=lambda b: PgUsageGate(conn, ENV, b).check().allowed
    )
    assert d.waiting
    assert any("usage gate closed" in s for s in d.skipped)


def test_headroom_setting_raises_the_share_and_pause_reads_plainly(
    conn: psycopg.Connection,
) -> None:
    from psycopg.types.json import Jsonb

    from idea_factory.ops.usage_gate import claude_paused

    now = datetime(2026, 12, 12, 5, tzinfo=UTC)
    event = RateLimitEvent(
        "allowed",
        "five_hour",
        None,
        None,
        False,
        {},
        {"five_hour": UsageWindow(0.7, now + timedelta(hours=1))},
    )
    # The default 60% share pauses at 70% used, and new runs wait instead of failing.
    PgUsageGate(conn, ENV, "claude_cli", clock=lambda: now).observe(event)
    reason = claude_paused(conn, ENV, now=now)
    assert reason is not None
    assert reason.startswith("Claude is paused until ")
    assert claude_paused(conn, ENV, now=now + timedelta(hours=2)) is None  # window reset
    # A person allows 90%: lifting the pause holds at 70% used.
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by)
           VALUES (%s, 'usage.headroom', %s, 'stephan')""",
        (ENV, Jsonb({"five_hour": 0.9, "seven_day": 2.0})),  # out-of-range values are ignored
    )
    gate = PgUsageGate(conn, ENV, "claude_cli", clock=lambda: now)
    gate.resume_manual("stephan: unpause")
    gate.observe(event)
    assert gate.check().allowed
    assert claude_paused(conn, ENV, now=now) is None
    from idea_factory.ops.usage_gate import headroom_policy

    assert headroom_policy(conn, ENV).max_utilization == {"five_hour": 0.9, "seven_day": 0.5}


def test_raising_the_share_lifts_only_a_usage_pause(conn: psycopg.Connection) -> None:
    from idea_factory.ops.usage_gate import claude_paused, headroom_policy, save_headroom

    now = datetime.now(UTC)
    event = RateLimitEvent(
        "allowed",
        "five_hour",
        None,
        None,
        False,
        {},
        {"five_hour": UsageWindow(0.7, now + timedelta(hours=1))},
    )
    PgUsageGate(conn, ENV, "claude_cli").observe(event)
    assert claude_paused(conn, ENV) is not None
    # Lowering or keeping a share leaves the pause.
    save_headroom(conn, ENV, {"seven_day": 0.4}, "stephan")
    assert claude_paused(conn, ENV) is not None
    # Raising one lifts it so the next call checks against the new share.
    save_headroom(conn, ENV, {"five_hour": 0.9}, "stephan")
    assert claude_paused(conn, ENV) is None
    assert headroom_policy(conn, ENV).max_utilization == {"five_hour": 0.9, "seven_day": 0.4}
    # Not raised above the usage it saw (70%): the pause stays.
    save_headroom(conn, ENV, {"five_hour": 0.6}, "stephan")
    PgUsageGate(conn, ENV, "claude_cli").observe(event)
    save_headroom(conn, ENV, {"five_hour": 0.65}, "stephan")
    assert claude_paused(conn, ENV) is not None
    # Both windows over their shares: raising only the weekly one keeps the pause.
    PgUsageGate(conn, ENV, "claude_cli").resume_manual("reset for test")
    save_headroom(conn, ENV, {"five_hour": 0.6, "seven_day": 0.5}, "stephan")
    both = RateLimitEvent(
        "allowed",
        "five_hour",
        None,
        None,
        False,
        {},
        {
            "five_hour": UsageWindow(0.8, now + timedelta(hours=1)),
            "seven_day": UsageWindow(0.7, now + timedelta(days=2)),
        },
    )
    PgUsageGate(conn, ENV, "claude_cli").observe(both)
    save_headroom(conn, ENV, {"seven_day": 0.9}, "stephan")
    assert claude_paused(conn, ENV) is not None
    save_headroom(conn, ENV, {"five_hour": 0.9}, "stephan")
    assert claude_paused(conn, ENV) is None
    # Claude's own limit (a rejected call) is not the factory's share: raising keeps it.
    PgUsageGate(conn, ENV, "claude_cli").resume_manual("reset for test")
    rejected = RateLimitEvent(
        "rejected", "five_hour", None, now + timedelta(hours=1), False, {}, {}
    )
    PgUsageGate(conn, ENV, "claude_cli").observe(rejected)
    save_headroom(conn, ENV, {"five_hour": 0.9}, "stephan")
    assert claude_paused(conn, ENV) is not None
    # A pause a person set stays, whatever the share.
    PgUsageGate(conn, ENV, "claude_cli").suspend_manual("stephan: break")
    save_headroom(conn, ENV, {"five_hour": 0.95}, "stephan")
    assert claude_paused(conn, ENV) == "Claude is paused in Settings until a person resumes it"
    with pytest.raises(ValueError, match="between"):
        save_headroom(conn, ENV, {"five_hour": 0.05}, "stephan")
