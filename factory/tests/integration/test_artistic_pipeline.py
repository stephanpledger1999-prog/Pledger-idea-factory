"""The artistic-intelligence pipeline v2 end to end (ADR 0032), against simulated CLIs:
the creative study against the knowledge base, knowledge-based concepts and art
direction, the observation-based critique of the image, a region fix composited onto the
original, the vision check and Claude as a separate critic, and the v1-vs-v2 benchmark."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from PIL import Image

from tests.integration.test_api import setup_db  # noqa: F401 - fixture
from tests.integration.test_api_artwork import _artwork
from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def test_v2_studies_builds_on_knowledge_critiques_and_fixes_one_region(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "gym_apparel", "--count", "2",
        "--quality", "high_quality", "--direction", "early morning training, quiet pride",
        "--pin", "negative_space",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "2 made" in out.stdout
    assert out.stdout.count("(kept)") == 2, out.stdout
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    critiques = [c for c in calls if c["stdin"].startswith("ART CRITIQUE.")]
    assert not [c for c in calls if c["stdin"].startswith("VISUAL QUALITY REVIEW")]
    # Two originals, two region fixes; a critique of each, the fixes' critiques check them.
    assert len(renders) == 4
    assert len(critiques) == 4
    region_fixes = [c for c in renders if "highlighted in magenta" in c["stdin"]]
    assert len(region_fixes) == 2
    assert all("KEEP exactly as they are: the large negative space" in c["stdin"]
               for c in region_fixes)  # fmt: skip
    checks = [c for c in critiques if "This image is a revision made to fix" in c["stdin"]]
    assert len(checks) == 2
    # The critique looks for the knowledge the piece was built on and the AI habits.
    assert all("ai_generic_epic" in c["stdin"] for c in critiques)
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM art_knowledge").fetchone()[0] >= 150  # type: ignore[index]
        study = c.execute("SELECT understanding, research FROM creative_study").fetchone()
        assert study is not None
        assert "dignified" in study[0]["intent"]
        # The pinned entry is among the influences; the proposal waits for a person.
        assert "negative_space" in [i["key"] for i in study[1]["influences"]]
        assert c.execute(
            "SELECT status, origin FROM art_knowledge WHERE name = 'Chalk dust as tone'"
        ).fetchone() == ("proposed", "model")
        concepts = c.execute("SELECT concept, version FROM creative_concept").fetchall()
        assert {v for _, v in concepts} == {"concepts-v5"}
        # Unknown keys a model invents are dropped.
        assert all("not_a_key" not in k["influences"] for k, _ in concepts)
        arts = c.execute(
            """SELECT id, brief, parent_artwork_id, relation_to_parent FROM artwork
               ORDER BY created_at"""
        ).fetchall()
        originals = [a for a in arts if a[2] is None]
        revisions = [a for a in arts if a[2] is not None]
        assert len(originals) == 2
        assert len(revisions) == 2
        for _id, brief, *_ in originals:
            assert brief["engine"] == "v2"
            assert brief["prompt_version"].startswith("creative-engine-v2.1/direction-v3/")
            assert brief["decisions"]
            assert all(d["purpose"] for d in brief["decisions"])
            assert all("made_up_key" not in d["knowledge"] for d in brief["decisions"])
        for _id, brief, _parent, relation in revisions:
            assert relation == "revision"
            ref = brief["refinement"]
            assert ref["scope"] == "region"
            assert ref["fix"]["target"] == "the left hand"
            assert ref["preserve"] == ["the large negative space", "the bone-white palette"]
            # Pixels outside the fixed area are the original's, checked pixel for pixel.
            assert ref["region"]["checks"]["outside_unchanged"] is True
        rows = c.execute(
            """SELECT evaluator, overall, scores FROM artwork_evaluation
               WHERE kind = 'visual_quality'"""
        ).fetchall()
        assert len(rows) == 4
        assert {r[0] for r in rows} == {"critique-v3@codex_cli"}
        assert all(r[1] is None for r in rows)  # no overall score
        assert all(len(r[2]["findings"]) == 11 for r in rows)
        assert sum(1 for r in rows if (r[2].get("fix_check") or {}).get("resolved")) == 2
        stages = dict(
            c.execute("SELECT stage, count(*) FROM art_knowledge_use GROUP BY stage").fetchall()
        )
        assert {"study", "concept", "direction", "critique"} <= set(stages)
        # Knowledge used by a concept and its direction belongs to the artwork it became.
        linked = c.execute(
            """SELECT count(*) FROM art_knowledge_use
               WHERE stage IN ('concept', 'direction') AND artwork_id IS NOT NULL"""
        ).fetchone()
        assert linked is not None
        assert linked[0] > 0


def test_region_fix_keeps_every_pixel_outside_the_box(tmp_path: Path) -> None:
    """The composite step on its own: a model image that differs everywhere changes only
    the padded box."""
    from idea_factory.generation.creative import engine

    orig = tmp_path / "orig.png"
    Image.new("RGB", (200, 100), (10, 20, 30)).save(orig)
    region = engine.region_inputs(
        str(orig), {"x0": 0.5, "y0": 0.5, "x1": 0.7, "y1": 0.9}, str(tmp_path)
    )
    assert region["ok"]
    assert region["pixels"] == [92, 46, 148, 94]
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    gen = raw_dir / "gen.png"
    Image.new("RGB", (100, 50), (250, 0, 0)).save(gen)  # half size: scaled up
    from idea_factory.knowledge.assets import store_file

    stored = store_file(tmp_path, gen)
    out = engine.region_composite(
        str(orig), {"images": [stored.as_dict()]}, region["mask_path"], str(tmp_path)
    )
    assert out is not None
    assert out["region_checks"]["outside_unchanged"] is True
    with Image.open(tmp_path / out["images"][0]["relpath"]) as im:
        px = im.convert("RGB")
        assert px.getpixel((10, 10)) == (10, 20, 30)
        assert px.getpixel((120, 70)) == (250, 0, 0)


def test_vision_check_gates_claude_as_critic(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    # Claude cannot be the critic before it has shown it sees images here.
    out = _cli(db_url, fake_cli, "art-settings", "--critic", "claude_cli")
    assert out.returncode != 0
    assert "vision check" in (out.stdout + out.stderr)
    out = _cli(db_url, fake_cli, "vision-check", "--backend", "claude_cli", "--use")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "PASSED" in out.stdout
    claude_call = json.loads((fake_cli.parent / "rec.json").read_text())
    assert claude_call["argv"][claude_call["argv"].index("--input-format") + 1] == "stream-json"
    assert claude_call["images"][0]["media_type"] == "image/png"
    out = _cli(db_url, fake_cli, "art-settings")
    assert "critic: claude_cli" in out.stdout
    assert "vision check claude_cli: passed" in out.stdout
    # The critique of new art now comes from Claude (structured output, image attached);
    # Codex only draws.
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1")
    assert out.returncode == 0, out.stdout + out.stderr
    assert not [c for c in json.loads(record.read_text()) if "ART CRITIQUE." in c["stdin"]]
    with psycopg.connect(db_url, autocommit=True) as c:
        row = c.execute(
            "SELECT evaluator, scores FROM artwork_evaluation WHERE kind = 'visual_quality'"
        ).fetchone()
        assert row is not None
        assert row[0] == "critique-v3@claude_cli"
        assert row[1]["critic"] == "claude_cli"


def test_benchmark_v1_engine_against_v2_with_one_judge(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "benchmark", "create", "--categories", "humor_slang",
        "--per-arm", "1", "--by", "Stephan",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Current engine (v1) vs Artistic pipeline (v2)" in out.stdout
    bid = out.stdout.split()[1].rstrip(":")
    out = _cli(db_url, fake_cli, "benchmark", "run", bid)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        arms = c.execute(
            """SELECT i.arm, w.brief->>'prompt_version', w.brief->>'title'
               FROM creative_benchmark_item i JOIN artwork w ON w.id = i.artwork_id
               ORDER BY i.arm"""
        ).fetchall()
        assert [a[0] for a in arms] == ["baseline", "engine"]
        assert arms[0][1].startswith("creative-engine-v1/")
        assert arms[1][1].startswith("creative-engine-v2.1/")
        # Both arms judged by the same critique; the v1 arm's own review does not count.
        judged = c.execute(
            """SELECT count(DISTINCT e.artwork_id) FROM artwork_evaluation e
               JOIN creative_benchmark_item i ON i.artwork_id = e.artwork_id
               WHERE e.evaluator = 'critique-v3@codex_cli'"""
        ).fetchone()
        assert judged == (2,)
    rep = json.loads(_cli(db_url, fake_cli, "benchmark", "report", bid).stdout)
    assert rep["engine_version"] == "v2"
    assert rep["judge"] == "critique-v3@codex_cli"
    assert rep["category_info"]["humor_slang"]["brief"].startswith("Tee that uses lifter slang")
    for arm in ("baseline", "engine"):
        o = rep["overall"][arm]
        assert o["reviewed"] == 1
        assert o["overall"] is None
        assert o["critique"]["pieces"] == 1
        assert o["critique"]["dimensions"]["execution"]["weak"] == 1
    assert len(rep["pieces"]) == 2


def test_resumed_run_reviews_with_its_pipeline_settings(
    setup_db: UUID,  # noqa: F811
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A run stopped between a render and its critique owes the review; the resume asks
    for it with this environment's pipeline settings (the engine and the critic)."""
    from idea_factory.generation import run_engine as engine_runs
    from idea_factory.generation.runs import GenerationConfig

    started: dict[str, Any] = {}

    class _Done:
        def get_result(self) -> dict[str, Any]:
            return {"calls": 1, "reviewed": started["ids"]}

    def start(_workflow: Any, req: dict[str, Any], ids: list[str]) -> _Done:
        started.update(req=req, ids=ids)
        return _Done()

    monkeypatch.setattr(engine_runs.DBOS, "start_workflow", start)
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Owed a critique")
        run = conn.execute(
            """INSERT INTO generation_run (business_id, config, status, requested_by)
               VALUES (%s, '{}', 'running', 'Stephan') RETURNING id""",
            (setup_db,),
        ).fetchone()
        assert run is not None
        conn.execute(
            """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id,
                   novelty) VALUES (%s, %s, 'artwork', %s, 'new_concept')""",
            (run[0], setup_db, art),
        )
        rt = engine_runs.Runtime(
            conn=conn, env="development", business=setup_db, asset_root=tmp_path,
            reasoning=engine_runs.Target("claude_cli", "sonnet"),
            image=engine_runs.Target("codex_cli", ""), business_profile="",
        )  # fmt: skip
        st = engine_runs.RunState(
            run_id=run[0], cfg=GenerationConfig(output_types=["artwork"]), project_id=None,
            action=None,
        )  # fmt: skip
        engine_runs._review_unreviewed(rt, st)
    assert started["ids"] == [str(art)]
    assert started["req"]["engine"] == "v2"
    assert started["req"]["critic_backend"] == "codex_cli"
    assert st.summary["reviewed_on_resume"] == 1


def test_one_call_briefs_record_the_pipeline_that_reviews_them(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    """Briefs written in one call (quick mode, topic and universe runs) say which pipeline
    made them, so a resumed run owes the right review; v1 and legacy briefs say nothing."""
    _ready(db_url, fake_cli)
    _codex(fake_cli, "ok")
    for engine in ("v2", "v1"):
        out = _cli(
            db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1",
            "--quality", "quick", "--engine", engine,
        )  # fmt: skip
        assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        stamps = [r[0] for r in c.execute(
            "SELECT brief->>'engine' FROM artwork ORDER BY created_at"
        ).fetchall()]  # fmt: skip
    assert stamps == ["v2", ""]
