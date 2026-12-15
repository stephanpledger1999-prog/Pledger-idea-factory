"""Art direction settings end to end (ADR 0033), against simulated CLIs: interpretation
methods and the six settings reach every stage, the art director's review sends weak
concepts back for a rewrite before any image is made, the image critique compares the
picture with the settings, references teach reusable guidance, and quick feedback scoped
to a direction steers that direction's next runs."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork
from tests.integration.test_cli_art import _ready
from tests.integration.test_cli_images import _cli, _codex
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_directions import _save

pytestmark = pytest.mark.integration


def test_make_art_follows_the_art_direction_settings(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(
        db_url, fake_cli, "make-art", "--mode", "gym_apparel", "--count", "4",
        "--direction", "dark fantasy for lifters",
        "--look", "interpretation=symbolic", "maturity=mature", "gym_imagery=subtle",
        "anime_influence=recognizable", "--avoid-look", "sticker-style artwork",
    )  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    critiques = [c for c in calls if c["stdin"].startswith("ART CRITIQUE.")]
    assert renders
    assert critiques
    # The render instruction carries the settings and the looks to avoid, whatever the art
    # director's own prompt said.
    for c in renders:
        assert "Art direction:" in c["stdin"]
        assert "sticker-style artwork" in c["stdin"]
        assert "chibi" in c["stdin"]  # mature adds the childish looks to avoid
    # The critique compares the picture with the settings.
    assert all("The person's art direction for this piece" in c["stdin"] for c in critiques)
    with psycopg.connect(db_url, autocommit=True) as c:
        concepts = [r[0] for r in c.execute("SELECT concept FROM creative_concept").fetchall()]
        # Symbolic rotates through the symbolic methods; no concept is literal.
        kinds = {x.get("interpretation") for x in concepts}
        assert kinds
        assert "literal" not in kinds
        assert "" not in kinds
        # The art director failed the concepts for literalness: the ones chosen for images
        # were rewritten before any image was made (one call), keeping what failed and the
        # original idea; the ones not chosen were not worth a rewrite.
        rows = c.execute("SELECT selected, concept FROM creative_concept").fetchall()
        chosen = [x for sel, x in rows if sel]
        assert len(chosen) == 6  # four pieces and two spares (ADR 0038)
        for x in chosen:
            assert x["revision"]["failed"] == ["literalness"]
            assert x["title"].startswith("Revised ")
            assert x["revision"]["from_title"].startswith("Concept ")
            assert x["interpretation"]
        assert not [x for sel, x in rows if not sel and x.get("revision")]
        assert c.execute(
            "SELECT count(*) FROM external_operation WHERE workflow = 'creative_revision'"
        ).fetchone() == (1,)
        briefs = [r[0] for r in c.execute("SELECT brief FROM artwork").fetchall()]
        assert any(b["title"].startswith("Directed") for b in briefs)
        for b in briefs:
            assert b["art_direction"]["controls"]["maturity"] == "mature"
            assert b["interpretation"]
            assert "Art direction:" in b["look"]
        q = "SELECT scores FROM artwork_evaluation WHERE kind = 'visual_quality'"
        rows = [r[0] for r in c.execute(q).fetchall()]
        assert rows
        assert all(r["direction_check"]["matches"] is False for r in rows)
        assert all(r["counts"]["off_direction"] == 1 for r in rows)


def test_without_settings_runs_keep_their_old_render_rules(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
) -> None:
    """No settings chosen: the defaults (symbolic) still guide every reasoning stage, the
    art director still reviews the concepts and the critique compares the image with the
    defaults, but no extra look rule is added to the render instruction."""
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    out = _cli(db_url, fake_cli, "make-art", "--mode", "gym_apparel", "--count", "2")
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    renders = [c for c in calls if c["stdin"].startswith("$imagegen")]
    critiques = [c for c in calls if c["stdin"].startswith("ART CRITIQUE.")]
    assert renders
    assert all("Art direction:" not in c["stdin"] for c in renders)
    assert critiques
    assert all("Interpretation: Symbolic" in c["stdin"] for c in critiques)
    with psycopg.connect(db_url, autocommit=True) as c:
        concepts = [r[0] for r in c.execute("SELECT concept FROM creative_concept").fetchall()]
        kinds = {x.get("interpretation") for x in concepts}
        assert kinds <= {"symbolic", "metaphorical", "mythological", "psychological",
                         "atmospheric", "narrative", "minimalist"}  # fmt: skip
        briefs = [r[0] for r in c.execute("SELECT brief FROM artwork").fetchall()]
        assert all(not b["look"] for b in briefs)
        assert all(b["art_direction"]["controls"]["interpretation"] == "symbolic" for b in briefs)
        assert all(b["art_direction"]["controls"]["maturity"] is None for b in briefs)


def _png(path: Path, color: tuple[int, int, int] = (10, 10, 10)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())
    return buf.getvalue()


def test_study_references_writes_reusable_guidance(  # type: ignore[no-untyped-def]
    db_url: str,
    fake_cli,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ready(db_url, fake_cli)
    record = _codex(fake_cli, "ok")
    assets = tmp_path / "assets"
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = UUID(conn.execute(
            "SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()[0])  # type: ignore[index]  # fmt: skip
        art = _artwork(conn, biz, "Ink knight")
        other = _artwork(conn, biz, "Unpicked")
        _png(assets / "m-Ink knight.png")
        _png(assets / "m-Unpicked.png")
        traits = [
            {"kind": "artwork", "id": str(art), "aspects": ["illustration_style", "texture"],
             "guidance": ""},
            {"kind": "artwork", "id": str(other), "aspects": [], "guidance": ""},
        ]  # fmt: skip
        d = conn.execute(
            """INSERT INTO creative_direction (business_id, name, reference_artwork_ids,
                   reference_traits, controls, created_by, updated_by)
               VALUES (%s, 'Ink study', %s, %s, %s, 'Stephan', 'Stephan') RETURNING id""",
            (biz, Jsonb([str(art), str(other)]), Jsonb(traits), Jsonb({"maturity": "mature"})),
        ).fetchone()
        assert d is not None
    out = _cli(db_url, fake_cli, "study-references", f"--direction-id={d[0]}", "--by",
               "Stephan", "--assets", str(assets))  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Learned from 1 reference(s)" in out.stdout
    calls = [c for c in json.loads(record.read_text()) if "REFERENCE STUDY." in c["stdin"]]
    assert len(calls) == 1
    prompt = calls[0]["stdin"]
    # Only the reference with chosen traits is looked at, with what was liked about it.
    assert "likes its illustration style, texture" in prompt
    assert "Unpicked" not in prompt
    assert "never name or describe its characters" in prompt
    with psycopg.connect(db_url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT reference_traits, reference_guidance FROM creative_direction WHERE id = %s",
            (d[0],),
        ).fetchone()
        assert row is not None
        assert row[0][0]["guidance"].startswith("Dense cross-hatched shadows")
        assert row[0][1]["guidance"] == ""
        assert row[1].startswith("Heavy black ink")
        assert conn.execute(
            "SELECT count(*) FROM audit_log WHERE action = 'direction.references_studied'"
        ).fetchone() == (1,)
    # A study whose references changed while it ran is discarded, not written over the
    # person's newer edits.
    from idea_factory.generation.creative import reference_study as rs

    monkeypatch.setenv("DATABASE_URL", db_url)
    stale = {
        "business_id": str(biz), "environment": "development", "backend": "codex_cli",
        "category": "subscription_usage", "idempotency_key": "k", "direction_id": str(d[0]),
        "prompt": "p", "by": "Stephan", "images": ["x.png"], "ids": [str(art)],
        "snapshot": rs.snapshot(traits, ""),  # what it was before the first study
    }  # fmt: skip
    out2 = rs.store_step(stale, "", {"references": [{"n": 1, "guidance": "Old."}],
                                     "combined": "Old look."})  # fmt: skip
    assert out2["status"] == "stale"
    with psycopg.connect(db_url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT reference_guidance FROM creative_direction WHERE id = %s", (d[0],)
        ).fetchone()
        assert row is not None
        assert row[0].startswith("Heavy black ink")


def _png_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (200, 180, 120)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_direction_settings_references_and_scoped_feedback(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    d = _save(client)
    did = d["id"]
    # Six settings with words for every level; the starter is mature, symbolic, behind.
    assert {k: v for k, v in d["controls"].items() if k not in ("ambition", "dials")} == {
        "interpretation": "symbolic", "maturity": "mature", "intensity": "bold",
        "detail": "intricate", "gym_imagery": "subtle", "anime_influence": "recognizable",
    }  # fmt: skip
    # The creative ambition (ADR 0038) is left to the output until the person picks one.
    assert d["controls"]["ambition"] is None
    assert "Symbolic" in d["look"]
    # An uploaded reference with chosen traits; an artwork trait must be a reference.
    up = client.post(
        "/api/creative-directions/reference-uploads",
        json={
            "actor": "Stephan",
            "data_base64": _png_b64(),
            "filename": "ink.png",
            "description": "Moodboard ink",
        },
        headers=H,
    )
    assert up.status_code == 200, up.text
    upload = up.json()["id"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Fallen knight")
    body = {
        **{k: v for k, v in d.items() if k in _INPUT}, "actor": "Stephan",
        "reference_artwork_ids": [str(art)],
        "reference_traits": [
            {"kind": "upload", "id": upload, "aspects": ["palette", "mood"], "guidance": ""},
            {"kind": "artwork", "id": str(art), "aspects": ["composition"],
             "guidance": "Small figure, huge dark sky."},
        ],
        "controls": {**d["controls"], "gym_imagery": None},
    }  # fmt: skip
    r = client.put(f"/api/creative-directions/{did}", json=body, headers=H)
    assert r.status_code == 200, r.text
    v = r.json()
    assert [t["kind"] for t in v["reference_traits"]] == ["upload", "artwork"]
    assert v["reference_traits"][0]["title"] == "Moodboard ink"
    assert v["controls"]["gym_imagery"] is None
    # A made-up upload is refused.
    bad = {**body, "reference_traits": [
        {"kind": "upload", "id": str(art), "aspects": ["mood"], "guidance": ""}]}  # fmt: skip
    assert client.put(f"/api/creative-directions/{did}", json=bad, headers=H).status_code == 404
    # Direction-scoped feedback needs the direction and steers its next compose.
    url = f"/api/artwork/{art}/reactions"
    assert client.post(url, json={"actor": "Stephan", "tag": "too_literal",
                                  "scope": "direction"}, headers=H).status_code == 422  # fmt: skip
    r = client.post(url, json={"actor": "Stephan", "tag": "too_literal", "scope": "direction",
                               "direction_id": did}, headers=H)  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == {"too_literal": "direction"}
    # The same tag for another direction is its own reaction: it neither replaces this
    # direction's nor shows up from here.
    other = _save(client, name="Quiet ink")["id"]
    r = client.post(url, json={"actor": "Stephan", "tag": "too_literal", "scope": "direction",
                               "direction_id": other}, headers=H)  # fmt: skip
    assert r.json()["tags"] == {"too_literal": "direction"}
    with psycopg.connect(db_url, autocommit=True) as conn:
        assert conn.execute(
            "SELECT count(*) FROM creative_feedback WHERE tag = 'too_literal'"
        ).fetchone() == (2,)
    r = client.post(url, json={"actor": "Stephan", "tag": "too_literal", "on": False,
                               "scope": "direction", "direction_id": other}, headers=H)  # fmt: skip
    assert r.json()["tags"] == {}
    # Follow-ups (collections, emblems, slogans) read only the current direction's.
    from idea_factory.knowledge import directions as dr

    with psycopg.connect(db_url, autocommit=True) as conn:
        assert dr.design_feedback(conn, art, None, UUID(did)) == ["too literal"]
        assert dr.design_feedback(conn, art, None, UUID(other)) == []
    client.post(url, json={"actor": "Stephan", "tag": "more_mature"}, headers=H)
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": did, "start": "surprise", "actor": "Stephan",
              "controls": {"interpretation": "abstract"}},
    ).json()  # fmt: skip
    ad = c["config"]["art_direction"]
    assert ad["controls"]["interpretation"] == "abstract"  # this batch only
    assert ad["controls"]["maturity"] == "mature"
    assert ad["reference_guidance"] == "Small figure, huge dark sky."
    # "Open" for one batch clears the saved setting for that batch only.
    opened = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": did, "start": "surprise", "controls": {"maturity": None}},
    ).json()  # fmt: skip
    assert opened["config"]["art_direction"]["controls"]["maturity"] is None
    assert opened["config"]["art_direction"]["controls"]["detail"] == "intricate"
    assert ad["type_layout"] == "behind"
    learned = {x["tag"]: x for x in c["learned"]}
    assert set(learned) == {"too_literal", "more_mature"}
    assert learned["too_literal"]["scopes"] == ["direction"]
    # The same feedback is listed, and reset, by direction.
    prefs = client.get("/api/creative/preferences", params={"direction_id": did}).json()
    assert [x["tag"] for x in prefs["items"]] == ["too_literal"]
    assert prefs["items"][0]["direction_name"] == "Anime Gym Streetwear"
    r = client.post("/api/creative/preferences/reset",
                    json={"actor": "Stephan", "scope": "direction", "direction_id": did},
                    headers=H)  # fmt: skip
    assert r.json() == {"removed": 1}
    # Front emblem: pairs with the back artwork, no words on the emblem.
    e = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": did, "start": "front_emblem", "artwork_id": str(art)},
    ).json()
    assert "small front chest emblems" in e["summary"]
    assert e["config"]["art_direction"]["placement"] == "front_emblem"
    assert e["config"]["art_direction"]["pair_with"] == str(art)
    # Its results carry the back piece's slogan, so a paired try-on keeps that headline.
    body = {"actor": "Stephan", "config": e["config"], "start": False}
    r = client.post("/api/generation/runs", json=body, headers=H)
    assert r.status_code == 200, r.text
    run = r.json()["run"]["id"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO creative_concept (business_id, run_id, batch_key, ref, output_type,
                   intent, quality_mode, title, strategy, concept, fingerprint, version,
                   artwork_id)
               VALUES (%s, %s, 'b', 0, 'apparel', 'apparel', 'balanced', 't', 'narrative', %s,
                       '{}', 'v', %s)""",
            (setup_db, run, Jsonb({"slogan": {"text": "IRON VIGIL"}}), art),
        )
    res = client.get(f"/api/creative-directions/runs/{run}/results").json()
    assert (res["pair_slogan"], res["pair_slogan_chosen"]) == ("IRON VIGIL", False)


