"""Studio area editing and product arrangements end to end (ADR 0026): select part of a
version, run the edit against a simulated Codex, check that only the selection changed,
accept / undo / discard, then place art and a separate text line on a tee, save, reopen
and change the layout, with the source artwork untouched."""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageDraw

from tests.integration.test_cli_images import _cli
from tests.integration.test_cli_slice import fake_cli  # noqa: F401 - fixture
from tests.integration.test_studio import H, _post, _sha, studio  # noqa: F401 - fixture

pytestmark = pytest.mark.integration


def _b64(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _file(root: Path, db_url: str, artwork_id: Any) -> Path:
    with psycopg.connect(db_url) as conn:
        row = conn.execute(
            """SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE w.id = %s""",
            (artwork_id,),
        ).fetchone()
    assert row is not None
    return root / row[0]


def test_area_edit_then_arrange_save_and_reopen(
    studio: tuple[TestClient, Path, Path, list[UUID]],  # noqa: F811
    db_url: str,
    fake_cli: Path,  # noqa: F811
) -> None:
    c, root, record, started = studio
    with psycopg.connect(db_url, autocommit=True) as conn:
        (art_id,) = conn.execute("SELECT id FROM artwork").fetchone()  # type: ignore[misc]
    source = _file(root, db_url, art_id)
    source_sha = _sha(source)
    with Image.open(source) as im:
        size = im.size
    design = str(_post(c, "/api/studio/designs", {"source_artwork_id": str(art_id)})["id"])
    v1 = c.get(f"/api/studio/designs/{design}").json()["versions"][0]

    # Select only the lower third (the "lettering"), as a painted overlay.
    mask = Image.new("RGBA", size, (0, 0, 0, 0))
    box = (size[0] // 8, size[1] * 2 // 3, size[0] * 7 // 8, size[1] - size[1] // 10)
    ImageDraw.Draw(mask).rectangle(box, fill=(255, 0, 200, 255))
    spec = {
        "version_id": v1["id"],
        "mask_png": _b64(mask),
        "change": "hand-lettered brush script, bone white",
        "keep": "the lifter, bowed barbell and chalk cloud",
    }
    pre = _post(c, f"/api/studio/designs/{design}/area-edit/preview", spec)
    assert "CHANGE in the highlighted area: hand-lettered brush script" in pre["prompts"][0]
    assert (
        "KEEP exactly as they are: the lifter, bowed barbell and chalk cloud." in pre["prompts"][0]
    )
    assert pre["capabilities"]["selection"]["how"] == "local"
    assert pre["capabilities"]["outside_selection"]["how"] == "local"
    assert 0.1 < pre["selection"]["share"] < 0.4

    wrong = c.post(
        f"/api/studio/designs/{design}/area-edit/preview",
        json={**spec, "mask_png": _b64(Image.new("L", (10, 10), 255))},
        headers=H,
    )
    assert wrong.status_code == 422
    assert "Select again" in wrong.json()["detail"]
    empty = c.post(
        f"/api/studio/designs/{design}/area-edit/preview",
        json={**spec, "mask_png": _b64(Image.new("L", size, 0))},
        headers=H,
    )
    assert empty.status_code == 422

    run = _post(c, f"/api/studio/designs/{design}/area-edit", spec)
    assert started[-1] == UUID(str(run["pass_id"]))
    out = _cli(db_url, fake_cli, "studio-pass", f"--pass={run['pass_id']}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    calls = json.loads(record.read_text())
    assert calls[-1]["argv"].count("-i") == 2  # the artwork and the highlighted copy

    d = c.get(f"/api/studio/designs/{design}").json()
    v2 = next(v for v in d["versions"] if v["number"] == 2)
    assert v2["state"] == "proposed"
    assert v2["action"] == "area_edit"
    assert v2["parent_version_id"] == v1["id"]
    assert v2["checks"]["outside_unchanged"] is True
    assert v2["mask"] is not None
    # Every pixel outside the selection is the original's.
    with Image.open(_file(root, db_url, v2["artwork_id"])) as a, Image.open(source) as b:
        after, before = a.convert("RGBA"), b.convert("RGBA")
    assert after.size == before.size
    keep = Image.new("L", size, 255)
    ImageDraw.Draw(keep).rectangle(box, fill=0)
    diff = ImageChops.difference(after, before).convert("L").point(lambda v: 255 if v else 0)
    assert ImageChops.multiply(diff, keep).getbbox() is None

    # A proposed edit can't be built on, made lead or placed until it is accepted.
    r = c.post(
        f"/api/studio/designs/{design}/preview",
        json={"action": "refine", "base_version_id": v2["id"], "controls": {"change": "x"}},
        headers=H,
    )
    assert r.status_code == 422
    r = c.post(
        f"/api/studio/designs/{design}/lead",
        json={"actor": "Stephan", "version_id": v2["id"]},
        headers=H,
    )
    assert r.status_code == 409
    url = f"/api/studio/designs/{design}/versions/{v2['id']}/decide"
    d = _post(c, url, {"decision": "accept"})
    assert _ver(d, 2)["state"] == "accepted"
    d = _post(c, url, {"decision": "undo"})
    assert _ver(d, 2)["state"] == "proposed"
    d = _post(c, url, {"decision": "accept"})
    assert (
        c.post(url, json={"actor": "Stephan", "decision": "discard"}, headers=H).status_code == 409
    )
    _post(c, f"/api/studio/designs/{design}/lead", {"version_id": v2["id"]})

    # Place v2 and a separate line of text on a tee back, save, reopen, change, save again.
    art = {
        "id": "art1",
        "kind": "art",
        "version_id": v2["id"],
        "x": 6,
        "y": 6,
        "w": 10,
        "h": 10,
        "rotation": 0,
        "lock_aspect": True,
    }
    text = {
        "id": "txt1",
        "kind": "text",
        "x": 6,
        "y": 13.5,
        "w": 6,
        "h": 1,
        "rotation": 0,
        "text": "EST. 2026",
        "font": "Impact",
        "color": "#efe9dc",
    }
    prod = Image.new("RGBA", (3600, 4800), (0, 0, 0, 0))
    mock = Image.new("RGB", (960, 1160), (20, 20, 20))
    body = {
        "product": "tee_back",
        "name": "PR tee back",
        "print_area": {"width_in": 12, "height_in": 16},
        "layers": [art, text],
        "production_png": _b64(prod),
        "mockup_png": _b64(mock),
        "product_color": "#EFE9DC",
    }
    saved = _post(c, f"/api/studio/designs/{design}/arrangements", body)
    arr = saved["design"]["arrangements"][0]
    assert arr["id"] == saved["id"]
    assert [la["id"] for la in arr["layers"]] == ["art1", "txt1"]
    assert arr["layers"][1]["text"] == "EST. 2026"
    reopened = c.get(f"/api/studio/designs/{design}").json()["arrangements"][0]
    assert reopened["layers"] == arr["layers"]
    assert reopened["product_color"] == "#efe9dc"
    moved = {**text, "x": 4.5, "y": 14.2}
    up = c.put(
        f"/api/studio/arrangements/{arr['id']}",
        json={"actor": "Stephan", **body, "layers": [art, moved], "product_color": "#141414"},
        headers=H,
    )
    assert up.status_code == 200, up.text
    again = c.get(f"/api/studio/designs/{design}").json()["arrangements"]
    assert len(again) == 1
    assert again[0]["layers"][1]["x"] == 4.5
    assert again[0]["layers"][0] == arr["layers"][0]
    assert again[0]["product_color"] == "#141414"
    with psycopg.connect(db_url) as conn:
        kinds = conn.execute(
            "SELECT purpose FROM product_adaptation WHERE arrangement_id = %s ORDER BY purpose",
            (arr["id"],),
        ).fetchall()
    assert [k[0] for k in kinds] == ["mockup", "production"]
    # Artwork Color (ADR 0029): the layout keeps it and its print file must match it
    assert again[0]["art_color"] == "original"
    red = Image.new("RGBA", (3600, 4800), (0, 0, 0, 0))
    red.paste((200, 30, 30, 255), (100, 100, 400, 400))
    r = c.put(
        f"/api/studio/arrangements/{arr['id']}",
        json={"actor": "Stephan", **body, "art_color": "black_ink", "production_png": _b64(red)},
        headers=H,
    )
    assert r.status_code == 422
    assert "Black Ink" in r.text
    ink = Image.new("RGBA", (3600, 4800), (0, 0, 0, 0))
    ink.paste((0, 0, 0, 255), (100, 100, 400, 400))
    r = c.put(
        f"/api/studio/arrangements/{arr['id']}",
        json={
            "actor": "Stephan",
            **body,
            "art_color": "black_ink",
            "art_color_swap": True,
            "production_png": _b64(ink),
        },
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert (
        c.get(f"/api/studio/designs/{design}").json()["arrangements"][0]["art_color"] == "black_ink"
    )

    # Refused: a print file of the wrong size, text only, a proposed version.
    bad = c.post(
        f"/api/studio/designs/{design}/arrangements",
        json={"actor": "Stephan", **body, "production_png": _b64(Image.new("RGBA", (100, 100)))},
        headers=H,
    )
    assert bad.status_code == 422
    bad = c.post(
        f"/api/studio/designs/{design}/arrangements",
        json={"actor": "Stephan", **body, "layers": [text]},
        headers=H,
    )
    assert bad.status_code == 422

    # A layout stores two adaptations, so one left under the cap is not enough.
    def _cap(limit: int) -> str:
        r = c.post(
            "/api/modes/adaptation", headers=H, json={"daily_limit": limit, "actor": "Stephan"}
        )
        assert r.status_code == 200, r.text
        return str({x["name"]: x for x in r.json()}["adaptation"]["allowance"])

    made = int(re.search(r"(\d+)/1000 today", _cap(1000)).group(1))  # type: ignore[union-attr]
    _cap(made + 1)
    tight = c.post(
        f"/api/studio/designs/{design}/arrangements", json={"actor": "Stephan", **body}, headers=H
    )
    assert tight.status_code == 409, tight.text
    _cap(0)

    # Undoing the lead edit falls back to the nearest accepted ancestor, skipping an
    # ancestor edit that was itself undone.
    run3 = _post(c, f"/api/studio/designs/{design}/area-edit", {**spec, "version_id": v2["id"]})
    out = _cli(db_url, fake_cli, "studio-pass", f"--pass={run3['pass_id']}", "--by=Stephan")
    assert out.returncode == 0, out.stdout + out.stderr
    v3 = _ver(c.get(f"/api/studio/designs/{design}").json(), 3)
    url3 = f"/api/studio/designs/{design}/versions/{v3['id']}/decide"
    _post(c, url3, {"decision": "accept"})
    _post(c, f"/api/studio/designs/{design}/lead", {"version_id": v3["id"]})
    _post(c, url, {"decision": "undo"})
    d = _post(c, url3, {"decision": "undo"})
    assert d["lead_version_id"] == v1["id"]

    # A pass recorded from an edit that is undone before it runs does not run.
    _post(c, url, {"decision": "accept"})
    run4 = _post(c, f"/api/studio/designs/{design}/area-edit", {**spec, "version_id": v2["id"]})
    _post(c, url, {"decision": "undo"})
    late = c.post(f"/api/studio/passes/{run4['pass_id']}/run", json={"actor": "Stephan"}, headers=H)
    assert late.status_code == 409
    out = _cli(db_url, fake_cli, "studio-pass", f"--pass={run4['pass_id']}", "--by=Stephan")
    assert out.returncode == 2
    assert "starting version is proposed" in out.stdout

    # The original artwork is still there, unchanged.
    assert _sha(source) == source_sha
    with psycopg.connect(db_url) as conn:
        st = conn.execute("SELECT status FROM artwork WHERE id = %s", (art_id,)).fetchone()
    assert st is not None
    assert st[0] != "quarantined"


def _ver(d: dict[str, Any], n: int) -> dict[str, Any]:
    return next(v for v in d["versions"] if v["number"] == n)
