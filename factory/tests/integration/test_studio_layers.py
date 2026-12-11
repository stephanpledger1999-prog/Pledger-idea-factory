"""Layered artwork editing end to end (ADR 0028): save a layered document made of the
artwork, a cut-out of it and a typed slogan, reopen it, move and stretch the slogan,
save again, and check every save is a new accepted version that the showcase can place,
with the source artwork untouched."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_studio import H, _post, _sha, studio  # noqa: F401 - fixture
from tests.integration.test_studio_edit import _file

pytestmark = pytest.mark.integration


def _png(size: tuple[int, int], color: tuple[int, int, int, int]) -> str:
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _doc(master: str, cutout: str, slogan: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": "7.4.0",
        "objects": [
            {"type": "Image", "src": master, "left": 0, "top": 0, "layerName": "Artwork"},
            {
                "type": "Image",
                "src": cutout,
                "left": 10,
                "top": 12,
                "layerName": "Cut-out",
                "layerSource": "cut",
            },
            {"type": "IText", "text": "PR OR DIE TRYING", "layerName": "Slogan", **slogan},
        ],
    }


def test_layered_document_save_reopen_and_change(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    source = _file(root, db_url, art_id)
    source_sha = _sha(source)
    with Image.open(source) as im:
        size = im.size
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    d = c.get(f"/api/studio/designs/{design}").json()
    v1 = d["versions"][0]
    assert d["layered"] == []
    with psycopg.connect(db_url) as conn:
        (master,) = conn.execute(  # type: ignore[misc]
            "SELECT master_asset_id FROM artwork WHERE id = %s", (art_id,)
        ).fetchone()

    body = {
        "name": "Slogan apart",
        "width": size[0],
        "height": size[1],
        "base_version_id": v1["id"],
        "document": _doc(
            f"asset:{master}",
            _png((40, 30), (200, 30, 30, 255)),
            {"left": 50, "top": 60, "scaleX": 1, "scaleY": 1},
        ),
        "flat_png": _png(size, (10, 10, 10, 255)),
    }
    saved = _post(c, f"/api/studio/designs/{design}/layered", body)
    doc_id = saved["id"]
    v2 = next(v for v in saved["design"]["versions"] if v["id"] == saved["version_id"])
    assert v2["action"] == "layer_edit"
    assert v2["state"] == "accepted"
    assert v2["parent_version_id"] == v1["id"]
    assert v2["checks"]["layers"] == 3
    assert saved["design"]["layered"][0]["id"] == doc_id

    # Reopen: the cut-out is stored as an asset, the artwork still points at its master.
    doc = c.get(f"/api/studio/layered/{doc_id}").json()
    srcs = [o.get("src") for o in doc["document"]["objects"]]
    assert srcs[0] == f"asset:{master}"
    assert srcs[1].startswith("asset:")
    assert srcs[1] != srcs[0]
    assert doc["document"]["objects"][2]["left"] == 50

    # Move the slogan and stretch it wider; save again.
    body2 = {
        **body,
        "document": {
            **doc["document"],
            "objects": [
                *doc["document"]["objects"][:2],
                {**doc["document"]["objects"][2], "left": 5, "top": 90, "scaleX": 1.6},
            ],
        },
        "flat_png": _png(size, (20, 20, 20, 255)),
    }
    body2.pop("base_version_id")
    r = c.put(f"/api/studio/layered/{doc_id}", json={"actor": "Stephan", **body2}, headers=H)
    assert r.status_code == 200, r.text
    again = r.json()
    v3 = next(v for v in again["design"]["versions"] if v["id"] == again["version_id"])
    assert v3["parent_version_id"] == v2["id"]
    assert v3["number"] == v2["number"] + 1
    reopened = c.get(f"/api/studio/layered/{doc_id}").json()
    slogan = reopened["document"]["objects"][2]
    assert (slogan["left"], slogan["top"], slogan["scaleX"]) == (5, 90, 1.6)
    assert reopened["saves"] == 2
    assert reopened["version_id"] == v3["id"]

    # Both results can go on the shirt; the source never changed.
    picks = {a["artwork_id"] for a in c.get("/api/studio/showcase/artworks").json()}
    assert {v2["artwork_id"], v3["artwork_id"]} <= picks
    assert _sha(source) == source_sha

    # Refused: outside image links, a wrong flattened size, every layer hidden.
    bad = {**body, "document": _doc("https://example.com/x.png", "asset:" + str(master), {})}
    r = c.post(f"/api/studio/designs/{design}/layered", json={"actor": "Stephan", **bad}, headers=H)
    assert r.status_code == 422
    bad = {**body, "flat_png": _png((size[0] + 3, size[1]), (1, 1, 1, 255))}
    r = c.post(f"/api/studio/designs/{design}/layered", json={"actor": "Stephan", **bad}, headers=H)
    assert r.status_code == 422
    bad = {**body, "flat_png": _png(size, (0, 0, 0, 0))}
    r = c.post(f"/api/studio/designs/{design}/layered", json={"actor": "Stephan", **bad}, headers=H)
    assert r.status_code == 422
    assert "hidden" in r.text


def test_uploaded_layer_needs_rights_review(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, _root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id, w, h) = conn.execute(  # type: ignore[misc]
            "SELECT id, width, height FROM artwork"
        ).fetchone()
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]
    doc = {
        "objects": [
            {"type": "Image", "src": _png((20, 20), (0, 0, 255, 255)), "layerSource": "upload"}
        ]
    }
    saved = _post(
        c,
        f"/api/studio/designs/{design}/layered",
        {
            "name": "With an upload",
            "width": w,
            "height": h,
            "base_version_id": v1["id"],
            "document": doc,
            "flat_png": _png((w, h), (0, 0, 255, 255)),
        },
    )
    v = next(x for x in saved["design"]["versions"] if x["id"] == saved["version_id"])
    assert v["checks"]["uploaded_images"] == 1
    assert v["commercial_status"] in ("needs_rights_review", "blocked")


def test_cut_pieces_keep_their_artwork_for_rights(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    """A cut-out's pixels no longer point at the master, so its layerArt still counts."""
    from types import SimpleNamespace

    from idea_factory.api.studio_layers import _art_ids

    c, _root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork LIMIT 1").fetchone()  # type: ignore[misc]
        design = UUID(
            str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
        )
        ctx = SimpleNamespace(conn=conn)
        doc = {
            "objects": [
                {"type": "Image", "src": "asset:" + str(uuid4()), "layerArt": str(art_id)},
                {"type": "Image", "layerArt": "not-a-uuid"},
                {"type": "Image", "layerArt": str(uuid4())},
            ]
        }
        assert _art_ids(ctx, design, doc) == [art_id]  # type: ignore[arg-type]
        assert _art_ids(ctx, design, {"objects": []}) == []  # type: ignore[arg-type]


def test_same_pixels_saved_twice_are_two_versions_and_cut_uploads_count(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
) -> None:
    c, _root, _record, _started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id, w, h) = conn.execute(  # type: ignore[misc]
            "SELECT id, width, height FROM artwork"
        ).fetchone()
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]
    # A cut-out taken from an uploaded image: it says "cut", but its pixels are an upload.
    doc = {
        "objects": [
            {
                "type": "Image",
                "src": _png((20, 20), (0, 0, 255, 255)),
                "layerSource": "cut",
                "layerUpload": True,
            }
        ]
    }
    body = {
        "name": "Same twice",
        "width": w,
        "height": h,
        "base_version_id": v1["id"],
        "document": doc,
        "flat_png": _png((w, h), (0, 0, 255, 255)),
    }
    first = _post(c, f"/api/studio/designs/{design}/layered", body)
    second = _post(c, f"/api/studio/designs/{design}/layered", body)
    assert first["version_id"] != second["version_id"]
    v = next(x for x in second["design"]["versions"] if x["id"] == second["version_id"])
    assert v["checks"]["layered_doc_id"] == second["id"]
    assert v["checks"]["uploaded_images"] == 1
    assert v["commercial_status"] in ("needs_rights_review", "blocked")
