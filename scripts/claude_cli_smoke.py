"""Real-subscription smoke test for the Claude Code CLI backend (ADR 0016, acceptance E-10).

Run this ON STEPHAN'S OWN MACHINE, after he has signed in to Claude Code with his
own subscription (`claude` then /login, or `claude auth login`). It makes two
small model calls through the factory adapter and prints what the CLI reported.

    cd factory
    uv run python ../scripts/claude_cli_smoke.py

It does not read, print or store any credential. Logs go to ./smoke-logs/.
It uses a little subscription usage (two short requests) and no paid API.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path

from idea_factory.adapters.claude_cli import (
    ClaudeCliConfig,
    ClaudeCliRunner,
    ExecutionRequest,
    OutcomeStatus,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 3,
        }
    },
    "required": ["ideas"],
}


async def main() -> int:
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        if os.environ.get(var):
            print(f"Note: {var} is set in this shell. The adapter does not pass it to the CLI.")
    binary = shutil.which("claude")
    if not binary:
        print("Claude Code CLI not found on PATH. Install it first.")
        return 2
    runner = ClaudeCliRunner(
        ClaudeCliConfig(binary=binary, timeout_s=180, log_dir=Path("smoke-logs"))
    )
    checks = [
        ExecutionRequest(
            prompt="Give three short names for a laser-engraved walnut keepsake box.",
            model="sonnet",
            effort="low",
            json_schema=SCHEMA,
            workflow="smoke_structured",
        ),
        ExecutionRequest(
            prompt="Reply with the single word: ready",
            model="haiku",
            effort="low",
            workflow="smoke_plain",
        ),
    ]
    ok = True
    for req in checks:
        out = await runner.run(req)
        print(f"\n[{req.workflow}] model={req.model} -> {out.status.value}: {out.detail}")
        print(f"  model used: {out.model}   duration: {out.duration_s:.1f}s   retries: {out.retries}")
        if out.structured_output is not None:
            print(f"  structured output: {out.structured_output}")
        elif out.text:
            print(f"  text: {out.text[:200]}")
        for info in out.rate_limits:
            print(
                f"  usage window {info.get('rateLimitType')}: status={info.get('status')} "
                f"utilization={info.get('utilization')} overage={info.get('isUsingOverage')}"
            )
        for name, util in out.window_utilization.items():
            print(f"  {name} utilization: {util:.0%}")
        if not out.rate_limits:
            print("  no usage-window information was reported")
        print(f"  API-equivalent estimate (not a charge): {out.estimated_api_equivalent_usd}")
        ok = ok and out.status is OutcomeStatus.SUCCEEDED
        if out.status is not OutcomeStatus.SUCCEEDED:
            break
    print(f"\nGate: {runner.gate.check()}")
    print(f"Logs: {Path('smoke-logs').resolve()}")
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
