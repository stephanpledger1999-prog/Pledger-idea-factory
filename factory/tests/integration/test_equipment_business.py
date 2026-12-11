"""Business ideas for selected equipment: sellable lines that say who buys them, what the
designs look like, what is sold and which machine makes each item (Stephan 2026-12-11)."""

from __future__ import annotations

import json
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from idea_factory.generation.prompts import ConstraintCard, build_prompt
from idea_factory.generation.schema import batch_json_schema, parse_batch
from idea_factory.generation.strategies import DEFAULT_ROTATION
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge.ideas import Lane
from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_creative_projects import _create, _last_run, _ready
from tests.integration.test_equipment import _business, _own
from tests.unit.test_generation_schema import _item

pytestmark = pytest.mark.integration


def _o1(c: psycopg.Connection) -> str:
    biz = _business(c)
    reg = eq.load(c, biz)
    assert reg is not None
    mid = eq.register_model(
        c, biz, type_slug="flatbed_uv_printer", manufacturer="xTool", model="O1 Omni",
        variant="DT+UV", summary="4-in-1 UV, UV DTF, DTF and DTG printer",
        processes=["uv_printing", "uv_dtf_transfer", "dtf_transfer", "dtg_printing"],
        specs={}, documentation=[], status="active", origin="custom", by="Stephan",
        person="Stephan",
    )  # fmt: skip
    _own(c, biz, str(mid), "planned")
    return str(mid)


def test_offer_schema_prompt_and_rotation() -> None:
    card = ConstraintCard(lane=Lane.ADJACENT, count=2, business_profile="shop",
                          strategy="equipment_business", offer=True)  # fmt: skip
    prompt = build_prompt(card)
    assert "Also give `offer`" in prompt
    assert "never invent a new tool" in prompt
    schema = batch_json_schema(2, offer=True)
    assert "offer" in schema["properties"]["ideas"]["items"]["required"]
    assert "offer" not in batch_json_schema(2)["properties"]["ideas"]["items"]["properties"]
    # An idea without an offer is rejected (and retried) when one is required
    parsed = parse_batch({"ideas": [_item()]}, offer=True)
    assert not parsed.valid
    assert parsed.invalid[0].errors[0]["loc"] == ["offer"]
    assert "equipment_business" not in DEFAULT_ROTATION


