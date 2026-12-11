"""Creative Projects, generation runs and exclusions end to end (ADR 0020), against simulated
Claude Code and Codex CLIs. Numbers in test names refer to Stephan's acceptance criteria:
P1-P13 (projects and generation controls), E1-E10 (exclusions)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from idea_factory.cli import EXIT_INCOMPLETE
from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_images import _codex as _codex_script
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _ready(db_url: str, bindir: Path, art: int = 2) -> list[UUID]:
    assert _cli(db_url, bindir, "setup").returncode == 0
    assert _cli(db_url, bindir, "authorize-subscription", "--by", "Stephan").returncode == 0
    assert _cli(db_url, bindir, "authorize-codex", "--by", "Stephan").returncode == 0
    _codex(bindir, "ok")
    if art:
        out = _cli(db_url, bindir, "make-art", "--mode", "fine_art", "--count", str(art))
        assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        return [r[0] for r in c.execute("SELECT id FROM artwork ORDER BY title")]


def _codex(bindir: Path, scenario: str) -> Path:
    """Point codex at the fake with `scenario` and start a fresh call record."""
    record = _codex_script(bindir, scenario)
    record.unlink(missing_ok=True)
    return record


_ROUND = [0]


def _fresh_ideas(bindir: Path) -> None:
    """The simulated CLI answers from batch.json; give every run new titles so nothing is a
    duplicate of an earlier run."""
    batch = bindir.parent / "batch.json"
    batch.with_suffix(".vary").touch()
    orig = batch.with_suffix(".orig")
    if not orig.exists():
        orig.write_text(batch.read_text())
    data = json.loads(orig.read_text())
    _ROUND[0] += 1
    words = [
        "copper",
        "tidal",
        "orchard",
        "granite",
        "violet",
        "comet",
        "harbor",
        "saffron",
        "meadow",
        "cobalt",
        "ember",
        "willow",
        "quartz",
        "falcon",
        "juniper",
        "aurora",
    ]
    for i, idea in enumerate(data["ideas"]):
        pick = [words[(_ROUND[0] * 5 + i * 3 + k) % len(words)] for k in range(4)]
        idea["title"] = f"{idea['title']} {' '.join(pick[:2])} {_ROUND[0]}-{i}"
        idea["summary"] = f"A {pick[2]} and {pick[3]} piece, round {_ROUND[0]} item {i}."
        idea["description"] = (
            " ".join(f"{w} {_ROUND[0]}{i}{k}" for k, w in enumerate(pick * 6))
            + " gift for people who like "
            + pick[0]
        )
    batch.write_text(json.dumps(data))


def _create(db_url: str, bindir: Path, cfg: dict[str, Any], *extra: str) -> Any:
    _fresh_ideas(bindir)
    path = bindir.parent / f"cfg-{hashlib.sha256(json.dumps(cfg).encode()).hexdigest()[:8]}.json"
    path.write_text(json.dumps(cfg, default=str))
    return _cli(db_url, bindir, "create", "--config", str(path), *extra)


def _last_run(c: psycopg.Connection) -> tuple[Any, ...]:
    row = c.execute(
        "SELECT id, status, resolved, conflicts, summary FROM generation_run "
        "ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    return tuple(row)


def _master(c: psycopg.Connection, art: UUID, root: Path) -> tuple[str, str]:
    sha, rel = c.execute(
        "SELECT a.sha256, a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id"
        " WHERE w.id = %s",
        (art,),
    ).fetchone()  # type: ignore[misc]
    return sha, hashlib.sha256((root / rel).read_bytes()).hexdigest()


def _root(c: psycopg.Connection, bindir: Path) -> Path:
    """Where the CLI keeps assets: the setting, else ./assets in its working folder."""
    row = c.execute("SELECT value FROM setting WHERE key = 'assets.root'").fetchone()
    return Path(row[0]) if row else bindir.parent / "assets"


def _project(db_url: str, bindir: Path, name: str, arts: list[UUID]) -> UUID:
    out = _cli(db_url, bindir, "create-project", "--name", name, "--artwork", *map(str, arts))
    assert out.returncode == 0, out.stderr
    return UUID(out.stdout.split()[1].rstrip(":"))


def _global_exclude(
    db_url: str, slug: str | None = None, keyword: str | None = None, strength: str = "strict"
) -> None:
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert biz is not None
        from idea_factory.knowledge.taxonomy import ensure_seed

        ensure_seed(c, UUID(biz[0]))
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        c.execute(
            """INSERT INTO area_rule (business_id, scope, effect, area_id, keyword, strength,
                   created_by, created_by_kind, updated_by)
               VALUES (%s, 'global', 'exclude',
                       (SELECT id FROM creative_area WHERE slug = %s), %s, %s, 'Stephan',
                       'person', 'Stephan')""",
            (UUID(biz[0]), slug, keyword, strength),
        )


def test_p1_p2_p9_p10_project_references_lineage_and_shared_assets(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    arts = _ready(db_url, fake_cli)
    with psycopg.connect(db_url, autocommit=True) as c:
        root = _root(c, fake_cli)
        assets_before = c.execute("SELECT count(*) FROM asset").fetchone()
        masters = {a: _master(c, a, root) for a in arts}
    p1 = _project(db_url, fake_cli, "Night sea", arts)
    p2 = _project(db_url, fake_cli, "Lanterns", arts[:1])  # P10: same artwork, two projects
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM asset").fetchone() == assets_before
        assert c.execute(
            "SELECT count(DISTINCT collection_id) FROM collection_member WHERE artwork_id = %s",
            (arts[0],),
        ).fetchone() == (2,)
        c.execute(
            "UPDATE collection_member SET reference_role = 'style', "
            "reference_strength = 0.9 WHERE collection_id = %s AND artwork_id = %s",
            (p1, arts[0]),
        )
    record = _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "analyze", "--project", str(p1))
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    assert calls[0]["stdin"].startswith("VISUAL ANALYSIS")
    assert calls[0]["argv"].count("-i") == 2  # the images themselves were looked at
    with psycopg.connect(db_url, autocommit=True) as c:
        prof = c.execute(
            "SELECT visual, profile FROM creative_profile WHERE collection_id = %s", (p1,)
        ).fetchone()
        assert prof is not None
        assert prof[0] is True
        assert "from the images" in prof[1]["summary"]
    record.unlink()
    out = _create(
        db_url,
        fake_cli,
        {
            "project_id": str(p1),
            "exploration": "project",
            "output_types": ["artwork"],
            "quantity": 2,
        },
    )
    assert out.returncode == 0, out.stdout + out.stderr
    renders = [c for c in json.loads(record.read_text()) if "$imagegen" in c["stdin"]]
    assert len(renders) == 2
    assert all(r["argv"].count("-i") == 2 for r in renders)  # P2: project art as references
    assert "style reference" in renders[0]["stdin"]
    assert "do not reproduce" in renders[0]["stdin"]
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, _resolved, _, _summary = _last_run(c)
        assert status == "done"
        new = c.execute(
            """SELECT o.artwork_id, o.source_ids, o.novelty, w.parameters->>'run_id', m.state,
                      m.source_run_id
               FROM generation_output o JOIN artwork w ON w.id = o.artwork_id
               JOIN collection_member m ON m.artwork_id = o.artwork_id
               WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall()
        assert len(new) == 2
        for _art, sources, novelty, rid, state, srun in new:
            assert set(map(str, arts)) <= set(sources)  # P9 lineage
            assert novelty == "new_concept"
            assert rid == str(run_id)
            assert srun == run_id
            assert state == "pending"  # default intake: review queue first
        # P9: the originals are untouched
        assert {a: _master(c, a, root) for a in arts} == masters
        assert all(s == f for s, f in masters.values())
        assert c.execute(
            "SELECT config->>'project_id' FROM generation_run WHERE id = %s", (run_id,)
        ).fetchone() == (str(p1),)
        assert p2 != p1


