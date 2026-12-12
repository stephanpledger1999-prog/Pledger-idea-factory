"""Art direction settings as prompt text and plans (ADR 0033)."""

from __future__ import annotations

from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import concepts as cc
from idea_factory.knowledge import directions as dr


def test_defaults_lean_symbolic_except_where_the_subject_is_the_point() -> None:
    assert adm.for_request({}, "gym_apparel").controls.interpretation == "symbolic"
    assert adm.for_request({}, "fan_art").controls.interpretation == "literal"
    # A batch rotates through several methods, never one reading of the brief.
    ms = adm.assign(5, adm.ArtDirection())
    assert len(set(ms)) == 5
    assert "literal" not in ms
    assert adm.assign(3, adm.parse({"interpretations": ["abstract"]})) == ["abstract"] * 3
    # Junk settings fall back to the defaults instead of failing a run.
    assert adm.parse({"controls": {"maturity": "ancient"}}) == adm.ArtDirection()


def test_settings_reach_reasoning_render_and_critique_text() -> None:
    ad = adm.parse(
        {
            "controls": {"interpretation": "symbolic", "maturity": "mature",
                         "gym_imagery": "none", "anime_influence": "recognizable"},
            "audience": "serious lifters", "subject": "fallen knights",
            "meaning": "rising after defeat", "avoid_look": ["Neon gradients", "neon gradients"],
            "placement": "front_emblem_back_print", "garments": ["oversized_tee"],
            "type_layout": "behind", "lettering": "separate",
        }
    )  # fmt: skip
    assert ad.avoid_look == ["Neon gradients"]
    text = adm.settings_text(ad, feedback="Learned: too literal.")
    assert "Art maturity: Mature" in text
    assert "Gym imagery: None" in text
    assert "it does not decide what is drawn" in text
    assert "chibi characters" in text  # mature keeps the childish looks out
    assert "Neon gradients" in text
    assert "lettering can sit behind the figure" in text
    assert "small coordinated front emblem" in text
    assert text.endswith("Learned: too literal.")
    rule = adm.render_rules(ad)
    assert rule.startswith("Art direction: conceptual and symbolic")
    assert "no gym equipment" in rule
    assert "chibi characters" in rule
    crit = adm.critique_text(ad, "mythological")
    assert "This piece's interpretation method: Mythological" in crit
    assert adm.short(ad).startswith("Symbolic · Art maturity mature")


def test_art_director_sends_back_only_what_matters() -> None:
    fail = {"criterion": "literalness", "verdict": "fail", "note": "draws the words"}
    minor = {"criterion": "composition", "verdict": "fail", "note": "crowded"}
    assert adm.needs_revision({"verdict": "develop", "checks": [fail, minor]}) == [fail, minor]
    assert adm.needs_revision({"verdict": "develop", "checks": [minor]}) == []
    assert adm.needs_revision({"verdict": "revise", "checks": [minor]}) == [minor]
    assert adm.check_penalty({"checks": [fail]}) > adm.check_penalty({"checks": [minor]}) > 0


def test_a_revise_verdict_with_concerns_only_is_still_rewritten() -> None:
    """Run 976abecc: the art director marked a picked concept revise with two concerns and
    no outright fail, and it was drawn as it stood; the image check then found both."""
    dup = {"criterion": "originality", "verdict": "concern", "note": "repeats ref 2's crop"}
    sfx = {"criterion": "cartoon_traits", "verdict": "concern", "note": "comic SFX burst"}
    ok = {"criterion": "composition", "verdict": "pass", "note": ""}
    assert adm.needs_revision({"verdict": "revise", "checks": [dup, sfx, ok]}) == [dup, sfx]
    assert adm.needs_revision({"verdict": "develop", "checks": [dup, sfx, ok]}) == []
    fail = {"criterion": "composition", "verdict": "fail", "note": "crowded"}
    assert adm.needs_revision({"verdict": "revise", "checks": [dup, fail]}) == [fail, dup]
    concept = {"ref": 10, "title": "Crack", "core_idea": "doubt as a fracture"}
    prompt = cc.revision_prompt([(concept, None, [dup, sfx])], brief="b", art_direction="s")
    assert "originality (concern): repeats ref 2's crop" in prompt
    assert "fails and concerns" in prompt


