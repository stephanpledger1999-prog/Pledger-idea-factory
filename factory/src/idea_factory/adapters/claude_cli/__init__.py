"""Subscription backend: the official Claude Code CLI in headless mode (ADR 0016).

Proof of concept. Verified against a simulated CLI and the real CLI's
unauthenticated output; not yet verified against a real subscription sign-in.
"""

from idea_factory.adapters.claude_cli.gate import GateState, HeadroomPolicy, UsageGate
from idea_factory.adapters.claude_cli.runner import (
    ClaudeCliConfig,
    ClaudeCliRunner,
    ExecutionOutcome,
    ExecutionRequest,
    OutcomeStatus,
)

__all__ = [
    "ClaudeCliConfig",
    "ClaudeCliRunner",
    "ExecutionOutcome",
    "ExecutionRequest",
    "GateState",
    "HeadroomPolicy",
    "OutcomeStatus",
    "UsageGate",
]
