"""Usage gate for the subscription backend (ADR 0016, section 3).

Decides whether new work may be dispatched to the Claude Code subscription backend.
It suspends on a hard limit (rejected), on configured headroom thresholds, and
indefinitely on paid overage until a person resumes it.

This class holds the decision logic and in-memory state. `idea_factory.ops.usage_gate`
wraps it with Postgres persistence so all workers share one gate (E-11).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol

from idea_factory.adapters.claude_cli.events import RateLimitEvent


class GateState(StrEnum):
    OPEN = "open"
    SUSPENDED_UNTIL = "suspended_until"  # resumes automatically at `until`
    SUSPENDED_MANUAL = "suspended_manual"  # only a person can resume


@dataclass(frozen=True)
class HeadroomPolicy:
    """Maximum utilization (0..1) the factory may use per limit window.

    Leaves the rest for Stephan's own interactive use. Values are configuration.
    """

    max_utilization: dict[str, float] = field(
        default_factory=lambda: {"five_hour": 0.6, "seven_day": 0.5}
    )
    unknown_reset_backoff: timedelta = timedelta(minutes=5)
    max_backoff: timedelta = timedelta(hours=1)


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    state: GateState
    until: datetime | None
    reason: str


class Gate(Protocol):
    """Interface shared by the in-memory and the Postgres-backed gate."""

    def check(self) -> GateDecision: ...
    def observe(self, event: RateLimitEvent) -> None: ...
    def observe_limit_error(self, resets_at: datetime | None = None) -> None: ...
    def suspend_manual(self, reason: str) -> None: ...
    def resume_manual(self, reason: str = ...) -> None: ...


class UsageGate:
    def __init__(
        self,
        policy: HeadroomPolicy | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._policy = policy or HeadroomPolicy()
        self._clock = clock or (lambda: datetime.now(tz=UTC))
        self._state = GateState.OPEN
        self._until: datetime | None = None
        self._reason = "open"
        self._consecutive_unknown = 0
        self.history: list[tuple[datetime, GateState, datetime | None, str]] = []

    def snapshot(self) -> tuple[GateState, datetime | None, str, int]:
        return self._state, self._until, self._reason, self._consecutive_unknown

    def restore(self, state: GateState, until: datetime | None, reason: str, level: int) -> None:
        self._state, self._until, self._reason, self._consecutive_unknown = (
            state,
            until,
            reason,
            level,
        )

    def check(self) -> GateDecision:
        now = self._clock()
        if self._state is GateState.SUSPENDED_UNTIL and self._until and now >= self._until:
            self._set(GateState.OPEN, None, "window reset reached; resumed automatically")
        return GateDecision(
            allowed=self._state is GateState.OPEN,
            state=self._state,
            until=self._until,
            reason=self._reason,
        )

    def observe(self, event: RateLimitEvent) -> None:
        """Feed every rate_limit_event from a run into the gate."""
        if event.is_using_overage or event.limit_type == "overage":
            if event.is_using_overage:
                self.suspend_manual("paid overage in use; stopped until a person resumes")
            return
        if event.status == "rejected":
            self._suspend_until(event.resets_at, f"{event.limit_type or 'usage'} limit reached")
            return
        for name, window in event.window_utilizations().items():
            threshold = self._policy.max_utilization.get(name)
            if (
                threshold is not None
                and window.utilization is not None
                and window.utilization >= threshold
            ):
                self._suspend_until(
                    window.resets_at or event.resets_at,
                    f"{name} utilization {window.utilization:.0%} "
                    f"reached headroom limit {threshold:.0%}",
                )

    def observe_limit_error(self, resets_at: datetime | None = None) -> None:
        """A run failed with a rate-limit error but no rate_limit_event."""
        self._suspend_until(resets_at, "rate limit error reported by the CLI")

    def suspend_manual(self, reason: str) -> None:
        self._set(GateState.SUSPENDED_MANUAL, None, reason)

    def resume_manual(self, reason: str = "resumed by a person") -> None:
        self._consecutive_unknown = 0
        self._set(GateState.OPEN, None, reason)

    def _suspend_until(self, resets_at: datetime | None, reason: str) -> None:
        if self._state is GateState.SUSPENDED_MANUAL:
            return  # never downgrade a manual stop
        now = self._clock()
        if resets_at is None or resets_at <= now:
            self._consecutive_unknown += 1
            backoff = min(
                self._policy.unknown_reset_backoff * (2 ** (self._consecutive_unknown - 1)),
                self._policy.max_backoff,
            )
            until = now + backoff
            reason += f"; reset time unknown, backing off {int(backoff.total_seconds())}s"
        else:
            self._consecutive_unknown = 0
            until = resets_at
        if self._until is not None and self._state is GateState.SUSPENDED_UNTIL:
            until = max(until, self._until)
        self._set(GateState.SUSPENDED_UNTIL, until, reason)

    def _set(self, state: GateState, until: datetime | None, reason: str) -> None:
        self._state, self._until, self._reason = state, until, reason
        self.history.append((self._clock(), state, until, reason))