def test_the_back_print_critique_does_not_expect_the_front_emblem_in_the_image() -> None:
    """Run 976abecc: every back piece was marked off direction for having no front emblem,
    which is made from it separately afterwards."""
    ad = adm.parse(
        {"placement": "front_emblem_back_print", "garments": ["oversized_tee"],
         "controls": {"anime_influence": "recognizable"}}
    )  # fmt: skip
    crit = adm.critique_text(ad)
    assert "front emblem is made separately" in crit
    assert "must also give a small coordinated front emblem" not in crit
    # The stages that compose still plan the emblem, and Recognizable names manga traits
    # so the render does not drift into engraving alone.
    assert "small coordinated front emblem" in adm.settings_text(ad)
    assert "spotted blacks" in adm.render_rules(ad)
    emblem = adm.parse({"placement": "front_emblem", "garments": ["oversized_tee"]})
    assert "small front chest emblem" in adm.critique_text(emblem)


def test_a_revision_never_sees_or_needs_the_pipeline_bookkeeping() -> None:
    concept = {
        "ref": 3, "title": "Bent barbell", "strategy": "visual_metaphor",
        "core_idea": "A bent barbell that says effort is quiet and nobody sees it.",
        "message": "Effort is quiet.", "audience": "lifters", "emotional_objective": "pride",
        "visual_idea": "A bent barbell drawn as a lonely horizon line at dawn.",
        "typography_role": "none", "style_direction": "ink", "medium": "ink",
        "palette_direction": "bone and black", "applications": ["tee back"],
        "originality": "An object, not a hero.", "ip_basis": "original",
        "fingerprint": {"subject": "barbell"}, "concept_id": "x", "selection": {"rank": 1},
        "template": "apparel_graphic",
    }  # fmt: skip
    prompt = cc.revision_prompt([(concept, None, [{"criterion": "literalness", "note": "x"}])],
                                brief="b", art_direction="s")  # fmt: skip
    assert prompt.startswith("CONCEPT REVISION.")
    assert '"concept_id"' not in prompt
    assert '"template"' not in prompt
    echoed = {k: v for k, v in concept.items() if k not in ("fingerprint",)}
    echoed["fingerprint"] = {
        "subject": "shield", "concept": "c", "composition": "c", "typography": "none",
        "slogan_structure": "none", "palette": "p", "character": "none", "style": "s",
        "commercial_concept": "tee",
    }  # fmt: skip
    # A model that echoes the bookkeeping back is still understood.
    assert set(cc.parse_revisions({"concepts": [echoed]}, {3})) == {3}
    assert cc.parse_revisions({"concepts": [echoed]}, {4}) == {}
    # The rewrite reads the person's taste like the first draft did, but an exploration
    # concept stays free of it.
    taste = "The person's taste: dark ink, no mascots."
    explore = {**concept, "selection": {"exploration": True}}
    prompt = cc.revision_prompt(
        [(concept, None, []), (explore, None, [])], brief="b", art_direction="", taste=taste
    )
    assert taste in prompt
    assert prompt.count("An exploration concept: keep it free") == 1
    assert "\n\n\n" not in prompt


def test_a_saved_direction_becomes_the_runs_art_direction() -> None:
    d = dr.Direction(
        id=None,
        name="Anime Gym Streetwear",
        controls={"interpretation": "symbolic", "maturity": "mature", "bogus": "x"},
        audience="lifters",
        reference_traits=[{"id": "a", "aspects": ["mood"], "guidance": "Fog and silence."}],
        type_layout="behind",
    )
    ad = dr.art_direction(d, dr.Brief(controls={"interpretation": "abstract"}))
    assert ad.controls.interpretation == "abstract"  # this batch only
    assert ad.controls.maturity == "mature"
    assert ad.reference_guidance == "Fog and silence."
    emblem = dr.art_direction(
        d, dr.Brief(start="front_emblem"), pair_with="00000000-0000-4000-8000-000000000001"
    )
    assert emblem.placement == "front_emblem"
    assert emblem.pair_with is not None
    text = dr.summary(d, dr.Brief())
    assert "Look: Symbolic · Art maturity mature" in text
    # The structured settings are not repeated in the editable text.
    assert "lifters" not in text


