"""Streetwear and tactical apparel graphics (ADR 0036): layout and lettering styles, the
image-and-words lockup, the Tactical Faith Streetwear starter, design variants of one
master, the transparent print master and apparel traits for reference images."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from idea_factory.api.directions import (
    STARTER_LOOKS,
    TACTICAL_LOOK,
    TACTICAL_STYLES,
    tactical_direction,
)
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.knowledge import studio as st
from idea_factory.knowledge.art_seed import NODES
from idea_factory.knowledge.colorways import make

LIB = vs.library()

REQUESTED = {
    # Stephan's list (13 Dec 2026), mapped to library keys: new ones and the ones that existed.
    "composition": ("circular_emblem", "badge_crest", "poster_layout", "back_statement",
                    "negative_space"),
    "illustration": ("tattoo_flash", "blackwork", "etching", "engraving", "crosshatching",
                     "pen_and_ink", "woodcut", "gothic", "dark_fantasy",
                     "religious_iconography", "tactical", "strength_culture"),
    "typography": ("bold_uppercase", "distressed_type", "military_stencil", "blackletter",
                   "arched_type", "stacked_type"),
    "texture": ("cracked", "distressed", "halftone", "film_grain", "rough_brush",
                "screen_print"),
}  # fmt: skip


def test_every_requested_trait_is_in_the_library() -> None:
    for group, keys in REQUESTED.items():
        for k in keys:
            assert k in LIB, (group, k)
    assert all(LIB[k].category == "layout" for k in REQUESTED["composition"])
    assert all(LIB[k].category == "lettering" for k in REQUESTED["typography"])
    assert {"layout", "lettering"} <= set(vs.CATEGORIES)


def test_layout_owns_composition_and_lettering_style_owns_lettering() -> None:
    blend = vs.StyleBlend(
        picks=[
            vs.StylePick(key="dark_fantasy", influence=90),
            vs.StylePick(key="circular_emblem", influence=50),
            vs.StylePick(key="blackletter", influence=50),
        ],
        primary="dark_fantasy",
    )
    owners = {a.aspect: a.owner for a in vs.plan(blend, LIB).aspects}
    assert owners["composition"] == "circular_emblem"
    assert owners["lettering"] == "blackletter"


def test_lockup_rule_only_when_layout_or_lettering_is_chosen() -> None:
    plain = vs.StyleBlend(picks=[vs.StylePick(key="engraving", influence=80)])
    assert "locked-up" not in vs.settings_block(plain, LIB)
    assert "locked up" not in vs.render_text(plain, LIB)
    lock = vs.StyleBlend(picks=[*plain.picks, vs.StylePick(key="badge_crest", influence=60)])
    assert "ONE locked-up garment graphic" in vs.settings_block(lock, LIB)
    assert vs.render_text(lock, LIB).endswith("locked up as one printable garment graphic.")
    assert any("not a drawing with text" in x for x in vs.critique_lines(lock, LIB))


def test_text_free_pieces_get_no_lockup_or_lettering() -> None:
    blend = vs.parse_blend(TACTICAL_STYLES)
    block = vs.settings_block(blend, LIB, words=False)
    assert "locked-up" not in block
    assert "no words" in block
    assert "Lettering:" not in block
    render = vs.render_text(blend, LIB, words=False)
    assert "lettering:" not in render
    assert render.endswith("No lettering in the image.")
    assert not any("not a drawing with text" in x for x in vs.critique_lines(blend, LIB, False))
    # The direction decides: a front emblem or a separately set slogan is text-free.
    tactical = adm.ArtDirection(styles=blend, lettering="in_art")
    assert adm.words_in_art(tactical)
    assert not adm.words_in_art(tactical.model_copy(update={"placement": "front_emblem"}))
    assert not adm.words_in_art(tactical.model_copy(update={"lettering": "separate"}))
    assert "No lettering in the image." in adm.render_rules(
        tactical.model_copy(update={"placement": "front_emblem"})
    )


def test_recommend_never_exceeds_the_blend_limit() -> None:
    locked = [
        vs.StylePick(key=k, influence=50, locked=True)
        for k in ("circular_emblem", "back_statement", "bold_uppercase", "distressed_type",
                  "military_stencil", "arched_type", "stacked_type")
    ]  # fmt: skip
    b, _ = vs.recommend(LIB, text="tactical faith gothic tattoo streetwear", locked=locked)
    assert len(b.picks) <= vs.MAX_PICKS
    assert [p.key for p in b.picks[:7]] == [p.key for p in locked]
    assert b.primary in {p.key for p in b.picks}


def test_starter_blend_renders_layout_lettering_and_ink_within_the_cap() -> None:
    g = vs.compile_style_guidance(TACTICAL_STYLES, LIB)
    assert g["conflicts"] == []
    render = g["render"]
    assert len(render) <= 520
    for words in ("composition:", "lettering:", "colour: pure black and white", "surface:"):
        assert words in render, words
    assert g["primary"] == "engraving"


def test_starter_is_original_and_valid() -> None:
    d = tactical_direction({"christian_art", "streetwear", "anime_fan_art"}, None)
    assert d["lettering"] == "in_art"
    assert d["include_areas"] == ["christian_art", "streetwear"]
    assert d["avoid_areas"] == ["anime_fan_art"]
    assert any("brand" in x for x in d["avoid"])
    assert any("copied brand" in x for x in TACTICAL_LOOK["avoid_look"])
    adm.ArtControls.model_validate(TACTICAL_LOOK["controls"])
    vs.StyleBlend.model_validate(TACTICAL_STYLES)
    assert "tactical_faith_streetwear" in STARTER_LOOKS
    # No brand is named anywhere in the starter.
    text = repr(d).lower()
    assert "combat iron" not in text


def test_recommend_reads_tactical_words() -> None:
    b, reasons = vs.recommend(LIB, text="tactical faith emblem, spiritual warfare back print")
    cats = {LIB[p.key].category for p in b.picks}
    assert {"layout", "lettering"} <= cats
    assert "tactical" in {p.key for p in b.picks} or "religious_iconography" in {
        p.key for p in b.picks
    }
    assert reasons


def test_custom_style_words_pick_layout_and_lettering() -> None:
    assert (
        vs.style_from_words("Crate stencil", "stencil lettering, chipped", LIB)["category"]
        == "lettering"
    )
    got = vs.style_from_words("Seal", "round emblem with words around", LIB)
    assert got["category"] == "layout"
    assert "composition" in got["aspects"]


def test_design_variants_compile_into_the_instruction() -> None:
    assert set(st.VARIANTS) == {
        "alt_composition", "alt_typography", "type_heavy", "illustration_heavy",
        "distressed", "clean",
    }  # fmt: skip
    c = st.clean_controls({"variant": "type_heavy"})
    assert c["variant"] == "type_heavy"
    text = st.compile_instruction("variation", c, [], has_start=True, variation=1, of=2)
    assert "Design variant (Typography-led)" in text
    assert "same visual language" in text
    # A variant keeps its own limits: no generic angle that would contradict it.
    clean = st.clean_controls({"variant": "clean"})
    for i in (1, 2, 3):
        third = st.compile_instruction("variation", clean, [], has_start=True, variation=i, of=3)
        assert "rougher" not in third
        assert "within what it keeps" in third
    # Without a starting version there is nothing to vary.
    assert "Design variant" not in st.compile_instruction("generate", c, [], has_start=False)
    with pytest.raises(ValueError, match="variant"):
        st.clean_controls({"variant": "neon"})


def test_transparent_version_keeps_colours_and_drops_the_background(tmp_path: Path) -> None:
    im = Image.new("RGB", (200, 200), (250, 248, 240))
    d = ImageDraw.Draw(im)
    d.ellipse([40, 40, 160, 160], fill=(200, 30, 30), outline=(0, 0, 0), width=8)
    src = tmp_path / "seal.png"
    im.save(src)
    out, op = make(src, "transparent", tmp_path / "v")
    with Image.open(out) as got:
        assert got.mode == "RGBA"
        assert got.getpixel((5, 5))[3] == 0
        assert got.getpixel((100, 100)) == (200, 30, 30, 255)
    assert op["kind"] == "transparent"


def test_reference_apparel_traits() -> None:
    for k in ("text_placement", "symbolism", "print_feel", "readability", "commercial_feel"):
        assert k in adm.ASPECTS


def test_knowledge_entries_for_the_genre() -> None:
    keys = {e["key"] for e in NODES}
    assert {"emblem_lockup", "monochrome_back_print", "military_stencil_type",
            "faith_warrior_streetwear", "text_beside_picture"} <= keys  # fmt: skip
    linked = {lk[1] for e in NODES for lk in e["links"]}
    assert linked <= keys
