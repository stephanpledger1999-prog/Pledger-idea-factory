"""Usage gate shared by all workers, persisted in Postgres (ADR 0016; acceptance E-11).

Each call locks the backend's usage_gate row, loads it into the decision logic of
`UsageGate`, applies the change, and saves the new state plus a history event in the
same transaction. Has the same interface as `UsageGate`, so `ClaudeCliRunner` can use it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.adapters.claude_cli.events import RateLimitEvent
from idea_factory.adapters.claude_cli.gate import GateDecision, GateState, HeadroomPolicy, UsageGate

HEADROOM_SETTING = "usage.headroom"  # {"five_hour": 0.6, "seven_day": 0.5}
HEADROOM_RANGE = (0.1, 0.95)
# The reason UsageGate.observe gives when usage reaches the factory's own share.
HEADROOM_PAUSE = re.compile(r"(\w+) utilization (\d+)% reached headroom limit \d+%")


def headroom_policy(conn: psycopg.Connection, environment: str) -> HeadroomPolicy:
    """The share of each Claude limit window the factory may use: the defaults, with any
    window a person set in the `usage.headroom` setting (0.1 to 0.95 each)."""
    policy = HeadroomPolicy()
    row = conn.execute(
        "SELECT value FROM setting WHERE environment = %s AND key = %s",
        (environment, HEADROOM_SETTING),
    ).fetchone()
    if row is None or not isinstance(row[0], dict):
        return policy
    lo, hi = HEADROOM_RANGE
    limits = dict(policy.max_utilization)
    for window, value in row[0].items():
        if window in limits and isinstance(value, int | float) and lo <= value <= hi:
            limits[window] = float(value)
    return HeadroomPolicy(max_utilization=limits)


def save_headroom(
    conn: psycopg.Connection, environment: str, limits: dict[str, float], by: str
) -> HeadroomPolicy:
    """Save the share of each window the factory may use (0.1 to 0.95 each).

    When a share goes up while Claude is paused because the factory reached its old
    share, the pause is lifted so the next call checks again against the new share
    (Claude reports usage on every call and the gate closes again if it is still over).
    A pause a person set stays."""
    lo, hi = HEADROOM_RANGE
    for window, value in limits.items():
        if window not in HeadroomPolicy().max_utilization:
            raise ValueError(f"unknown window {window}")
        if not lo <= value <= hi:
            raise ValueError(f"{window} must be between {lo:.0%} and {hi:.0%}")
    before = headroom_policy(conn, environment).max_utilization
    merged = {**before, **{k: float(v) for k, v in limits.items()}}
    conn.execute(
        """INSERT INTO setting (environment, key, value, updated_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (environment, key) DO UPDATE
           SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (environment, HEADROOM_SETTING, Jsonb(merged), by),
    )
    raised = sorted(k for k, v in merged.items() if v > before.get(k, 0))
    if raised:
        shares = ", ".join(f"{k.replace('_', '-')} {merged[k]:.0%}" for k in raised)
        PgUsageGate(conn, environment, "claude_cli").resume_usage_pause(
            merged, f"{by}: share raised ({shares}); checking again"
        )
    return HeadroomPolicy(max_utilization=merged)


