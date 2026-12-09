"""Plugs the Codex image backend into durable dispatch (ADR 0017).

- succeeded -> new images copied into the asset store; cost $0 (plan usage is not money)
- usage limited / gate closed / timed out -> ProviderDeferred (queue waits, nothing charged)
- not signed in with ChatGPT, sign-in problem, no image, other failure -> error
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

from idea_factory.adapters.codex_cli.runner import CodexRunner, CodexStatus, ImageRequest
from idea_factory.knowledge.assets import store_file
from idea_factory.ops.dispatch import ProviderDeferred

DEFERRABLE = {CodexStatus.USAGE_LIMITED, CodexStatus.GATE_CLOSED, CodexStatus.TIMED_OUT}


def codex_image_provider(
    runner: CodexRunner, asset_root: Path
) -> Callable[[dict[str, Any]], tuple[dict[str, Any], Decimal]]:
    """Payload keys: prompt, input_images (absolute paths), workflow."""

    def provider(payload: dict[str, Any]) -> tuple[dict[str, Any], Decimal]:
        req = ImageRequest(
            prompt=payload["prompt"],
            workflow=payload.get("workflow", "visual_concept"),
            input_images=tuple(Path(p) for p in payload.get("input_images", [])),
        )
        out = asyncio.run(runner.run(req))
        if out.status is CodexStatus.SUCCEEDED:
            stored = [store_file(asset_root, Path(p)).as_dict() for p in out.images]
            return (
                {
                    "images": stored,
                    "thread_id": out.thread_id,
                    "usage": out.usage,
                    "agent_messages": out.agent_messages[-3:],
                    "model": runner.cfg.model,
                },
                Decimal(0),
            )
        if out.status in DEFERRABLE:
            raise ProviderDeferred(out.detail)
        raise RuntimeError(f"{out.status.value}: {out.detail}")

    return provider
