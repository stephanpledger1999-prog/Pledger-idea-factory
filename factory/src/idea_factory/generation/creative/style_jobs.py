"""The Visual Style Studio's model calls (ADR 0034): style extraction from an uploaded image
and sample thumbnails for the style library.

- Extraction (`style_extract`): one image-reading call (Codex analysis, as the reference
  study uses) looks at an uploaded image and says which library styles it shows, how
  strongly, and which traits the library has no style for. The result is a suggested blend
  (visual_style_extraction) and the new traits become custom styles (source 'extracted').
  The Artwork DNA analyzer (thread "Build Artwork DNA", migration 0029) can replace the
  call inside `extract_inputs`/`store_extraction` without changing the job.
- Thumbnails (`style_thumbnail`): one generated sample image per style, of a fixed subject
  per category so the cards compare like with like. Until a style has one, the app draws a
  swatch and labels it as a swatch.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import lenient
from idea_factory.generation.creative import visual_styles as vs
from idea_factory.ops.dispatch import dispatch

EXTRACT_WORKFLOW = "style_extract"
THUMB_WORKFLOW = "style_thumbnail"
EXTRACT_VERSION = "style-extract-v1"
THUMB_VERSION = "style-thumbnail-v1"


@dataclass
class ExtractRequest:
    business_id: str
    environment: str
    backend: str
    category: str
    idempotency_key: str
    asset_id: str
    image: str
    prompt: str
    by: str


def extract_prompt(lib: dict[str, vs.Style]) -> str:
    cats: dict[str, list[str]] = {}
    for s in lib.values():
        cats.setdefault(s.category, []).append(f"{s.key} ({s.name})")
    listing = "\n".join(
        f"- {vs.CATEGORIES.get(c, (c,))[0]}: {', '.join(v)}" for c, v in cats.items()
    )
    return "\n\n".join([
        "STYLE EXTRACTION. One image is attached. Identify its visual style: which of the "
        "library styles below it shows, and how strongly (influence 0-100; the leading one "
        "highest). Judge only the treatment (line, shading, medium, surface, colour, mood, "
        "lettering style), never the subject. At most 6 styles, at most one colour treatment.",
        "Library styles (use these keys exactly):\n" + listing,
        "If the image has a distinctive trait the library has no style for, describe it in "
        "`new_styles` (at most 2): a short name, a category (style, medium, tattoo, texture or "
        "color) and one sentence on how it looks that a designer could reuse. Never name an "
        "artist, a brand, a franchise or a character.",
        'Return JSON only: {"styles": [{"key": "...", "influence": 70}], "primary": "...", '
        '"new_styles": [{"name": "...", "category": "...", "look": "..."}], '
        '"summary": "one or two sentences on the look"}',
    ])  # fmt: skip


def extract_inputs(
    conn: psycopg.Connection, business: UUID, asset_id: UUID, asset_root: Path
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT storage_path FROM asset WHERE id = %s AND business_id = %s", (asset_id, business)
    ).fetchone()
    if row is None:
        raise LookupError("no such image")
    path = asset_root / str(row[0])
    if not path.is_file():
        raise LookupError("the image file is not on this computer")
    from idea_factory.knowledge import style_library as sl

    return {"image": str(path), "prompt": extract_prompt(sl.load_library(conn, business))}


def normalize_extraction(data: Any, lib: dict[str, vs.Style]) -> dict[str, Any]:
    """Accept the shapes Codex answers in (see lenient.py) and keep only known styles."""
    if not isinstance(data, dict):
        return {"picks": [], "primary": "", "new_styles": [], "summary": ""}
    picks: list[dict[str, Any]] = []
    for item in data.get("styles") or data.get("matches") or []:
        if isinstance(item, str):
            item = {"key": item}
        if not isinstance(item, dict):
            continue
        key = str(lenient.first(item, "key", "id", "style") or "").strip().lower()
        if key not in lib or any(p["key"] == key for p in picks):
            continue
        n = lenient.number(lenient.first(item, "influence", "weight", "strength", "score"))
        inf = int(max(5, min(100, (n or 60) * (100 if (n or 60) <= 1 else 1))))
        picks.append({"key": key, "influence": inf})
    colors = [p for p in picks if lib[p["key"]].category == "color"]
    for extra in colors[1:]:
        picks.remove(extra)
    picks = sorted(picks, key=lambda p: -p["influence"])[:6]
    primary = str(data.get("primary") or "").strip().lower()
    if not any(p["key"] == primary for p in picks):
        primary = picks[0]["key"] if picks else ""
    new = []
    for n in (data.get("new_styles") or [])[:2]:
        if not isinstance(n, dict):
            continue
        name = lenient.text(lenient.first(n, "name", "title"), 60)
        look = lenient.text(lenient.first(n, "look", "description", "how"), 300)
        cat = str(n.get("category") or "style").lower()
        if name and look and len(name) >= 2:
            new.append({"name": name, "look": look,
                        "category": cat if cat in vs.CATEGORIES else "custom"})  # fmt: skip
    summary = lenient.text(lenient.first(data, "summary", "description", "overall"), 1500)
    return {"picks": picks, "primary": primary, "new_styles": new, "summary": summary}


@DBOS.step()
def store_extraction(req_fields: dict[str, Any], operation_id: str, data: Any) -> dict[str, Any]:
    from idea_factory.knowledge import style_library as sl

    req = ExtractRequest(**req_fields)
    business = UUID(req.business_id)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.transaction():
        lib = sl.load_library(conn, business)
        got = normalize_extraction(data, lib)
        new_keys = []
        for n in got["new_styles"]:
            spec = vs.style_from_words(n["name"], n["look"], lib)
            if n["category"] in vs.CATEGORIES and n["category"] != "custom":
                spec["category"] = n["category"]
            key = sl.add_custom(conn, business, spec, req.by, "extracted", UUID(req.asset_id))
            new_keys.append(key)
        picks = got["picks"] + [{"key": k, "influence": 40} for k in new_keys]
        if not picks:
            return {"status": "unusable_output", "styles": 0}
        lib = sl.load_library(conn, business)
        blend = sl.with_custom(
            vs.StyleBlend(picks=[vs.StylePick(**p) for p in picks[:12]], primary=got["primary"]),
            lib,
        )
        row = conn.execute(
            """INSERT INTO visual_style_extraction (business_id, asset_id, blend, summary,
                   new_styles, backend, operation_id, made_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (business, UUID(req.asset_id), Jsonb(blend.model_dump(mode="json")),
             got["summary"], Jsonb(new_keys), req.backend, operation_id, req.by),
        ).fetchone()  # fmt: skip
        assert row is not None  # noqa: S101
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'styles.extracted', %s, %s)""",
            (req.environment, req.by, req.asset_id,
             Jsonb({"extraction": str(row[0]), "styles": len(picks), "new": new_keys,
                    "prompt_version": EXTRACT_VERSION})),
        )  # fmt: skip
    return {"status": "extracted", "styles": len(picks), "new": new_keys, "id": str(row[0]),
            "summary": got["summary"]}  # fmt: skip


@DBOS.workflow()
def style_extract(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.generation.constraints import extract_json

    req = ExtractRequest(**req_fields)
    out = dispatch(
        {
            "environment": req.environment, "backend": req.backend, "category": req.category,
            "workflow": EXTRACT_WORKFLOW, "estimate_usd": "0", "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {"prompt": req.prompt, "input_images": [req.image],
                        "workflow": EXTRACT_WORKFLOW, "analyze": True},
            "max_attempts": 1,
        }
    )  # fmt: skip
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "styles": 0,
                "detail": str(out.get("reason") or out.get("error") or "")}  # fmt: skip
    result = out["result"]
    data = result.get("structured_output")
    if data is None:
        data = extract_json(str(result.get("text") or ""))
    return store_extraction(asdict(req), str(out.get("operation_id") or ""), data)


# ---- thumbnails -----------------------------------------------------------------------------

# The same subject per category, so cards compare the treatment, not the subject.
SUBJECTS: dict[str, str] = {
    "style": "a lone armoured knight standing on a cliff edge, three-quarter view",
    "medium": "a lion's head, front view",
    "tattoo": "a rose wrapped around a dagger",
    "texture": "a simple circular emblem with a mountain inside",
    "color": "a stylised wolf's head emblem",
    "custom": "a lone armoured knight standing on a cliff edge, three-quarter view",
}


def thumbnail_prompt(s: vs.Style) -> str:
    subject = SUBJECTS.get(s.category, SUBJECTS["custom"])
    return (
        f"A small square sample image that shows one visual style clearly: {s.look}. "
        f"Subject: {subject}. Original artwork; no text, no logo, no frame, no mockup. "
        "Plain background so the treatment is easy to see."
    )


@dataclass
class ThumbRequest:
    business_id: str
    environment: str
    backend: str
    category: str
    idempotency_key: str
    asset_root: str
    by: str
    styles: list[dict[str, str]] = field(default_factory=list)  # [{key, prompt}]


@DBOS.step()
def store_thumbnail(
    req_fields: dict[str, Any], key: str, prompt: str, operation_id: str, result: dict[str, Any]
) -> str | None:
    from idea_factory.knowledge.assets import AssetLineage, StoredFile, record_asset

    req = ThumbRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    f = StoredFile(**images[-1])
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        asset = record_asset(
            conn, f,
            AssetLineage(
                business_id=UUID(req.business_id), kind="thumbnail",
                brief=f"Style sample: {key}", prompt=prompt, prompt_version=THUMB_VERSION,
                provider=req.backend, license_terms="Generated sample for the style library.",
                created_by=req.by, model=result.get("model"), operation_id=UUID(operation_id),
                provider_ref=result.get("thread_id"),
            ),
        )  # fmt: skip
        conn.execute(
            """INSERT INTO visual_style_thumbnail (business_id, style_key, asset_id, prompt,
                   made_by) VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (business_id, style_key) DO UPDATE SET asset_id = EXCLUDED.asset_id,
                   prompt = EXCLUDED.prompt, made_by = EXCLUDED.made_by, made_at = now()""",
            (UUID(req.business_id), key, asset, prompt, req.by),
        )
    return str(asset)


@DBOS.workflow()
def style_thumbnails(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.adapters.codex_cli.runner import image_prompt

    req = ThumbRequest(**req_fields)
    made: list[str] = []
    failed: list[str] = []
    for i, item in enumerate(req.styles):
        out = dispatch(
            {
                "environment": req.environment, "backend": req.backend,
                "category": req.category, "workflow": THUMB_WORKFLOW, "estimate_usd": "0",
                "budget_ids": [], "idempotency_key": f"{req.idempotency_key}/{i}",
                "payload": {"prompt": image_prompt(item["prompt"]), "input_images": [],
                            "workflow": THUMB_WORKFLOW},
                "max_attempts": 1,
            }
        )  # fmt: skip
        if out.get("status") != "succeeded":
            failed.append(item["key"])
            if out.get("status") in ("waiting", "paused", "blocked", "stopped"):
                break
            continue
        asset = store_thumbnail(
            asdict(req), item["key"], item["prompt"], str(out["operation_id"]), out["result"]
        )
        (made if asset else failed).append(item["key"])
    return {"status": "done" if not failed else "partial", "made": made, "failed": failed}


def missing_thumbnails(
    conn: psycopg.Connection, business: UUID, limit: int, keys: list[str] | None = None
) -> list[dict[str, str]]:
    from idea_factory.knowledge import style_library as sl

    lib = sl.load_library(conn, business)
    have = sl.thumbnails(conn, business)
    order = keys or list(lib)
    return [
        {"key": k, "prompt": thumbnail_prompt(lib[k])}
        for k in order
        if k in lib and (keys or k not in have)
    ][:limit]
