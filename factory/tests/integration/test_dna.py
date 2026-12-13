"""Artwork DNA endpoints (ADR 0035): observed vs edited DNA, revisions, blending, compare,
search, project/brand DNA, Generate Using Artwork DNA, saved styles, preferences."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from idea_factory.api import jobs
from idea_factory.api.models import JobRequest
from idea_factory.generation.creative import dna
from idea_factory.knowledge import dna_store as ds
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork
from tests.unit.test_dna import ANSWER

pytestmark = pytest.mark.integration

INK = {
    "summary": "Soft watercolour landscape.",
    "distributions": {
        "influences": {"Impressionism": 60, "Japanese woodblock": 40},
        "textures": {"Watercolour wash": 70, "Paper grain": 30},
        "mediums": {"Watercolour": 100},
    },
    "intensities": {"contrast": 20, "realism": 55, "complexity": 30},
}


def _observe(conn: psycopg.Connection, biz: UUID, art: UUID, answer: dict[str, Any]) -> UUID:
    prof = dna.read_analysis(answer)
    assert prof is not None
    return ds.insert_dna(
        conn,
        biz,
        artwork_id=art,
        asset_id=None,
        profile=prof,
        measured={"contrast": 0.8},
        brief_text="a mature ink figure",
        backend="codex_cli",
        model=None,
        by="Stephan",
    )


@pytest.fixture
def two(setup_db: UUID, db_url: str) -> tuple[UUID, UUID]:  # noqa: F811 - fixture
    with psycopg.connect(db_url, autocommit=True) as conn:
        a = _artwork(conn, setup_db, "Iron Saint", style="ink")
        b = _artwork(conn, setup_db, "Quiet Pond", style="watercolour")
        _observe(conn, setup_db, a, ANSWER)
        _observe(conn, setup_db, b, INK)
    return a, b


def test_observed_edit_revisions_and_reset(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
) -> None:
    a, _ = two
    v = client.get(f"/api/dna/artwork/{a}").json()
    assert v["observed"]["backend"] == "codex_cli"
    assert v["edited"] is None
    assert v["effective_source"] == "observed"
    prof = v["effective"]
    # Lock manga at 60: the rest is spread over what is left and still sums to 100.
    inf = prof["distributions"]["influences"]
    inf[0]["share"] = 60
    inf[0]["locked"] = True
    r = client.post(
        f"/api/dna/artwork/{a}/edit",
        json={"actor": "Mallory", "profile": prof},
        headers=H,
    )
    assert r.status_code == 403
    r = client.post(
        f"/api/dna/artwork/{a}/edit",
        json={"actor": "Stephan", "profile": prof, "note": "more manga"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    e = r.json()
    shares = [i["share"] for i in e["edited"]["profile"]["distributions"]["influences"]]
    assert shares[0] == 60
    assert sum(shares) == 100
    assert e["effective_source"] == "edited"
    # The analysed DNA is kept unchanged beside the edit.
    assert e["observed"]["profile"]["distributions"]["influences"][0]["share"] == 40
    rev = e["edited"]["revision"]
    # A second editor that opened before the first adjustment cannot overwrite it.
    late = client.post(
        f"/api/dna/artwork/{a}/edit",
        json={"actor": "Dani", "profile": prof, "expected_revision": None},
        headers=H,
    )
    assert late.status_code == 409
    # A stale revision is refused rather than overwriting someone else's edit.
    stale = client.post(
        f"/api/dna/artwork/{a}/edit",
        json={"actor": "Dani", "profile": prof, "expected_revision": rev - 1},
        headers=H,
    )
    assert stale.status_code == 409
    r = client.post(f"/api/dna/artwork/{a}/reset", json={"actor": "Stephan"}, headers=H)
    assert r.status_code == 200, r.text
    back = r.json()
    assert back["effective"]["distributions"]["influences"][0]["share"] == 40
    assert len(back["revisions"]) >= 2  # history is kept, reset is a new revision


def test_normalize_and_randomize_keep_locks(client: TestClient) -> None:  # noqa: F811
    prof = dna.read_analysis(ANSWER)
    assert prof is not None
    prof["distributions"]["textures"][0]["locked"] = True
    keep = prof["distributions"]["textures"][0]["share"]
    r = client.post(
        "/api/dna/randomize", json={"profile": prof, "category": "textures", "seed": 3}, headers=H
    )
    assert r.status_code == 200, r.text
    t = r.json()["distributions"]["textures"]
    assert t[0]["share"] == keep
    assert sum(i["share"] for i in t) == 100


def test_blend_compare_and_search(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
) -> None:
    a, b = two
    body = {
        "sources": [
            {"artwork_id": str(a), "weight": 70},
            {"artwork_id": str(b), "weight": 30, "only": ["textures"]},
        ]
    }
    p = client.post("/api/dna/blend/preview", json=body, headers=H).json()
    names = [i["label"] for i in p["profile"]["distributions"]["textures"]]
    assert "Watercolour wash" in names  # picked from the second piece
    assert "Impressionism" not in [
        i["label"] for i in p["profile"]["distributions"]["influences"]
    ]  # influences came only from the first
    r = client.post(
        "/api/dna/blend", json={**body, "actor": "Stephan", "name": "Ink + wash"}, headers=H
    )
    assert r.status_code == 200, r.text
    assert r.json()["profile"]["kind"] == "blend"
    c = client.post(
        "/api/dna/compare",
        json={"items": [{"artwork_id": str(a)}, {"artwork_id": str(b)}]},
        headers=H,
    ).json()
    assert c["similarity"][0]["overall"] < 0.5
    s = client.post(
        "/api/dna/search",
        json={
            "terms": [
                {"intensity": "contrast", "min": 70},
                {"category": "textures", "label": "distressed"},
            ]
        },
        headers=H,
    ).json()
    assert [str(h["artwork_id"]) for h in s["hits"]] == [str(a)]
    assert s["hits"][0]["image"]
    listed = client.get("/api/dna/analysed").json()
    assert {x["artwork_id"] for x in listed} == {str(a), str(b)}
    assert [
        x["title"] for x in client.get("/api/dna/analysed", params={"q": "watercolour"}).json()
    ] == ["Quiet Pond"]


def test_project_brand_dna_and_apply(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a, b = two
    with psycopg.connect(db_url, autocommit=True) as conn:
        proj = conn.execute(
            """INSERT INTO collection (business_id, name, concept, created_by, kind)
               VALUES (%s, 'Ink set', 'p', 'Stephan', 'project') RETURNING id""",
            (setup_db,),
        ).fetchone()[0]  # type: ignore[index]
        for art in (a, b):
            conn.execute(
                "INSERT INTO collection_member (collection_id, business_id, artwork_id) "
                "VALUES (%s, %s, %s)",
                (proj, setup_db, art),
            )
        ws = conn.execute(
            "SELECT workspace_id FROM business WHERE id = %s", (setup_db,)
        ).fetchone()[0]  # type: ignore[index]
        brand = conn.execute(
            """INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage)
               VALUES (%s, %s, 'Lamplight', 'concept') RETURNING id""",
            (ws, setup_db),
        ).fetchone()[0]  # type: ignore[index]
        # A declined suggestion does not shape the project's DNA.
        third = _artwork(conn, setup_db, "Declined", style="ink")
        _observe(conn, setup_db, third, ANSWER)
        conn.execute(
            "INSERT INTO collection_member (collection_id, business_id, artwork_id, state) "
            "VALUES (%s, %s, %s, 'declined')",
            (proj, setup_db, third),
        )
    g = client.get(f"/api/dna/project/{proj}").json()
    assert g["report"]["pieces"] == 2
    assert g["working"] is None
    r = client.post(
        f"/api/dna/project/{proj}/build", json={"actor": "Stephan", "signature": True}, headers=H
    )
    assert r.status_code == 200, r.text
    built = r.json()
    assert built["signature"]["signature"] is True
    assert built["signature"]["kind"] == "project"
    # Apply one artwork's DNA as the brand's signature; it persists across requests.
    r = client.post(
        "/api/dna/apply",
        json={"actor": "Stephan", "source": {"artwork_id": str(a)}, "brand_id": str(brand)},
        headers=H,
    )
    assert r.status_code == 200, r.text
    again = client.get(f"/api/dna/brand/{brand}").json()
    assert again["signature"]["brand_id"] == str(brand)


def test_generate_records_request_and_compares_later(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a, _ = two
    bad = client.post(
        "/api/dna/generate",
        json={"actor": "Stephan", "source": {"artwork_id": str(a)}, "keep": ["subject"]},
        headers=H,
    )
    assert bad.status_code == 422  # the subject can only be changed, never kept
    r = client.post(
        "/api/dna/generate",
        json={
            "actor": "Stephan",
            "source": {"artwork_id": str(a)},
            "keep": ["style", "texture", "contrast"],
            "change": ["subject", "composition", "palette"],
            "fidelity": "close",
            "subject": "a lighthouse keeper",
            "quantity": 1,
            "start": False,
        },
        headers=H,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert "Keep" in out["guidance"]
    assert "never reproduce" in out["guidance"]
    gid, run_id = out["generation_id"], out["run"]["id"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        cfg = conn.execute("SELECT config FROM generation_run WHERE id = %s", (run_id,)).fetchone()[
            0
        ]  # type: ignore[index]
        assert cfg["art_direction"]["style_dna"] == out["guidance"]
        # A named subject is drawn as asked, not reinterpreted away.
        assert cfg["art_direction"]["subject"] == "a lighthouse keeper"
        assert cfg["art_direction"]["interpretations"][0] == "literal"
        assert "Subject (chosen by the person, fixed)" in out["guidance"]
        gen = ds.generation_for_run(conn, setup_db, UUID(run_id))
        assert gen is not None
        assert str(gen["id"]) == gid
        # A result piece: lineage shows it before (and without) any analysis.
        made = _artwork(conn, setup_db, "Keeper", style="ink")
        conn.execute(
            """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id,
                   novelty) VALUES (%s, %s, 'artwork', %s, 'new_concept')""",
            (run_id, setup_db, made),
        )
    lin = client.get(f"/api/dna/artwork/{made}").json()["lineage"]
    assert [f["generation_id"] for f in lin["made_from"]] == [gid]
    assert lin["made_from"][0]["comparison"] is None
    src_lin = client.get(f"/api/dna/artwork/{a}").json()["lineage"]
    assert src_lin["used_for"][0]["artworks"][0]["title"] == "Keeper"
    with psycopg.connect(db_url, autocommit=True) as conn:
        # Analysed: requested vs observed is stored, never called proof.
        obs = _observe(conn, setup_db, made, INK)
        observed = ds.get_dna(conn, setup_db, obs)
        assert observed is not None
        cmp = dna.requested_vs_observed(gen["requested"], observed["profile"], gen["keep"])
        ds.record_result(conn, setup_db, UUID(gid), made, observed_dna_id=obs, comparison=cmp)
    g = client.get(f"/api/dna/generations/{gid}").json()
    assert g["fidelity"] == "close"
    assert g["results"][0]["comparison"]["note"]
    assert "not proof" in g["results"][0]["comparison"]["note"]


def test_save_as_style_lands_in_shared_library(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    db_url: str,
) -> None:
    a, _ = two
    r = client.post(
        "/api/dna/save-style",
        json={"actor": "Stephan", "source": {"artwork_id": str(a)}, "name": "Iron ink"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["picks"] >= 1
    with psycopg.connect(db_url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT origin, dna_profile_id, name FROM style_preset WHERE id = %s",
            (s["preset_id"],),
        ).fetchone()
    assert row is not None
    assert row[0] == "dna"
    assert str(row[1]) == s["dna_profile_id"]
    # The full DNA stays reachable from the style.
    p = client.get(f"/api/dna/profiles/{s['dna_profile_id']}").json()
    assert p["profile"]["kind"] == "style"


def test_preferences_never_applied(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a, _ = two
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO artwork_feedback (business_id, artwork_id, actor, rating)
               VALUES (%s, %s, 'Stephan', 5)""",
            (setup_db, a),
        )
    # Liked and also adjusted by the same person: still one piece.
    prof = client.get(f"/api/dna/artwork/{a}").json()["effective"]
    r = client.post(
        f"/api/dna/artwork/{a}/edit", json={"actor": "Stephan", "profile": prof}, headers=H
    )
    assert r.status_code == 200, r.text
    p = client.get("/api/dna/preferences", params={"person": "Stephan"}).json()
    assert p["liked_pieces"] == 1
    assert "never applied to new runs automatically" in p["note"]
    assert client.get("/api/dna/preferences", params={"person": "Dani"}).json()["liked_pieces"] == 0


