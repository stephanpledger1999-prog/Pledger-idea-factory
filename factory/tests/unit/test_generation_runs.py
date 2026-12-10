"""Run configuration helpers that need no database (ADR 0020)."""

from __future__ import annotations

from idea_factory.generation.run_engine import _estimate, brand_calls
from idea_factory.generation.runs import GenerationConfig, Slice, action_config


def test_autonomy_keeps_its_authorized_output_types() -> None:
    base = {"project_id": "00000000-0000-0000-0000-000000000001", "output_types": ["ideas"]}
    assert action_config("complementary", base, keep_outputs=True).output_types == ["ideas"]
    # A contextual action on its own decides what it makes.
    assert action_config("complementary", base).output_types == ["artwork"]


def test_call_estimates_count_every_batch_and_item() -> None:
    cfg = GenerationConfig()
    # Eight artworks are two batches of four: briefs + check for each, then eight renders.
    assert _estimate(Slice("artwork", 8), cfg, False, "art") == 2 * 2 + 8
    assert _estimate(Slice("artwork", 8), cfg, True, "art") == 2 * 2 + 16
    assert _estimate(Slice("brand_identities", 2), cfg, True, "brand") == 2 * brand_calls(True)
    assert _estimate(Slice("universes", 3), cfg, False, "universe") == 15
