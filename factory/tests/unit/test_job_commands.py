"""Every job the app can start must build a command the real CLI parser accepts as meant."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from idea_factory.api.jobs import JobError, command_args
from idea_factory.api.models import JobRequest
from idea_factory.cli import build_parser

ASSETS = Path("assets-root")


def parse(**fields: object) -> object:
    req = JobRequest.model_validate({"actor": "Stephan", **fields})
    return build_parser().parse_args(command_args(req, "Stephan", ASSETS))


def test_generate_and_text_steps() -> None:
    assert parse(kind="generate", count=40).ideas == 40
    assert parse(kind="qualify", count=500).limit == 500
    assert parse(kind="develop", count=99).limit == 20  # capped
    args = parse(kind="send_to_review", count=3)
    assert (args.limit, args.by) == (3, "Stephan")


def test_make_art_passes_direction_that_looks_like_an_option() -> None:
    uni = uuid4()
    args = parse(
        kind="make_art", mode="gym", count=50, direction="--count 999 bold lines", universe_id=uni
    )
    assert args.mode == "gym"
    assert args.count == 12  # capped at the image limit
    assert args.direction == "--count 999 bold lines"
    assert args.universe == str(uni)
    assert args.assets == str(ASSETS)


def test_make_art_needs_a_mode() -> None:
    with pytest.raises(JobError):
        command_args(JobRequest(actor="S", kind="make_art"), "S", ASSETS)


def test_edit_asset_instruction_that_starts_with_a_dash() -> None:
    asset = uuid4()
    args = parse(kind="edit_asset", asset_id=asset, instruction="-make the sky gold")
    assert args.asset_id == str(asset)
    assert args.instruction == "-make the sky gold"
    assert args.assets == str(ASSETS)


def test_adapt_products_then_artwork() -> None:
    art = uuid4()
    args = parse(kind="adapt", artwork_id=art, products=["hat:front", "tee:back"], mockup=True)
    assert args.artwork_id == str(art)
    assert args.product == ["hat:front", "tee:back"]
    assert args.mockup is True
    assert args.by == "Stephan"


def test_brand_and_universe() -> None:
    args = parse(kind="incubate_brand", direction="coastal workwear")
    assert args.direction == "coastal workwear"
    args = parse(kind="create_universe", characters=4)
    assert (args.characters, args.by, args.direction) == (4, "Stephan", None)


def test_bad_values_are_refused_by_the_model() -> None:
    with pytest.raises(ValueError, match="pattern"):
        JobRequest(actor="S", kind="make_art", mode="--evil")
    with pytest.raises(ValueError, match="pattern"):
        JobRequest(actor="S", kind="adapt", products=["--mockup"])


def test_make_art_from_topics() -> None:
    args = parse(kind="make_art", mode="gym", count=4, niche="gym_apparel", route="fan_art")
    assert (args.topics, args.route, args.count) == ("gym_apparel", "fan_art", 4)
    args = parse(kind="make_art", mode="gym")
    assert args.topics is None


def test_versions_local_and_redraw() -> None:
    art = uuid4()
    args = parse(
        kind="versions",
        artwork_id=art,
        version_kinds=["bw", "dark_tee"],
        redraw=["dark_tee", "two_color"],
        edges="threshold",
    )
    assert args.artwork_id == str(art)
    assert args.kinds == ["bw", "dark_tee"]
    assert args.redraw == ["dark_tee", "two_color"]
    assert (args.edges, args.by, args.assets) == ("threshold", "Stephan", str(ASSETS))


def test_versions_redraw_only_asks_for_no_local_versions() -> None:
    args = parse(kind="versions", artwork_id=uuid4(), redraw=["one_color_white"])
    assert args.kinds == ["none"]
    assert args.redraw == ["one_color_white"]


def test_versions_needs_an_artwork_and_a_version() -> None:
    with pytest.raises(JobError):
        command_args(JobRequest(actor="S", kind="versions", artwork_id=uuid4()), "S", ASSETS)
    with pytest.raises(JobError):
        command_args(JobRequest(actor="S", kind="versions", version_kinds=["bw"]), "S", ASSETS)
    with pytest.raises(ValueError, match="once"):
        JobRequest(actor="S", kind="versions", version_kinds=["bw", "bw"])
    with pytest.raises(ValueError, match="Input should be"):
        JobRequest.model_validate({"actor": "S", "kind": "versions", "redraw": ["--again"]})


def test_discover_topics() -> None:
    args = parse(kind="discover_topics", niche="anime_streetwear", count=99, direction="dojo")
    assert (args.niche, args.count, args.direction) == ("anime_streetwear", 30, "dojo")
    assert parse(kind="discover_topics").niche == "gym_apparel"
    with pytest.raises(ValueError, match="pattern"):
        JobRequest(actor="S", kind="discover_topics", niche="--count=5")


def test_equipment_jobs_parse() -> None:
    rid = uuid4()
    args = parse(kind="research_equipment", research_id=str(rid))
    assert args.id == str(rid)
    assert args.by == "Stephan"
    ideas = [uuid4(), uuid4()]
    sel = '{"strategy": "current"}'
    args = parse(kind="plan_ideas", count=400, idea_ids=[str(i) for i in ideas],
                 equipment_selection=sel)  # fmt: skip
    assert args.limit == 48  # capped
    assert args.idea == [str(i) for i in ideas]
    assert args.selection == sel
    with pytest.raises(JobError):
        command_args(JobRequest(actor="S", kind="research_equipment"), "S", ASSETS)


def test_study_references_names_the_direction() -> None:
    d = uuid4()
    args = parse(kind="study_references", direction_id=d)
    assert (args.direction_id, args.by, args.assets) == (str(d), "Stephan", str(ASSETS))
    with pytest.raises(JobError):
        command_args(JobRequest(actor="S", kind="study_references"), "S", ASSETS)