def test_analyze_job_command(tmp_path: Path) -> None:
    ids = ["11111111-1111-4111-8111-111111111111"]
    args = jobs.command_args(
        JobRequest(kind="analyze_dna", actor="Stephan", member_ids=ids), "Stephan", tmp_path
    )
    assert "analyze-dna" in args
    assert args[-1] == ids[0]
    assert args.index("--") < args.index(ids[0])
    args = jobs.command_args(JobRequest(kind="analyze_dna", actor="Stephan"), "Stephan", tmp_path)
    assert "--missing" in " ".join(args)


def test_generate_refuses_quarantined_profile_and_v1_engine(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    db_url: str,
) -> None:
    from idea_factory.generation.creative import settings as cset

    a, _ = two
    prof = client.get(f"/api/dna/artwork/{a}").json()["effective"]
    e = client.post(
        f"/api/dna/artwork/{a}/edit", json={"actor": "Stephan", "profile": prof}, headers=H
    ).json()
    pid = e["edited"]["id"]
    body = {
        "actor": "Stephan",
        "source": {"profile_id": pid},
        "keep": ["style"],
        "change": ["subject"],
        "quantity": 1,
        "start": False,
    }
    with psycopg.connect(db_url, autocommit=True) as conn:
        cset._put(conn, cset.ENGINE_KEY, "v1", "Stephan")
    r = client.post("/api/dna/generate", json=body, headers=H)
    assert r.status_code == 409
    assert "v2" in r.json()["detail"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        cset._put(conn, cset.ENGINE_KEY, "v2", "Stephan")
    ok = client.post("/api/dna/generate", json=body, headers=H)
    assert ok.status_code == 200, ok.text
    used = client.get(f"/api/dna/artwork/{a}").json()["lineage"]["used_for"]
    assert ok.json()["generation_id"] in [u["generation_id"] for u in used]
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (a,))
    # The adjusted profile of a quarantined artwork is refused like the artwork itself.
    r = client.post("/api/dna/generate", json=body, headers=H)
    assert r.status_code == 409
    assert "quarantined" in r.json()["detail"]
    r = client.post(
        "/api/dna/blend/preview",
        json={"sources": [{"profile_id": pid, "weight": 100}]},
        headers=H,
    )
    assert r.status_code == 409