def test_p3_p8_ideas_from_a_project_are_categorized(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    arts = _ready(db_url, fake_cli)
    p = _project(db_url, fake_cli, "Night sea", arts)
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE collection SET intake = 'auto' WHERE id = %s", (p,))
    out = _create(
        db_url,
        fake_cli,
        {"project_id": str(p), "exploration": "project", "output_types": ["ideas"], "quantity": 3},
    )
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, *_ = _last_run(c)
        assert status == "done"
        rows = c.execute(
            """SELECT o.idea_id, o.area_slugs, m.state FROM generation_output o
               JOIN collection_member m ON m.idea_id = o.idea_id AND m.collection_id = %s
               WHERE o.run_id = %s AND o.output_type = 'ideas'""",
            (p, run_id),
        ).fetchall()
        assert len(rows) >= 3
        assert all(r[1] == ["home_decor"] and r[2] == "member" for r in rows)
        assigned = c.execute(
            "SELECT count(*) FROM area_assignment WHERE run_id = %s AND idea_id IS NOT NULL",
            (run_id,),
        ).fetchone()
        assert assigned is not None
        assert assigned[0] >= 3


def test_p4_p5_p6_e1_e2_area_selection_and_open_exploration(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, "horror")
    _global_exclude(db_url, "childrens_apparel")
    _global_exclude(db_url, "personalized_products")
    # P6 + E1: nothing included, exclusions still apply
    out = _create(db_url, fake_cli, {"output_types": ["ideas"], "quantity": 2})
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "done"
        assert resolved["plan"] == [
            {
                "output_type": "ideas",
                "count": 2,
                "areas": [],
                "combine": False,
                "discovery": False,
                "equipment": [],
            }
        ]
        d = resolved["direction_preview"]
        assert "No area is selected" in d
        assert "STRICT EXCLUSIONS" in d
        assert "Horror" in d
        assert "Children's apparel" in d
        assert "Personalized products" in d
    # P5: one area
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["ideas"],
            "quantity": 2,
            "exploration": "focused",
            "areas": [{"area": "dark_fantasy", "state": "include"}],
        },
    )
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert [s["areas"] for s in resolved["plan"]] == [["dark_fantasy"]]
        assert "Creative area: Dark fantasy" in resolved["direction_preview"]
    # P4 + E2: several areas included and excluded at once, weighted
    cfg = {
        "output_types": ["ideas"],
        "quantity": 4,
        "exploration": "focused",
        "areas": [
            {"area": "gym_apparel", "state": "include", "weight": 3},
            {"area": "christian_art", "state": "include"},
            {"area": "gothic", "state": "exclude", "strength": "soft"},
        ],
        "keywords": [{"keyword": "skull", "state": "exclude"}],
    }
    out = _create(db_url, fake_cli, cfg)
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, resolved, *_ = _last_run(c)
        assert status == "done"
        assert {tuple(s["areas"]): s["count"] for s in resolved["plan"]} == {
            ("gym_apparel",): 3,
            ("christian_art",): 1,
        }
        eff = resolved["effective"]
        assert set(eff["included"]) == {"gym_apparel", "christian_art"}
        assert {"horror", "gothic", "childrens_apparel"} <= set(eff["excluded"])
        assert eff["keywords"][0]["keyword"] == "skull"
    # combine instead of distributing
    cfg |= {"distribution": "combine"}
    out = _create(db_url, fake_cli, cfg)
    with psycopg.connect(db_url, autocommit=True) as c:
        _, _, resolved, *_ = _last_run(c)
        assert len(resolved["plan"]) == 1
        assert resolved["plan"][0]["combine"] is True
        assert "Combine these creative areas" in resolved["direction_preview"]


