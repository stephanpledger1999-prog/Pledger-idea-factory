from decimal import Decimal

import pytest

from idea_factory.adapters.claude_cli.provider import to_dispatch_result
from idea_factory.adapters.claude_cli.runner import ExecutionOutcome, OutcomeStatus
from idea_factory.ops.dispatch import ProviderDeferred, ProviderUncertain


def outcome(status: OutcomeStatus, **kw: object) -> ExecutionOutcome:
    return ExecutionOutcome("r1", status, "detail", **kw)  # type: ignore[arg-type]


def test_success_costs_nothing_and_keeps_estimate_as_indicator() -> None:
    result, cost = to_dispatch_result(
        outcome(
            OutcomeStatus.SUCCEEDED, structured_output={"a": 1}, estimated_api_equivalent_usd=0.04
        )
    )
    assert cost == Decimal(0)
    assert result["structured_output"] == {"a": 1}
    assert result["api_equivalent_usd_estimate"] == 0.04


@pytest.mark.parametrize(
    "status", [OutcomeStatus.USAGE_LIMITED, OutcomeStatus.GATE_CLOSED, OutcomeStatus.TIMED_OUT]
)
def test_limits_and_timeouts_defer(status: OutcomeStatus) -> None:
    with pytest.raises(ProviderDeferred):
        to_dispatch_result(outcome(status))


def test_overage_is_uncertain() -> None:
    with pytest.raises(ProviderUncertain):
        to_dispatch_result(outcome(OutcomeStatus.OVERAGE_BLOCKED))


@pytest.mark.parametrize(
    "status",
    [OutcomeStatus.AUTH_FAILED, OutcomeStatus.PAID_CREDENTIAL_DETECTED, OutcomeStatus.FAILED],
)
def test_other_failures_are_errors(status: OutcomeStatus) -> None:
    with pytest.raises(RuntimeError, match=status.value):
        to_dispatch_result(outcome(status))
