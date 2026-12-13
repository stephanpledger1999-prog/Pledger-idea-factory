"""Artwork DNA pure logic (ADR 0035)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from idea_factory.generation.creative import dna

ANSWER = {
    "summary": "Heavy ink seinen figure with distressed print texture.",
    "distributions": {
        "influences": [
            {
                "label": "Japanese manga",
                "share": 40,
                "confidence": 0.8,
                "evidence": "screen-tone shading",
            },
            {
                "label": "Dark fantasy",
                "share": "25%",
                "confidence": "high",
                "evidence": "horned helm",
            },
            {"label": "Underground streetwear", "share": 20, "evidence": "bold back-print layout"},
            {"label": "Traditional engraving", "share": 15, "evidence": "parallel hatching"},
        ],
        "textures": {
            "Distressed ink": 35,
            "Halftone": 25,
            "Crosshatching": 20,
            "Film grain": 15,
            "Metallic texture": 5,
        },
        "typography": ["Blackletter", "Condensed sans"],
        "nonsense": [{"label": "x"}],
    },
    "intensities": {
        "realism": {"value": 45, "confidence": 0.7, "evidence": "anatomy plausible"},
        "contrast": {"value": "90", "evidence": "pure black on bone"},
        "complexity": 0.7,
        "symbolism": {"value": 60},
    },
    "manufacturing": {"methods": [{"method": "screen print", "verdict": "great", "why": "2 inks"}]},
    "brief_match": {"followed": ["mature tone"], "deviated": ["added text"], "extra": ["a moon"]},
}


def test_read_analysis_normalizes_and_keeps_evidence() -> None:
    p = dna.read_analysis(ANSWER)
    assert p is not None
    inf = p["distributions"]["influences"]
    assert [i["share"] for i in inf] == [40, 25, 20, 15]
    assert inf[1]["confidence"] == 0.85
    assert "horned" in inf[1]["evidence"]
    assert sum(i["share"] for i in p["distributions"]["textures"]) == 100
    # A plain list: order is the ranking, confidence is capped (no shares were given).
    typo = p["distributions"]["typography"]
    assert typo[0]["label"] == "Blackletter"
    assert typo[0]["share"] > typo[1]["share"]
    assert typo[0]["confidence"] <= 0.4
    assert p["intensities"]["contrast"]["value"] == 90
    assert p["intensities"]["complexity"]["value"] == 70
    assert p["manufacturing"]["methods"][0]["verdict"] == "good"
    assert p["brief_match"]["unrequested"] == ["a moon"]


def test_read_analysis_rejects_thin_answers() -> None:
    assert dna.read_analysis({"summary": "nice"}) is None
    assert dna.read_analysis("not json") is None


def test_normalize_keeps_locked_and_sums_to_100() -> None:
    items = [
        {"label": "A", "share": 50, "locked": True},
        {"label": "B", "share": 10},
        {"label": "C", "share": 30},
    ]
    out = dna.normalize(items)
    assert out[0]["share"] == 50
    assert sum(i["share"] for i in out) == 100
    assert out[2]["share"] > out[1]["share"]


def test_edit_helpers() -> None:
    p = dna.read_analysis(ANSWER)
    assert p is not None
    p["distributions"]["influences"][0]["locked"] = True
    r = dna.randomize(p, "influences", seed=3)
    assert r["distributions"]["influences"][0]["share"] == 40
    assert sum(i["share"] for i in r["distributions"]["influences"]) == 100
    other = {"distributions": {"textures": [{"label": "Woodcut", "share": 100}]}}
    c = dna.copy_category(p, other, "textures")
    assert [i["label"] for i in c["distributions"]["textures"]] == ["Woodcut"]
    # Exclusions and guidelines survive cleaning.
    p["excluded"] = {"textures": ["Chibi"]}
    p["guidelines"] = {"typography": "blackletter only", "bogus": "x"}
    q = dna.clean_profile(p)
    assert q["excluded"] == {"textures": ["Chibi"]}
    assert q["guidelines"] == {"typography": "blackletter only"}


def test_blend_weights_picks_and_conflicts() -> None:
    a = {
        "distributions": {
            "textures": [{"label": "Distressed", "share": 100}],
            "influences": [{"label": "Photographic realism", "share": 100}],
        },
        "intensities": {"contrast": {"value": 95}, "realism": {"value": 90}},
    }
    b = {
        "distributions": {
            "textures": [{"label": "Clean vector", "share": 100}],
            "influences": [{"label": "Chibi cartoon", "share": 100}],
            "typography": [{"label": "Blackletter", "share": 100}],
        },
        "intensities": {"contrast": {"value": 20}},
    }
    out = dna.blend(
        [{"profile": a, "weight": 70, "name": "A"}, {"profile": b, "weight": 30, "name": "B"}]
    )
    inf = {i["label"]: i["share"] for i in out["profile"]["distributions"]["influences"]}
    assert inf["Photographic realism"] == 70
    assert inf["Chibi cartoon"] == 30
    assert out["profile"]["intensities"]["contrast"]["value"] == round(0.7 * 95 + 0.3 * 20)
    kinds = {c["key"] for c in out["conflicts"]}
    assert "contrast" in kinds
    assert any(c["kind"] == "style" for c in out["conflicts"])
    # Texture picked from A only, typography from B only.
    picked = dna.blend(
        [
            {"profile": a, "weight": 50, "name": "A", "only": ["textures"]},
            {"profile": b, "weight": 50, "name": "B", "only": ["typography"]},
        ]
    )
    d = picked["profile"]["distributions"]
    assert [i["label"] for i in d["textures"]] == ["Distressed"]
    assert [i["label"] for i in d["typography"]] == ["Blackletter"]
    assert "influences" not in d
    resolved, notes = dna.resolve(
        out["profile"],
        out["conflicts"],
        {c["key"]: "coherent interpretation" for c in out["conflicts"] if c["kind"] == "style"},
    )
    assert notes
    assert "Reconcile" in resolved["guidelines"]["notes"]


def test_similarity_compare_and_search() -> None:
    p = dna.read_analysis(ANSWER)
    assert p is not None
    assert dna.similarity(p, p) == 1.0
    other = {
        "distributions": {"textures": [{"label": "Watercolor wash", "share": 100}]},
        "intensities": {"contrast": {"value": 10}},
    }
    s = dna.similarity(p, dna.clean_profile(other))
    assert s is not None
    assert s < 0.5
    cmp = dna.compare([("a", p), ("b", dna.clean_profile(other))])
    assert cmp["distributions"]["textures"]["Distressed ink"] == [35, None]
    assert cmp["intensities"]["contrast"] == [90, 10]
    ok, score = dna.matches(
        p,
        [
            {"intensity": "contrast", "min": 70},
            {"category": "textures", "label": "distressed"},
            {"category": "typography", "label": "blackletter"},
        ],
    )
    assert ok
    assert score > 0
    assert dna.matches(p, [{"category": "textures", "label": "watercolor"}])[0] is False


def test_guidance_keeps_and_changes() -> None:
    p = dna.read_analysis(ANSWER)
    assert p is not None
    p["excluded"] = {"textures": ["Chibi"]}
    text = dna.guidance(
        p,
        keep=["style", "texture", "contrast"],
        change=["subject", "composition", "slogan"],
        fidelity="close",
        name="Ronin back print",
    )
    assert "STYLE DNA" in text
    assert "dominant japanese manga (~40%)" in text
    assert "Contrast: very high (90/100)" in text
    assert "Change completely" in text
    assert "subject" in text
    assert "written slogan" in text
    assert "Never use: Chibi" in text
    assert "never reproduce the source" in text
    assert "creative guidance, not exact weights" in text
    hint = dna.render_hint(p, ["style", "texture", "contrast"])
    assert hint.startswith("Style DNA:")
    assert "japanese manga" in hint


def test_requested_vs_observed_uses_words() -> None:
    req = dna.read_analysis(ANSWER)
    assert req is not None
    obs = dna.clean_profile(
        {
            "distributions": {
                "influences": [{"label": "Manga", "share": 60}, {"label": "Gothic", "share": 40}],
                "textures": [{"label": "Halftone dots", "share": 100}],
            },
            "intensities": {"contrast": {"value": 50}, "realism": {"value": 50}},
        }
    )
    out = dna.requested_vs_observed(req, obs, ["style", "texture", "contrast"])
    by = {r["label"]: r for r in out["rows"]}
    assert by["Japanese manga"]["verdict"] == "strong"
    assert by["Dark fantasy"]["verdict"] == "missing"
    assert by["Halftone"]["observed"] == 100
    assert by["Contrast"]["verdict"] == "lower than asked"
    assert "not proof" in out["note"]


def test_aggregate_and_preferences() -> None:
    def prof(*labels: str, contrast: int = 80) -> dict:
        return dna.clean_profile(
            {
                "distributions": {"textures": [{"label": x, "share": 50} for x in labels]},
                "intensities": {"contrast": {"value": contrast}},
            }
        )

    ps = [
        ("1", prof("Distressed ink", "Halftone")),
        ("2", prof("Distressed ink", "Grain")),
        ("3", prof("Distressed ink", "Marble", contrast=30)),
    ]
    agg = dna.aggregate(ps)
    assert agg["signature"][0]["label"] == "Distressed ink"
    assert agg["signature"][0]["pieces"] == 3
    assert any(d["label"] == "Marble" for d in agg["differences"])
    assert agg["intensities"]["contrast"]["consistent"] is False
    assert any(u["category"] == "typography" for u in agg["unexplored"])
    assert agg["profile"]["distributions"]["textures"][0]["label"] == "Distressed ink"
    prefs = dna.preferences([p for _, p in ps[:2]], [p for _, p in ps] + [prof("Watercolor")] * 4)
    assert prefs
    assert prefs[0]["label"].lower() == "distressed ink"


def test_measure_from_pixels(tmp_path: Path) -> None:
    im = Image.new("RGBA", (200, 200), (255, 255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle((50, 50, 150, 150), fill=(0, 0, 0, 255))
    path = tmp_path / "a.png"
    im.save(path)
    m = dna.measure(path)
    assert 20 <= m["ink_coverage"] <= 30
    assert m["saturation"] < 5
    assert m["luminance_contrast"] > 50
    assert m["edge_density"] > 0
    assert "luminance contrast" in dna.measured_text(m)
    prompt = dna.analysis_prompt(title="T", brief_text="a brief", measured=m)
    assert "never a living artist" in prompt
    assert "NOT a measurement" in prompt


def test_clean_profile_survives_odd_shapes() -> None:
    odd = {"distributions": [], "intensities": "x", "excluded": ["a"], "guidelines": 3}
    p = dna.clean_profile(odd)
    assert p["distributions"] == {}
    assert "excluded" not in p


def test_one_percent_is_one_percent() -> None:
    p = dna.read_analysis(
        {
            "distributions": {"influences": {"Ink": 99, "Wash": 1}, "textures": {"Grain": 100}},
            "intensities": {"contrast": {"value": 1}, "realism": 0.4, "complexity": 50},
        }
    )
    assert p is not None
    assert [i["share"] for i in p["distributions"]["influences"]] == [99, 1]
    assert p["intensities"]["contrast"]["value"] == 1
    assert p["intensities"]["realism"]["value"] == 40


def test_blend_honours_a_named_intensity() -> None:
    a = dna.read_analysis(
        {
            "distributions": {
                "influences": {"Ink": 100},
                "textures": {"Grain": 100},
                "mediums": {"Pen": 100},
            },
            "intensities": {"realism": 90},
        }
    )
    b = dna.read_analysis(
        {
            "distributions": {
                "influences": {"Wash": 100},
                "textures": {"Paper": 100},
                "mediums": {"Brush": 100},
            },
            "intensities": {"realism": 10},
        }
    )
    assert a
    assert b
    out = dna.blend(
        [
            {"profile": a, "weight": 50, "only": ["realism"], "name": "A"},
            {"profile": b, "weight": 50, "only": ["influences"], "name": "B"},
        ]
    )
    assert out["profile"]["intensities"]["realism"]["value"] == 90


def test_guidance_keeps_constraints_when_long() -> None:
    dists = {
        cat: {f"{cat} trait number {n} with a long descriptive name": 20 for n in range(5)}
        for cat in dna.DISTRIBUTIONS
    }
    p = dna.clean_profile(dna.read_analysis({"distributions": dists}) or {})
    p["excluded"] = {"textures": ["glitter"]}
    p["guidelines"] = {"notes": "x" * 500, "typography": "y" * 500}
    text = dna.guidance(p, keep=list(dna.INHERIT_GROUPS), change=["subject"])
    assert len(text) <= 1500
    assert "Never use: glitter" in text
    assert "Change completely" in text
    assert "never reproduce" in text


def test_ink_coverage_on_transparent_canvas(tmp_path: Path) -> None:
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 49, 99], fill=(0, 0, 0, 255))
    im.putpixel((0, 0), (0, 0, 0, 0))
    path = tmp_path / "half.png"
    im.save(path)
    m = dna.measure(path)
    assert 40 <= m["ink_coverage"] <= 60


def test_search_zero_max_and_favour_survives_normalizing() -> None:
    p = dna.read_analysis(
        {
            "distributions": {
                "influences": {"Photographic realism": 100},
                "illustration": {"Flat vector": 100},
                "mediums": {"Pen": 100},
            },
            "intensities": {"realism": 90},
        }
    )
    assert p is not None
    assert dna.matches(p, [{"intensity": "realism", "min": 0, "max": 0}])[0] is False
    conflict = {
        "kind": "style",
        "key": "x",
        "label": "Photographic realism vs Flat vector",
        "options": ["favour photographic realism", "favour flat vector"],
    }
    q, _ = dna.resolve(p, [conflict], {"x": "favour photographic realism"})
    assert "illustration" not in q["distributions"]
    assert q["distributions"]["influences"][0]["share"] == 100


def test_blend_keeps_exclusions_and_flags_kept_excluded_traits() -> None:
    a = {
        "distributions": {"palette": [{"label": "Neon green", "share": 100}]},
        "excluded": {"palette": ["neon"], "textures": ["glitter"]},
    }
    b = {"distributions": {"palette": [{"label": "Bone white", "share": 100}]}}
    alone = dna.blend([{"profile": a, "weight": 100, "name": "A"}])
    assert alone["profile"]["excluded"]["textures"] == ["glitter"]
    out = dna.blend([{"profile": a, "weight": 50, "name": "A"}, {"profile": b, "weight": 50}])
    ex = [c for c in out["conflicts"] if c["kind"] == "exclusion"]
    assert len(ex) == 1
    assert ex[0]["trait"] == "Neon green"
    # Unresolved: the exclusion wins.
    q, _ = dna.resolve(out["profile"], out["conflicts"], {})
    assert [i["label"] for i in q["distributions"]["palette"]] == ["Bone white"]
    assert "neon" in q["excluded"]["palette"]
    # Chosen: the trait stays and the exclusion goes.
    q, _ = dna.resolve(out["profile"], out["conflicts"], {ex[0]["key"]: "use Neon green"})
    assert {i["label"] for i in q["distributions"]["palette"]} == {"Neon green", "Bone white"}
    assert "palette" not in (q.get("excluded") or {})


def test_conflict_keys_unique_per_pair() -> None:
    dists = {
        "influences": [
            {"label": "Minimalist", "share": 25},
            {"label": "Baroque", "share": 25},
            {"label": "Neon", "share": 25},
            {"label": "Monochrome", "share": 25},
        ]
    }
    keys = [c["key"] for c in dna.style_conflicts(dists, {})]
    assert len(keys) == 2
    assert len(set(keys)) == 2


def test_locked_group_not_also_changed_and_hint_uses_strongest() -> None:
    p = {
        "distributions": {
            "palette": [{"label": "Monochrome", "share": 100, "locked": True}],
            "influences": [
                {"label": "Ink", "share": 5},
                {"label": "Watercolour", "share": 5},
                {"label": "Woodcut", "share": 90},
            ],
        }
    }
    text = dna.guidance(p, keep=["style"], change=["palette", "subject"])
    assert "monochrome" in text.lower()
    change = next(x for x in text.splitlines() if x.startswith("- Change completely"))
    assert "palette" not in change
    assert "subject" in change
    assert "woodcut" in dna.render_hint(p, ["style"])


def test_guidelines_follow_effective_keep() -> None:
    p = {
        "distributions": {"influences": [{"label": "Ink", "share": 100}]},
        "guidelines": {"color": "Use only crimson and bone white", "typography": "Blackletter"},
    }
    changed = dna.guidance(p, keep=["style"], change=["palette"])
    assert "crimson" not in changed
    assert "Blackletter" not in changed
    kept = dna.guidance(p, keep=["style", "palette", "typography"], change=[])
    assert "crimson" in kept
    assert "Blackletter" in kept


def test_dna_style_note_carries_intensities_and_typography() -> None:
    from idea_factory.knowledge import dna_styles

    note = dna_styles.dna_note(
        {
            "distributions": {"typography": [{"label": "Blackletter", "share": 100}]},
            "intensities": {"contrast": {"value": 92}, "realism": {"value": 10}},
        }
    )
    assert "very high contrast" in note
    assert "blackletter" in note.lower()
    assert len(note) <= 300


def test_contradictory_labels_are_not_the_same_trait() -> None:
    req = dna.clean_profile(
        {"distributions": {"palette": [{"label": "Black and white", "share": 100}]}}
    )
    obs = dna.clean_profile(
        {"distributions": {"palette": [{"label": "Black and red", "share": 100}]}}
    )
    out = dna.requested_vs_observed(req, obs, ["palette"])
    assert out["followed"] == 0
    assert dna._same("Watercolour wash", "watercolor wash texture")


def test_symbolism_distribution_and_intensity_pick_separately() -> None:
    a = {
        "distributions": {"symbolism": [{"label": "Ravens", "share": 100}]},
        "intensities": {"symbolism": {"value": 10}},
    }
    b = {
        "distributions": {"symbolism": [{"label": "Keys", "share": 100}]},
        "intensities": {"symbolism": {"value": 90}},
    }
    out = dna.blend(
        [
            {"profile": a, "weight": 50, "name": "A", "only": ["symbolism"]},
            {"profile": b, "weight": 50, "name": "B", "only": ["i:symbolism"]},
        ]
    )
    p = out["profile"]
    assert [i["label"] for i in p["distributions"]["symbolism"]] == ["Ravens"]
    assert p["intensities"]["symbolism"]["value"] == 90


def test_result_check_includes_locked_characteristics() -> None:
    req = dna.clean_profile(
        {
            "distributions": {
                "influences": [{"label": "Woodcut", "share": 100}],
                "palette": [{"label": "Monochrome", "share": 100, "locked": True}],
            }
        }
    )
    obs = dna.clean_profile(
        {
            "distributions": {
                "influences": [{"label": "Woodcut", "share": 100}],
                "palette": [{"label": "Neon", "share": 100}],
            }
        }
    )
    out = dna.requested_vs_observed(req, obs, ["style"])
    assert out["deviated"] >= 1


def test_blend_keeps_guidelines_and_flags_differences() -> None:
    a = {
        "distributions": {"typography": [{"label": "Hand lettering", "share": 100}]},
        "guidelines": {"typography": "Use only lowercase letters"},
    }
    b = {
        "distributions": {"typography": [{"label": "Blackletter", "share": 100}]},
        "guidelines": {"typography": "All caps, tall and narrow"},
    }
    alone = dna.blend([{"profile": a, "weight": 100, "name": "A"}])
    assert alone["profile"]["guidelines"]["typography"] == "Use only lowercase letters"
    both = dna.blend(
        [{"profile": a, "weight": 50, "name": "A"}, {"profile": b, "weight": 50, "name": "B"}]
    )
    c = next(x for x in both["conflicts"] if x["kind"] == "guideline")
    q, _ = dna.resolve(both["profile"], both["conflicts"], {c["key"]: "B"})
    assert q["guidelines"]["typography"] == "All caps, tall and narrow"


def test_dna_style_note_keeps_exclusions_first() -> None:
    from idea_factory.knowledge import dna_styles

    note = dna_styles.dna_note(
        {
            "distributions": {"typography": [{"label": "Blackletter", "share": 100}]},
            "excluded": {"textures": ["glitter foil"]},
        }
    )
    assert note.startswith("From Artwork DNA: never use glitter foil")


def test_intensity_out_of_hundred_not_rescaled() -> None:
    assert dna.read_intensity({"value": "5/100"})["value"] == 5  # type: ignore[index]
    assert dna.read_intensity({"value": "10/100"})["value"] == 10  # type: ignore[index]
    assert dna.read_intensity({"value": "7/10"})["value"] == 70  # type: ignore[index]