def test_e3_e5_discovered_descendant_of_an_excluded_parent_is_excluded(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, "fine_art")
    record = _codex(fake_cli, "ok")
    out = _create(
        db_url, fake_cli, {"output_types": ["artwork"], "quantity": 2, "max_regenerations": 1}
    )
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    assert not record.exists() or not [
        c for c in json.loads(record.read_text()) if "$imagegen" in c["stdin"]
    ]  # nothing rendered: rejected at the brief
    with psycopg.connect(db_url, autocommit=True) as c:
        area = c.execute("""SELECT a.origin, p.slug FROM creative_area a
                            JOIN creative_area p ON p.id = a.parent_id
                            WHERE a.slug = 'lantern_art'""").fetchone()
        assert area == ("discovered", "fine_art")
        run_id, status, _, conflicts, summary = _last_run(c)
        assert status in ("failed", "partial")
        assert summary["slices"][0]["regenerations"] == 1  # bounded regeneration
        assert any(k["kind"] == "unsatisfied" for k in conflicts)  # reported, not hidden
        v = c.execute(
            "SELECT stage, action, rule->>'rule' FROM exclusion_violation WHERE run_id = %s",
            (run_id,),
        ).fetchall()
        assert ("semantic", "rejected_brief", "lantern_art") in v


