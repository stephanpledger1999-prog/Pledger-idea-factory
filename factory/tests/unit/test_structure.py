"""Structure labels and generation strategies (ADR 0018)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from idea_factory.generation.prompts import ConstraintCard, build_prompt
from idea_factory.generation.strategies import STRATEGIES
from idea_factory.knowledge.ideas import Lane
from idea_factory.knowledge.structure import (
    StructureLabel,
    build_label_prompt,
    describe,
    labels_json_schema,
    parse_labels,
    signature,
)

LABEL = {
    "ref": 0,
    "archetype": "matched_set_or_bundle",
    "personalization": "name_or_text",
    "object_count": "three_plus",
    "audience_specificity": "niche",
    "value_driver": "sentimental",
    "novelty_axis": "new_audience",
}


def test_signature_ignores_wording_and_includes_product_type() -> None:
    a = StructureLabel.model_validate(LABEL)
    assert signature(a, "keepsake") == (
        "matched_set_or_bundle|name_or_text|three_plus|niche|sentimental|keepsake"
    )
    assert signature(LABEL, "keepsake") == signature(a, "keepsake")
    words = describe(signature(a, "keepsake"))
    assert "several objects" in words
    assert "niche audience" in words


def test_labels_are_validated_and_unknown_refs_dropped() -> None:
    good = parse_labels({"labels": [LABEL, {**LABEL, "ref": 7}]}, {0})
    assert [lab.ref for lab in good] == [0]
    with pytest.raises(ValidationError):
        parse_labels({"labels": [{**LABEL, "archetype": "gift"}]}, {0})
    schema = labels_json_schema(3)
    assert schema["properties"]["labels"]["minItems"] == 3


def test_label_prompt_lists_each_idea_with_ref() -> None:
    p = build_label_prompt([{"ref": 0, "title": "A", "summary": "s", "product_type": "keepsake"}])
    assert "ref 0: A [keepsake] - s" in p


def test_every_strategy_builds_a_prompt_with_its_guidance() -> None:
    for name, strat in STRATEGIES.items():
        card = ConstraintCard(Lane.ADJACENT, 5, "profile", strategy=name)
        prompt = build_prompt(card)
        assert strat.guidance in prompt
        assert "different in structure" in prompt


def test_overused_structures_are_named_in_the_prompt() -> None:
    card = ConstraintCard(
        Lane.ADJACENT, 5, "profile", overused_structures=("matched set for a niche audience",)
    )
    assert "matched set for a niche audience" in build_prompt(card)
    with pytest.raises(ValueError, match="unknown strategy"):
        ConstraintCard(Lane.ADJACENT, 5, "profile", strategy="nope")
