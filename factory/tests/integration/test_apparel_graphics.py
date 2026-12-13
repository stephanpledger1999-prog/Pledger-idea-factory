"""Streetwear and tactical apparel graphics (ADR 0036) through the app: the starter is
listed and saved, its look reaches a batch's art direction with the lockup rule, reference
images take the apparel traits, the starter can be applied to an older direction, the
style library serves the new categories, and the Studio previews a design variant."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from idea_factory.generation.creative import art_direction as adm
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_studio import _post, _version, studio  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _tactical(api: TestClient) -> dict[str, Any]:
    api.headers.update(H)
    starters = api.get("/api/creative-directions-starters").json()
    keys = [s["key"] for s in starters]
    assert keys == ["anime_gym_streetwear", "tactical_faith_streetwear"]
    return dict(starters[1]["direction"])


def test_tactical_starter_saves_and_composes_with_the_lockup(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
    db_url: str,
) -> None:
    starter = _tactical(client)
    r = client.post("/api/creative-directions", json={**starter, "actor": "Stephan"}, headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["name"] == "Tactical Faith Streetwear"
    assert d["lettering"] == "in_art"
    assert d["style_blend"]["primary"] == "engraving"
    assert "copied brand artwork, slogans or logos" in d["avoid_look"]

    c = client.post(
        "/api/creative-directions/compose",
        json={"direction_id": d["id"], "start": "idea", "idea": "the watchman on the wall"},
    ).json()
    ad = adm.ArtDirection.model_validate(c["config"]["art_direction"])
    keys = {p.key for p in ad.styles.picks}
    assert {"circular_emblem", "bold_uppercase", "pure_bw"} <= keys
    rules = adm.render_rules(ad)
    assert "locked up as one printable garment graphic" in rules
    assert "lettering:" in rules
    assert "ONE locked-up garment graphic" in adm.settings_text(ad)

    # Reference images take the apparel traits.
    with psycopg.connect(db_url, autocommit=True) as conn:
        art = _artwork(conn, setup_db, "Seal reference")
    body = {
        **{k: v for k, v in d.items() if k in starter},
        "actor": "Stephan",
        "reference_artwork_ids": [str(art)],
        "reference_traits": [
            {"kind": "artwork", "id": str(art),
             "aspects": ["text_placement", "symbolism", "print_feel", "readability",
                         "commercial_feel", "composition"]},
        ],
    }  # fmt: skip
    u = client.put(f"/api/creative-directions/{d['id']}", json=body, headers=H)
    assert u.status_code == 200, u.text
    assert u.json()["reference_traits"][0]["aspects"][:2] == ["text_placement", "symbolism"]


def test_apply_tactical_starter_and_library_categories(
    client: TestClient,  # noqa: F811
    setup_db: UUID,  # noqa: F811
) -> None:
    starter = _tactical(client)
    # A direction with another blend (an earlier starter's) gets the tactical one.
    mine = {**starter, "actor": "Stephan", "name": "My faith line", "notes": "my note",
            "controls": {}, "avoid_look": [],
            "style_blend": {"picks": [{"key": "seinen", "influence": 80}],
                            "primary": "seinen"}}  # fmt: skip
    d = client.post("/api/creative-directions", json=mine, headers=H).json()
    r = client.post(
        f"/api/creative-directions/{d['id']}/apply-starter",
        json={"actor": "Stephan", "starter": "tactical_faith_streetwear"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["name"] == "My faith line"
    assert v["controls"]["detail"] == "intricate"
    assert v["notes"].startswith("my note\n")
    assert "gore or glorified violence" in v["avoid_look"]
    assert v["style_blend"]["primary"] == "engraving"
    assert "circular_emblem" in {p["key"] for p in v["style_blend"]["picks"]}

    lib = client.get("/api/visual-styles").json()
    cats = [c["key"] for c in lib["categories"]]
    assert "layout" in cats
    assert "lettering" in cats
    styles = {s["key"]: s for s in lib["styles"]}
    assert styles["circular_emblem"]["category"] == "layout"
    assert styles["military_stencil"]["category"] == "lettering"
    made = client.post(
        "/api/visual-styles/custom",
        json={"actor": "Stephan", "name": "Chipped crate stencil",
              "description": "chipped crate stencil lettering", "category": "lettering"},
    )  # fmt: skip
    assert made.status_code == 200, made.text
    assert made.json()["category"] == "lettering"


def test_studio_previews_a_design_variant(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, _root, _record, _ = studio
    caps = c.get("/api/studio/capabilities").json()
    assert [v["key"] for v in caps["variants"]][:2] == ["alt_composition", "alt_typography"]
    with psycopg.connect(db_url, autocommit=True) as conn:
        art_id = conn.execute("SELECT id FROM artwork").fetchone()[0]  # type: ignore[index]
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = _version(c.get(f"/api/studio/designs/{design}").json(), 1)
    spec = {"action": "variation", "base_version_id": v1["id"], "count": 2,
            "controls": {"variant": "illustration_heavy"}}  # fmt: skip
    pv = _post(c, f"/api/studio/designs/{design}/preview", spec)
    assert len(pv["prompts"]) == 2
    assert all("Design variant (Illustration-led)" in p for p in pv["prompts"])
    # A refine with only a variant is a change; generate cannot take one.
    ok = _post(c, f"/api/studio/designs/{design}/preview",
               {**spec, "action": "refine", "count": 1})  # fmt: skip
    assert "Design variant" in ok["prompts"][0]
    bad = c.post(
        f"/api/studio/designs/{design}/preview",
        json={"actor": "Stephan", "action": "generate", "controls": {"variant": "clean"}},
        headers=H,
    )
    assert bad.status_code == 422
