"""Creative Intelligence Engine units (ADR 0030): strategies, niches, templates, concept
selection, diversity, the quality director's scoring and the technical checks."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from idea_factory.generation.creative import concepts as cc
from idea_factory.generation.creative import director as dr
from idea_factory.generation.creative import intents, niches, templates
from idea_factory.generation.creative import modes as qm
from idea_factory.generation.creative import strategies as cs
from idea_factory.generation.strategies import DEFAULT_ROTATION
from idea_factory.knowledge import technical
from idea_factory.knowledge.diversity import Comparer, repetition_report


def test_library_has_the_requested_strategies_and_assigns_them_apart() -> None:
    names = {s.name for s in cs.BUILTIN}
    assert len(names) == 17
    assert {"narrative", "visual_metaphor", "typography_slogan", "humor", "collection"} <= names
    picked = cs.assign(6, preferred=["typography_slogan"])
    assert picked[0].name == "typography_slogan"
    assert len({s.name for s in picked}) == 6
    # Different batches start elsewhere in the library.
    assert cs.assign(3, offset=0) != cs.assign(3, offset=5)


def test_default_rotation_is_design_first() -> None:
    assert "innovative_product" not in DEFAULT_ROTATION
    assert "unconventional_manufacturing" not in DEFAULT_ROTATION
    assert "design_product" in DEFAULT_ROTATION
    assert intents.intent_of("product_concepts") == "merchandise_design"
    assert intents.allows_invention("inventions")
    assert not intents.allows_invention("product_concepts")


def test_niche_detection_and_least_used_angles() -> None:
    assert niches.detect(["gym_apparel"], "artwork", "") == ["gym"]
    assert "faith" in niches.detect([], "open_exploration", "Christian youth camp shirts")
    assert "headwear" in niches.detect([], "apparel_graphic", "", "headwear")
    gym = niches.CURATED["gym"]
    assert len(gym.angles) == 17  # every area Stephan listed
    picked = niches.pick_angles(list(gym.angles), {gym.angles[0]: 5}, 3)
    assert gym.angles[0] not in picked


def test_templates_follow_the_output_not_one_habit() -> None:
    assert templates.choose("gym_apparel", "apparel").id == "apparel_graphic"
    assert (
        templates.choose("gym_apparel", "apparel", typography_led=True).id == "typography_graphic"
    )
    assert templates.choose("fine_art", "artwork").id == "standalone_art"
    assert templates.choose("apparel_graphic", "headwear").id == "headwear_mark"
    # Apparel art is not forced onto a black shirt, and a painting keeps its scene.
    assert "black shirt" not in templates.TEMPLATES["apparel_graphic"].direction.replace(
        "do not assume a black shirt", ""
    )
    assert templates.TEMPLATES["standalone_art"].render_rules == ""
    assert "exactly" in templates.text_rule("CHALK TALKS")
    assert "No text" in templates.text_rule("")


def test_quality_modes_cost_more_only_where_they_add_work() -> None:
    assert qm.get("quick").reasoning_calls() == 1
    assert qm.get("balanced").reasoning_calls() == 3
    assert qm.get("deep_exploration").reasoning_calls() == 4
    assert qm.get("quick").calls_per_piece() == 1
    assert qm.get("high_quality").calls_per_piece() == 4  # render, review, fix, review
    assert qm.get(None).name == "balanced"


def _fp(subject: str, composition: str, style: str = "woodcut") -> dict[str, str]:
    return {
        "subject": subject, "concept": f"idea about {subject}", "composition": composition,
        "typography": "none", "slogan_structure": "none", "palette": "black and white",
        "character": "none", "style": style, "commercial_concept": "tee",
    }  # fmt: skip


def _concept(ref: int, fp: dict[str, str]) -> dict[str, object]:
    return {"ref": ref, "title": f"c{ref}", "fingerprint": fp, "slogan": None}


def _review(ref: int, score: int, verdict: str = "develop") -> dict[str, object]:
    return {
        "ref": ref, "verdict": verdict,
        "scores": {"originality": score, "emotional_impact": score, "message_clarity": score,
                   "visual_potential": score, "commercial_appeal": score, "brief_fit": score,
                   "slogan_quality": 0, "cliche_risk": 3},
    }  # fmt: skip


def test_selection_prefers_quality_then_diversity() -> None:
    cmp = Comparer()
    a = _concept(0, _fp("bent barbell", "centered emblem"))
    b = _concept(1, _fp("bent barbell", "centered emblem"))  # same idea as a
    c = _concept(2, _fp("lighthouse keeper", "extreme crop"))
    reviews = {0: _review(0, 8), 1: _review(1, 8), 2: _review(2, 7)}
    chosen = cc.select([a, b, c], reviews, 2, similarity=cmp.repeats, library=[])
    assert [x["ref"] for x in chosen] == [0, 2]
    assert "subject" in next(x for x in [b] if x)["fingerprint"]
    # A dropped concept is not chosen while enough others remain.
    reviews[0] = _review(0, 9, "drop")
    chosen = cc.select([a, b, c], reviews, 2, similarity=cmp.repeats, library=[])
    assert 0 not in [x["ref"] for x in chosen]


def test_collections_may_share_style_and_palette() -> None:
    cmp = Comparer()
    items = [
        {"fingerprint": _fp("wolf", "centered emblem"), "collections": ["c1"]},
        {"fingerprint": _fp("raven", "split panels"), "collections": ["c1"]},
        {"fingerprint": _fp("wolf", "centered emblem"), "collections": []},
    ]
    rep = repetition_report(items, cmp.repeats)
    assert rep["repeat_rate"]["style"] == round(1 / 3, 3)  # only the non-collection repeat
    assert rep["repeat_rate"]["subject"] == round(1 / 3, 3)
    assert rep["distinct_concepts"] == 2


def test_empty_levels_never_count_as_repeats() -> None:
    cmp = Comparer()
    s = cmp.scores(_fp("wolf", "a"), _fp("raven", "b"))
    assert "typography" not in s
    assert "character" not in s


def test_director_scoring_penalises_defects_and_spelling() -> None:
    data = {
        "scores": {k: 8 for k in dr.CRITERIA} | {"brand_consistency": None},
        "explanations": {},
        "spelling_ok": False,
        "defects": [{"kind": "melted letters", "where": "top", "severity": "major"}],
        "suggested_edits": [
            {"target": "lettering", "instruction": "redraw the letters", "scope": "typography",
             "priority": 1},
        ],
        "summary": "Good art, broken word.",
    }  # fmt: skip
    r = dr.parse(data)
    assert r is not None
    assert r["overall"] == 6.6  # 8 - 0.4 (major defect) - 1.0 (spelling)
    edit = dr.refinement(r)
    assert edit is not None
    assert edit["scope"] == "typography"
    assert "letter for letter" in dr.refine_instruction(edit, "CHALK TALKS")
    assert dr.parse({"scores": "nope"}) is None
    # Region edits are for a person in the Studio, never automatic.
    region = dict(r, suggested_edits=[{**r["suggested_edits"][0], "scope": "region"}])
    assert dr.refinement(region) is None


def test_technical_checks_measure_the_file_not_the_art(tmp_path: Path) -> None:
    small = tmp_path / "small.png"
    Image.new("RGB", (600, 800), (255, 255, 255)).save(small)
    r = technical.check(small, ["tee back print"], ["dtf"])
    back = r["print_sizes"][0]
    assert back["dpi"] == 50
    assert back["status"] == "too_low"
    assert r["ready"] is False
    assert r["background"]["plain"]
    big = tmp_path / "big.png"
    im = Image.new("RGBA", (3600, 4800), (0, 0, 0, 0))
    im.paste((200, 30, 30, 255), (1000, 1000, 2600, 3800))
    im.save(big)
    r = technical.check(big, ["back print"], ["dtf", "embroidery"])
    assert r["has_alpha"]
    assert r["transparent_share"] > 0.5
    assert r["print_sizes"][0]["status"] == "good"
    assert r["ready"], r["issues"]
    assert technical.processes_for(["cap front", "engraved panel"]) == [
        "embroidery", "laser engraving",
    ]  # fmt: skip


def test_creative_dna_keeps_a_third_for_exploration() -> None:
    from idea_factory.knowledge import taste

    cmp = Comparer()
    subjects = ["wolf", "anchor", "lighthouse", "plate", "chalk", "raven"]
    concepts = [_concept(i, _fp(s, f"comp {i}", f"style {i}")) for i, s in enumerate(subjects)]
    # The taste-steered concepts (refs 0-3) all score higher than the free ones (4-5).
    reviews = {i: _review(i, 9 if i < 4 else 6) for i in range(6)}
    start = taste.explore_from(6)
    assert start == 4
    chosen = cc.select(concepts, reviews, 3, similarity=cmp.repeats, library=[], explore_from=start)
    assert sum(1 for c in chosen if c["selection"]["exploration"]) == 1
    # Without taste nothing is reserved.
    plain = cc.select(concepts, reviews, 3, similarity=cmp.repeats, library=[])
    assert all(c["ref"] < 4 for c in plain)
    profile = {
        "signals": 4,
        "aspects": {"style": {"like": [["woodcut", 2]], "dislike": [["glossy 3D", 1]]}},
        "notes": ["less glow"],
    }
    text = taste.taste_text([("Stephan's taste", profile)], start, 6)
    assert "not evidence of what customers will buy" in text
    assert "ref 4 to 5 are exploration" in text
    assert "likes woodcut" in text
    assert "dislikes glossy 3D" in text
    assert taste.taste_text([("thin", {**profile, "signals": 2})], start, 6) == ""


def test_an_opaque_rgba_file_with_a_busy_background_still_needs_removal(tmp_path: Path) -> None:
    import random

    rnd = random.Random(3)  # noqa: S311 - test noise, not security
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 255))
    px = im.load()
    assert px is not None
    for x in range(400):
        for y in range(400):
            px[x, y] = (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256), 255)
    path = tmp_path / "opaque.png"
    im.save(path)
    r = technical.check(path, ["tee back print"])
    assert r["has_alpha"]
    assert r["transparent_share"] < 0.01
    assert not r["background"]["plain"]
    assert any("background removal" in i for i in r["issues"])
    # A full-scene poster keeps its background.
    assert not any("background removal" in i for i in technical.check(path, ["poster"])["issues"])


def test_specific_placements_win_over_garment_words(tmp_path: Path) -> None:
    path = tmp_path / "cap.png"
    Image.new("RGBA", (1200, 675), (0, 0, 0, 0)).save(path)
    r = technical.check(path, ["cap front", "t-shirt left chest"])
    assert [s["area_in"] for s in r["print_sizes"]] == [[4.0, 2.25], [4.0, 4.0]]
    assert r["print_sizes"][0]["dpi"] == 300


def test_niche_keywords_match_whole_words() -> None:
    assert niches.detect([], "nature", "A landscape that shows mountains", "artwork") == []
    assert niches.detect([], "nature", "a cap with a wolf", "artwork") == ["headwear"]
    assert "engraving" in niches.detect([], "nature", "engraved slate", "artwork")


def test_alternatives_repeat_the_original_brief() -> None:
    concepts = [
        {"title": "A", "strategy": "narrative", "core_idea": "x"},
        {"title": "B", "strategy": "humor", "core_idea": "y"},
    ]
    p = cc.alternatives_prompt(concepts, 2, 2, ["collection", "humor"], "Rights: original only")
    assert "The brief:\nRights: original only" in p
    assert "Rights" not in cc.alternatives_prompt(concepts, 2, 2, ["humor"])


def test_art_estimate_counts_a_look_at_every_refinement() -> None:
    from idea_factory.generation.run_engine import art_calls

    hq = qm.get("high_quality")
    assert hq.director
    assert hq.refine >= 1
    # A look at each render: the piece and its refinements, and its one redo (ADR 0038):
    # a recomposition, or a spare with its own refinements when the piece is replaced.
    looks = 1 + hq.refine
    assert art_calls(4, "high_quality", True) - art_calls(4, "high_quality", False) == 4 * (
        looks + hq.redo * looks
    )
    assert art_calls(4, "quick", True) - art_calls(4, "quick", False) == 4


def test_review_prompt_treats_missing_lettering_as_unknown() -> None:
    old = dr.prompt({"title": "Old", "render_prompt": 'Bold "LIFT" across the top'},
                    expected_text=None)  # fmt: skip
    assert "LIFT" in old
    assert "should contain no text" not in old
    none = dr.prompt({"title": "New"}, expected_text="")
    assert "should contain no text" in none


def test_engraving_contrast_ignores_hidden_colour_under_transparency(tmp_path: Path) -> None:
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste((0, 0, 0, 255), (100, 100, 300, 300))
    path = tmp_path / "mark.png"
    im.save(path)
    r = technical.check(path, ["engraved panel"], ["laser engraving"])
    assert r["tonal_contrast"] > 55
    assert r["processes"][0]["ok"], r["processes"]


def test_unknown_lettering_in_legacy_and_old_briefs() -> None:
    from idea_factory.generation.creative.engine import _expected_text

    assert _expected_text({"typography": {"text": "LIFT"}}) == "LIFT"
    assert _expected_text({"typography": None, "prompt_version": "creative-engine-v1/x"}) == ""
    assert _expected_text({"typography": None, "prompt_version": "art-brief-v1"}) is None
    assert _expected_text({"title": "old"}) is None


def test_concept_pool_covers_large_direct_requests() -> None:
    assert qm.get("balanced").concept_count(30) >= 30
    assert qm.get("balanced").concept_count(4) <= 20


def test_full_bleed_resolution_uses_fill(tmp_path: Path) -> None:
    path = tmp_path / "wide.png"
    Image.new("RGB", (5400, 1800), (40, 40, 40)).save(path)
    poster = technical.check(path, ["poster"])["print_sizes"][0]
    assert poster["dpi"] == 75
    assert poster["status"] == "too_low"


def test_exclusions_never_pick_a_niche() -> None:
    d = "Botanical study of ferns\nSTRICT EXCLUSIONS. Never create anything in: anime."
    assert niches.detect([], "nature", d, "artwork") == []


def test_product_words_match_whole_words(tmp_path: Path) -> None:
    path = tmp_path / "d.png"
    Image.new("RGB", (3600, 4200), (40, 40, 40)).save(path)
    r = technical.check(path, ["T-shirt design", "poster design", "engraved slate"])
    assert [s["area_in"] for s in r["print_sizes"]] == [[12.0, 14.0], [18.0, 24.0], [8.0, 10.0]]


def test_screened_brief_text_includes_lettering() -> None:
    from idea_factory.generation.art import ArtBrief, brief_text

    b = ArtBrief.model_validate(
        {
            "title": "Chalk", "description": "A chalk cloud over a bowed barbell, gym poster.",
            "style": "ink", "subject": "barbell", "mood": "grit", "palette": ["black", "bone"],
            "composition": "centered barbell under cloud", "categories": ["gym"],
            "ip_basis": "original", "aspect": "portrait",
            "render_prompt": "Ink drawing of a bowed barbell under a chalk cloud.",
            "typography": {"text": "NO DAYS OFF", "lettering": "", "placement": "",
                           "integration": ""},
        }
    )  # fmt: skip
    assert "NO DAYS OFF" in brief_text(b)


def test_process_inference_matches_whole_words() -> None:
    assert technical.processes_for(["landscape poster"]) == []
    assert technical.processes_for(["embroidered cap"]) == ["embroidery"]


def test_dropped_concepts_only_fill_spares() -> None:
    def c(ref: int, fp: str) -> dict[str, object]:
        return {"ref": ref, "fingerprint": {"concept": fp}, "slogan": None}

    concepts = [c(0, "a"), c(1, "b"), c(2, "c")]

    def rv(verdict: str, v: int) -> dict[str, object]:
        keys = ["originality", "emotional_impact", "message_clarity", "visual_potential",
                "commercial_appeal", "brief_fit"]  # fmt: skip
        return {"verdict": verdict, "scores": {**dict.fromkeys(keys, v), "cliche_risk": 0}}

    reviews = {0: rv("develop", 6), 1: rv("develop", 6), 2: rv("drop", 10)}
    picked = cc.select(
        concepts, reviews, 3, similarity=lambda a, b: {}, library=[], reserve_within=2
    )
    assert [p["ref"] for p in picked][:2] == [0, 1]