def test_business_ideas_on_planned_equipment_say_what_sells_and_what_makes_it(
    db_url: str,
    fake_cli: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        o1 = _o1(c)
    cfg = {
        "output_types": ["business_opportunities"],
        "quantity": 2,
        "equipment": {"strategy": "combined", "picks": [{"kind": "model", "ref": o1}]},
    }
    out = _create(db_url, fake_cli, cfg)
    assert out.returncode == 0, out.stdout + out.stderr
    prompt = (fake_cli.parent / "batch.offer_prompt").read_text()
    assert "Business lines on the selected equipment" in prompt
    assert "O1 Omni" in prompt
    assert "Do not invent new tools" in prompt
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, _, _, summary = _last_run(c)
        assert status == "done", summary
        assert summary["slices"][0]["strategy"] == "equipment_business"
        rows = c.execute(
            """SELECT o.idea_id, v.body FROM generation_output o
               JOIN idea i ON i.id = o.idea_id
               JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall()
        assert len(rows) == 2
        assert all(r[1]["offer"]["items"][0]["equipment"] for r in rows)
        facets = c.execute(
            "SELECT DISTINCT value FROM idea_facet WHERE facet = 'strategy' AND idea_id = ANY(%s)",
            ([r[0] for r in rows],),
        ).fetchall()
        assert facets == [("new_opportunity",)]
        idea_id = rows[0][0]
        # Every machine the offer names is in the checked plan, so none slips past the check
        plan = c.execute(
            "SELECT plan, checks FROM manufacturing_plan WHERE idea_id = %s", (idea_id,)
        ).fetchone()
        assert plan is not None
        refs = [e["ref"] for e in plan[0]["supporting_equipment"]]
        assert "xTool OR1 Rotary" in refs
        assert "xTool WonderPress" in refs
        assert any(f["kind"] == "unknown_equipment" for f in plan[1]["findings"])
        # A model named without its manufacturer still resolves when it is distinctive
        reg = eq.load(c, _business(c))
        assert reg.equipment("O1 Omni")[0] == o1
    # Replanning an existing idea (app "plan ideas" job) checks the offer's machines too
    sel = json.dumps({"strategy": "combined", "picks": [{"kind": "model", "ref": o1}]})
    out = _cli(db_url, fake_cli, "plan-ideas", "--idea", str(idea_id), "--selection", sel)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        newest = c.execute(
            """SELECT version, plan FROM manufacturing_plan WHERE idea_id = %s
               ORDER BY version DESC LIMIT 1""",
            (idea_id,),
        ).fetchone()
        assert newest is not None
        assert newest[0] == 2
        refs = [e["ref"] for e in newest[1]["supporting_equipment"]]
        assert "xTool OR1 Rotary" in refs
        assert "xTool WonderPress" in refs
    from idea_factory.api import auth
    from idea_factory.api.app import create_app

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("FACTORY_ENV", "development")
    auth.CONFIG.clear()
    with TestClient(create_app(ui_dir=tmp_path / "no-ui"), base_url="http://127.0.0.1") as client:
        got = client.get(f"/api/ideas/{idea_id}").json()
    assert got["offer"]["buyers"].startswith("Powerlifting")
    assert got["offer"]["items"][1]["equipment"] == ["xTool O1 Omni DT+UV", "xTool OR1 Rotary"]


def test_strict_business_runs_hold_ideas_whose_offer_needs_other_equipment(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        o1 = _o1(c)
    cfg = {
        "output_types": ["business_opportunities"],
        "quantity": 2,
        "equipment": {
            "strategy": "combined",
            "strict": True,
            "picks": [{"kind": "model", "ref": o1}],
        },
    }
    out = _create(db_url, fake_cli, cfg)
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, _, _, _, summary = _last_run(c)
        states = c.execute(
            "SELECT state FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchall()
    # The offers name a rotary and a heat press that are not registered or selected
    assert states, (out.stdout, summary)
    assert {s[0] for s in states} == {"quarantined"}, summary


def test_offer_equipment_listed_as_optional_becomes_required(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation.equipment_gen import with_offer_equipment

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        o1 = _o1(c)
        reg = eq.load(c, _business(c))
    plan = {
        "primary_equipment": [{"ref": f"model:{o1}", "name": "O1", "requirement": "required"}],
        "supporting_equipment": [
            {"ref": "heat press", "name": "Heat press", "requirement": "optional"}
        ],
    }
    offer = {"items": [{"item": "Tee", "design": "x", "equipment": ["heat press", "O1 Omni"]},
                       {"item": "Mug", "design": "y", "equipment": ["Mug press"]}]}  # fmt: skip
    got = with_offer_equipment(reg, plan, offer)
    assert got["supporting_equipment"][0]["requirement"] == "required"
    assert [e["ref"] for e in got["supporting_equipment"]] == ["heat press", "Mug press"]
    assert len(got["primary_equipment"]) == 1


def test_offer_machines_are_not_size_checked_against_another_products_size(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation.equipment_gen import with_offer_equipment
    from tests.integration.test_equipment import _plan

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        o1 = _o1(c)
        press = eq.register_model(
            c, biz, type_slug="auto_heat_press", manufacturer="xTool", model="WonderPress",
            variant="", summary="heat press", processes=["heat_pressing", "dtf_transfer"],
            specs={"working_area": {"value": "380 x 380 mm", "evidence": "estimate"}},
            documentation=[], status="active", origin="custom", by="Stephan", person="Stephan",
        )  # fmt: skip
        _own(c, biz, str(press), "planned")
        reg = eq.load(c, biz)
        assert reg is not None
        ctx = eq.resolve_selection(
            reg, strategy="combined", strict=False,
            picks=[{"kind": "model", "ref": o1, "state": "include"},
                   {"kind": "model", "ref": str(press), "state": "include"}],
            ownership=[], supporting_processes=[], plan_manufacturing=True,
            excluded_areas={}, included_areas={}, stored_rules=[],
        )  # fmt: skip
    # The plan is for a 300 x 400 mm sign; the offer also sells tees made on the press
    plan = _plan(f"model:{o1}", ["uv_printing"], ["Acrylic"],
                 object_size_mm={"x_mm": 300, "y_mm": 400})  # fmt: skip
    offer = {"items": [
        {"item": "Sign", "design": "x", "equipment": ["xTool O1 Omni DT+UV"]},
        {"item": "Tee", "design": "y", "equipment": ["xTool WonderPress"]},
    ]}  # fmt: skip
    got = eq.check_plan(reg, ctx, with_offer_equipment(reg, plan, offer))
    assert not any(f["kind"] == "too_large" for f in got["findings"]), got["findings"]
    assert any(
        f["kind"] == "size_unconfirmed" and "Tee" in f["message"] for f in got["findings"]
    ), got["findings"]
    assert got["status"] != "incompatible"

    # A machine the plan's own steps use keeps the plan's size check
    stepped = {**plan, "sequence": [*plan["sequence"], {"order": 2, "process": "heat_pressing",
               "equipment": "xTool WonderPress", "materials": ["Cotton"]}]}  # fmt: skip
    got = eq.check_plan(reg, ctx, with_offer_equipment(reg, stepped, offer))
    assert any(f["kind"] == "too_large" for f in got["findings"]), got["findings"]
    # An entry whose ref and name disagree covers only the machine the checker uses
    odd = {"ref": f"model:{o1}", "name": "xTool WonderPress", "requirement": "required"}
    mixed = {**plan, "primary_equipment": [odd]}
    refs = [e["ref"] for e in with_offer_equipment(reg, mixed, offer)["supporting_equipment"]]
    assert "xTool WonderPress" in refs