def test_e5_semantic_and_visual_violations_are_quarantined(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    # Semantic: no word "horror" anywhere, but the model judges the scene as horror.
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["artwork"],
            "quantity": 1,
            "max_regenerations": 0,
            "areas": [{"area": "horror", "state": "exclude"}],
        },
    )
    assert out.returncode == EXIT_INCOMPLETE
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            "SELECT stage FROM exclusion_violation WHERE run_id = %s AND rule->>'rule' = 'horror'",
            (run_id,),
        ).fetchall()
        assert c.execute("SELECT count(*) FROM artwork").fetchone() == (0,)
    # Visual: the brief passes, the image shows the excluded concept.
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["artwork"],
            "quantity": 1,
            "max_regenerations": 0,
            "keywords": [{"keyword": "nautical"}],
        },
    )
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, _status, *_ = _last_run(c)
        rows = c.execute(
            """SELECT w.status, o.state, v.stage, v.action FROM artwork w
               JOIN generation_output o ON o.artwork_id = w.id
               JOIN exclusion_violation v ON v.artwork_id = w.id WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall()
        assert rows == [("quarantined", "quarantined", "visual", "quarantined")]
        assert c.execute(
            "SELECT count(*) FROM asset a JOIN artwork w ON w.master_asset_id = a.id"
        ).fetchone() == (1,)  # kept, not deleted
    # Keyword: an idea that names an excluded keyword is quarantined.
    out = _create(
        db_url,
        fake_cli,
        {"output_types": ["ideas"], "quantity": 5, "keywords": [{"keyword": "slate"}]},
    )
    with psycopg.connect(db_url, autocommit=True) as c:
        q = c.execute("""SELECT v.title FROM idea i JOIN idea_version v ON v.idea_id = i.id
                         WHERE i.status = 'quarantined'""").fetchall()
        assert any("Slate" in t[0] for t in q)


def test_e4_e9_global_exclusions_beat_project_and_preset_inclusions(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, "horror")
    out = _create(
        db_url,
        fake_cli,
        {
            "output_types": ["ideas"],
            "quantity": 2,
            "exploration": "focused",
            "areas": [{"area": "horror", "state": "include", "exception": True}],
        },
    )
    assert out.returncode == EXIT_INCOMPLETE
    assert "blocked" in out.stdout
    assert "the exclusion wins" in out.stdout
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, _, conflicts, _ = _last_run(c)
        assert status == "blocked"
        kinds = {k["kind"] for k in conflicts}
        assert {"included_but_excluded", "unsatisfiable"} <= kinds
        assert c.execute(
            "SELECT action FROM exclusion_violation WHERE stage = 'pre_generation'"
        ).fetchone() == ("blocked_run",)


def test_p11_coordinated_apparel_collection(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    arts = _ready(db_url, fake_cli)
    p = _project(db_url, fake_cli, "Night sea", arts)
    path = fake_cli.parent / "col.json"
    path.write_text(
        json.dumps({"project_id": str(p), "quantity": 2, "collection_name": "Night Shift Drop"})
    )
    out = _cli(db_url, fake_cli, "create", "--action", "apparel_collection", "--config", str(path))
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        _run_id, _status, *_ = _last_run(c)
        col = c.execute(
            "SELECT id, kind, parent_collection_id FROM collection WHERE name = 'Night Shift Drop'"
        ).fetchone()
        assert col is not None
        assert col[1] == "collection"
        assert col[2] == p
        pieces = c.execute(
            """SELECT w.mode, o.novelty, m.state FROM collection_member m
               JOIN artwork w ON w.id = m.artwork_id
               JOIN generation_output o ON o.artwork_id = w.id
               WHERE m.collection_id = %s""",
            (col[0],),
        ).fetchall()
        assert len(pieces) == 2
        assert all(r == ("apparel_graphic", "collection_piece", "member") for r in pieces)


def test_p13_runs_respect_emergency_stop_and_usage_limits(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    arts = _ready(db_url, fake_cli)
    p = _project(db_url, fake_cli, "Night sea", arts)
    # Usage limit on the image plan: the run stops at the first render, nothing more is sent.
    record = _codex(fake_cli, "limit")
    out = _create(
        db_url,
        fake_cli,
        {
            "project_id": str(p),
            "exploration": "project",
            "output_types": ["artwork"],
            "quantity": 3,
        },
    )
    assert out.returncode == EXIT_INCOMPLETE
    assert len(json.loads(record.read_text())) == 1
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, *_ = _last_run(c)
        assert status == "stopped"
    # Mode caps apply to runs too.
    assert _cli(db_url, fake_cli, "set-mode", "ideas", "--off", "--by", "Stephan").returncode == 0
    out = _create(db_url, fake_cli, {"output_types": ["ideas"], "quantity": 2})
    with psycopg.connect(db_url, autocommit=True) as c:
        _, status, _, _, summary = _last_run(c)
        assert "switched off" in summary["slices"][0]["status"]
    # Emergency stop: nothing starts.
    assert (
        _cli(
            db_url, fake_cli, "stop", "--by", "Stephan", "--reason", "test", "--emergency"
        ).returncode
        == 0
    )
    out = _create(db_url, fake_cli, {"output_types": ["ideas"], "quantity": 2})
    assert out.returncode != 0
    assert "controls are not running" in (out.stdout + out.stderr)


def _pr_or_die(db_url: str, bindir: Path) -> UUID:
    """The existing artwork "PR or Die Trying", recorded the way the factory records art."""
    from PIL import Image

    from idea_factory.knowledge.artwork import ArtworkInput, record_artwork
    from idea_factory.knowledge.assets import store_file

    with psycopg.connect(db_url, autocommit=True) as c:
        root = _root(c, bindir)
        root.mkdir(parents=True, exist_ok=True)
        src = bindir.parent / "pr-or-die.png"
        Image.new("RGB", (32, 40), (200, 20, 20)).save(src)
        biz = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert biz is not None
        return record_artwork(
            c,
            root,
            store_file(root, src),
            ArtworkInput(
                business_id=UUID(biz[0]),
                title="PR or Die Trying",
                description="A powerlifter grinding out a max deadlift, skull plates on the bar, "
                "PR OR DIE TRYING in distressed caps.",
                mode="gym_apparel",
                style="bold ink illustration",
                subject="powerlifter and barbell",
                prompt="render prompt",
                brief={"prompt_version": "art-brief-v1"},
                provider="codex_cli",
                ip_basis="original",
                created_by="test",
            ),
        )


def test_brand_development_from_pr_or_die_trying(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    art = _pr_or_die(db_url, fake_cli)
    with psycopg.connect(db_url, autocommit=True) as c:
        root = _root(c, fake_cli)
        before = _master(c, art, root)
        row_before = c.execute(
            "SELECT title, description, status, prompt, palette FROM artwork WHERE id = %s", (art,)
        ).fetchone()
    record = _codex(fake_cli, "ok")
    # 2: concept profile from the actual image
    out = _cli(db_url, fake_cli, "analyze", "--artwork", str(art))
    assert out.returncode == 0, out.stdout + out.stderr
    # 1-7: develop into a brand, keeping the name, artwork as signature design
    path = fake_cli.parent / "brand.json"
    path.write_text(
        json.dumps(
            {
                "source": {"kind": "artwork", "id": str(art)},
                "brand_options": {
                    "name_mode": "source",
                    "identity": "preserve",
                    "artwork_role": "signature",
                    "follow_up_art": 1,
                    "follow_up_collection": 2,
                    "follow_up_ideas": 2,
                },
            }
        )
    )
    out = _cli(db_url, fake_cli, "create", "--action", "develop_brand", "--config", str(path))
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    brand_renders = [c for c in calls if "signature artwork" in c["stdin"]]
    assert len(brand_renders) == 6
    assert all("-i" in c["argv"] for c in brand_renders)
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, _, _, summary = _last_run(c)
        assert status == "done", summary
        brand_id = UUID(summary["brand_id"])
        name, concept = c.execute(
            """SELECT b.name, k.concept FROM brand b JOIN brand_concept k ON k.brand_id = b.id
               WHERE b.id = %s""",
            (brand_id,),
        ).fetchone()  # type: ignore[misc]
        assert name == "PR or Die Trying"  # the artwork's own name, as chosen
        assert "Tidework" in concept["name_alternatives"]
        for key in (
            "mission",
            "vision",
            "goals",
            "values",
            "palette",
            "typography",
            "visual_direction",
        ):
            assert concept[key]
        assert c.execute(
            "SELECT relation FROM brand_source WHERE brand_id = %s AND artwork_id = %s",
            (brand_id, art),
        ).fetchone() == ("signature",)
        risks = c.execute(
            "SELECT kind, risk, still_needed FROM name_screening WHERE brand_id = %s", (brand_id,)
        ).fetchall()
        assert ("brand_name", "medium") in {(r[0], r[1]) for r in risks}
        assert all("Not legal clearance" in r[2] for r in risks)
        ws = UUID(summary["workspace_id"])
        assert c.execute(
            "SELECT brand_id, kind FROM collection WHERE id = %s", (ws,)
        ).fetchone() == (brand_id, "project")
        assert c.execute(
            "SELECT reference_role FROM collection_member WHERE collection_id = "
            "%s AND artwork_id = %s",
            (ws, art),
        ).fetchone() == ("primary",)
        types = dict(
            c.execute(
                "SELECT output_type, count(*) FROM generation_output WHERE run_id = %s "
                "GROUP BY output_type",
                (run_id,),
            ).fetchall()
        )
        assert types["brand_identities"] == 1
        assert types["artwork"] == 1
        assert types["collections"] == 2
        assert types["product_concepts"] >= 2
        # 8: lineage from the source to everything made
        assert c.execute(
            "SELECT bool_and(source_ids ? %s) FROM generation_output WHERE run_id = %s",
            (str(art), run_id),
        ).fetchone() == (True,)
        branded = c.execute(
            "SELECT count(*) FROM artwork WHERE brand_id = %s", (brand_id,)
        ).fetchone()
        assert branded is not None
        assert branded[0] >= 6 + 1 + 2
        # every new piece points back at the artwork it was made from
        assert c.execute(
            "SELECT count(*) FROM artwork WHERE brand_id = %s AND id <> %s "
            "AND (parent_artwork_id IS DISTINCT FROM %s "
            "OR relation_to_parent IS DISTINCT FROM 'derived')",
            (brand_id, art, art),
        ).fetchone() == (0,)
        # the preview of the same run lists the follow-ups it will make
        from idea_factory.generation.runs import action_config, preview

        biz = c.execute("SELECT business_id FROM artwork WHERE id = %s", (art,)).fetchone()
        pv = preview(
            c, biz[0], action_config("develop_brand", json.loads(path.read_text())), None,
            "develop_brand",
        )  # fmt: skip
        planned = {p["output_type"]: p["count"] for p in pv["plan"]}
        assert planned == {
            "brand_identities": 1, "artwork": 1, "collections": 2, "product_concepts": 2,
        }  # fmt: skip
        # held brand art leaves the Brand Incubator and its counts
        from idea_factory.api.creative import _BRANDS_SQL, _OWNED_ART_SQL

        held, held_status = c.execute(
            "SELECT id, status FROM artwork WHERE brand_id = %s AND id <> %s LIMIT 1",
            (brand_id, art),
        ).fetchone()
        before_n = c.execute(_BRANDS_SQL, (biz[0], brand_id, brand_id)).fetchone()[6]
        c.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (held,))
        owned = c.execute(_OWNED_ART_SQL, (biz[0], brand_id, brand_id, None, None)).fetchall()
        assert held not in {r[0] for r in owned}
        assert c.execute(_BRANDS_SQL, (biz[0], brand_id, brand_id)).fetchone()[6] == before_n - 1
        c.execute("UPDATE artwork SET status = %s WHERE id = %s", (held_status, held))
        col = c.execute(
            "SELECT brand_id FROM collection WHERE kind = 'collection' AND "
            "parent_collection_id = %s",
            (ws,),
        ).fetchone()
        assert col == (brand_id,)
    # "Generate for this brand" (no project): the workspace's signature art is a reference,
    # and the workspace's review intake holds the new piece for review.
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE collection SET intake = 'review' WHERE id = %s", (ws,))
    record = _codex(fake_cli, "ok")
    out = _create(
        db_url,
        fake_cli,
        {"output_types": ["artwork"], "quantity": 1, "brand_id": str(brand_id),
         "add_to_brand": True},
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    renders = [c for c in json.loads(record.read_text()) if "-i" in c["argv"]]
    assert renders
    with psycopg.connect(db_url, autocommit=True) as c:
        run2, _status, _, _, summary = _last_run(c)
        assert str(art) in summary["refs"]["source_ids"]
        assert c.execute(
            """SELECT m.state, o.state FROM collection_member m JOIN generation_output o
               ON o.artwork_id = m.artwork_id AND o.run_id = m.source_run_id
               WHERE m.collection_id = %s AND m.source_run_id = %s""",
            (ws, run2),
        ).fetchall() == [("pending", "pending_review")]
    # 9: continue generating from the brand workspace
    path.write_text(
        json.dumps(
            {
                "brand_id": str(brand_id),
                "add_to_brand": True,
                "project_id": str(ws),
                "exploration": "project",
                "output_types": ["artwork"],
                "quantity": 1,
            }
        )
    )
    out = _cli(db_url, fake_cli, "create", "--config", str(path))
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            """SELECT w.brand_id FROM generation_output o JOIN artwork w
                            ON w.id = o.artwork_id WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall() == [(brand_id,)]
        # 10: the source artwork is unchanged
        assert _master(c, art, root) == before
        assert (
            c.execute(
                "SELECT title, description, status, prompt, palette FROM artwork WHERE id = %s",
                (art,),
            ).fetchone()
            == row_before
        )


def test_e5_items_the_check_skips_are_held(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    (fake_cli.parent / "batch.noverdict").touch()
    try:
        out = _create(
            db_url,
            fake_cli,
            {
                "output_types": ["artwork"],
                "quantity": 1,
                "max_regenerations": 0,
                "areas": [{"area": "horror", "state": "exclude"}],
            },
        )
    finally:
        (fake_cli.parent / "batch.noverdict").unlink()
    assert out.returncode == EXIT_INCOMPLETE
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            "SELECT count(*) FROM exclusion_violation WHERE run_id = %s "
            "AND rule->>'rule' = 'unchecked'",
            (run_id,),
        ).fetchone() == (2,)  # the brief asked for and its spare
        assert c.execute("SELECT count(*) FROM artwork").fetchone() == (0,)


def test_brand_runs_apply_exclusions_and_make_every_brand_asked(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    art = _pr_or_die(db_url, fake_cli)
    # Two brands asked for: two made, each with its own designs.
    record = _codex(fake_cli, "ok")
    out = _create(db_url, fake_cli, {"output_types": ["brand_identities"], "quantity": 2})
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, status, *_ = _last_run(c)
        assert status == "done"
        assert c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s AND brand_id IS NOT NULL",
            (run_id,),
        ).fetchone() == (2,)
    assert len(json.loads(record.read_text())) == 12
    # A strict exclusion the concept breaks: nothing rendered, the brand is held.
    _global_exclude(db_url, keyword="harbor")
    record = _codex(fake_cli, "ok")
    path = fake_cli.parent / "brand-x.json"
    path.write_text(json.dumps({"source": {"kind": "artwork", "id": str(art)}}))
    out = _cli(db_url, fake_cli, "create", "--action", "develop_brand", "--config", str(path))
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            "SELECT state FROM generation_output WHERE run_id = %s AND brand_id IS NOT NULL",
            (run_id,),
        ).fetchall() == [("quarantined",)]
        assert (
            c.execute(
                "SELECT count(*) FROM exclusion_violation WHERE run_id = %s AND stage = 'keyword'",
                (run_id,),
            ).fetchone()[0]
            >= 1
        )  # type: ignore[index]
    calls = json.loads(record.read_text()) if record.exists() else []
    assert not [c for c in calls if "signature artwork" in c["stdin"]]
    # The held brand is out of the incubator and cannot be developed until released.
    with psycopg.connect(db_url, autocommit=True) as c:
        (held,) = c.execute(
            "SELECT brand_id FROM generation_output WHERE run_id = %s AND brand_id IS NOT NULL",
            (run_id,),
        ).fetchone()  # type: ignore[misc]
        assert c.execute("SELECT lifecycle_stage FROM brand WHERE id = %s", (held,)).fetchone() == (
            "quarantined",
        )
    path.write_text(json.dumps({"brand_id": str(held), "output_types": ["artwork"]}))
    _cli(db_url, fake_cli, "create", "--config", str(path))
    with psycopg.connect(db_url, autocommit=True) as c:
        _rid, status, *_ = _last_run(c)
        assert status == "blocked"


