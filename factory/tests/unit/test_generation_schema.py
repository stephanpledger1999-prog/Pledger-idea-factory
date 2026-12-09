"""V-01: generated output is validated; malformed output never becomes an idea."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from idea_factory.generation.prompts import ConstraintCard, build_prompt
from idea_factory.generation.schema import batch_json_schema, parse_batch
from idea_factory.knowledge.ideas import Lane

GOOD: dict[str, Any] = {
    "title": "Engraved anniversary cutting board",
    "summary": "Walnut board with the couple's names and wedding date.",
    "description": "A walnut cutting board engraved with names, a date and a short verse, "
    "sold as a gift for milestone anniversaries.",
    "product_type": "home_decor",
    "occasions": ["anniversary"],
    "audiences": ["couples"],
    "media": ["laser_engraving"],
    "price_band": "25_to_75",
    "suggested_themes": ["Anniversary keepsakes"],
    "claims": [
        {
            "field": "price",
            "statement": "Buyers would pay about $45",
            "provenance": "assumption",
            "confidence": 0.4,
        },
        {
            "field": "time",
            "statement": "About 14 minutes to engrave",
            "provenance": "estimate",
            "confidence": 0.5,
            "inputs": {"area_cm2": 300, "speed_cm2_per_min": 21},
        },
    ],
}


def _item(**changes: Any) -> dict[str, Any]:
    item = copy.deepcopy(GOOD)
    item.update(changes)
    return item


def test_valid_batch_from_structured_output() -> None:
    parsed = parse_batch({"ideas": [GOOD, GOOD]})
    assert parsed.usable
    assert len(parsed.valid) == 2
    assert not parsed.invalid


def test_valid_batch_from_fenced_text() -> None:
    text = "```json\n" + json.dumps({"ideas": [GOOD]}) + "\n```"
    assert len(parse_batch(None, text).valid) == 1


@pytest.mark.parametrize(
    ("structured", "text", "kind"),
    [
        (None, None, "empty_output"),
        (None, "Here are some ideas: 1. Mug", "invalid_json"),
        ({"ideas": []}, None, "too_short"),
        ({"items": [GOOD]}, None, "missing"),
        ([GOOD], None, "model_type"),
    ],
)
def test_unusable_output_is_fatal(structured: Any, text: str | None, kind: str) -> None:
    parsed = parse_batch(structured, text)
    assert not parsed.usable
    assert parsed.fatal is not None
    assert any(kind in e["type"] for e in parsed.fatal)


@pytest.mark.parametrize(
    "bad",
    [
        _item(
            claims=[
                {
                    "field": "cost",
                    "statement": "Blank costs $6",
                    "provenance": "verified",
                    "confidence": 1,
                }
            ]
        ),
        _item(
            claims=[
                {
                    "field": "demand",
                    "statement": "Searches rise",
                    "provenance": "sourced",
                    "confidence": 0.9,
                }
            ]
        ),
        _item(product_type="spaceship"),
        _item(title=""),
        _item(occasions=[]),
        _item(claims=[]),
        _item(suggested_themes=["   "]),
        _item(extra_field="not allowed"),
        _item(
            claims=[{"field": "p", "statement": "abc", "provenance": "assumption", "confidence": 3}]
        ),
    ],
)
def test_invalid_items_are_isolated(bad: dict[str, Any]) -> None:
    parsed = parse_batch({"ideas": [GOOD, bad]})
    assert len(parsed.valid) == 1
    assert len(parsed.invalid) == 1
    assert parsed.invalid[0].index == 1


def test_items_over_the_limit_are_rejected() -> None:
    parsed = parse_batch({"ideas": [GOOD] * 3}, max_items=2)
    assert len(parsed.valid) == 2
    assert [e.index for e in parsed.invalid] == [2]


def test_json_schema_excludes_verified_and_sourced() -> None:
    schema = json.dumps(batch_json_schema(5))
    assert '"verified"' not in schema
    assert '"sourced"' not in schema
    assert batch_json_schema(5)["properties"]["ideas"]["maxItems"] == 5


def test_prompt_mentions_lane_count_and_avoid_list() -> None:
    prompt = build_prompt(
        ConstraintCard(
            lane=Lane.EXPERIMENTAL,
            count=4,
            business_profile="Engraving shop.",
            avoid_titles=["Old idea"],
        )
    )
    assert "Experimental lane" in prompt
    assert "exactly 4" in prompt
    assert "Old idea" in prompt
    with pytest.raises(ValueError, match="count"):
        ConstraintCard(lane=Lane.ADJACENT, count=0, business_profile="x")


def test_estimate_without_inputs_is_relabelled_as_assumption() -> None:
    item = _item(
        claims=[
            {
                "field": "price",
                "statement": "About $40 to $70",
                "provenance": "estimate",
                "confidence": 0.5,
            }
        ]
    )
    parsed = parse_batch({"ideas": [item]})
    assert len(parsed.valid) == 1
    claim = parsed.valid[0].claims[0]
    assert claim.provenance == "assumption"
    assert claim.relabelled
