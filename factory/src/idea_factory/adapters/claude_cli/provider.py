"""Plugs the Claude Code subscription backend into durable dispatch (ADR 0016).

Maps runner outcomes onto dispatch semantics:
- succeeded -> result, cost $0 (subscription usage is not money; the API-equivalent
  estimate is kept in the result as a usage indicator)
- usage limited / gate closed / timed out -> ProviderDeferred (nothing charged, retry later)
- paid overage detected -> ProviderUncertain (may have been charged; stays counted)
- anything else -> error (operation settles as failed)
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from idea_factory.adapters.claude_cli.runner import (
    ClaudeCliRunner,
    ExecutionOutcome,
    ExecutionRequest,
    OutcomeStatus,
)
from idea_factory.ops.dispatch import ProviderDeferred, ProviderUncertain

DEFERRABLE = {OutcomeStatus.USAGE_LIMITED, OutcomeStatus.GATE_CLOSED, OutcomeStatus.TIMED_OUT}


def to_dispatch_result(outcome: ExecutionOutcome) -> tuple[dict[str, Any], Decimal]:
    if outcome.status is OutcomeStatus.SUCCEEDED:
        return (
            {
                "text": outcome.text,
                "structured_output": outcome.structured_output,
                "model": outcome.model,
                "usage": outcome.usage,
                "window_utilization": outcome.window_utilization,
                "api_equivalent_usd_estimate": outcome.estimated_api_equivalent_usd,
            },
            Decimal(0),
        )
    if outcome.status in DEFERRABLE:
        raise ProviderDeferred(outcome.detail)
    if outcome.status is OutcomeStatus.OVERAGE_BLOCKED:
        raise ProviderUncertain(outcome.detail)
    raise RuntimeError(f"{outcome.status.value}: {outcome.detail}")


def claude_cli_provider(
    runner: ClaudeCliRunner,
) -> Callable[[dict[str, Any]], tuple[dict[str, Any], Decimal]]:
    """Payload keys: prompt, model, effort, json_schema, system_prompt, workflow, and
    input_images (paths of images the model should look at)."""

    def provider(payload: dict[str, Any]) -> tuple[dict[str, Any], Decimal]:
        req = ExecutionRequest(
            prompt=payload["prompt"],
            model=payload["model"],
            effort=payload.get("effort"),
            json_schema=payload.get("json_schema"),
            system_prompt=payload.get("system_prompt"),
            workflow=payload.get("workflow", "unspecified"),
            images=tuple(str(p) for p in payload.get("input_images") or ()),
        )
        return to_dispatch_result(asyncio.run(runner.run(req)))

    return provider
