"""Prompts for raw discovery. Versioned: every stored idea records PROMPT_VERSION."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from idea_factory.knowledge.ideas import Lane

PROMPT_VERSION = "raw-discovery-v3"

LANE_GUIDANCE = {
    Lane.ESTABLISHED: (
        "Established lane: products close to what personalization shops already sell well. "
        "Aim for a sharper angle, better personalization or an underserved occasion."
    ),
    Lane.ADJACENT: (
        "Adjacent lane: move one step away from familiar products, such as a new audience, "
        "a new material, a new occasion or a product-plus-service combination."
    ),
    Lane.EXPERIMENTAL: (
        "Experimental lane: unusual, speculative or category-creating ideas. Originality "
        "matters more than proven demand; label uncertain statements honestly."
    ),
}

SYSTEM_PROMPT = (
    "You are the raw discovery stage of a creative research system for a customization, "
    "engraving and printing business. You propose product ideas. You never claim that "
    "anything is verified, never invent sources or statistics, and never assume that any "
    "equipment is owned. Every claim you make is labelled: 'assumption' (stated without "
    "evidence), 'speculation' (exploratory) or 'estimate' (calculated, with its inputs). "
    "Reply with JSON that matches the provided schema and nothing else."
)


@dataclass(frozen=True)
class ConstraintCard:
    """What one generation call is asked to explore."""

    lane: Lane
    count: int
    business_profile: str
    focus: str | None = None  # e.g. an occasion, audience or theme to explore
    avoid_titles: Sequence[str] = field(default_factory=tuple)  # recent ideas, to reduce repeats
    existing_themes: Sequence[str] = field(default_factory=tuple)  # reuse before inventing

    def __post_init__(self) -> None:
        if not 1 <= self.count <= 20:
            raise ValueError("count must be between 1 and 20")


def build_prompt(card: ConstraintCard) -> str:
    parts = [
        f"Business profile:\n{card.business_profile.strip()}",
        LANE_GUIDANCE[card.lane],
        f"Propose exactly {card.count} distinct product ideas.",
    ]
    if card.focus:
        parts.append(f"Focus: {card.focus.strip()}")
    if card.avoid_titles:
        listed = json.dumps(list(card.avoid_titles)[:40], ensure_ascii=False)
        parts.append(f"Do not repeat or lightly reword these existing ideas: {listed}")
    if card.existing_themes:
        themes = json.dumps(list(card.existing_themes)[:40], ensure_ascii=False)
        parts.append(
            "Existing themes: " + themes + ". For suggested_themes, reuse one of these "
            "exactly when it fits; propose a new theme only for a genuinely different "
            "concept. Themes are broad groupings (for example 'Anniversary keepsakes'), "
            "not descriptions of a single product."
        )
    else:
        parts.append(
            "Themes are broad groupings (for example 'Anniversary keepsakes'), not "
            "descriptions of a single product."
        )
    parts.append(
        "For each idea give: title, a one or two sentence summary, a description of what it "
        "is and how it is personalized, product_type, occasions, audiences, the media it "
        "could be made with, a price_band, one or two short suggested theme names, and "
        "one to eight labelled claims (for example likely price, effort to make, who buys it). "
        "Label a claim 'estimate' only when you include its inputs, for example "
        '{"material_cost_usd": 8, "markup": 3}; a price you cannot calculate is an '
        "'assumption'. "
        'Return {"ideas": [...]}.'
    )
    return "\n\n".join(parts)
