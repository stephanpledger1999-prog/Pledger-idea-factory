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
    """Payload keys: prompt, input_images (absolute paths), workflow, analyze.

    With `analyze` true the call looks at the input images and answers in text (visual
    analysis, exclusion checks): no image is expected, and any image made is not kept.
    """

    def provider(payload: dict[str, Any]) -> tuple[dict[str, Any], Decimal]:
        req = ImageRequest(
            prompt=payload["prompt"],
            workflow=payload.get("workflow", "visual_concept"),
            input_images=tuple(Path(p) for p in payload.get("input_images", [])),
        )
        out = asyncio.run(runner.run(req))
        if payload.get("analyze"):
            if out.status in (CodexStatus.SUCCEEDED, CodexStatus.NO_IMAGE) and out.agent_messages:
                return (
                    {
                        "text": out.agent_messages[-1],
                        "agent_messages": out.agent_messages[-3:],
                        "thread_id": out.thread_id,
                        "usage": out.usage,
                        "model": runner.cfg.model,
                        "images": [],
                    },
                    Decimal(0),
                )
            if out.status in DEFERRABLE:
                raise ProviderDeferred(out.detail)
            raise RuntimeError(f"{out.status.value}: {out.detail or 'no answer'}")
        if out.status is CodexStatus.SUCCEEDED:
            # Codex can save intermediate renders in the same thread folder (seen on an edit
            # 2026-12-09: an unchanged re-render, then the real edit). Keep only the newest.
            final = out.images[-1]
            stored = [store_file(asset_root, Path(final)).as_dict()]
            return (
                {
                    "images": stored,
                    "discarded_intermediates": out.images[:-1],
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