_INPUT = {
    "name", "art_styles", "slogan_tone", "garments", "placement", "lettering", "palette",
    "reference_artwork_ids", "reference_notes", "avoid", "avoid_areas", "include_areas",
    "equipment_preset_id", "notes", "variety", "quantity", "controls", "interpretations",
    "audience", "subject_matter", "meaning", "avoid_look", "reference_traits",
    "reference_guidance", "type_layout",
}  # fmt: skip


def test_apply_starter_updates_the_look_and_keeps_the_rest(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    """An older Anime Gym Streetwear direction gets the mature look; its name, garments,
    references and areas stay, and the audit keeps the values it had."""
    old: dict[str, Any] = {
        **{k: v for k, v in _save(client, name="Old gym").items() if k in _INPUT},
        "actor": "Stephan", "art_styles": ["bold anime cel shading"], "controls": {},
        "avoid_look": [], "type_layout": "above", "notes": "keep my note",
    }  # fmt: skip
    did = client.get("/api/creative-directions").json()[0]["id"]
    assert client.put(f"/api/creative-directions/{did}", json=old, headers=H).status_code == 200
    r = client.post(
        f"/api/creative-directions/{did}/apply-starter",
        json={"actor": "Stephan", "starter": "anime_gym_streetwear"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["name"] == "Old gym"
    assert v["art_styles"][0].startswith("mature seinen")
    assert v["controls"]["maturity"] == "mature"
    assert "chibi characters" in v["avoid_look"]
    assert v["type_layout"] == "behind"
    assert v["garments"] == ["oversized_tee", "hoodie"]
    assert v["notes"].startswith("keep my note\n")
    with psycopg.connect(db_url, autocommit=True) as conn:
        audit = conn.execute(
            "SELECT details FROM audit_log WHERE action = 'direction.apply_starter'"
        ).fetchone()
        assert audit is not None
        assert audit[0]["before"]["art_styles"] == ["bold anime cel shading"]


def test_older_directions_get_trait_entries_for_their_artwork_references(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    """Directions saved before ADR 0033 have reference artwork but no traits: each reference
    shows up ready for "what I like" picks, and saving keeps the entry."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Old moodboard")
        row = conn.execute(
            """INSERT INTO creative_direction (business_id, name, reference_artwork_ids,
                   created_by, updated_by)
               VALUES (%s, 'Before traits', %s, 'Stephan', 'Stephan') RETURNING id""",
            (setup_db, Jsonb([str(art)])),
        ).fetchone()
        assert row is not None
    v = client.get(f"/api/creative-directions/{row[0]}").json()
    assert [(t["kind"], t["id"], t["aspects"], t["title"]) for t in v["reference_traits"]] == [
        ("artwork", str(art), [], "Old moodboard")
    ]
    # An older client that sends no traits still saves one for the artwork reference.
    body = {**{k: x for k, x in v.items() if k in _INPUT}, "actor": "Stephan",
            "reference_traits": []}  # fmt: skip
    assert client.put(f"/api/creative-directions/{row[0]}", json=body, headers=H).status_code == 200
    with psycopg.connect(db_url, autocommit=True) as conn:
        stored = conn.execute(
            "SELECT reference_traits FROM creative_direction WHERE id = %s", (row[0],)
        ).fetchone()
    assert stored is not None
    assert [t["id"] for t in stored[0]] == [str(art)]
