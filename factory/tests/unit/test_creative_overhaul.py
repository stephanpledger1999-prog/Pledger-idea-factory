"""Creative overhaul (ADR 0038): ambition, low-effort guard, rubric, verdicts, blind critic."""

from __future__ import annotations

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import critic as cr
from idea_factory.generation.creative import modes
from idea_factory.generation.creative import rubric as rb


def _findings() -> list[dict[str, str]]:
    return [
        {"dimension": d, "observation": "observed something real here", "assessment": "weak"}
        for d in cr.DIMENSIONS[:4]
    ]


def _concept(subject: str, visual: str = "") -> dict[str, object]:
    return {"hero_subject": subject, "visual_idea": visual, "fingerprint": {"subject": subject}}


def test_rubric_caps_sum_to_100() -> None:
    assert sum(c[1] for c in rb.CATEGORIES.values()) == 100
    assert rb.CATEGORIES["visual_impact"][1] == 20
    assert rb.CATEGORIES["commercial_desirability"][1] == 5


def test_ordinary_object_is_low_effort_for_statement_art() -> None:
    for subject in (
        "a sheet of graph paper with checkmarks",
        "an empty squat rack and its long shadow",
        "a closed doorway",
        "a compass on a table",
    ):
        got = amb.low_effort(_concept(subject), ambition="statement", output_type="apparel_graphic")
        assert got["flag"], subject
        assert got["penalty"] > 0


def test_living_subject_or_transformation_lifts_the_object() -> None:
    lifted = (
        "a titan gripping a colossal cracking clock face",
        "a winged man kneeling beside an empty chair in a ruined cathedral",
    )
    for subject in lifted:
        got = amb.low_effort(_concept(subject), ambition="statement")
        assert not got["flag"], subject


def test_minimalism_stays_available_for_marks_and_when_asked() -> None:
    c = _concept("a compass")
    assert not amb.low_effort(c, ambition="minimalist")["flag"]
    assert amb.default_ambition("logo", "") == "minimalist"
    assert amb.default_ambition("apparel", "back_only") == "statement"


def test_generic_slogans_are_caught() -> None:
    assert amb.generic_slogan("No pain, no gain") == "no pain no gain"
    assert amb.generic_slogan("He was not always a man of war.") is None


def test_targets_and_calibrated_target() -> None:
    assert rb.target_for("statement") == 80
    assert rb.target_for("minimalist") < 80
    assert rb.target_for("statement", 84) == 84


def test_decide_only_makes_verdicts_stricter() -> None:
    assert rb.decide("approve", 85, target=80)["verdict"] == "approve"
    assert rb.decide("approve", 75, target=80)["verdict"] == "minor_refinement"
    assert rb.decide("approve", 62, target=80)["verdict"] == "major_revision"
    assert rb.decide("approve", 50, target=80)["verdict"] == "replace_subject"
    assert rb.decide("approve", 35, target=80)["verdict"] == "abandon"
    # A strict critic is never softened by a good score.
    assert rb.decide("replace_composition", 90, target=80)["verdict"] == "replace_composition"
    # An ordinary object as the whole subject is replaced, unless minimalism is allowed.
    assert rb.decide("approve", 85, target=80, mundane=True)["verdict"] == "replace_subject"
    got = rb.decide("approve", 85, target=80, mundane=True, minimal_allowed=True)
    assert got["verdict"] == "approve"


def test_actions() -> None:
    assert rb.action("approve") == "keep"
    assert rb.action("minor_refinement") == "fix"
    assert rb.action("major_revision") == "recompose"
    assert rb.action("replace_composition") == "recompose"
    assert rb.action("replace_subject") == "replace"
    assert rb.action("abandon") == "replace"


def test_calibration_needs_enough_ratings() -> None:
    few = rb.calibrate([(70, 90), (60, 40)])
    assert few["suggested"] is None
    pairs = [(82, 92), (78, 92), (85, 85), (74, 85), (55, 30), (60, 40), (48, 30), (66, 45)]
    got = rb.calibrate(pairs)
    assert got["suggested"] is not None
    assert 50 <= got["suggested"] <= 92
    assert got["correlation"] > 0.5


def test_critic_reads_rubric_and_verdict_leniently() -> None:
    data = {
        "seen": "a lone sheet of paper with ticks",
        "findings": _findings(),
        "summary": "flat",
        "rubric": {
            "Visual impact": 6, "originality": 4, "execution": 9, "emotion": 3,
            "composition": 5, "storytelling": 3, "brand": 6, "commercial": 2,
        },
        "desirability": {k: 1 for k in amb.DESIRABILITY},
        "verdict": "new subject",
        "redirect": "show the person who kept showing up",
        "mundane_subject": "yes",
    }  # fmt: skip
    out = cr.parse(data)
    assert out is not None
    assert out["version"] == cr.CRITIC_VERSION_V3
    assert out["score"] == 38
    assert out["verdict"] == "replace_subject"
    assert out["mundane_subject"] is True
    assert out["desirability_share"] == 0.0


def test_critic_clamps_points_to_category_caps() -> None:
    data = {
        "seen": "a kneeling winged man",
        "findings": _findings(),
        "rubric": {k: 99 for k in rb.CATEGORIES},
    }
    out = cr.parse(data)
    assert out is not None
    assert out["score"] == 100


def test_blind_prompt_hides_the_explanation() -> None:
    brief = {
        "subject": "a kneeling winged man",
        "style": "engraved ink",
        "core_idea": "SECRET EXPLANATION",
        "message": "SECRET MESSAGE",
    }
    text = cr.prompt(
        brief,
        expected_text="",
        scoring={"target": 80, "minimal_ok": False, "ambition": "statement"},
    )
    assert "SECRET" not in text
    assert "100-point rubric" in text


def test_candidate_counts_stay_bounded() -> None:
    m = modes.get("balanced")
    assert m.candidate_count(1) >= 8
    assert m.candidate_count(10) == modes.CANDIDATE_CAP


def test_taste_exploration_is_translated_per_concept_call() -> None:
    from idea_factory.generation.creative.engine import chunk_taste
    from idea_factory.knowledge import taste

    note = taste.taste_text(
        [("Stephan's taste", {"signals": 99, "aspects": {}, "notes": ["more figures"]})], 16, 24
    )
    assert "ref 16 to 23" in note
    first = chunk_taste(note, 16, 0, 12)
    assert "exploration" not in first
    assert "more figures" in first
    second = chunk_taste(note, 16, 12, 12)
    assert "Concepts ref 4 to 11 are exploration" in second


def test_fallback_quality_accepts_replace_subject_without_desirability() -> None:
    from idea_factory.generation.creative import concepts as cc

    scores = {
        k: 7
        for k in (
            "originality", "emotional_impact", "message_clarity", "visual_potential",
            "commercial_appeal", "brief_fit", "cliche_risk",
        )
    }  # fmt: skip
    review = {"verdict": "replace_subject", "scores": scores}
    develop = {"verdict": "develop", "scores": scores}
    assert cc.quality(review, has_words=False) < cc.quality(develop, has_words=False)