def test_lineage_through_a_saved_blend(
    client: TestClient,  # noqa: F811
    two: tuple[UUID, UUID],
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    a, b = two
    saved = client.post(
        "/api/dna/blend",
        json={
            "actor": "Stephan",
            "name": "Ink and wash",
            "sources": [{"artwork_id": str(a), "weight": 70}, {"artwork_id": str(b), "weight": 30}],
        },
        headers=H,
    )
    assert saved.status_code == 200, saved.text
    pid = saved.json()["profile"]["id"]
    r = client.post(
        "/api/dna/generate",
        json={
            "actor": "Stephan",
            "source": {"profile_id": pid},
            "keep": ["style"],
            "change": ["subject"],
            "quantity": 1,
            "start": False,
        },
        headers=H,
    )
    assert r.status_code == 200, r.text
    gid, run_id = r.json()["generation_id"], r.json()["run"]["id"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        made = _artwork(conn, setup_db, "Blend child", style="ink")
        conn.execute(
            """INSERT INTO generation_output (run_id, business_id, output_type, artwork_id,
                   novelty) VALUES (%s, %s, 'artwork', %s, 'new_concept')""",
            (run_id, setup_db, made),
        )
    for src in (a, b):
        used = client.get(f"/api/dna/artwork/{src}").json()["lineage"]["used_for"]
        assert gid in [u["generation_id"] for u in used]
    made_from = client.get(f"/api/dna/artwork/{made}").json()["lineage"]["made_from"]
    assert {x["artwork_id"] for x in made_from[0]["blended_from"]} == {str(a), str(b)}


def test_dna_style_keeps_a_texture_pick_among_many_style_traits(
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    from idea_factory.knowledge import dna_styles

    two_each = {
        c: [{"label": f"{c} one", "share": 50}, {"label": f"{c} two", "share": 50}]
        for c in ("influences", "illustration", "movements", "cultures", "rendering", "mediums")
    }
    textures = [{"label": f"Grain {n}", "share": 25} for n in range(4)]
    with psycopg.connect(db_url, autocommit=True) as conn:
        blend, _ = dna_styles.blend_from(
            conn, setup_db, {"distributions": {**two_each, "textures": textures}}, "Stephan"
        )
    assert any("grain" in p.key for p in blend.picks)