def test_e8_permitted_child_is_not_blocked_by_its_parents_words(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation import constraints as cs
    from idea_factory.knowledge import taxonomy as taxo

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        biz = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert biz is not None
        taxo.ensure_seed(c, UUID(biz[0]))
        taxo.add_area(c, UUID(biz[0]), name="Botanical Nature", parent="nature", by="Stephan")
        tax = taxo.load(c, UUID(biz[0]))
    eff = cs.resolve(
        tax,
        [
            cs.Rule("global", "exclude", area="nature"),
            cs.Rule("global", "include", area="botanical_nature", exception=True),
        ],
    )
    assert eff.exceptions
    assert cs.keyword_hits(tax, eff, "Botanical Nature illustration of ferns") == []
    assert cs.keyword_hits(tax, eff, "A nature walk at dawn")
    prompt = cs.build_eval_prompt(tax, eff, [{"ref": 0, "title": "x", "text": "x"}])
    assert "Botanical Nature (botanical_nature) is permitted" in prompt
    assert "is permitted" in cs.visual_check_prompt(tax, eff)
    # Retiring a parent that still has active children keeps the tree whole.
    with psycopg.connect(db_url, autocommit=True) as c:
        c.execute("UPDATE creative_area SET status = 'retired' WHERE slug = 'nature'")
        tax = taxo.load(c, UUID(biz[0]))
    assert tax.path(tax.by_slug["botanical_nature"].id)
    prompt = cs.build_eval_prompt(tax, cs.resolve(tax, []), [{"ref": 0, "title": "x", "text": "x"}])
    assert "botanical_nature (" in prompt
    assert "\nnature (" not in prompt


def test_restarted_runs_only_make_what_is_missing(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    out = _create(db_url, fake_cli, {"output_types": ["ideas"], "quantity": 3})
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        before = c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchone()
        c.execute("UPDATE generation_run SET status = 'partial' WHERE id = %s", (run_id,))
    _fresh_ideas(fake_cli)
    out = _cli(db_url, fake_cli, "create", "--run", str(run_id))
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        assert (
            c.execute(
                "SELECT count(*) FROM generation_output WHERE run_id = %s", (run_id,)
            ).fetchone()
            == before
        )
        status, summary = c.execute(
            "SELECT status, summary FROM generation_run WHERE id = %s", (run_id,)
        ).fetchone()  # type: ignore[misc]
        assert status == "done"
        assert summary["resumed"] == {"ideas": 3}
        # The resumed run keeps the calls it already spent (none more were needed).
        assert (
            c.execute("SELECT calls_used FROM generation_run WHERE id = %s", (run_id,)).fetchone()[
                0
            ]
            == summary["external_calls_estimate"]
            > 0
        )  # type: ignore[index]
        # Each output records the slice that made it, so restarts resume per slice.
        assert c.execute(
            "SELECT DISTINCT slice_no FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchall() == [(0,)]


def test_mockups_get_the_image_check(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    _create(
        db_url,
        fake_cli,
        {"output_types": ["product_mockups"], "quantity": 1, "visual_check": "on",
         "keywords": [{"keyword": "nautical"}]},
    )  # fmt: skip
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, _status, _, _, summary = _last_run(c)
        assert c.execute(
            "SELECT state FROM generation_output WHERE run_id = %s AND asset_id IS NOT NULL",
            (run_id,),
        ).fetchall() == [("quarantined",)], summary
        assert c.execute(
            "SELECT count(*) FROM exclusion_violation WHERE run_id = %s AND stage = 'visual' "
            "AND asset_id IS NOT NULL",
            (run_id,),
        ).fetchone() == (1,)
        # Held out of the library (Creative Studio, the idea's images) until released.
        assert c.execute(
            """SELECT a.status FROM asset a JOIN generation_output o ON o.asset_id = a.id
               WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall() == [("quarantined",)]
        # The ideas behind mockups are their own output type.
        assert c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s "
            "AND output_type = 'mockup_ideas'",
            (run_id,),
        ).fetchone() == (1,)


def test_universe_runs_apply_exclusions(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, keyword="glows")
    record = _codex(fake_cli, "ok")
    _create(db_url, fake_cli, {"output_types": ["universes"], "quantity": 1})
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            """SELECT o.state, u.status FROM generation_output o JOIN universe u
               ON u.id = o.universe_id WHERE o.run_id = %s""",
            (run_id,),
        ).fetchall() == [("quarantined", "quarantined")]
        (uid,) = c.execute(
            "SELECT universe_id FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchone()  # type: ignore[misc]
        # Held out of later generation until a person releases it.
        from idea_factory.generation.universe import universe_bible

        with pytest.raises(ValueError, match="held by an exclusion"):
            universe_bible(c, uid)
    assert not record.exists() or json.loads(record.read_text()) == []


def test_universe_characters_an_exclusion_rejects_are_held(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, keyword="diver")
    _codex(fake_cli, "ok")
    _create(db_url, fake_cli, {"output_types": ["universes"], "quantity": 1})
    with psycopg.connect(db_url, autocommit=True) as c:
        assert dict(c.execute("SELECT name, status FROM character").fetchall()) == {
            "Mara Venn": "active",
            "Oren Salt": "quarantined",
        }
        (uid,) = c.execute("SELECT id FROM universe").fetchone()  # type: ignore[misc]
    from idea_factory.generation.universe import universe_bible

    with psycopg.connect(db_url, autocommit=True) as c:
        bible = universe_bible(c, uid)
    assert [k["name"] for k in bible["characters"]] == ["Mara Venn"]


def test_direct_commands_respect_global_exclusions(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    _ready(db_url, fake_cli, art=0)
    _global_exclude(db_url, slug="horror")
    out = _cli(db_url, fake_cli, "make-art", "--mode", "fine_art", "--count", "1")
    assert out.returncode == EXIT_INCOMPLETE, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute("SELECT count(*) FROM artwork").fetchone() == (0,)
        run_id, status, *_ = _last_run(c)
        assert status in ("failed", "partial")
        assert (
            c.execute(
                "SELECT count(*) FROM exclusion_violation WHERE run_id = %s AND rule->>'rule' = "
                "'horror'",
                (run_id,),
            ).fetchone()[0]
            >= 1
        )  # type: ignore[index]


def test_restarted_collection_runs_finish_the_same_collection(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _codex(fake_cli, "ok")
    out = _create(db_url, fake_cli, {"output_types": ["collections"], "quantity": 2})
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        # As if the run stopped after its first piece.
        c.execute(
            """DELETE FROM generation_output WHERE id = (SELECT max(id) FROM generation_output
               WHERE run_id = %s AND output_type = 'collections')""",
            (run_id,),
        )
        c.execute("UPDATE generation_run SET status = 'partial' WHERE id = %s", (run_id,))
    out = _cli(db_url, fake_cli, "create", "--run", str(run_id))
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        assert c.execute(
            "SELECT count(*) FROM collection WHERE created_by = %s AND kind = 'collection'",
            (f"run {run_id}",),
        ).fetchone() == (1,)
        assert c.execute(
            "SELECT count(*) FROM generation_output WHERE run_id = %s "
            "AND output_type = 'collections'",
            (run_id,),
        ).fetchone() == (2,)


def test_run_due_honours_each_projects_own_schedule(db_url: str, fake_cli: Path) -> None:  # noqa: F811
    from idea_factory.generation.schedule import project_due as _project_due

    _ready(db_url, fake_cli, art=0)

    with psycopg.connect(db_url, autocommit=True) as c:
        from idea_factory.knowledge import projects as pj

        business = c.execute("SELECT id FROM business LIMIT 1").fetchone()[0]  # type: ignore[index]
        pid = pj.create_project(c, business, name="Weekly sea", by="test")
        assert _project_due(c, pid, "weekly")
        c.execute(
            """INSERT INTO generation_run (business_id, project_id, config, requested_by, origin,
                   created_at)
               VALUES (%s, %s, '{}', 'test', 'autonomous', now() - interval '2 days')""",
            (business, pid),
        )
        assert not _project_due(c, pid, "weekly")
        assert _project_due(c, pid, "daily")


def test_soft_keyword_mentions_the_model_calls_incidental_are_allowed(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli, art=0)
    _fresh_ideas(fake_cli)
    soft = {"keyword": "piece", "state": "exclude", "strength": "soft"}
    out = _create(db_url, fake_cli, {"output_types": ["ideas"], "quantity": 2, "keywords": [soft]})
    assert out.returncode == 0, out.stdout + out.stderr
    with psycopg.connect(db_url, autocommit=True) as c:
        run_id, *_ = _last_run(c)
        assert c.execute(
            "SELECT DISTINCT state FROM generation_output WHERE run_id = %s", (run_id,)
        ).fetchall() == [("accepted",)]
        assert c.execute(
            "SELECT DISTINCT severity, action FROM exclusion_violation "
            "WHERE run_id = %s AND stage = 'keyword'",
            (run_id,),
        ).fetchall() == [("incidental", "allowed")]


def test_brand_runs_use_their_workspace_rules_and_retired_areas_stay_excluded(
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    from idea_factory.generation.runs import GenerationConfig, preview
    from idea_factory.knowledge import projects as pj

    _ready(db_url, fake_cli, art=0)
    with psycopg.connect(db_url, autocommit=True) as c:
        row = c.execute("SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()
        assert row is not None
        biz = UUID(row[0])
        c.execute("SELECT set_config('app.person', 'Stephan', false)")
        from idea_factory.knowledge.taxonomy import ensure_seed

        ensure_seed(c, biz)
        (brand,) = c.execute(
            """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
               SELECT workspace_id, id, 'Ironvow', 'concept' FROM business WHERE id = %s
               RETURNING id""",
            (biz,),
        ).fetchone()  # type: ignore[misc]
        ws = pj.create_project(c, biz, name="Ironvow workspace", by="test", brand_id=brand)
        c.execute(
            """INSERT INTO area_rule (business_id, scope, scope_ref, effect, area_id, strength,
                   created_by, created_by_kind, updated_by)
               VALUES (%s, 'project', %s, 'exclude',
                       (SELECT id FROM creative_area WHERE slug = 'gothic'), 'strict',
                       'Stephan', 'person', 'Stephan')""",
            (biz, str(ws)),
        )
        pv = preview(c, biz, GenerationConfig.model_validate({"brand_id": str(brand)}))
        assert "gothic" in pv["effective"]["excluded"]
        # Retiring an excluded area hides it from new choices; its exclusion still applies.
        _global_exclude(db_url, slug="fine_art")
        c.execute("UPDATE creative_area SET status = 'retired' WHERE slug = 'fine_art'")
        pv = preview(c, biz, GenerationConfig.model_validate({}))
        assert "fine_art" in pv["effective"]["excluded"]
