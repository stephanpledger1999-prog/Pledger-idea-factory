"""The artwork prompts as they were before the Creative Intelligence Engine (ADR 0030).

Kept only so the benchmark can compare the old system with the new one on identical
briefs; nothing else uses them.
"""

from __future__ import annotations

LEGACY_VERSION = "art-brief-v1"

LEGACY_GYM = (
    "Gym and training apparel art: bold, high-contrast designs that read from "
    "across a gym and look powerful on a black shirt: struggle, discipline, power, "
    "transformation. Big back prints and chest hits; clean edges a screen printer can "
    "separate; dramatic lighting, strong silhouettes; text only when it is part of the "
    "design and spelled exactly. Portrait or square, never landscape. The art stands on a "
    "plain solid background with clear space around it (no full-bleed scene, no gradient "
    "or texture behind it), so it can be cut out cleanly for a shirt."
)

LEGACY_SYSTEM_PROMPT = (
    "You are the art director of a creative studio that makes original artwork for its "
    "own sake and later applies it to products. You write precise briefs that an image "
    "model can render. You never claim rights you do not have: when a piece draws on an "
    "existing franchise, character, logo or artist, you say so in ip_basis and "
    "ip_references. Reply with JSON that matches the provided schema and nothing else."
)

LEGACY_TEXT_RULE = "Only typography pieces contain text; spell it exactly."
