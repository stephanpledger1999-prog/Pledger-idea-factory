"""Critiques in the shapes Codex actually writes are read, not thrown away (seen on the PC,
2026-12-12: every Codex critique was rejected by the strict models)."""

from __future__ import annotations

from idea_factory.generation.creative import critic as cr
from idea_factory.generation.creative import director as dr
from idea_factory.generation.creative import reference_study as rs

DIMS = list(cr.DIMENSIONS)


def _codex_style() -> dict:
    return {
        "seen": "A knight's cracked shield half sunk in ash, black ink on a dark field.",
        "findings": [
            {
                "dimension": d,
                "observation": f"The {d} reads clearly at the top left.",
                "assessment": "works",
                "why": "contrast",
                "knowledge": [],
                "improvement": "",
            }
            for d in DIMS
        ],
        "preserve": ["the cracked shield silhouette"],
        # Plain strings instead of {rule, effect}.
        "intentional_breaks": ["Off-centre subject: the empty side carries the silence"],
        "ai_habits": [],
        "text_found": "",
        "spelling_ok": None,
        # "moderate", a description and no kind; a list box in percent.
        "defects": [
            {
                "description": "Smudged hatching on the lower rim",
                "severity": "moderate",
                "box": [10, 70, 40, 90],
            },
            {"type": "warped edge", "location": "right side", "severity": "Major"},
        ],
        # type/change instead of scope/instruction/target.
        "fixes": [
            {
                "type": "region",
                "change": "Clean up the smudged hatching on the lower rim",
                "box": {"x0": 0.1, "y0": 0.7, "x1": 0.4, "y1": 0.9},
            },
            {"type": "colour", "change": "Lift the bone ink so it reads on charcoal"},
        ],
        "summary": "Strong symbol; a smudge at the bottom.",
        "overall_score": 8,  # a key the critique never asked for
    }


def test_codex_shapes_are_read_into_the_critique() -> None:
    out = cr.parse(_codex_style(), set())
    assert out is not None
    assert len(out["findings"]) == 11
    assert out["intentional_breaks"] == [
        {"rule": "Off-centre subject", "effect": "the empty side carries the silence"}
    ]
    d0, d1 = out["defects"]
    assert d0["kind"].startswith("Smudged hatching")
    assert d0["severity"] == "minor"
    assert d0["box"] == {"x0": 0.1, "y0": 0.7, "x1": 0.4, "y1": 0.9}
    assert (d1["kind"], d1["where"], d1["severity"]) == ("warped edge", "right side", "major")
    f0, f1 = out["fixes"]
    assert (f0["scope"], f0["priority"], f0["dimension"]) == ("region", 1, "execution")
    assert f0["instruction"].startswith("Clean up")
    assert f0["box"] is not None
    assert (f1["scope"], f1["dimension"], f1["priority"]) == ("color", "color", 2)
    assert out["counts"]["major_defects"] == 1
    assert "overall_score" not in out


def test_findings_as_an_object_and_direction_check_variants() -> None:
    data = _codex_style()
    data["findings"] = {
        "Conceptual depth": {"observation": "The shield stands for unseen effort.",
                             "assessment": "Strong"},
        "colour_harmony": {"observation": "Bone ink on charcoal, nothing else.",
                           "assessment": "good"},
        "Visual impact": {"observation": "Reads across a room as one shape.",
                          "assessment": "works"},
        "technical quality": {"observation": "Clean edges, no halo at all.",
                              "assessment": "N/A"},
    }  # fmt: skip
    data["direction_check"] = {"matches": "false", "off_settings": ["Gym imagery", "bogus"],
                               "avoided_seen": "cartoon gym equipment"}  # fmt: skip
    out = cr.parse(data, set())
    assert out is not None
    assert [f["dimension"] for f in out["findings"]] == ["concept", "color", "impact", "technical"]
    assert out["findings"][0]["assessment"] == "strong"
    assert out["direction_check"]["matches"] is False
    assert out["direction_check"]["off_settings"] == ["gym_imagery"]
    assert out["direction_check"]["avoided_seen"] == ["cartoon gym equipment"]
    assert out["counts"]["off_direction"] == 1


def test_unreadable_answers_still_fail() -> None:
    assert cr.parse({"scores": {"composition": 7}}, set()) is None  # a v1 review
    assert cr.parse({"seen": "x", "findings": []}, set()) is None
    assert cr.parse("not json", set()) is None


def test_the_prompt_spells_out_every_shape() -> None:
    p = cr.prompt({"title": "t"}, expected_text="", direction="- Interpretation: Symbolic.")
    assert '"intentional_breaks": [{"rule": "", "effect": ""}]' in p
    assert '"fixes": [{"target": "", "instruction": "", "scope": "region"' in p
    assert '"direction_check": {"matches": true' in p


def test_v1_review_in_codex_shapes() -> None:
    data = {
        "scores": {"composition": "7", "originality": 6.6,
                   "aesthetic": {"score": 8, "explanation": "Restrained palette."},
                   "Emotional impact": 5, "unknown": 9},
        "explanations": {"composition": "Clear focal point."},
        "defects": [{"description": "Halo around the figure", "severity": "moderate"}],
        "fixes": [{"type": "typography", "change": "Fix the second word's spacing"}],
        "summary": "Good.",
    }  # fmt: skip
    out = dr.parse(data)
    assert out is not None
    assert out["scores"]["composition"] == 7
    assert out["scores"]["originality"] == 7
    assert out["scores"]["aesthetic"] == 8
    assert out["scores"]["emotional_impact"] == 5
    assert out["explanations"]["aesthetic"] == "Restrained palette."
    assert out["defects"][0]["severity"] == "minor"
    assert out["suggested_edits"][0]["scope"] == "typography"
    assert dr.parse({"seen": "x"}) is None


def test_reference_study_variants() -> None:
    out = rs.normalize(
        {"references": ["Dense hatching.", {"image": "2", "notes": ["Fog", "mood"]}]}
    )
    assert out == {
        "references": [{"n": 1, "guidance": "Dense hatching."}, {"n": 2, "guidance": "Fog; mood"}],
        "combined": "Dense hatching.; Fog; mood",
    }
