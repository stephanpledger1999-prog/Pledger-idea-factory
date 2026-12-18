"""Creative interpretation (ADR 0039): lenses, surface variants, obvious props, the board
card, audience psychology and the Shredded Empire creative world."""

from __future__ import annotations

import json
import re
from importlib import resources

from idea_factory.generation.creative import concepts as cc
from idea_factory.generation.creative import interpretation as ip
from idea_factory.generation.creative import psychology as psy


def test_lenses_cover_all_ten_and_weights_repeat_favourites() -> None:
    assert len(ip.LENSES) == 10
    assert set(ip.assign_lenses(10)) == set(ip.LENSES)
    assert set(ip.assign_lenses(12, offset=7)) == set(ip.LENSES)
    weighted = ip.assign_lenses(30, weights={"mythological": 3, "historical": 2})
    assert (
        weighted.count("mythological")
        > weighted.count("historical")
        > weighted.count("human_behavior")
    )
    # Every lens still comes up once before any repeat, from every starting point.
    assert len(set(weighted[:10])) == 10
    raw = (
        resources.files("idea_factory.generation.creative")
        .joinpath("profiles/shredded_empire.json")
        .read_text()
    )
    brand = psy.CreativeProfile.model_validate(json.loads(raw)).lens_weights
    assert brand
    for offset in range(10):
        assert set(ip.assign_lenses(12, offset=offset, weights=brand)) == set(ip.LENSES)


def test_refine_schema_resolves_every_reference() -> None:
    from idea_factory.generation.creative import board

    schema = board.refine_schema()
    text = json.dumps(schema)
    refs = set(re.findall(r'"#/\$defs/([A-Za-z_]+)"', text))
    assert "Lasting" in refs
    assert refs <= set(schema["$defs"])
    assert "$defs" not in schema["properties"]["reading"]


def _c(ref: int, subject: str, comp: str, lens: str = "", **extra: object) -> dict:
    return {
        "ref": ref,
        "hero_subject": subject,
        "fingerprint": {"subject": subject, "composition": comp},
        "lens": lens,
        **extra,
    }


def test_surface_variants_are_restyles_not_new_interpretations() -> None:
    concepts = [
        _c(0, "marble woman gathering her hair", "low angle three quarter crop"),
        # Same subject and composition, new accessories, colour and background.
        _c(
            1, "marble woman gathering her hair, gold earrings, red sky",
            "low angle three quarter crop",
        ),
        # Same words but a different lens: a different way of communicating.
        _c(2, "marble woman gathering her hair", "low angle three quarter crop", "mythological"),
        _c(3, "old boxer wrapping his hands", "close crop on hands"),
    ]  # fmt: skip
    concepts[0]["lens"] = "body_language"
    concepts[1]["lens"] = "body_language"
    assert ip.surface_variants(concepts) == {1: 0}


def test_obvious_props_unless_transformed_or_wanted() -> None:
    assert ip.obvious_prop(_c(0, "man holding a barbell", "")) == "barbell"
    assert ip.obvious_prop(_c(0, "barbell carved from a broken column", "")) is None
    assert ip.obvious_prop(_c(0, "man holding a barbell", ""), props_wanted=True) is None
    assert ip.obvious_prop(_c(0, "kneeling statue, eyes closed", "")) is None
    found = ip.checks(
        [_c(0, "athlete with dumbbells", "centred"), _c(1, "athlete with dumbbells", "centred")]
    )
    assert found[0] == {"penalty": ip.PROP_PENALTY, "prop": "dumbbells"}
    assert found[1]["penalty"] == ip.PROP_PENALTY + ip.SURFACE_PENALTY


def test_card_has_every_field_the_person_reviews() -> None:
    card = ip.card(
        _c(
            0, "marble empress", "", "body_language", title="Before the Weight",
            visual_idea="A marble empress gathers her hair.", human_experience="quiet confidence",
            hidden_meaning="armour put on", audience_connection="women who lift alone",
            why_wear="it says it without a slogan", style_direction="engraved marble",
        )
    )  # fmt: skip
    for key in (
        "name", "visual", "human_experience", "artistic_direction", "audience_connection",
        "hidden_meaning", "typography", "why_wear",
    ):  # fmt: skip
        assert card[key], key
    assert card["lens_label"] == "Body language"
    assert card["typography"].startswith("none")


def test_gate_share_and_soften() -> None:
    assert cc.gate_share(None) is None
    gate = {"pose": 5, "audience": 5, "depth": 1}
    assert cc.gate_share(gate) is None  # fewer than four answered
    full = cc.Gate(pose=5, audience=5, depth=1, silhouette=1, without_slogan=3, print=3)
    gate = full.model_dump()
    share = cc.gate_share(gate)
    assert share is not None
    assert 0.4 < share < 0.6
    soft = cc._soften(
        {
            "lens": "not_a_lens",
            "subject_study": {"gaze": "down", "bogus": "x"},
            "why_wear": "w" * 900,
        }
    )
    assert soft["lens"] == ""
    assert soft["subject_study"] == {"gaze": "down"}
    assert len(soft["why_wear"]) < 900


def test_gym_psychology_and_brand_world() -> None:
    assert psy.detect("Back print for people who train at the gym") == "gym"
    assert psy.detect("a wedding invitation") is None
    names = {e.name.lower() for e in psy.GYM.experiences}
    assert {"body dysmorphia", "training after heartbreak"} <= names
    raw = (
        resources.files("idea_factory.generation.creative")
        .joinpath("profiles/shredded_empire.json")
        .read_text()
    )
    world = psy.CreativeProfile.model_validate(json.loads(raw))
    assert len(world.experiences) >= 12
    assert any("09" in a or "crown" in a.lower() for a in world.avoid)
    text = psy.profile_text(world, brand=True)
    assert text.startswith("CREATIVE WORLD OF SHREDDED EMPIRE")
    assert "do not carry it to other work" in text
    both = psy.merged(world, "gym")
    assert both is not None
    assert len(both.experiences) >= len(world.experiences)
    # A profile ignores unknown lenses and clamps weights.
    p = psy.CreativeProfile(name="xx", lens_weights={"mythological": 9, "nope": 2})
    assert p.lens_weights == {"mythological": 3}


def test_board_and_draw_fit_the_default_call_limit() -> None:
    from idea_factory.generation import run_engine as re_

    for q in ("balanced", "high_quality", "deep_exploration", "brand_consistent"):
        assert re_.board_calls(q) <= 40, q
        assert re_.chosen_calls(6, q, True) < re_.art_calls(6, q, True), q
    assert re_.chosen_calls(6, "balanced", False) <= 40
    assert re_.chosen_calls(6, "deep_exploration", False) <= 40


def test_chosen_draw_is_one_slice_sized_to_the_choice() -> None:
    from uuid import uuid4

    from idea_factory.generation import run_engine as re_
    from idea_factory.generation.runs import GenerationConfig, Slice

    cfg = GenerationConfig.model_validate({"chosen_concepts": [str(uuid4()) for _ in range(6)]})
    slices = [
        Slice("artwork", 2, areas=["gym"], no=0),
        Slice("ideas", 3, no=1),
        Slice("artwork", 2, areas=["faith"], no=2),
        Slice("artwork", 2, areas=["anime"], no=3),
    ]
    out = re_._collapse_chosen(slices, cfg)
    art = [s for s in out if s.output_type == "artwork"]
    assert len(art) == 1
    assert (art[0].count, art[0].areas, art[0].no) == (6, [], 0)
    assert [s.output_type for s in out] == ["artwork", "ideas"]
    assert re_._collapse_chosen(slices, GenerationConfig()) == slices