def test_render_rules_fit_the_brief_whatever_the_avoid_list() -> None:
    from idea_factory.generation.art import ArtBrief

    long_looks = [f"an overly specific look to avoid number {i} " + "x" * 50 for i in range(20)]
    ad = adm.ArtDirection(
        controls=adm.ArtControls(
            interpretation="symbolic", maturity="mature", intensity="extreme",
            detail="intricate", gym_imagery="none", anime_influence="full_manga",
        ),
        avoid_look=long_looks,
        placement="front_emblem_back_print",
    )  # fmt: skip
    rule = adm.render_rules(ad)
    assert len(rule) <= ArtBrief.model_fields["look"].metadata[0].max_length
    assert rule.startswith("Art direction: conceptual and symbolic")
    assert rule.endswith("the shirt itself is the shadow.")
    assert "Avoid: an overly specific look to avoid number 0" in rule


def test_a_headwear_slice_designs_for_the_hat() -> None:
    data = {"placement": "front_emblem_back_print", "garments": ["oversized_tee", "hat"],
            "type_layout": "behind", "lettering": "separate",
            "controls": {"interpretation": "symbolic"}}  # fmt: skip
    tee = adm.for_request(data, "gym_apparel", "apparel")
    hat = adm.for_request(data, "gym_apparel", "headwear")
    assert "12 x 16" in " ".join(adm.garment_lines(tee))
    lines = " ".join(adm.garment_lines(hat))
    assert "cap or hat" in lines
    assert "12 x 16" not in lines
    assert "behind the figure" not in lines
    assert "dark tee" not in adm.render_rules(hat)
    assert adm.for_request({"placement": "artwork_only"}, "fine_art", "headwear").placement == (
        "artwork_only"
    )


def test_methods_picked_by_hand_replace_the_interpretation_setting() -> None:
    """Only Literal picked under the default Symbolic setting: no stage is told to avoid
    the literal, and a literal concept is not sent back for being literal."""
    ad = adm.ArtDirection(interpretations=["literal"])
    assert ad.controls.interpretation == "symbolic"
    assert adm.assign(2, ad) == ["literal", "literal"]
    text = adm.settings_text(ad)
    assert "never illustrate the slogan's words or the activity literally" not in text
    assert adm.INDEPENDENT not in text
    assert "a literal subject is allowed here" in text
    assert "Interpretation methods for this batch: Literal." in text
    assert "conceptual and symbolic" not in adm.render_rules(ad, "literal")
    assert "Symbolic" not in adm.critique_text(ad, "literal")
    assert "Symbolic" not in adm.short(ad)
    review = {"verdict": "revise", "checks": [
        {"criterion": "literalness", "verdict": "fail", "note": "shows the lift"}]}  # fmt: skip
    assert adm.needs_revision(review, "literal") == []
    assert adm.check_penalty(review, "literal") == 0.0
    assert adm.needs_revision(review, "symbolic") != []
    # Mixed picks: each piece's render rule follows its own method.
    mixed = adm.ArtDirection(interpretations=["literal", "mythological", "abstract"])
    assert "conceptual and symbolic" in adm.render_rules(mixed, "mythological")
    assert "abstract: form" in adm.render_rules(mixed, "abstract")
    assert "conceptual and symbolic" not in adm.render_rules(mixed, "literal")
    # Without hand-picked methods the setting decides, as before.
    assert "conceptual and symbolic" in adm.render_rules(adm.ArtDirection(), "literal")
