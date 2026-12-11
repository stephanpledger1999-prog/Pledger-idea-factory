"""Prompts for raw discovery. Versioned: every stored idea records PROMPT_VERSION."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from idea_factory.generation.strategies import get as get_strategy
from idea_factory.knowledge.ideas import Lane

PROMPT_VERSION = "raw-discovery-v5"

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
    "You are the raw discovery stage of a creative research system for a creative "
    "manufacturing business: customization, engraving, printing, apparel, art and brands. "
    "You propose original ideas with real creative ambition. You never claim that "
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
    strategy: str = "gift_product"
    # Structures that are already over-represented, described in words, to steer away from.
    overused_structures: Sequence[str] = field(default_factory=tuple)
    offer: bool = False  # each idea says what it sells and which machine makes each item

    def __post_init__(self) -> None:
        if not 1 <= self.count <= 20:
            raise ValueError("count must be between 1 and 20")
        get_strategy(self.strategy)


def build_prompt(card: ConstraintCard) -> str:
    strategy = get_strategy(card.strategy)
    parts = [
        f"Business profile:\n{card.business_profile.strip()}",
        f"Strategy for this batch: {strategy.label}. {strategy.guidance}",
        LANE_GUIDANCE[card.lane],
        f"Propose exactly {card.count} ideas. Make them different in structure, not only in "
        "wording: vary the kind of thing, who it is for, why people want it and how it "
        "is made. Do not give several ideas the same shape with a different audience.",
    ]
    if card.focus:
        parts.append(f"Focus: {card.focus.strip()}")
    if card.overused_structures:
        listed = "; ".join(list(card.overused_structures)[:8])
        parts.append(
            "These idea structures are already over-represented in the library. Do not "
            f"produce more ideas with these structures: {listed}."
        )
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
        "is, what makes it distinctive and (only if it is personalized) how, product_type, "
        "occasions ('none' when it is not tied to an occasion), audiences, the media it "
        "could be made with, a price_band, one or two short suggested theme names, and "
        "one to eight labelled claims (for example likely price, effort to make, who buys it). "
        "Label a claim 'estimate' only when you include its inputs, for example "
        '{"material_cost_usd": 8, "markup": 3}; a price you cannot calculate is an '
        "'assumption'. "
        'Return {"ideas": [...]}.'
    )
    if card.offer:
        parts.append(
            "Each idea is a business concept the shop can sell with the selected equipment. "
            "Also give `offer`: `buyers` (who would buy it and why), `design_direction` (what "
            "the designs look like: subject, style, palette, typography), `items` (each "
            "product to sell, with `design` describing its artwork and `equipment` naming "
            "the machine or add-on from the equipment list that makes it, exactly as named "
            "there) and optional `services` (for example custom orders or event packages). "
            "Every item must be makeable with the listed equipment within its stated "
            "capabilities; never invent a new tool, machine or process."
        )
    return "\n\n".join(parts)
