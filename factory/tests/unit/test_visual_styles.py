"""Visual Style Studio engine (ADR 0034): the library, blending into one plan, conflicts and
compatible suggestions, Surprise me, the rule-based recommender, custom styles from words,
restyle instructions, and how a blend reaches every stage through ArtDirection."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from idea_factory.generation.creative import art_direction as ad
from idea_factory.generation.creative import visual_styles as vs

LIB = vs.library()

REQUESTED = {
    "style": [
        "realism",
        "hyperrealism",
        "semi_realism",
        "anime",
        "manga",
        "seinen",
        "tattoo_style",
        "industrial",
        "gothic",
        "dark_fantasy",
        "renaissance",
        "classical",
        "surrealism",
        "abstract",
        "minimalism",
        "cyberpunk",
        "steampunk",
        "brutalism",
        "graffiti",
        "street_art",
        "vintage",
        "retro",
        "comic_book",
        "technical_illustration",
        "architectural",
        "biomechanical",
        "japanese_traditional",
        "medieval",
        "mythological",
        "luxury",
        "grunge",
    ],
    "medium": [
        "graphite",
        "rough_sketch",
        "detailed_pencil",
        "charcoal",
        "ink_drawing",
        "ballpoint",
        "fine_line",
        "crosshatching",
        "stippling",
        "etching",
        "engraving",
        "woodcut",
        "scratchboard",
        "watercolor",
        "oil_painting",
        "acrylic",
        "airbrush",
        "digital_painting",
        "screen_print",
        "halftone",
        "vector",
        "blueprint",
        "photographic",
    ],
    "tattoo": [
        "blackwork",
        "black_grey_realism",
        "fine_line_tattoo",
        "american_traditional",
        "neo_traditional",
        "irezumi",
        "tribal",
        "geometric",
        "chicano",
        "dotwork",
        "ornamental",
        "trash_polka",
        "dark_illustrative",
        "engraving_tattoo",
        "gothic_tattoo",
        "biomech_tattoo",
    ],
    "texture": [
        "distressed",
        "weathered",
        "cracked",
        "faded",
        "vintage_wash",
        "paper_grain",
        "film_grain",
        "ink_bleed",
        "rough_brush",
        "dry_brush",
        "metallic",
        "brushed_steel",
        "concrete",
        "marble",
        "stone",
        "chrome",
        "rust",
        "embossed",
        "carved",
        "glowing",
        "smoke",
        "fragmented",
    ],
    "color": [
        "pure_bw",
        "black_grey",
        "grayscale",
        "monochromatic",
        "single_ink",
        "two_tone",
        "limited_palette",
        "muted",
        "earth_tones",
        "high_contrast",
        "neon",
        "washed_vintage",
        "full_color",
        "custom_palette",
        "color_accents",
    ],
}


def blend(*picks: tuple[str, int], primary: str = "", **kw: object) -> vs.StyleBlend:
    return vs.StyleBlend(
        picks=[vs.StylePick(key=k, influence=i) for k, i in picks], primary=primary, **kw
    )  # type: ignore[arg-type]


def test_library_holds_every_requested_style_with_beginner_text() -> None:
    for category, keys in REQUESTED.items():
        for k in keys:
            assert k in LIB, k
            s = LIB[k]
            assert s.category == category, k
            assert len(s.description) >= 20, k  # a beginner can read what it is
            assert s.look, k
            assert s.aspects, k
            assert s.swatch[0] in vs.PATTERNS, k
    # Colour treatments carry a chroma level; contrast and accents modify any of them.
    modifiers = {"high_contrast", "color_accents"}
    assert all(LIB[k].chroma is not None for k in REQUESTED["color"] if k not in modifiers)
    assert len({s.key for s in vs.SEED}) == len(vs.SEED)


def test_blend_gives_each_aspect_one_owner_and_the_primary_leads() -> None:
    b = blend(
        ("seinen", 80),
        ("ink_drawing", 60),
        ("engraving", 45),
        ("distressed", 30),
        ("limited_palette", 70),
        primary="seinen",
    )
    r = vs.plan(b, LIB)
    assert r.primary == "seinen"
    assert r.order[0][0] == "seinen"
    owners = {a.aspect: a.owner for a in r.aspects}
    assert owners["form"] == "seinen"
    assert owners["color"] == "limited_palette"  # a colour treatment owns colour
    assert owners["texture"] in ("distressed", "engraving", "ink_drawing")
    # One coherent instruction, not a list of keywords.
    text = vs.render_text(b, LIB)
    assert "One coherent style, not a collage." in text
    assert len(text) <= 520
    settings = vs.settings_block(b, LIB)
    assert "Seinen" in settings


def test_influence_moves_ownership() -> None:
    low = vs.plan(blend(("anime", 90), ("realism", 20), primary="anime"), LIB)
    high = vs.plan(blend(("anime", 20), ("realism", 90), primary="realism"), LIB)
    assert {a.owner for a in low.aspects if a.aspect == "form"} == {"anime"}
    assert {a.owner for a in high.aspects if a.aspect == "form"} == {"realism"}


def test_excluded_styles_become_looks_to_avoid() -> None:
    b = vs.StyleBlend(
        picks=[vs.StylePick(key="seinen", influence=80), vs.StylePick(key="anime", excluded=True)]
    )
    assert [p.key for p in b.active()] == ["seinen"]
    assert ["anime" in n.lower() for n in vs.avoid_names(b, LIB)] == [True]
    d = ad.ArtDirection(styles=b)
    assert any("anime" in x.lower() for x in ad.avoid_looks(d))


def test_conflicts_and_compatible_suggestions() -> None:
    clash = vs.conflicts(blend(("pure_bw", 70), ("full_color", 70)), LIB)
    assert clash
    assert clash[0]["severity"] == "clash"
    accents = vs.conflicts(blend(("color_accents", 60), ("full_color", 60)), LIB)
    assert accents
    # A curated pairing is not reported as a tension.
    assert not [
        c
        for c in vs.conflicts(blend(("seinen", 80), ("gothic", 40)), LIB)
        if c["severity"] == "tension"
    ]
    sug = vs.suggestions(blend(("pure_bw", 70), ("full_color", 70)), LIB)
    assert any(s["kind"] == "swap" for s in sug)


def test_surprise_keeps_locked_styles_and_is_compatible() -> None:
    locked = vs.StyleBlend(picks=[vs.StylePick(key="gothic", influence=70, locked=True)])
    for seed in range(15):
        out = vs.surprise(locked, LIB, seed=seed)
        keys = [p.key for p in out.picks]
        assert "gothic" in keys
        assert 2 <= len(keys) <= 6
        assert not [c for c in vs.conflicts(out, LIB) if c["severity"] == "clash"], keys
        assert sum(1 for k in keys if LIB[k].category == "color") <= 1
    first = vs.surprise(locked, LIB, seed=3)
    again = vs.surprise(locked, LIB, seed=3)
    assert first == again  # the same seed gives the same mix


def test_recommend_reads_brief_garment_and_settings() -> None:
    b, reasons = vs.recommend(
        LIB,
        text="dark manga lifter, gothic cathedral, back print",
        garments=["tshirt"],
        controls={"maturity": "mature", "anime_influence": "recognizable"},
    )
    keys = [p.key for p in b.picks]
    assert any(k in keys for k in ("seinen", "manga"))
    assert "gothic" in keys
    assert reasons
    # At most six looks; an apparel layout and a lettering style come on top (ADR 0036).
    assert len([p for p in b.picks if LIB[p.key].category not in ("layout", "lettering")]) <= 6
    assert len(b.picks) <= 8
    locked = [vs.StylePick(key="woodcut", influence=55, locked=True)]
    b2, _ = vs.recommend(LIB, text="cute", locked=locked)
    assert "woodcut" in [p.key for p in b2.picks]


def test_custom_style_from_words_and_in_a_blend() -> None:
    row = vs.style_from_words(
        "Gas station signage",
        "faded 90s gas station signage, chunky outlines, sun-bleached reds",
        LIB,
    )
    assert row["key"].endswith("gas_station_signage")
    assert row["description"]
    s = vs.custom_style({**row, "source": "person"})
    b = blend((s.key, 70), ("halftone", 40), custom=[{**row, "source": "person"}])
    lib = {**LIB, **vs.lib_for(b)}
    assert s.key in lib
    assert "Gas station signage" in vs.short_text(b, lib)
    assert vs.render_text(b, lib)


def test_palette_reaches_the_colour_wording() -> None:
    b = blend(("seinen", 80), ("custom_palette", 70), palette=["bone white", "aged gold"])
    assert "bone white" in vs.render_text(b, LIB)
    acc = blend(("ink_drawing", 80), ("color_accents", 70), palette=["blood red"])
    assert "blood red" in vs.render_text(acc, LIB)


def test_blend_limits() -> None:
    with pytest.raises(ValidationError):
        vs.StyleBlend(picks=[vs.StylePick(key=f"k{i:02d}") for i in range(13)])
    with pytest.raises(ValidationError):
        vs.StylePick(key="seinen", influence=101)
    assert vs.parse_blend(None).empty()
    assert vs.parse_blend({"picks": "nonsense"}).empty()


def test_quick_transforms_and_restyle_preserve_the_composition() -> None:
    for key in vs.QUICK_TRANSFORMS:
        b = vs.quick_blend(key)
        assert all(p.key in LIB for p in b.picks), key
        text = vs.restyle_instruction(b, LIB)
        assert "Preserve the subject, composition, proportions" in text
        assert len(text) <= 1200
    area = vs.restyle_instruction(vs.quick_blend("engraved"), LIB, area=True)
    assert "Engraving" in area


def test_styles_reach_every_stage_through_art_direction() -> None:
    b = blend(("seinen", 80), ("engraving", 50), ("pure_bw", 70), primary="seinen")
    d = ad.ArtDirection(styles=b)
    assert "Seinen" in ad.settings_text(d)
    rules = ad.render_rules(d)
    assert rules.startswith("Visual style:")
    assert "seinen" in rules.lower()
    assert len(rules) <= ad.LOOK_MAX
    assert "seinen" in ad.critique_text(d).lower()
    assert "style_fit" in ad.CRITERIA
    # The direction summary stays short; the look line shows styles only when asked.
    assert "styles:" not in ad.short(d)
    assert "styles:" in ad.short(d, styles=True)
    # No styles: nothing changes from before.
    plain = ad.ArtDirection()
    assert "seinen" not in ad.render_rules(plain).lower()


def test_recommend_keeps_every_locked_style() -> None:
    keys = ["seinen", "gothic", "engraving", "blackwork", "distressed", "stone", "film_grain"]
    locked = [vs.StylePick(key=k, influence=50, locked=True) for k in keys]
    b, _ = vs.recommend(LIB, text="dark manga", locked=locked)
    assert set(keys) <= {p.key for p in b.picks}


def test_restyle_names_the_avoided_styles() -> None:
    b = vs.StyleBlend(
        picks=[
            vs.StylePick(key="engraving", influence=80),
            vs.StylePick(key="anime", excluded=True),
        ]
    )
    for area in (False, True):
        text = vs.restyle_instruction(b, LIB, area=area)
        assert "Stay away from:" in text
        assert "anime" in text.lower()


def test_surprise_never_exceeds_the_blend_limit() -> None:
    keys = [s.key for s in vs.SEED if s.category == "texture"][: vs.MAX_PICKS]
    full = vs.StyleBlend(picks=[vs.StylePick(key=k, locked=True) for k in keys])
    out = vs.surprise(full, LIB, seed=1)
    assert [p.key for p in out.picks] == keys


def test_a_full_blend_previews_and_recommends() -> None:
    keys = ["seinen", *[s.key for s in vs.SEED if s.category == "texture"][:11]]
    full = vs.StyleBlend(picks=[vs.StylePick(key=k, locked=True) for k in keys])
    assert vs.compile_style_guidance(full, LIB)["render"]
    assert all(s["kind"] != "pairs_well" for s in vs.suggestions(full, LIB))
    b, _ = vs.recommend(LIB, text="gothic", locked=list(full.picks))
    assert len(b.picks) == 12


def test_a_clash_without_a_clean_swap_offers_removal() -> None:
    b = vs.StyleBlend(
        picks=[vs.StylePick(key=k, influence=60) for k in
               ("pure_bw", "full_color", "high_contrast", "color_accents")],
        primary="full_color",
    )  # fmt: skip
    sug = vs.suggestions(b, LIB)
    assert {s["key"] for s in sug if s["kind"] == "remove"} == {"pure_bw", "color_accents"}


def test_avoided_styles_are_never_suggested() -> None:
    b = vs.StyleBlend(
        picks=[
            vs.StylePick(key="pure_bw", influence=80),
            vs.StylePick(key="full_color", influence=50),
            vs.StylePick(key="high_contrast", excluded=True),
        ],
        primary="pure_bw",
    )
    assert "high_contrast" not in {s["key"] for s in vs.suggestions(b, LIB)}
    b = vs.StyleBlend(
        picks=[vs.StylePick(key="seinen", influence=80),
               vs.StylePick(key="crosshatching", excluded=True)],
    )  # fmt: skip
    assert "crosshatching" not in {s["key"] for s in vs.suggestions(b, LIB)}


def test_a_long_restyle_keeps_the_chosen_palette_and_whole_sentences() -> None:
    b = vs.StyleBlend(
        picks=[vs.StylePick(key="realism", influence=80)]
        + [vs.StylePick(key=k, influence=50) for k in
           ("manga", "graphite", "engraving", "distressed", "custom_palette")],
        primary="realism",
        palette=["cyan", "orange"],
    )  # fmt: skip
    text = vs.restyle_instruction(b, LIB)
    assert len(text) <= vs.RESTYLE_MAX
    assert "cyan" in text
    assert "orange" in text
    assert text.endswith(".")


def test_recommend_keeps_the_palette_of_a_locked_colour_treatment() -> None:
    locked = [vs.StylePick(key="custom_palette", influence=60, locked=True)]
    b, _ = vs.recommend(LIB, text="gothic", locked=locked, palette=["#0a0a0a", "gold"])
    assert b.palette == ["#0a0a0a", "gold"]
    assert "gold" in vs.render_text(b, LIB)
