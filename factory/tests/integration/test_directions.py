"""Saved creative directions, results with quick actions, independent slogans and quick
feedback (ADR 0031)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _starter(api: TestClient) -> dict[str, Any]:
    api.headers.update(H)  # every write, compose included, comes from the app
    s = api.get("/api/creative-directions-starters").json()
    assert s[0]["name"] == "Anime Gym Streetwear"
    return dict(s[0]["direction"])


def _save(api: TestClient, **over: Any) -> dict[str, Any]:
    body = {**_starter(api), "actor": "Stephan", **over}
    r = api.post("/api/creative-directions", json=body, headers=H)
    assert r.status_code == 200, r.text
    return dict(r.json())


def _project(conn: psycopg.Connection, biz: UUID, name: str = "Gym drop") -> UUID:
    row = conn.execute(
        """INSERT INTO collection (business_id, name, concept, created_by, kind)
           VALUES (%s, %s, 'p', 'Stephan', 'project') RETURNING id""",
        (biz, name),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def test_save_and_reuse_a_direction(client: TestClient, setup_db: UUID, db_url: str) -> None:  # noqa: F811
    starter = _starter(client)
    assert starter["garments"] == ["oversized_tee", "hoodie"]
    assert starter["placement"] == "front_emblem_back_print"
    assert "original_anime" in starter["include_areas"]
    assert starter["avoid_areas"] == ["anime_fan_art"]
    d = _save(client)
    assert d["name"] == "Anime Gym Streetwear"
    assert "small front emblem and a bold back print" in d["summary"]
    assert "serious lifting language" in d["summary"]
    assert "Look: Symbolic" in d["summary"]
    assert d["controls"]["maturity"] == "mature"
    assert d["type_layout"] == "behind"
    assert "chibi characters" in d["avoid_look"]
    # The same name twice is refused; the list holds it once.
    assert client.post("/api/creative-directions", json={**starter, "actor": "Dani"},
                       headers=H).status_code == 409  # fmt: skip
    assert [x["name"] for x in client.get("/api/creative-directions").json()] == [d["name"]]
    # Unknown areas and outsiders are refused.
    bad = {**starter, "actor": "Stephan", "name": "Other", "include_areas": ["nope"]}
    assert client.post("/api/creative-directions", json=bad, headers=H).status_code == 422
    assert client.post("/api/creative-directions", json={**starter, "actor": "Mallory",
                       "name": "Xyz"}, headers=H).status_code == 403  # fmt: skip

    # Surprise me: four interpretations by default, inside the direction.
    c = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "start": "surprise"}).json()  # fmt: skip
    assert "Make 4 clearly different interpretations" in c["summary"]
    assert "surprise me" in c["summary"]
    assert "free of lettering" in c["summary"]
    cfg = c["config"]
    assert cfg["output_types"] == ["apparel"]
    assert cfg["quantity"] == 4
    assert cfg["direction"] == c["summary"]
    assert cfg["direction_id"] == d["id"]
    assert {(a["area"], a["state"]) for a in cfg["areas"]} >= {
        ("original_anime", "include"), ("anime_fan_art", "exclude")
    }  # fmt: skip
    assert cfg["exploration"] == "hybrid"
    # I have an idea, explore further, six of them.
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d["id"], "start": "idea", "idea": "a samurai deadlift at dawn",
              "variety": "explore", "quantity": 6},
    ).json()  # fmt: skip
    assert "Idea: a samurai deadlift at dawn" in c["summary"]
    assert "Explore further" in c["summary"]
    assert c["config"]["quantity"] == 6
    assert c["config"]["creative_freedom"] == 5
    # Stay close lowers freedom.
    c = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "variety": "close"}).json()  # fmt: skip
    assert c["config"]["creative_freedom"] == 2
    # Use these references: needs some.
    r = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "start": "references"})  # fmt: skip
    assert r.status_code == 422
    with psycopg.connect(db_url, autocommit=True) as conn:
        ref = _artwork(conn, setup_db, "Chalk ghost")
    c = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "start": "references",
                          "reference_ids": [str(ref)]}).json()  # fmt: skip
    assert "Chalk ghost" in c["summary"]
    assert c["config"]["similar_to"] == [{"kind": "artwork", "id": str(ref)}]
    assert c["config"]["exploration"] == "similarity"

    # Editing keeps the id; archiving hides it from the list.
    upd = {**starter, "actor": "Dani", "name": "Anime Gym Streetwear", "quantity": 6}
    r = client.put(f"/api/creative-directions/{d['id']}", json=upd, headers=H)
    assert r.status_code == 200
    assert r.json()["quantity"] == 6
    client.post(f"/api/creative-directions/{d['id']}/archive",
                json={"actor": "Stephan"}, headers=H)  # fmt: skip
    assert client.get("/api/creative-directions").json() == []
    assert len(client.get("/api/creative-directions", params={"archived": True}).json()) == 1


def test_results_actions_slogans_and_project(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    d = _save(client)
    with psycopg.connect(db_url, autocommit=True) as conn:
        proj = _project(conn, setup_db)
    c = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "project_id": str(proj)}).json()  # fmt: skip
    assert c["config"]["project_id"] == str(proj)
    assert c["config"]["exploration"] == "project"
    # An edited summary is what the run is told.
    cfg = {**c["config"], "direction": c["summary"] + "\nMake one of them about leg day."}
    body = {"actor": "Stephan", "config": cfg, "start": False}
    r = client.post("/api/generation/runs", json=body, headers=H)
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["config"]["direction"].endswith("leg day.")
    assert run["config"]["direction_id"] == d["id"]
    # The project now works in this direction.
    pc = client.get(f"/api/projects/{proj}/creative").json()
    assert pc["direction"]["name"] == "Anime Gym Streetwear"
    assert pc["last_run_id"] == run["id"]

    # Pretend the run made two pieces; the first concept wrote a slogan kept out of the art.
    with psycopg.connect(db_url, autocommit=True) as conn:
        a1 = _artwork(conn, setup_db, "Dawn deadlift ronin")
        a2 = _artwork(conn, setup_db, "Chalk cloud spirit")
        conn.execute(
            """INSERT INTO creative_concept (business_id, run_id, batch_key, ref, output_type,
                   intent, quality_mode, title, strategy, concept, fingerprint, version,
                   artwork_id)
               VALUES (%s, %s, 'b', 0, 'apparel', 'apparel', 'balanced', 't', 'narrative', %s,
                       '{}', 'v', %s)""",
            (setup_db, run["id"], Jsonb({"slogan": {"text": "BAR BEFORE SUNRISE"}}), a1),
        )
        for a in (a1, a2):
            conn.execute(
                """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id,
                       novelty) VALUES (%s, %s, 'apparel', %s, 'new_concept')""",
                (run["id"], setup_db, a),
            )
    res = client.get(f"/api/creative-directions/runs/{run['id']}/results",
                     params={"actor": "Stephan"}).json()  # fmt: skip
    assert res["direction_id"] == d["id"]
    assert res["project_id"] == str(proj)
    cards = {x["title"]: x for x in res["results"]}
    assert cards["Dawn deadlift ronin"]["slogan"] == "BAR BEFORE SUNRISE"
    assert cards["Dawn deadlift ronin"]["slogan_chosen"] is False
    assert cards["Chalk cloud spirit"]["slogan"] == ""

    # Keep artwork, try new slogans: a person's own line, chosen for the project.
    r = client.post(f"/api/artwork/{a1}/slogans",
                    json={"actor": "Stephan", "text": "  NO  SPOTTER NEEDED ",
                          "project_id": str(proj)}, headers=H)  # fmt: skip
    assert r.status_code == 200, r.text
    sl = r.json()
    assert sl["chosen"] == "NO SPOTTER NEEDED"
    assert [s["source"] for s in sl["slogans"]] == ["concept", "person"]
    concept_id = sl["slogans"][0]["id"]
    r = client.post(f"/api/artwork/{a1}/slogans/{concept_id}/choose",
                    json={"actor": "Stephan", "project_id": str(proj)}, headers=H)  # fmt: skip
    assert r.json()["chosen"] == "BAR BEFORE SUNRISE"
    assert sum(s["chosen"] for s in r.json()["slogans"]) == 1
    # Keep slogan, explore artwork: the chosen slogan carries into the brief.
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d["id"], "start": "keep_slogan", "artwork_id": str(a1),
              "project_id": str(proj)},
    ).json()  # fmt: skip
    assert 'Keep this slogan exactly: "BAR BEFORE SUNRISE"' in c["summary"]
    assert "free of lettering (typography_role none)" in c["summary"]
    assert c["config"]["source"] == {"kind": "artwork", "id": str(a1)}
    r = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "start": "keep_slogan",
                          "artwork_id": str(a2)})  # fmt: skip
    assert r.status_code == 422  # no slogan yet
    # Build a collection around it.
    c = client.post("/api/creative-directions/compose",
                    json={"direction_id": d["id"], "start": "collection",
                          "artwork_id": str(a1)}).json()  # fmt: skip
    assert c["config"]["output_types"] == ["collections"]
    assert "coordinated collection" in c["summary"]
    # Combine selected elements of two results.
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d["id"], "start": "combine",
              "combine": [{"artwork_id": str(a1), "elements": ["subject"]},
                          {"artwork_id": str(a2), "elements": ["palette", "style"]}]},
    ).json()  # fmt: skip
    assert "the subject or character of “Dawn deadlift ronin”" in c["summary"]
    assert c["config"]["novelty"] == "combination"
    assert len(c["config"]["similar_to"]) == 2

    # Write slogans starts a job (refused for an unknown project).
    r = client.post(f"/api/artwork/{a1}/slogans/write",
                    json={"actor": "Stephan", "project_id": "00000000-0000-0000-0000-000000000000"},
                    headers=H)  # fmt: skip
    assert r.status_code == 404

    # The project keeps the direction and the selection.
    pc = client.get(f"/api/projects/{proj}/creative").json()
    assert [(s["artwork_title"], s["text"]) for s in pc["slogans"]] == [
        ("Dawn deadlift ronin", "BAR BEFORE SUNRISE")
    ]
    res = client.get(f"/api/creative-directions/runs/{run['id']}/results").json()
    assert {x["title"]: x["slogan_chosen"] for x in res["results"]}["Dawn deadlift ronin"]


def test_quick_feedback_scopes_and_reset(client: TestClient, setup_db: UUID, db_url: str) -> None:  # noqa: F811
    with psycopg.connect(db_url, autocommit=True) as conn:
        a = _artwork(conn, setup_db, "Busy barbell", style="maximal collage")
        b = _artwork(conn, setup_db, "Clean emblem", style="flat emblem")
        proj = _project(conn, setup_db)
    url = f"/api/artwork/{a}/reactions"
    r = client.post(url, json={"actor": "Stephan", "tag": "too_cluttered"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == {"too_cluttered": "future"}
    client.post(url, json={"actor": "Stephan", "tag": "wrong_style", "scope": "design"},
                headers=H)  # fmt: skip
    assert (
        client.post(
            url, json={"actor": "Stephan", "tag": "favorite", "scope": "project"}, headers=H
        ).status_code
        == 422
    )  # project scope needs a project
    client.post(f"/api/artwork/{b}/reactions",
                json={"actor": "Stephan", "tag": "would_wear", "scope": "project",
                      "project_id": str(proj)}, headers=H)  # fmt: skip
    # Only future-batch feedback steers the person's Creative DNA.
    p = client.get("/api/creative/taste", params={"actor": "Stephan"}).json()
    assert p["signals"] == 1
    assert "composition" in p["aspects"]
    assert "style" not in p["aspects"]
    # Project feedback steers that project only.
    pp = client.get("/api/creative/taste", params={"project_id": str(proj)}).json()
    assert "product_suitability" in pp["aspects"]
    # Design feedback is used when refining that design.
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": _save(client)["id"], "start": "collection", "artwork_id": str(a)},
    ).json()
    assert "too busy; wrong style" in c["summary"]
    # Review, remove one, reset a scope.
    prefs = client.get("/api/creative/preferences", params={"actor": "Stephan"}).json()["items"]
    assert {(x["tag"], x["scope"]) for x in prefs} == {
        ("too_cluttered", "future"), ("wrong_style", "design"), ("would_wear", "project")
    }  # fmt: skip
    one = next(x["id"] for x in prefs if x["tag"] == "wrong_style")
    r = client.post("/api/creative/preferences/reset", json={"actor": "Stephan", "ids": [one]},
                    headers=H)  # fmt: skip
    assert r.json()["removed"] == 1
    r = client.post("/api/creative/preferences/reset",
                    json={"actor": "Stephan", "scope": "future"}, headers=H)  # fmt: skip
    assert r.json()["removed"] == 1
    assert client.get("/api/creative/taste", params={"actor": "Stephan"}).json()["signals"] == 0
    # Dani can't reset Stephan's, and toggling off removes a tag.
    r = client.post("/api/creative/preferences/reset", json={"actor": "Dani", "scope": "all"},
                    headers=H)  # fmt: skip
    assert r.json()["removed"] == 0
    r = client.post(
        f"/api/artwork/{b}/reactions",
        json={"actor": "Stephan", "tag": "would_wear", "on": False},
        headers=H,
    )
    assert r.json()["tags"] == {}
    # The older per-aspect buttons are unaffected by tags.
    r = client.post(
        f"/api/artwork/{a}/taste",
        json={"actor": "Stephan", "aspect": "style", "verdict": "like"},
        headers=H,
    )
    assert [m["aspect"] for m in r.json()["marks"]] == ["style"]


def test_choices_and_feedback_stay_with_their_project(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        a = _artwork(conn, setup_db, "Twin projects ronin")
        p1 = _project(conn, setup_db, "Drop one")
        p2 = _project(conn, setup_db, "Drop two")
    url = f"/api/artwork/{a}/slogans"
    one = client.post(url, json={"actor": "Stephan", "text": "LIFT LOUD", "project_id": str(p1)},
                      headers=H).json()  # fmt: skip
    sid = one["slogans"][0]["id"]
    # The same line chosen in a second project, then another line there: the first project's
    # choice is untouched.
    client.post(f"{url}/{sid}/choose", json={"actor": "Stephan", "project_id": str(p2)},
                headers=H)  # fmt: skip
    client.post(url, json={"actor": "Stephan", "text": "QUIET REPS", "project_id": str(p2)},
                headers=H)  # fmt: skip
    assert client.get(url, params={"project_id": str(p1)}).json()["chosen"] == "LIFT LOUD"
    assert client.get(url, params={"project_id": str(p2)}).json()["chosen"] == "QUIET REPS"
    assert [s["text"] for s in client.get(f"/api/projects/{p1}/creative").json()["slogans"]] == [
        "LIFT LOUD"
    ]
    # Weak slogan records the line on screen for that project.
    client.post(f"/api/artwork/{a}/reactions",
                json={"actor": "Stephan", "tag": "weak_slogan", "scope": "project",
                      "project_id": str(p2)}, headers=H)  # fmt: skip
    prefs = client.get("/api/creative/preferences", params={"actor": "Stephan"}).json()["items"]
    assert [x["value"] for x in prefs if x["tag"] == "weak_slogan"] == ["QUIET REPS"]
    # Project-only feedback does not shape refinements in another project.
    d = _save(client, name="Twin check")["id"]
    body = {"direction_id": d, "start": "collection", "artwork_id": str(a)}
    c2 = client.post("/api/creative-directions/compose", json={**body, "project_id": str(p2)})
    c1 = client.post("/api/creative-directions/compose", json={**body, "project_id": str(p1)})
    assert "weak slogan" in c2.json()["summary"]
    assert "weak slogan" not in c1.json()["summary"]
    # A reaction in one project is not shown, replaced or removed from another.
    rx = f"/api/artwork/{a}/reactions"
    r = client.post(rx, json={"actor": "Stephan", "tag": "favorite", "scope": "project",
                              "project_id": str(p1)}, headers=H)  # fmt: skip
    assert r.json()["tags"] == {"favorite": "project"}
    r = client.post(rx, json={"actor": "Stephan", "tag": "favorite", "on": False,
                              "scope": "project", "project_id": str(p2)}, headers=H)  # fmt: skip
    assert r.json()["tags"] == {"weak_slogan": "project"}  # project two's own, nothing of one
    tags = client.post(rx, json={"actor": "Stephan", "tag": "too_generic",
                                 "project_id": str(p1)}, headers=H).json()["tags"]  # fmt: skip
    assert tags == {"favorite": "project", "too_generic": "future"}
    # Combining a picked slogan uses the line chosen for it in that project.
    with psycopg.connect(db_url, autocommit=True) as conn:
        b = _artwork(conn, setup_db, "Second piece")
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d, "start": "combine", "project_id": str(p2),
              "combine": [{"artwork_id": str(a), "elements": ["slogan"]},
                          {"artwork_id": str(b), "elements": ["style"]}]},
    ).json()  # fmt: skip
    assert 'the slogan "QUIET REPS" of “Twin projects ronin”' in c["summary"]


def test_long_briefs_keep_the_word_rules(client: TestClient) -> None:  # noqa: F811
    d = _save(client, name="Wordy one", lettering="none",
              art_styles=[f"style number {i} " + "x" * 45 for i in range(8)],
              notes="n" * 600, reference_notes="r" * 600)["id"]  # fmt: skip
    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d, "start": "idea", "idea": "y" * 800},
    ).json()
    assert len(c["summary"]) <= 1500
    assert "Words: none. Pure illustration" in c["summary"]
    assert "Avoid:" in c["summary"]


def test_write_slogans_keeps_the_artwork(db_url: str, fake_cli) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """Keep artwork, try new slogans: one text call; the artwork row is untouched."""
    from tests.integration.test_cli_images import _cli

    assert _cli(db_url, fake_cli, "setup").returncode == 0
    assert _cli(db_url, fake_cli, "authorize-subscription", "--by", "Stephan").returncode == 0
    with psycopg.connect(db_url, autocommit=True) as conn:
        biz = UUID(conn.execute(
            "SELECT value FROM setting WHERE key = 'slice.business_id'").fetchone()[0])  # type: ignore[index]  # fmt: skip
        art = _artwork(conn, biz, "Dawn deadlift ronin")
        before = conn.execute("SELECT row_to_json(a)::text FROM artwork a WHERE id = %s",
                              (art,)).fetchone()  # fmt: skip
    out = _cli(db_url, fake_cli, "write-slogans", "--by", "Stephan", "--count", "4",
               "--note", "more humour", "--", str(art))  # fmt: skip
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Wrote 4 new slogans." in out.stdout
    # The same lines again are not stored twice.
    out = _cli(db_url, fake_cli, "write-slogans", "--by", "Stephan", "--count", "2", str(art))
    assert "Wrote 0 new slogans." in out.stdout
    with psycopg.connect(db_url, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT text, source, created_by FROM design_slogan WHERE artwork_id = %s", (art,)
        ).fetchall()
        assert len(rows) == 4
        assert {r[1] for r in rows} == {"written"}
        after = conn.execute("SELECT row_to_json(a)::text FROM artwork a WHERE id = %s",
                             (art,)).fetchone()  # fmt: skip
        assert before == after
        prompt = conn.execute(
            "SELECT count(*) FROM external_operation WHERE workflow = 'slogan_writing'"
        ).fetchone()
        assert prompt is not None
        assert prompt[0] == 2


def test_follow_ups_keep_references_and_combined_slogans_by_pick() -> None:
    from idea_factory.knowledge import directions as dirs

    d = dirs.Direction(id=None, name="Gym", garments=["tee"])
    refs = ["11111111-1111-4111-8111-111111111111"]
    keep = dirs.Brief(start="keep_slogan", reference_ids=refs, slogan="LIFT")
    cfg = dirs.config(d, keep, "x", project_id=None, equipment=None, source_id="a1")
    assert cfg["similar_to"] == [{"kind": "artwork", "id": refs[0]}]
    assert cfg["source"] == {"kind": "artwork", "id": "a1"}
    assert cfg["exploration"] != "similarity"  # a follow-up, not a reference run
    surprise = dirs.config(d, dirs.Brief(), "x", project_id=None, equipment=None)
    assert "similar_to" not in surprise
    # Two picks with the same title keep their own slogans.
    both = dirs.Brief(
        start="combine",
        reference_ids=refs + refs,
        combine=[("Ronin", ["slogan"]), ("Ronin", ["slogan"])],
        combine_slogans=["FIRST REP", "LAST REP"],
    )
    text = dirs.summary(d, both)
    assert 'the slogan "FIRST REP"' in text
    assert 'the slogan "LAST REP"' in text


def test_removing_an_equipment_preset_keeps_the_direction(client: TestClient) -> None:  # noqa: F811
    sel = {"strategy": "combined", "picks": [{"kind": "type", "ref": "dtf_printer"}]}
    body = {"actor": "Stephan", "name": "Preset to remove", "selection": sel}
    r = client.post("/api/equipment/presets", headers=H, json=body)
    assert r.status_code == 200, r.text
    pid = next(p["id"] for p in r.json()["presets"] if p["name"] == "Preset to remove")
    d = _save(client, name="On a preset", equipment_preset_id=pid)
    assert d["equipment_preset_id"] == pid
    r = client.post(f"/api/equipment/presets/{pid}/remove", json={"actor": "Stephan"}, headers=H)
    assert r.status_code == 200, r.text
    again = next(x for x in client.get("/api/creative-directions").json() if x["id"] == d["id"])
    assert again["equipment_preset_id"] is None


def test_original_anime_is_not_held_as_fan_art(setup_db: UUID, db_url: str) -> None:  # noqa: F811
    """The starter wants original anime art and excludes anime fan art: the checks must
    hold franchise copies, never the style the direction asks for."""
    from idea_factory.generation import constraints as cs
    from idea_factory.knowledge import taxonomy as taxo

    with psycopg.connect(db_url, autocommit=True) as c:
        taxo.ensure_seed(c, setup_db)
        tax = taxo.load(c, setup_db)
    eff = cs.resolve(
        tax,
        [
            cs.Rule("global", "exclude", area="anime_fan_art", strength="strict"),
            cs.Rule("global", "include", area="original_anime"),
        ],
    )
    items = [{"ref": 0, "title": "x", "text": "x"}]
    for prompt in (cs.build_eval_prompt(tax, eff, items), cs.visual_check_prompt(tax, eff)):
        assert "existing franchise owned by others" in prompt
        assert "not fan art" in prompt
        assert "Wanted: Original anime (original_anime)" in prompt
        assert "only because it shares its look or style" in prompt
