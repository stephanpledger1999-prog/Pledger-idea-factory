"""Creative Studio building blocks (ADR 0025): instructions, capabilities, palette, layouts."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from idea_factory.knowledge import studio as st


def _controls(**kw: object) -> dict[str, object]:
    return st.clean_controls(kw)


def test_instruction_orders_images_and_states_rules() -> None:
    refs = [st.RefInput("composition", 90, "a poster"), st.RefInput("palette", 10)]
    c = _controls(keep="the barbell", change="the lettering", avoid="gradients", aspect="4:5")
    text = st.compile_instruction("refine", c, refs, has_start=True)
    lines = text.splitlines()
    assert lines[0].startswith("Image 1 is the current version")
    assert "KEEP exactly as they are: the barbell." in lines
    assert "CHANGE: the lettering." in lines
    assert "AVOID: gradients." in lines
    assert "Format: 4:5 aspect ratio." in lines
    assert any(x.startswith("Image 2 is a reference") and "closely (90%)" in x for x in lines)
    assert any(x.startswith("Image 3 is a reference") and "light hint (10%)" in x for x in lines)
    # Deterministic: the preview is what is sent.
    assert text == st.compile_instruction("refine", c, refs, has_start=True)


def test_generate_without_start_and_variation_angles() -> None:
    c = _controls(subject="a lion lifting")
    gen = st.compile_instruction("generate", c, [], brief="gym tee", has_start=False)
    assert gen.startswith("Create a new original artwork")
    assert "Brief: gym tee" in gen
    assert "Image 1" not in gen
    a = st.compile_instruction("variation", c, [], has_start=True, variation=1, of=2)
    b = st.compile_instruction("variation", c, [], has_start=True, variation=2, of=2)
    assert a != b
    assert "variation 2 of 2" in b
    ex = st.compile_instruction(
        "refine", _controls(change="x"), [], has_start=True, exclusions="no skulls"
    )
    assert "AVOID: no skulls." in ex


def test_controls_are_validated() -> None:
    with pytest.raises(ValueError, match="rrggbb"):
        st.clean_controls({"palette_hex": ["black"]})
    with pytest.raises(ValueError, match="aspect"):
        st.clean_controls({"aspect": "5:9"})
    c = st.clean_controls({"palette_hex": ["#000000", "#000000"], "enforce_palette": True})
    assert c["palette_hex"] == ["#000000"]
    assert c["enforce_palette"]
    assert not st.clean_controls({"enforce_palette": True})["enforce_palette"]  # no colours


def test_capabilities_say_how_each_control_is_applied() -> None:
    caps = st.capabilities("codex_cli")
    hows = {k: v["how"] for k, v in caps.items()}
    assert hows["references"] == "direct"
    assert hows["reference_roles"] == "prompt"
    assert hows["palette_exact"] == "local"
    assert hows["seed"] == "unsupported"
    area = st.capabilities("codex_cli", area=True)
    assert area["selection"]["how"] == "local"
    assert set(hows) | set(area) == set(st.CONTROL_LABELS)
    with pytest.raises(ValueError, match="no capability profile"):
        st.capabilities("nope")


def test_palette_check_and_snap(tmp_path: Path) -> None:
    im = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
    for x in range(5):
        for y in range(10):
            im.putpixel((x, y), (200, 30, 30, 255))  # red, off palette
    im.putpixel((9, 9), (0, 0, 0, 0))
    src = tmp_path / "a.png"
    im.save(src)
    pal = ["#000000", "#efe9dc"]
    before = st.palette_check(src, pal)
    assert before["share_in_palette"] == pytest.approx(0.5, abs=0.05)
    assert not before["passes"]
    assert before["off_palette"]
    snapped = st.snap_to_palette(src, pal, tmp_path)
    after = st.palette_check(snapped, pal)
    assert after["share_in_palette"] == 1.0
    assert after["passes"]
    with Image.open(snapped) as s:
        assert s.getpixel((9, 9))[3] == 0  # transparency kept


def test_parse_area_and_wrap() -> None:
    assert st.parse_area("330 x 420 mm") == (12.99, 16.54)
    assert st.parse_area("15 \u00d7 15 in") == (15.0, 15.0)
    assert st.parse_area(None) is None
    assert st.parse_area("big") is None
    assert st.wrap_width(2.95, 0.25) == pytest.approx(9.02, abs=0.01)


def test_equipment_checks_and_chain() -> None:
    o1 = SimpleNamespace(
        id="o1",
        name="O1",
        type_slug="flatbed_uv_printer",
        status="active",
        specs={"working_area": {"value": "330 x 420 mm", "evidence": "sourced"}},
    )
    press = SimpleNamespace(
        id="wp",
        name="Press",
        type_slug="auto_heat_press",
        status="active",
        specs={"working_area": {"value": "380 x 380 mm", "evidence": "sourced"}},
    )
    tee = st.PRODUCTS["tee_back"]
    checks = st.equipment_checks(tee, 12, 16, None, [o1, press])
    assert [(c["machine"], c["level"]) for c in checks] == [("O1", "ok"), ("Press", "problem")]
    assert st.equipment_checks(tee, 12, 16, None, [])[0]["level"] == "unknown"
    holdings = [SimpleNamespace(model_id="o1", capability_class="planned")]
    opts = st.equipment_options(tee, {"o1": o1, "wp": press}, holdings)
    dtf = next(o for o in opts if o["process"] == "dtf_transfer")
    assert not dtf["covered"]
    assert "Powder and cure the film" in dtf["missing"]
    assert dtf["steps"][0]["machines"][0]["capability_class"] == "planned"


def test_render_layout_places_art_on_the_print_area(tmp_path: Path) -> None:
    art = tmp_path / "art.png"
    Image.new("RGBA", (600, 300), (10, 10, 10, 255)).save(art)
    out, ops = st.render_layout(
        art,
        tmp_path / "o",
        width_in=4,
        height_in=2,
        scale=0.5,
        offset_x_in=0,
        offset_y_in=0.25,
        knock_out_bg=False,
    )
    place = next(o for o in ops if o["op"] == "place")
    assert place["art_in"] == [2.0, 1.0]
    assert place["effective_dpi"] == 300
    with Image.open(out) as im:
        assert im.size == (1200, 600)
        assert im.getpixel((0, 0))[3] == 0  # outside the art stays transparent
        assert im.getpixel((600, 75 + 150))[3] == 255


def test_print_step_needs_a_machine_that_lists_the_process() -> None:
    uv_only = SimpleNamespace(
        id="uv",
        name="UV flatbed",
        type_slug="flatbed_uv_printer",
        status="active",
        processes=["uv_printing"],
    )
    unknown = SimpleNamespace(
        id="un", name="Unlisted", type_slug="flatbed_uv_printer", status="active", processes=[]
    )
    holdings = [
        SimpleNamespace(model_id="uv", capability_class="planned"),
        SimpleNamespace(model_id="un", capability_class="planned"),
    ]
    chain = st.process_chain("dtf_transfer", [uv_only, unknown], holdings)
    printers = chain[0]["machines"]
    assert [m["name"] for m in printers] == ["Unlisted"]
    assert printers[0]["process_unconfirmed"] is True
    rotary = st.process_chain("uv_printing", [uv_only], holdings[:1])
    assert rotary[1]["machines"][0]["process_unconfirmed"] is False
