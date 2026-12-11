"""Equipment registry and equipment-driven generation end to end (ADR 0021), against the
simulated Claude Code CLI. Q1-Q14 in test names are Stephan's acceptance criteria."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge import taxonomy as taxo
from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_creative_projects import (
    _create,
    _fresh_ideas,
    _global_exclude,
    _last_run,
    _ready,
)

pytestmark = pytest.mark.integration


def _business(c: psycopg.Connection) -> UUID:
    row = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
    assert row is not None
    biz = UUID(row[0])
    taxo.ensure_seed(c, biz)
    return biz


def _model(c: psycopg.Connection, name: str) -> str:
    row = c.execute(
        "SELECT id FROM equipment_model WHERE manufacturer || ' ' || model ILIKE %s",
        (f"%{name}%",),
    ).fetchone()
    assert row is not None, name
    return str(row[0])


def _own(c: psycopg.Connection, biz: UUID, model_id: str, cls: str = "current") -> None:
    c.execute("SELECT set_config('app.person', 'Stephan', false)")
    c.execute(
        """INSERT INTO equipment_inventory (business_id, model_id, type_area_id, label,
               capability_class, verified_by, verified_at, supplier, created_by, updated_by)
           VALUES (%s, %s, (SELECT type_area_id FROM equipment_model WHERE id = %s), 'mine',
                   %s, %s, CASE WHEN %s = 'current' THEN now() END, %s, 'Stephan', 'Stephan')""",
        (
            biz,
            model_id,
            model_id,
            cls,
            "Stephan" if cls == "current" else None,
            cls,
            "Local print shop" if cls == "outsourced" else None,
        ),
    )
    c.execute("SELECT set_config('app.person', '', false)")


def _with_text(bindir: Path, words: str) -> None:
    """Give every simulated idea these words (the simulated planner reacts to them)."""
    batch = bindir.parent / "batch.json"
    data = json.loads(batch.read_text())
    for idea in data["ideas"]:
        idea["description"] += " " + words
    batch.write_text(json.dumps(data))


def _create_with(db_url: str, bindir: Path, cfg: dict[str, Any], words: str) -> Any:
    path = bindir.parent / "cfg-words.json"
    path.write_text(json.dumps(cfg, default=str))
    _fresh_ideas(bindir)
    _with_text(bindir, words)
    return _cli(db_url, bindir, "create", "--config", str(path))


def _plans(c: psycopg.Connection, run_id: Any) -> list[tuple[Any, ...]]:
    return c.execute(
        "SELECT idea_id, status, checks, plan FROM manufacturing_plan WHERE run_id = %s",
        (run_id,),
    ).fetchall()


def test_q1_q2_q12_q14_taxonomy_registration_persistence_and_evidence(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    out = _cli(db_url, fake_cli, "equipment", "taxonomy")
    assert out.returncode == 0, out.stderr
    for name in (
        "Laser engraving and cutting",
        "Embroidery",
        "3D printing",
        "Digital design and production software",
    ):
        assert name in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        assert taxo.ensure_seed(c, biz) == 0  # idempotent
        cats = c.execute(
            "SELECT count(*) FROM creative_area WHERE kind = 'equipment_category'"
        ).fetchone()
        assert cats is not None
        assert cats[0] >= 26
        # Q2: register a model by hand; a person may verify a spec, a workflow may not
        reg = eq.load(c, biz)
        mid = eq.register_model(
            c, biz, type_slug="co2_laser", manufacturer="Test", model="Beam 40",
            variant="", summary="", processes=["laser_cutting", "laser_engraving"],
            specs={"working_area": {"value": "400 x 300 mm", "evidence": "estimate"}},
            documentation=[], status="active", origin="custom", by="Stephan", person="Stephan",
        )  # fmt: skip
        with pytest.raises(eq.EquipmentError):
            eq.update_specs(
                c, biz, mid,
                {"working_area": {"value": "400 x 300 mm", "evidence": "verified"}},
                by="workflow", person=None,
            )  # fmt: skip
        with pytest.raises(psycopg.errors.RaiseException):  # the database refuses it too
            c.execute(
                """UPDATE equipment_model SET specs = jsonb_set(specs, '{working_area}',
                       '{"value": "1", "evidence": "verified", "verified_by": "x"}')
                   WHERE id = %s""",
                (mid,),
            )
        eq.update_specs(
            c, biz, mid,
            {"working_area": {"value": "400 x 300 mm", "evidence": "verified",
                              "source": "https://example.com/manual"}},
            by="Stephan", person="Stephan",
        )  # fmt: skip
        assert reg is not None
    # Q12: a fresh connection sees everything (nothing lives in memory)
    with psycopg.connect(db_url, autocommit=True) as c:
        reg = eq.load(c, _business(c))
        beam = reg.models[str(mid)]
        assert beam.specs["working_area"]["evidence"] == "verified"
        assert beam.specs["working_area"]["verified_by"] == "Stephan"
        # Q14: seeded specs carry their evidence; nothing is owned by default
        p2s = reg.models[_model(c, "P2S")]
        assert p2s.specs["working_area"]["evidence"] == "sourced"
        assert p2s.specs["working_area"]["source"].startswith("https://")
        assert reg.holdings == []
        assert {m.status for m in reg.models.values()} == {"active"}
        changes = c.execute(
            "SELECT count(*) FROM equipment_spec_change WHERE model_id = %s", (mid,)
        ).fetchone()
        assert changes is not None
        assert changes[0] >= 1


def test_q3_q4_q13_single_and_combined_equipment_runs_get_checked_plans(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    # Q3: one type, explored individually
    cfg = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {"strategy": "individual", "picks": [{"kind": "type", "ref": "co2_laser"}]},
    }
    out = _create(db_url, fake_cli, cfg)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, resolved, _, summary = _last_run(c)
        assert status == "done", summary
        assert [u["key"] for u in resolved["equipment"]["units"]] == ["type:co2_laser"]
        assert "EQUIPMENT" in resolved["direction_preview"]
        assert "CO2 laser" in resolved["direction_preview"]
        plans = _plans(c, run_id)
        assert len(plans) == 2
        # Simulated plans use the CO2 laser on hardwood: compatible, but nothing is owned
        # or verified, so never "verified"
        assert {p[1] for p in plans} <= {"compatible_unverified", "unknown"}
        links = c.execute(
            "SELECT count(*) FROM equipment_link WHERE idea_id = ANY(%s)",
            ([p[0] for p in plans],),
        ).fetchone()
        assert links is not None
        assert links[0] >= 2
    # Q4: several types combined into one concept
    cfg = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {
            "strategy": "combined",
            "picks": [
                {"kind": "type", "ref": "dtf_printer"},
                {"kind": "category", "ref": "embroidery_equipment"},
            ],
        },
    }
    out = _create_with(db_url, fake_cli, cfg, "hoodie")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, resolved, _, summary = _last_run(c)
        assert status == "done", summary
        assert [len(s["equipment"]) for s in resolved["plan"]] == [2]
        assert "Combine" in resolved["direction_preview"]
        plan = _plans(c, run_id)[0][3]
        assert plan["supporting_equipment"][0]["ref"] == "heat press"
        assert "heat_pressing" in plan["processes"]


def test_q13_strict_runs_hold_unsafe_and_out_of_selection_concepts(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    cfg = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {
            "strategy": "strict",
            "strict": True,
            "picks": [{"kind": "type", "ref": "co2_laser"}],
        },
    }
    out = _create_with(db_url, fake_cli, cfg, "cut from pvc sheet")
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, _status, _resolved, _, _summary = _last_run(c)
        plans = _plans(c, run_id)
        assert plans
        assert {p[1] for p in plans} == {"unsafe"}
        unsafe = [f for f in plans[0][2]["findings"] if f["level"] == "unsafe"]
        assert unsafe
        assert "PVC" in unsafe[0]["message"]
        assert unsafe[0]["source"].startswith("https://")
        held = c.execute(
            "SELECT count(*) FROM idea WHERE id = ANY(%s) AND status = 'quarantined'",
            ([p[0] for p in plans],),
        ).fetchone()
        assert held is not None
        assert held[0] == len(plans)
        v = c.execute(
            "SELECT count(*) FROM exclusion_violation WHERE run_id = %s AND stage = 'equipment'",
            (run_id,),
        ).fetchone()
        assert v is not None
        assert v[0] == len(plans)
    assert out.returncode in (0, EXIT_INCOMPLETE)
    # Equipment outside the strict selection (a CNC router) is held too
    out = _create_with(db_url, fake_cli, cfg, "router")
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        plans = _plans(c, run_id)
        assert plans
        assert {p[1] for p in plans} == {"outside_selection"}


def test_q6_q7_q8_owned_only_exclusions_and_unpurchased_exploration(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    owned = {"output_types": ["ideas"], "quantity": 2, "equipment": {"strategy": "current"}}
    # Q7: nothing is owned yet, so an owned-only run is blocked, never guessed
    out = _create(db_url, fake_cli, owned)
    assert out.returncode != 0
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, conflicts, _ = _last_run(c)
        assert status == "blocked"
        assert any(x["kind"] == "equipment_unsatisfiable" for x in conflicts)
        biz = _business(c)
        p2s = _model(c, "P2S")
        # A workflow can't put anything in My Equipment
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                """INSERT INTO equipment_inventory (business_id, model_id, type_area_id, label,
                       capability_class, created_by, updated_by)
                   VALUES (%s, %s, (SELECT type_area_id FROM equipment_model WHERE id = %s),
                           'x', 'planned', 'workflow', 'workflow')""",
                (biz, p2s, p2s),
            )
        _own(c, biz, p2s)
    out = _create(db_url, fake_cli, owned)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "done"
        assert [u["model_id"] for u in resolved["equipment"]["units"]] == [p2s]
    # Q6: a global category exclusion beats a run's pick of a type under it
    _global_exclude(db_url, "laser_processing")
    picked = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {"strategy": "individual", "picks": [{"kind": "type", "ref": "co2_laser"}]},
    }
    out = _create(db_url, fake_cli, picked)
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, conflicts, _ = _last_run(c)
        assert status == "blocked"
        kinds = {x["kind"] for x in conflicts}
        assert "included_but_excluded" in kinds, conflicts
        assert resolved["equipment"]["units"] == []
    # Q8: explore equipment that is not owned (future strategy) with a model exclusion
    f1 = None
    with psycopg.connect(db_url, autocommit=True) as c:
        f1 = _model(c, "F1 Ultra")
    future = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {
            "strategy": "future",
            "picks": [
                {"kind": "type", "ref": "dtf_printer"},
                {"kind": "model", "ref": f1, "state": "exclude"},
            ],
        },
    }
    out = _create_with(db_url, fake_cli, future, "tee")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _run_id, status, resolved, *_ = _last_run(c)
        assert status == "done"
        assert "does not own" in resolved["direction_preview"]
        assert "not in My Equipment" in resolved["direction_preview"]
        assert f1 in resolved["equipment"]["excluded_models"]


def test_q9_q10_brand_restrictions_and_reusable_presets(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        # A brand restricted to DTF, heat press and embroidery (a person sets brand rules)
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        brand = c.execute(
            """INSERT INTO brand (business_id, workspace_id, name)
               SELECT id, workspace_id, 'Iron Oath' FROM business WHERE id = %s RETURNING id""",
            (biz,),
        ).fetchone()
        assert brand is not None
        for slug in ("dtf_printing", "heat_transfer", "embroidery_equipment"):
            c.execute(
                """INSERT INTO area_rule (business_id, scope, scope_ref, effect, area_id,
                       strength, created_by, created_by_kind, updated_by)
                   VALUES (%s, 'brand', %s, 'include',
                           (SELECT id FROM creative_area WHERE slug = %s), 'strict',
                           'Stephan', 'person', 'Stephan')""",
                (biz, str(brand[0]), slug),
            )
        c.execute("SELECT set_config('app.person', '', false)")
    cfg = {
        "output_types": ["ideas"],
        "quantity": 2,
        "brand_id": str(brand[0]),
        "equipment": {"strategy": "unrestricted"},
    }
    out = _create_with(db_url, fake_cli, cfg, "hoodie")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "done"
        restr = resolved["equipment"]["restrictions"]
        assert restr
        assert restr[0]["scope"] == "brand"
        assert "dtf_printer" in restr[0]["types"]
        assert "co2_laser" not in restr[0]["types"]
    # The same brand can't pick a laser: the restriction wins
    cfg["equipment"] = {"strategy": "individual", "picks": [{"kind": "type", "ref": "co2_laser"}]}
    _create(db_url, fake_cli, cfg)
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "blocked"
    # Q10: a preset keeps an equipment selection and is reused by name
    sel = {
        "strategy": "combined",
        "picks": [
            {"kind": "type", "ref": "dtf_printer"},
            {"kind": "category", "ref": "embroidery_equipment"},
        ],
    }
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute(
            """INSERT INTO generation_preset (business_id, name, config, created_by, updated_by)
               VALUES (%s, 'Gym DTF + embroidery', %s, 'Stephan', 'Stephan')""",
            (biz, json.dumps({"output_types": ["ideas"], "quantity": 2, "equipment": sel})),
        )
    _fresh_ideas(fake_cli)
    out = _cli(db_url, fake_cli, "create", "--preset", "Gym DTF + embroidery")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "done"
        assert {u["key"] for u in resolved["equipment"]["units"]} == {
            "type:dtf_printer",
            "category:embroidery_equipment",
        }


def test_q11_opportunity_report_and_research_proposals(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    cfg = {
        "output_types": ["ideas"],
        "quantity": 2,
        "equipment": {"strategy": "future", "picks": [{"kind": "type", "ref": "co2_laser"}]},
    }
    out = _create(db_url, fake_cli, cfg)
    assert out.returncode == 0, out.stdout + out.stderr
    cfg["equipment"]["picks"] = [{"kind": "type", "ref": "dtf_printer"}]
    out = _create_with(db_url, fake_cli, cfg, "tee")
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        reg = eq.load(c, biz)
        # Laser-only concepts: buying a CO2 laser would unlock them
        rep = eq.opportunity(c, biz, reg, model_id=_model(c, "P2S"))
        assert len(rep["ideas_unlocked"]) >= 2
        assert rep["ownership"] == "not in My Equipment"
        assert "not of customers" in rep["demand"]
        assert rep["acquisition_cost"] is None or rep["acquisition_cost"]["evidence"] != "verified"
        # DTF concepts also need a heat press that isn't owned: required, not unlocked
        rep = eq.opportunity(c, biz, reg, model_id=_model(c, "F13"))
        assert len(rep["ideas_requiring"]) >= 2
        assert rep["ideas_unlocked"] == []
        assert rep["acquisition_cost"]["evidence"] == "sourced"
        ranked = eq.rank_opportunities(c, biz, reg)
        assert ranked
        assert ranked[0]["score"] >= ranked[-1]["score"]
    # Research proposes a machine: every field AI-generated, a new type is discovered
    out = _cli(db_url, fake_cli, "research-equipment", "--query", "Acme Puffer 3000")
    assert out.returncode == 0, out.stdout + out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    with psycopg.connect(db_url, autocommit=True) as c:
        row = c.execute(
            """SELECT m.status, m.origin, m.specs, m.processes, a.origin, a.kind
               FROM equipment_model m JOIN creative_area a ON a.id = m.type_area_id
               WHERE m.id = %s""",
            (res["model_id"],),
        ).fetchone()
        assert row is not None
        status, origin, specs, procs, area_origin, kind = row
        assert (status, origin) == ("proposed", "research")
        assert {s["evidence"] for s in specs.values()} == {"ai_generated"}
        assert procs == ["heat_pressing"]  # unknown process ids are dropped
        assert (area_origin, kind) == ("discovered", "equipment_type")
        # The proposal is announced in the Equipment section; seeded machines never are.
        notes = c.execute(
            "SELECT entity_id::text FROM notification WHERE kind = 'equipment_discovered'"
        ).fetchall()
        assert notes == [(res["model_id"],)]


def test_production_needs_verified_compatible_plans_and_ready_art_needs_a_person(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    cfg = {
        "output_types": ["ideas"],
        "quantity": 1,
        "equipment": {"strategy": "individual", "picks": [{"kind": "type", "ref": "co2_laser"}]},
    }
    assert _create(db_url, fake_cli, cfg).returncode == 0
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        run_id, *_ = _last_run(c)
        plan = c.execute(
            "SELECT id, idea_id, status FROM manufacturing_plan WHERE run_id = %s", (run_id,)
        ).fetchone()
        assert plan is not None
        assert plan[2] != "compatible_verified"
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                """INSERT INTO production_authorization (business_id, plan_id, idea_id,
                       authorized_by) VALUES (%s, %s, %s, 'Stephan')""",
                (biz, plan[0], plan[1]),
            )


def test_q5_artwork_for_processes_is_a_concept_until_a_person_checks_it(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    cfg = {
        "output_types": ["artwork"],
        "quantity": 1,
        "equipment": {
            "strategy": "combined",
            "picks": [{"kind": "type", "ref": "co2_laser"}, {"kind": "type", "ref": "dtf_printer"}],
        },
    }
    out = _create(db_url, fake_cli, cfg)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, resolved, *_ = _last_run(c)
        assert status == "done"
        d = resolved["direction_preview"]
        assert "Laser engraving" in d
        assert "DTF" in d
        rows = c.execute(
            "SELECT artwork_id, process_slug, level FROM artwork_readiness WHERE run_id = %s",
            (run_id,),
        ).fetchall()
        assert rows
        assert {r[2] for r in rows} == {"concept"}
        art, proc = rows[0][0], rows[0][1]
        # Nobody (not even a person) can call it manufacturing-ready without passed checks
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                """INSERT INTO artwork_readiness (business_id, artwork_id, process_slug, level,
                       checks, set_by)
                   SELECT business_id, id, %s, 'manufacturing_ready',
                          '{"test_burn": {"passed": true}, "line_weight": {"passed": false}}',
                          'Stephan'
                   FROM artwork WHERE id = %s""",
                (proc, art),
            )
        c.execute("SELECT set_config('app.person', '', false)")
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                """INSERT INTO artwork_readiness (business_id, artwork_id, process_slug, level,
                       checks, set_by)
                   SELECT business_id, id, %s, 'manufacturing_ready',
                          '{"test_burn": {"passed": true}}', 'workflow'
                   FROM artwork WHERE id = %s""",
                (proc, art),
            )


def _plan(primary: str, procs: list[str], mats: list[str], **kw: Any) -> dict[str, Any]:
    return {
        "primary_equipment": [{"ref": primary, "name": primary, "requirement": "required"}],
        "supporting_equipment": kw.pop("supporting", []),
        "processes": procs,
        "sequence": [{"order": 1, "process": procs[0], "equipment": primary, "materials": mats}],
        "materials": mats,
        **kw,
    }


def test_q13_q14_deterministic_checks_name_unknowns_and_never_verify_by_guessing(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        reg = eq.load(c, biz)
        p2s = _model(c, "P2S")
        ctx = eq.resolve_selection(
            reg, strategy="strict", strict=True,
            picks=[{"kind": "model", "ref": p2s, "state": "include"}], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        key = ctx.units[0].key

        def check(plan: dict[str, Any]) -> dict[str, Any]:
            return eq.check_plan(reg, ctx, plan)

        ok = check(_plan(key, ["laser_engraving"], ["Hardwood"]))
        assert ok["status"] == "compatible_unverified"  # sourced, not verified, not owned
        assert any(f["kind"] == "not_held" for f in ok["findings"])
        food = check(_plan(key, ["laser_engraving"], ["Slate"],
                           food_contact_processes=["laser_engraving"]))  # fmt: skip
        assert food["status"] in ("unknown", "unsafe", "compatible_unverified")
        assert any("food" in f["message"].lower() for f in food["findings"])
        big = check(_plan(key, ["laser_cutting"], ["Plywood"],
                          object_size_mm={"x_mm": 2000, "y_mm": 1000}))  # fmt: skip
        assert big["status"] == "incompatible"
        assert any(f["kind"] == "too_large" for f in big["findings"])
        odd = check(_plan(key, ["laser_engraving"], ["unobtainium"]))
        assert odd["status"] == "unknown"
        assert any(f["kind"] == "unknown_material" for f in odd["findings"])
        other = check(_plan("Glass kiln", ["glass_fusing"], ["Glass"]))
        assert other["status"] == "outside_selection"
        # Material rules: only a person marks one verified, and only a person can loosen a
        # prohibition
        rule = c.execute(
            "SELECT id FROM material_rule WHERE verdict = 'prohibited' LIMIT 1"
        ).fetchone()
        assert rule is not None
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute("UPDATE material_rule SET verdict = 'compatible' WHERE id = %s", (rule[0],))
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute(
                """UPDATE material_rule SET evidence = 'verified', verified_by = 'workflow',
                       verified_at = now() WHERE id = %s""",
                (rule[0],),
            )


def test_steps_and_owned_only_type_picks_cannot_widen_the_selection(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        p2s, f1 = _model(c, "P2S"), _model(c, "F1 Ultra")
        reg = eq.load(c, biz)
        ctx = eq.resolve_selection(
            reg, strategy="strict", strict=True,
            picks=[{"kind": "model", "ref": p2s, "state": "include"}], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        key = ctx.units[0].key
        # A machine named only in a step gets the same checks as the listed equipment
        plan = _plan(key, ["laser_engraving"], ["Hardwood"])
        plan["sequence"].append(
            {"order": 2, "process": "heat_pressing", "equipment": "Ricoma EM-1010",
             "materials": ["Cotton"]}
        )  # fmt: skip
        got = eq.check_plan(reg, ctx, plan)
        assert got["status"] in ("outside_selection", "incompatible")
        assert any(
            f["kind"] == "outside_selection" and "EM-1010" in f["message"] for f in got["findings"]
        )
        assert any(u["from_step"] and u["role"] == "supporting" for u in got["uses"])
        # Owned-only: a category pick narrows to the machines actually held
        _own(c, biz, f1)
        reg = eq.load(c, biz)
        cur = eq.resolve_selection(
            reg, strategy="current", strict=True,
            picks=[{"kind": "category", "ref": "laser_processing", "state": "include"}],
            ownership=[], supporting_processes=[], plan_manufacturing=True,
            excluded_areas={}, included_areas={}, stored_rules=[],
        )  # fmt: skip
        assert [u.model_id for u in cur.units] == [f1]
        unowned = eq.check_plan(reg, cur, _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"]))
        assert unowned["status"] == "outside_selection"


def test_restrictions_types_and_conditions_bind_every_plan(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        p2s = _model(c, "P2S")
        _own(c, biz, p2s)
        # A person verifies a conditional rule (plywood glue varies by brand)
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        c.execute(
            """UPDATE material_rule SET evidence = 'verified', verified_by = 'Stephan',
                   verified_at = now()
               WHERE business_id = %s AND process_slug = 'laser_cutting'
                 AND material_slug = 'plywood'""",
            (biz,),
        )
        c.execute("SELECT set_config('app.person', '', false)")
        reg = eq.load(c, biz)
        brand_only_p2s = [{"effect": "include", "scope": "brand", "model_id": p2s,
                           "manufacturer": None}]  # fmt: skip
        ctx = eq.resolve_selection(
            reg, strategy="unrestricted", strict=False, picks=[], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=brand_only_p2s,
        )  # fmt: skip
        # Conditional rules never make a plan verified, even when the rule is verified
        ply = eq.check_plan(reg, ctx, _plan(f"model:{p2s}", ["laser_cutting"], ["Plywood"]))
        assert ply["status"] == "compatible_unverified", ply["findings"]
        # A brand restriction binds a non-strict run too
        other = eq.check_plan(reg, ctx, _plan("Ricoma EM-1010", ["embroidery"], ["Cotton"]))
        assert any(f["kind"] == "outside_restriction" for f in other["findings"])
        assert other["status"] in ("outside_selection", "incompatible")
        # Equipment named by type can't take on a process its machines don't do
        free = eq.resolve_selection(
            reg, strategy="unrestricted", strict=False, picks=[], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        resin = eq.check_plan(
            reg, free, _plan("type:fdm_printer", ["resin_printing"], ["Photopolymer resin"])
        )
        assert resin["status"] == "incompatible"
        assert any(f["kind"] == "unsupported_process" for f in resin["findings"])
        # A machine with no recorded processes can't confirm any process
        reg.models[p2s].processes = []
        bare = eq.check_plan(reg, free, _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"]))
        assert any(f["kind"] == "unconfirmed_process" for f in bare["findings"])
        assert bare["status"] != "compatible_verified"
        # A step's machine is required even when the draft calls it optional, and a step
        # with no machine needs required equipment that can do it
        reg = eq.load(c, biz)
        sat = "Elegoo Saturn 4 Ultra 16K"
        opt = _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"],
                    supporting=[{"ref": sat, "name": sat, "requirement": "optional"}])  # fmt: skip
        opt["sequence"].append({"order": 2, "process": "resin_printing",
                                "equipment": "Elegoo Saturn 4 Ultra 16K",
                                "materials": ["Photopolymer resin"]})  # fmt: skip
        got = eq.check_plan(reg, free, opt)
        saturn = next(u for u in got["uses"] if "Saturn" in u["name"])
        assert saturn["requirement"] == "required"
        assert saturn["owned"] is False
        bare_step = _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"])
        bare_step["sequence"].append({"order": 2, "process": "resin_printing", "equipment": "",
                                      "materials": ["Photopolymer resin"]})  # fmt: skip
        got = eq.check_plan(reg, free, bare_step)
        assert any("names no equipment" in f["message"] for f in got["findings"])
        assert got["status"] != "compatible_verified"
        # Type-specific material rules apply to a step that names no machine: PVC on a CO2
        # laser is prohibited whether or not the step names the laser
        pvc = _plan(f"model:{p2s}", ["laser_cutting"], ["PVC"])
        named = eq.check_plan(reg, free, pvc)
        pvc["sequence"][0]["equipment"] = ""
        unnamed = eq.check_plan(reg, free, pvc)
        assert named["status"] == unnamed["status"] == "unsafe"
        # Every recognized component of a mixed material is checked
        assert {"pvc", "cast_acrylic"} <= set(reg.material_parts("PVC-backed cast acrylic"))
        mixed = eq.check_plan(
            reg, free, _plan(f"model:{p2s}", ["laser_cutting"], ["PVC-backed cast acrylic"])
        )
        assert mixed["status"] == "unsafe"
        # A type-level requirement is checked against the machines held of that type
        big = _plan("type:co2_laser", ["laser_cutting"], ["Plywood"],
                    object_size_mm={"x_mm": 2000, "y_mm": 1000})  # fmt: skip
        assert eq.check_plan(reg, free, big)["status"] == "incompatible"
        # Named by type, ownership needs a held machine that isn't excluded and does the work
        typed = _plan("type:co2_laser", ["laser_engraving"], ["Hardwood"])
        assert next(u for u in eq.check_plan(reg, free, typed)["uses"])["owned"] is True
        no_p2s = eq.resolve_selection(
            reg, strategy="unrestricted", strict=False,
            picks=[{"kind": "model", "ref": p2s, "state": "exclude"}], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        assert next(u for u in eq.check_plan(reg, no_p2s, typed)["uses"])["owned"] is False
        reg.models[p2s].processes = ["laser_engraving"]
        cut = _plan("type:co2_laser", ["laser_cutting"], ["Hardwood"])
        assert next(u for u in eq.check_plan(reg, free, cut)["uses"])["owned"] is False
        huge = _plan("type:co2_laser", ["laser_engraving"], ["Hardwood"],
                     object_size_mm={"x_mm": 2000, "y_mm": 1000})  # fmt: skip
        assert next(u for u in eq.check_plan(reg, free, huge)["uses"])["owned"] is False
        # A machine's own recorded prohibition overrides a generic compatible rule
        reg = eq.load(c, biz)
        reg.models[p2s].specs["prohibited_materials"] = {"value": ["hardwood"],
                                                         "evidence": "verified"}  # fmt: skip
        banned = eq.check_plan(reg, free, _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"]))
        assert banned["status"] == "unsafe"
        assert any(f["kind"] == "machine_prohibited" for f in banned["findings"])
        # ... and when the plan names only the machine's type
        by_type = eq.check_plan(reg, free, _plan("type:co2_laser", ["laser_engraving"],
                                                 ["Hardwood"]))  # fmt: skip
        assert by_type["status"] == "unsafe", by_type["findings"]
        assert next(u for u in by_type["uses"])["owned"] is False
        reg = eq.load(c, biz)
        # Named supporting equipment for an authorized supporting process stays in selection
        hp = {"ref": "type:clamshell_heat_press", "name": "Clamshell heat press",
              "requirement": "required"}  # fmt: skip
        press = _plan(f"model:{p2s}", ["laser_engraving"], ["Hardwood"], supporting=[hp])
        press["sequence"].append({"order": 2, "process": "heat_pressing",
                                  "equipment": "type:clamshell_heat_press",
                                  "materials": ["Cotton"]})  # fmt: skip

        def strict(support: list[str]) -> eq.EquipmentContext:
            return eq.resolve_selection(
                reg, strategy="strict", strict=True,
                picks=[{"kind": "model", "ref": p2s, "state": "include"}], ownership=[],
                supporting_processes=support, plan_manufacturing=True, excluded_areas={},
                included_areas={}, stored_rules=[],
            )  # fmt: skip

        def outside(ctx: eq.EquipmentContext) -> bool:
            got = eq.check_plan(reg, ctx, press)["findings"]
            return any(f["kind"] == "outside_selection" for f in got)

        assert outside(strict([])) is True
        assert outside(strict(["heat_pressing"])) is False
        # A resolved exception (CO2 lasers allowed under an excluded laser category) holds
        lifted = eq.resolve_selection(
            reg, strategy="unrestricted", strict=False, picks=[], ownership=[],
            supporting_processes=[], plan_manufacturing=True,
            excluded_areas={"laser_processing": [{}], "fiber_laser": [{}]},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        assert lifted.excluded_types == ["fiber_laser"]
        # Explicit units are converted; unknown units leave the size unknown
        assert eq._dims("24 x 12 inches") == {"x_mm": 24 * 25.4, "y_mm": 12 * 25.4}
        assert eq._dims("60 x 30 cm") == {"x_mm": 600.0, "y_mm": 300.0}
        assert eq._dims("10 x 5 yards") == {}
        # Strict with nothing selected fails closed
        empty = eq.resolve_selection(
            reg, strategy="unrestricted", strict=True, picks=[], ownership=[],
            supporting_processes=[], plan_manufacturing=True, excluded_areas={},
            included_areas={}, stored_rules=[],
        )  # fmt: skip
        assert any(x["kind"] == "equipment_unsatisfiable" for x in empty.conflicts)
        anything = eq.check_plan(reg, empty, _plan(f"model:{p2s}", ["laser_engraving"],
                                                   ["Hardwood"]))  # fmt: skip
        assert anything["status"] == "outside_selection"


def test_overlapping_restrictions_at_two_scopes_keep_the_shared_equipment(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    """Regression (ADR 0023 audit): an area included at two persistent scopes was kept
    only under the higher scope, so the lower scope's restriction lost it and the two
    restrictions looked disjoint; every unit then fell outside one of them."""
    from idea_factory.generation.runs import GenerationConfig, preview

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = _business(c)
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        for scope, ref, slug in (
            ("global", "", "dtf_printing"),
            ("global", "", "heat_transfer"),
            ("mode", "ideas", "dtf_printing"),
            ("mode", "ideas", "embroidery_equipment"),
        ):
            c.execute(
                """INSERT INTO area_rule (business_id, scope, scope_ref, effect, area_id,
                       strength, created_by, created_by_kind, updated_by)
                   VALUES (%s, %s, %s, 'include',
                           (SELECT id FROM creative_area WHERE slug = %s), 'strict',
                           'Stephan', 'person', 'Stephan')""",
                (biz, scope, ref, slug),
            )
        cfg = GenerationConfig.model_validate(
            {
                "output_types": ["ideas"],
                "quantity": 2,
                "equipment": {
                    "strategy": "individual",
                    "picks": [{"kind": "type", "ref": "dtf_printer"}],
                },
            }
        )
        pv = preview(c, biz, cfg, None, None)
        restr = {r["scope"]: set(r["types"]) for r in pv["equipment"]["restrictions"]}
        assert "dtf_printer" in restr["global"]
        assert "dtf_printer" in restr["mode"]
        assert not pv["blocked"], pv["conflicts"]
        assert [u["key"] for u in pv["equipment"]["units"]] == ["type:dtf_printer"]
        # Equipment only one scope allows is still refused.
        cfg2 = cfg.model_copy(
            update={
                "equipment": cfg.equipment.model_copy(  # type: ignore[union-attr]
                    update={"picks": [eq_pick("type", "multi_needle_embroidery")]}
                )
            }
        )
        assert preview(c, biz, cfg2, None, None)["blocked"]


def eq_pick(kind: str, ref: str) -> Any:
    from idea_factory.generation.equipment_gen import EquipmentPick

    return EquipmentPick.model_validate({"kind": kind, "ref": ref})