class PgUsageGate:
    def __init__(
        self,
        conn: psycopg.Connection,
        environment: str,
        backend: str,
        policy: HeadroomPolicy | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._conn, self._env, self._backend = conn, environment, backend
        self._policy = policy or headroom_policy(conn, environment)
        self._clock = clock or (lambda: datetime.now(tz=UTC))
        conn.execute(
            """INSERT INTO usage_gate (environment, backend) VALUES (%s, %s)
               ON CONFLICT DO NOTHING""",
            (environment, backend),
        )

    def _apply(
        self, change: Callable[[UsageGate], object], utilization: dict[str, float] | None = None
    ) -> GateDecision:
        with self._conn.transaction():
            row = self._conn.execute(
                """SELECT state, until, reason, backoff_level FROM usage_gate
                   WHERE environment = %s AND backend = %s FOR UPDATE""",
                (self._env, self._backend),
            ).fetchone()
            assert row is not None  # noqa: S101 (created in __init__)
            gate = UsageGate(self._policy, self._clock)
            gate.restore(GateState(row[0]), row[1], row[2], row[3])
            before = gate.snapshot()
            change(gate)
            decision = gate.check()
            after = gate.snapshot()
            if after != before:
                self._conn.execute(
                    """UPDATE usage_gate SET state = %s, until = %s, reason = %s,
                              backoff_level = %s, updated_at = now()
                       WHERE environment = %s AND backend = %s""",
                    (after[0].value, after[1], after[2], after[3], self._env, self._backend),
                )
                self._conn.execute(
                    """INSERT INTO usage_gate_event
                         (environment, backend, state, until, reason, window_utilization)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (
                        self._env,
                        self._backend,
                        after[0].value,
                        after[1],
                        after[2],
                        Jsonb(utilization or {}),
                    ),
                )
            return decision

    def check(self) -> GateDecision:
        return self._apply(lambda g: None)

    def observe(self, event: RateLimitEvent) -> None:
        util = {
            k: w.utilization
            for k, w in event.window_utilizations().items()
            if w.utilization is not None
        }
        self._apply(lambda g: g.observe(event), util)

    def observe_limit_error(self, resets_at: datetime | None = None) -> None:
        self._apply(lambda g: g.observe_limit_error(resets_at))

    def suspend_manual(self, reason: str) -> None:
        self._apply(lambda g: g.suspend_manual(reason))

    def resume_manual(self, reason: str = "resumed by a person") -> None:
        self._apply(lambda g: g.resume_manual(reason))

    def resume_usage_pause(self, limits: dict[str, float], reason: str) -> None:
        """Lift the gate only if it is closed because the factory reached its own share and
        every window's last reported usage is now below its new share. A pause from
        Claude's real limit, a rate-limit error, overage or a person stays. Checked under
        the row lock, so a pause set at the same moment stays too."""

        def change(g: UsageGate) -> None:
            state, _, why, _ = g.snapshot()
            if state is not GateState.SUSPENDED_UNTIL or not HEADROOM_PAUSE.fullmatch(why):
                return
            # The usage Claude last reported for every window (saved with each event).
            row = self._conn.execute(
                """SELECT window_utilization FROM usage_gate_event
                   WHERE environment = %s AND backend = %s AND window_utilization <> '{}'
                   ORDER BY id DESC LIMIT 1""",
                (self._env, self._backend),
            ).fetchone()
            used: dict[str, float] = dict(row[0]) if row and isinstance(row[0], dict) else {}
            hit = HEADROOM_PAUSE.fullmatch(why)
            assert hit is not None  # noqa: S101 (matched above)
            used.setdefault(hit.group(1), int(hit.group(2)) / 100)
            if all(u < limits.get(w, 1.0) for w, u in used.items() if w in limits):
                g.resume_manual(reason)

        self._apply(change)


def _clock_time(at: datetime) -> str:
    """A time on this computer's clock, like 11:50 PM."""
    return at.astimezone().strftime("%I:%M %p").lstrip("0")


def claude_paused(
    conn: psycopg.Connection, environment: str, now: datetime | None = None
) -> str | None:
    """Why Claude can't take new work now (the usage gate is closed), or None.

    Every run starts with Claude, so a run started during a pause would only fail; it
    waits in line instead and starts by itself when the pause ends."""
    row = conn.execute(
        "SELECT state, until FROM usage_gate WHERE environment = %s AND backend = 'claude_cli'",
        (environment,),
    ).fetchone()
    if row is None or row[0] == "open":
        return None
    state, until = row
    if state == "suspended_until":
        if until is None:
            return "Waiting for the Claude usage pause to end"
        if until <= (now or datetime.now(UTC)):
            return None  # the window has reset; the next call reopens the gate
        return (
            f"Claude is paused until {_clock_time(until)} (the factory's share of your "
            "Claude allowance is used up for now)"
        )
    return "Claude is paused in Settings until a person resumes it"
