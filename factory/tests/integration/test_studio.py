"""Creative Studio workspace end to end (ADR 0025): a design from existing art, references
with roles and strengths, an instruction previewed then recorded, refine / variations /
branching passes run by the command line against a simulated Codex, a lead pick, and a tee
layout checked against planned equipment, with the source art left untouched."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration
H = {"X-Factory-Client": "command-center"}
BONE = "#efe9dc"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def studio(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Path, Path, list[UUID]]]:
    """A factory with one artwork, the app on the same database, and passes started by
    hand (the test runs the command line itself)."""
    from idea_factory.api import auth
    from idea_factory.api import studio as studio_api
    from idea_factory.api.app import create_app

    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    root = fake_cli.parent / "assets"
    assert _cli(db_url, fake_cli, "set-asset-root", str(root), "--by", "Stephan").returncode == 0
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1")
    assert out.returncode == 0, out.stdout + out.stderr
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("FACTORY_ENV", "development")
    started: list[UUID] = []

    def fake_run(ctx: Any, pass_id: UUID, actor: str) -> tuple[Any, str]:
        started.append(pass_id)
        return None, "Recorded (test runs it)."

    monkeypatch.setattr(studio_api, "_run_pass", fake_run)
    auth.CONFIG.clear()
    with TestClient(create_app(ui_dir=fake_cli.parent / "no-ui"), base_url="http://127.0.0.1") as c:
        yield c, root, record, started


def _post(c: TestClient, url: str, body: dict[str, Any]) -> dict[str, Any]:
    r = c.post(url, json={"actor": "Stephan", **body}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _version(d: dict[str, Any], n: int) -> dict[str, Any]:
    return next(v for v in d["versions"] if v["number"] == n)


def _pass(c: TestClient, db_url: str, bindir: Path, design: str, body: dict[str, Any]) -> str:
    started = _post(c, f"/api/studio/designs/{design}/passes", body)
    out = _cli(db_url, bindir, "studio-pass", f"--pass={started['pass_id']}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    return str(started["pass_id"])


def _equipment(c: TestClient) -> dict[str, str]:
    """The planned xTool setup (sizes as published), nothing owned."""

    def model(type_: str, name: str, processes: list[str], specs: dict[str, Any]) -> str:
        r = _post(
            c,
            "/api/equipment/models",
            {
                "type": type_,
                "manufacturer": "xTool",
                "model": name,
                "processes": processes,
                "specs": {
                    k: {"value": v, "evidence": "sourced", "source": "https://www.xtool.com/"}
                    for k, v in specs.items()
                },
            },
        )
        _post(
            c,
            "/api/equipment/inventory",
            {"model_id": r["id"], "label": f"xTool {name}", "capability_class": "planned"},
        )
        return str(r["id"])

    return {
        "o1": model(
            "flatbed_uv_printer",
            "O1 Omni",
            ["uv_printing", "dtf_transfer", "dtg_printing"],
            {"working_area": "330 x 420 mm"},
        ),
        "oven": model(
            "dtf_curing_oven", "Craft Oven", ["dtf_transfer"], {"working_area": "432 x 432 mm"}
        ),
        "press": model(
            "auto_heat_press",
            "WonderPress",
            ["heat_pressing", "dtf_transfer"],
            {"working_area": "380 x 380 mm"},
        ),
        "rotary": model(
            "rotary_uv_printer",
            "OR1 Rotary",
            ["uv_printing"],
            {"max_object_dimensions": "Cup opening inner diameter 46-100 mm"},
        ),
    }


def test_studio_workflow_versions_branches_lead_and_tee_layout(
    studio: tuple[TestClient, Path, Path, list[UUID]],
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    c, root, record, _ = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        art_id, master_rel, title = conn.execute(  # type: ignore[misc]
            """SELECT w.id, a.storage_path, w.title FROM artwork w
               JOIN asset a ON a.id = w.master_asset_id"""
        ).fetchone()
        art_count = conn.execute("SELECT count(*) FROM artwork").fetchone()[0]  # type: ignore[index]
    source_sha = _sha(root / master_rel)

    # A design from existing art: version 1 is the art itself and starts as the lead.
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    d = c.get(f"/api/studio/designs/{design}").json()
    assert d["title"] == title
    v1 = _version(d, 1)
    assert v1["action"] == "source"
    assert v1["artwork_id"] == str(art_id)
    assert d["lead_version_id"] == v1["id"]

    # References: library art for typography, an upload for palette (rights unknown).
    _post(
        c,
        f"/api/studio/designs/{design}/references",
        {"artwork_id": str(art_id), "role": "typography", "strength": 80},
    )
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (239, 233, 220)).save(buf, "PNG")
    up = c.post(
        f"/api/studio/designs/{design}/references/upload",
        params={"actor": "Stephan", "role": "palette", "strength": 30},
        content=buf.getvalue(),
        headers={**H, "Content-Type": "image/png"},
    )
    assert up.status_code == 200, up.text
    bad = c.post(
        f"/api/studio/designs/{design}/references/upload",
        params={"actor": "Stephan", "role": "palette"},
        content=b"not an image",
        headers={**H, "Content-Type": "image/png"},
    )
    assert bad.status_code == 422
    refs = up.json()["references"]
    assert [(r["role"], r["strength"]) for r in refs] == [("typography", 80), ("palette", 30)]
    # Strength and role can be adjusted later.
    adjusted = c.put(
        f"/api/studio/references/{refs[0]['id']}",
        json={"actor": "Stephan", "strength": 70},
        headers=H,
    ).json()
    assert adjusted["references"][0]["strength"] == 70

    controls = {
        "keep": "the bowed barbell and the chalk cloud",
        "change": "the typography: heavier condensed letterforms",
        "palette": "black and bone white only",
        "palette_hex": ["#000000", BONE],
        "enforce_palette": True,
        "background": "keep",
    }
    refine = {"action": "refine", "base_version_id": v1["id"], "controls": controls}

    # Preview: exactly what would be sent, and how each control is applied. Nothing recorded.
    pv = _post(c, f"/api/studio/designs/{design}/preview", refine)
    text = pv["prompts"][0]
    assert "Image 1 is the current version" in text
    assert "KEEP exactly as they are: the bowed barbell and the chalk cloud." in text
    assert "CHANGE: the typography" in text
    assert f"#000000, {BONE}" in text
    assert "Image 2 is a reference" in text
    assert "clearly (70%)" in text
    assert "Image 3 is a reference" in text
    assert "loosely (30%)" in text
    caps = pv["capabilities"]
    assert caps["starting_version"]["how"] == "direct"
    assert caps["typography"]["how"] == "prompt"
    assert caps["palette_exact"]["how"] == "local"
    assert caps["seed"]["how"] == "unsupported"
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM studio_pass").fetchone() == (0,)
    # Refining needs something to change.
    r = c.post(
        f"/api/studio/designs/{design}/preview",
        json={"action": "refine", "base_version_id": v1["id"], "controls": {"keep": "x"}},
        headers=H,
    )
    assert r.status_code == 422

    # Refine v1 -> v2. The previewed instruction is the one sent, with the start and both
    # references attached as images.
    p2 = _pass(c, db_url, fake_cli, design, refine)
    calls = json.loads(record.read_text())
    assert calls[-1]["argv"].count("-i") == 3
    assert text in calls[-1]["stdin"]
    d = c.get(f"/api/studio/designs/{design}").json()
    v2 = _version(d, 2)
    assert (v2["parent_version_id"], v2["action"], v2["pass_id"]) == (v1["id"], "refine", p2)
    assert v2["checks"]["palette"]["share_in_palette"] == 1.0  # enforced locally
    assert v2["instruction"] == text
    with psycopg.connect(db_url, autocommit=True) as conn:
        rel, status, ip = conn.execute(  # type: ignore[misc]
            """SELECT relation_to_parent, commercial_status, ip_basis FROM artwork
               WHERE id = %s""",
            (v2["artwork_id"],),
        ).fetchone()
        assert conn.execute("SELECT status FROM studio_pass WHERE id = %s", (p2,)).fetchone() == (
            "done",
        )
    assert rel == "revision"
    assert status == "needs_rights_review"  # the uploaded reference has unknown rights
    assert ip == "reference_inspired"

    # Variations of v2 -> v3, v4 (each its own call and angle); a branch from v1 -> v5.
    _pass(
        c,
        db_url,
        fake_cli,
        design,
        {
            "action": "variation",
            "base_version_id": v2["id"],
            "count": 2,
            "controls": {"keep": controls["keep"]},
        },
    )
    calls = json.loads(record.read_text())
    assert "variation 1 of 2" in calls[-2]["stdin"]
    assert "variation 2 of 2" in calls[-1]["stdin"]
    _pass(
        c,
        db_url,
        fake_cli,
        design,
        {
            "action": "refine",
            "base_version_id": v1["id"],
            "controls": {"change": "hand-lettered title"},
        },
    )
    d = c.get(f"/api/studio/designs/{design}").json()
    assert [(v["number"], v["action"]) for v in d["versions"]] == [
        (1, "source"),
        (2, "refine"),
        (3, "variation"),
        (4, "variation"),
        (5, "refine"),
    ]
    assert _version(d, 3)["parent_version_id"] == v2["id"]
    assert _version(d, 5)["parent_version_id"] == v1["id"]  # a branch from an earlier version

    # Pick the lead; a version of another design is refused.
    v3 = _version(d, 3)
    d = _post(c, f"/api/studio/designs/{design}/lead", {"version_id": v3["id"]})
    assert d["lead_version_id"] == v3["id"]
    other = str(_post(c, "/api/studio/designs", {"title": "Other", "brief": "a lion"})["id"])
    r = c.post(
        f"/api/studio/designs/{other}/lead",
        json={"actor": "Stephan", "version_id": v3["id"]},
        headers=H,
    )
    assert r.status_code == 404

    # Product options: processes matched against the planned machines.
    eqp = _equipment(c)
    tee = c.get("/api/studio/products/tee_back").json()
    dtf = next(p for p in tee["processes"] if p["process"] == "dtf_transfer")
    assert dtf["covered"]
    assert dtf["capability_classes"] == ["planned"]
    assert tee["machines"][eqp["o1"]]["specs"]["working_area"]["value"] == "330 x 420 mm"

    # A tee back layout of the lead: the WonderPress platen (15 in) is shorter than 16 in.
    d = _post(
        c,
        f"/api/studio/designs/{design}/layouts",
        {
            "version_id": v3["id"],
            "product": "tee_back",
            "process": "dtf_transfer",
            "equipment_model_ids": [eqp["o1"], eqp["oven"], eqp["press"]],
        },
    )
    lay = d["layouts"][0]
    fit = {(f["machine"], f["level"]) for f in lay["checks"]["fit"]}
    assert ("xTool O1 Omni", "ok") in fit
    assert ("xTool WonderPress", "problem") in fit
    # The simulated image is tiny, so the enlargement is flagged too.
    assert ("", "problem") in fit
    assert lay["print_area"]["width_in"] == 12
    assert lay["print_area"]["evidence"] == "estimate"
    assert len(lay["production"]) == 1
    assert lay["mockups"] == []
    with psycopg.connect(db_url, autocommit=True) as conn:
        path, kind = conn.execute(  # type: ignore[misc]
            "SELECT storage_path, kind FROM asset WHERE id = %s",
            (lay["production"][0]["asset_id"],),
        ).fetchone()
    assert kind == "production_file"
    with Image.open(root / path) as im:
        assert im.size == (3600, 4800)
        assert im.mode == "RGBA"

    # A tumbler wrap checks the rotary's cup range; the hat front lists embroidery as
    # missing equipment rather than inventing a machine.
    d = _post(
        c,
        f"/api/studio/designs/{design}/layouts",
        {
            "version_id": v3["id"],
            "product": "tumbler_wrap",
            "process": "uv_printing",
            "equipment_model_ids": [eqp["rotary"]],
            "repeat": 2,
        },
    )
    wrap = d["layouts"][0]
    assert wrap["checks"]["fit"][0]["level"] == "ok"
    assert wrap["print_area"]["width_in"] == pytest.approx(9.02, abs=0.01)
    hat = c.get("/api/studio/products/hat_front").json()
    emb = next(p for p in hat["processes"] if p["process"] == "embroidery")
    assert not emb["covered"]
    assert emb["missing"]

    # The mockup is stored apart from the art, linked to its layout.
    out = _cli(db_url, fake_cli, "studio-mockup", f"--layout={lay['id']}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    d = c.get(f"/api/studio/designs/{design}").json()
    tee_layout = next(x for x in d["layouts"] if x["id"] == lay["id"])
    assert len(tee_layout["mockups"]) == 1

    # The source art is untouched and still its own reusable artwork.
    assert _sha(root / master_rel) == source_sha
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert conn.execute("SELECT status FROM artwork WHERE id = %s", (art_id,)).fetchone() != (
            "archived",
        )
        made = conn.execute("SELECT count(*) FROM artwork").fetchone()[0]  # type: ignore[index]
        mock_parent = conn.execute(
            """SELECT a.kind FROM product_adaptation p JOIN asset a ON a.id = p.asset_id
               WHERE p.layout_id = %s AND p.purpose = 'mockup'""",
            (lay["id"],),
        ).fetchone()
    assert made == art_count + 4  # four new versions; layouts and mockups are not artwork
    assert mock_parent is not None


def test_pass_is_not_run_twice_and_held_art_is_refused(
    studio: tuple[TestClient, Path, Path, list[UUID]],
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    c, _, record, started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]
    p = _pass(
        c,
        db_url,
        fake_cli,
        design,
        {
            "action": "refine",
            "base_version_id": v1["id"],
            "controls": {"change": "thicker outline"},
        },
    )
    assert started[-1] == UUID(p)
    calls = len(json.loads(record.read_text()))
    again = _cli(db_url, fake_cli, "studio-pass", f"--pass={p}", "--by=Stephan")
    assert again.returncode != 0
    assert "record a new pass" in again.stdout
    assert len(json.loads(record.read_text())) == calls
    r = c.post(f"/api/studio/passes/{p}/run", json={"actor": "Stephan"}, headers=H)
    assert r.status_code == 409

    # Held (quarantined) art can't start a design or a pass.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (art_id,))
    r = c.post(
        "/api/studio/designs",
        json={"actor": "Stephan", "source_artwork_id": str(art_id)},
        headers=H,
    )
    assert r.status_code == 409
    rec = _post(
        c,
        f"/api/studio/designs/{design}/passes",
        {"action": "refine", "base_version_id": v1["id"], "controls": {"change": "more chalk"}},
    )
    out = _cli(db_url, fake_cli, "studio-pass", f"--pass={rec['pass_id']}", "--by=Stephan")
    assert out.returncode != 0
    assert "Not running" in out.stdout
    assert len(json.loads(record.read_text())) == calls


def test_review_fixes_format_only_fan_art_layout_gates_and_interrupted_pass(
    studio: tuple[TestClient, Path, Path, list[UUID]],
    db_url: str,
) -> None:
    from idea_factory.api.jobs import reconcile_abandoned_passes, reconcile_passes
    from idea_factory.knowledge import studio_db

    c, _, _, _ = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]

    # A format-only or exact-palette refinement is a real change.
    for controls in (
        {"aspect": "1:1"},
        {"background": "transparent"},
        {"palette_hex": ["#000000", "#efe9dc"], "enforce_palette": True},
    ):
        r = c.post(
            f"/api/studio/designs/{design}/preview",
            json={"action": "refine", "base_version_id": v1["id"], "controls": controls},
            headers=H,
        )
        assert r.status_code == 200, (controls, r.text)

    # A fan-art reference keeps the result exploration only.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE artwork SET commercial_status = 'needs_rights_review' WHERE id = %s",
            (art_id,),
        )
        conn.execute("CREATE TEMP TABLE fan AS SELECT * FROM artwork WHERE id = %s", (art_id,))
        conn.execute(
            "UPDATE fan SET id = gen_random_uuid(), title = 'Fan piece', ip_basis = 'fan_art', "
            "commercial_status = 'exploration_only'"
        )
        fan = conn.execute("INSERT INTO artwork SELECT * FROM fan RETURNING id").fetchone()
        assert fan is not None
        art = studio_db.inherited(
            conn,
            studio_db.design(conn, UUID(design)),
            art_id,
            [{"artwork_id": str(fan[0]), "role": "style", "strength": 50}],
            {},
            "refine",
        )
        assert art["ip_basis"] == "fan_art"
        assert art["commercial_status"] == "exploration_only"

    # Apply to product obeys the adaptation mode switch.
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE creative_mode SET enabled = false WHERE name = 'adaptation'")
    r = c.post(
        f"/api/studio/designs/{design}/layouts",
        json={
            "actor": "Stephan",
            "version_id": v1["id"],
            "product": "tee_back",
            "process": "dtf_transfer",
        },
        headers=H,
    )
    assert r.status_code == 409
    assert "switched off" in r.json()["detail"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE creative_mode SET enabled = true WHERE name = 'adaptation'")

    # A pass whose job ended (or whose worker is gone) is settled, not left running.
    rec = _post(
        c,
        f"/api/studio/designs/{design}/passes",
        {"action": "refine", "base_version_id": v1["id"], "controls": {"change": "bolder"}},
    )
    rec2 = _post(
        c,
        f"/api/studio/designs/{design}/passes",
        {"action": "refine", "base_version_id": v1["id"], "controls": {"change": "thinner"}},
    )
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE studio_pass SET status = 'running', job_id = 'abc123abc123', "
            "started_at = now() WHERE id = %s",
            (rec["pass_id"],),
        )
        conn.execute(
            "UPDATE studio_pass SET status = 'running', job_id = 'def456def456', "
            "started_at = now() - interval '10 minutes' WHERE id = %s",
            (rec2["pass_id"],),
        )
        assert reconcile_passes(conn, "abc123abc123") == 1
        assert reconcile_abandoned_passes(conn, {"zzz"}) == 1
        rows = conn.execute(
            "SELECT status, result->>'interrupted' FROM studio_pass WHERE id = ANY(%s)",
            ([UUID(rec["pass_id"]), UUID(rec2["pass_id"])],),
        ).fetchall()
        assert rows == [("failed", "true"), ("failed", "true")]
