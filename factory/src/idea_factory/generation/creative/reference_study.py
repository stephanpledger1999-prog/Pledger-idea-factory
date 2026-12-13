"""Learn from a saved direction's reference images (ADR 0033).

The person attaches reference images to a creative direction (their own artwork or
uploads) and picks what they like about each one: illustration style, composition,
typography, palette, character design, texture, mood, placement, level of detail. One
image-reading call by the art critic looks at all of them and writes reusable, original
guidance for exactly those traits, never a description of the image's subject, characters,
logos or lettering. The guidance is stored on the direction and every later run from it
reads it as part of its art direction settings; the images themselves are never sent to
the image model, so nothing is copied.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import lenient
from idea_factory.knowledge import directions as dr
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "reference_study"
PROMPT_VERSION = "reference-study-v2"
MAX_IMAGES = 12  # as many as a direction keeps references (api ReferenceTraitIn list)


class RefGuidance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n: int = Field(ge=1, le=MAX_IMAGES)
    guidance: str = Field(min_length=1, max_length=900)


class ReferenceStudy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    references: list[RefGuidance] = Field(min_length=1, max_length=MAX_IMAGES)
    combined: str = Field(min_length=1, max_length=1500)


@dataclass
class StudyRequest:
    business_id: str
    environment: str
    backend: str
    category: str
    idempotency_key: str
    direction_id: str
    prompt: str
    by: str
    images: list[str] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)  # reference id of each image, in order
    # What the study was asked for: each picked reference's aspects and guidance, and the
    # combined guidance, when it started. A study whose picks or guidance changed while it
    # ran is discarded rather than overwrite the person's newer edits.
    snapshot: dict[str, Any] = field(default_factory=dict)
    model: str | None = None  # the Claude CLI (structured output); None = Codex analysis
    effort: str | None = None


def inputs(
    conn: psycopg.Connection, business: UUID, direction_id: UUID, asset_root: Path
) -> dict[str, Any]:
    """The images to look at (references with chosen traits, in order) and the prompt."""
    d = dr.load(conn, business, direction_id)
    if d is None:
        raise LookupError("no such creative direction")
    picked = [
        t for t in d.reference_traits if isinstance(t, dict) and t.get("id") and t.get("aspects")
    ][:MAX_IMAGES]
    if not picked:
        raise LookupError("choose what you like about at least one reference first")
    images: list[str] = []
    ids: list[str] = []
    lines: list[str] = []
    for t in picked:
        if t.get("kind") == "upload":
            row = conn.execute(
                "SELECT storage_path, coalesce(nullif(brief, ''), 'uploaded reference') "
                "FROM asset WHERE id = %s AND business_id = %s",
                (UUID(str(t["id"])), business),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT a.storage_path, w.title FROM artwork w
                   JOIN asset a ON a.id = w.master_asset_id
                   WHERE w.id = %s AND w.business_id = %s""",
                (UUID(str(t["id"])), business),
            ).fetchone()
        if row is None:
            continue
        path = asset_root / str(row[0])
        if not path.is_file():
            continue
        images.append(str(path))
        ids.append(str(t["id"]))
        liked = ", ".join(adm.ASPECTS[a].lower() for a in t["aspects"] if a in adm.ASPECTS)
        kind = "an uploaded reference" if t.get("kind") == "upload" else "the person's artwork"
        lines.append(f"Image {len(images)} ({kind}, “{str(row[1])[:80]}”): likes its {liked}.")
    if not images:
        raise LookupError("none of the chosen references has an image file on this computer")
    ad = dr.art_direction(d, dr.Brief())
    parts = [
        f"REFERENCE STUDY. {len(images)} reference image(s) are attached, in this order, to "
        f"the saved creative direction “{d.name}”. For each one the person chose what they "
        "like about it:",
        "\n".join(lines),
        "For each image, write guidance about ONLY the chosen traits that a designer could "
        "reuse in new, original artwork: concrete and visual (line weight and character, "
        "shape language, layout and use of negative space, value structure, colour families "
        "and how much of each, texture technique, typographic treatment, how the mood is "
        "made). For apparel traits say how it is built: where and how the words sit "
        "against the image (ring, banner, headline band, stacked block), what the symbols "
        "stand for, how the print feels (ink coverage, distress, halftone, one or two "
        "inks), what keeps it readable at a distance, and what makes it feel like a premium "
        "garment graphic someone would buy. Do not describe what the image depicts, and "
        "never name or describe its "
        "characters, logos, lettering text, brand or artist. Never say to copy, trace or "
        "recreate it.",
        "Then write `combined`: one paragraph that merges the picks into one coherent look "
        "for this direction, resolving conflicts in favour of the direction's own settings "
        "below.",
        adm.settings_text(ad),
        'Return JSON only: {"references": [{"n": 1, "guidance": "..."}], "combined": "..."}',
    ]
    return {
        "prompt": "\n\n".join(parts), "images": images, "ids": ids,
        "snapshot": snapshot(d.reference_traits, d.reference_guidance),
    }  # fmt: skip


def snapshot(traits: list[Any], guidance: str) -> dict[str, Any]:
    picked = {
        str(t["id"]): [sorted(t.get("aspects") or []), str(t.get("guidance") or "")]
        for t in traits
        if isinstance(t, dict) and t.get("id") and t.get("aspects")
    }
    return {"picked": picked, "guidance": guidance or ""}


def normalize(data: Any) -> Any:
    """Codex answers without a schema: accept "image"/"index" for n, "notes"/"traits" for
    guidance, guidance given as a list, and a missing combined paragraph (then the
    per-image guidance joined). See lenient.py."""
    if not isinstance(data, dict):
        return data
    refs = []
    for i, r in enumerate(data.get("references") or []):
        if isinstance(r, str):
            r = {"n": i + 1, "guidance": r}
        if not isinstance(r, dict):
            continue
        n = lenient.number(lenient.first(r, "n", "image", "index", "number"))
        guidance = lenient.text(lenient.first(r, "guidance", "notes", "traits", "advice"), 900)
        if n is not None and guidance:
            refs.append({"n": int(n), "guidance": guidance})
    combined = lenient.text(lenient.first(data, "combined", "summary", "overall"), 1500)
    if not combined:
        combined = lenient.text([r["guidance"] for r in refs], 1500)
    return {"references": refs[:MAX_IMAGES], "combined": combined}


@DBOS.step()
def store_step(req_fields: dict[str, Any], operation_id: str, data: Any) -> dict[str, Any]:
    """Write the guidance onto the direction's references (matched by id, so an edit made
    while the call ran is kept) and the combined paragraph; audited."""
    req = StudyRequest(**req_fields)
    try:
        study = ReferenceStudy.model_validate(normalize(data))
    except ValidationError:
        return {"status": "unusable_output", "learned": 0}
    n = len(req.ids)
    by_id = {req.ids[g.n - 1]: " ".join(g.guidance.split()) for g in study.references if g.n <= n}
    combined = " ".join(study.combined.split())[:1500]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.transaction():
        row = conn.execute(
            "SELECT reference_traits, reference_guidance FROM creative_direction "
            "WHERE id = %s AND business_id = %s FOR UPDATE",
            (UUID(req.direction_id), UUID(req.business_id)),
        ).fetchone()
        if row is None:
            return {"status": "direction_gone", "learned": 0}
        if req.snapshot and snapshot(list(row[0] or []), str(row[1] or "")) != req.snapshot:
            # The references, the picks or the guidance changed while the study ran.
            return {"status": "stale", "learned": 0,
                    "detail": "the references changed while it ran; run it again"}  # fmt: skip
        traits = [dict(t) for t in row[0] or [] if isinstance(t, dict)]
        learned = 0
        for t in traits:
            if str(t.get("id")) in by_id:
                t["guidance"] = by_id[str(t["id"])][:900]
                learned += 1
        conn.execute(
            """UPDATE creative_direction SET reference_traits = %s, reference_guidance = %s,
                   updated_by = %s, updated_at = now() WHERE id = %s""",
            (Jsonb(traits), combined, req.by, UUID(req.direction_id)),
        )
        conn.execute(
            """INSERT INTO audit_log (environment, actor, action, subject, details)
               VALUES (%s, %s, 'direction.references_studied', %s, %s)""",
            (
                req.environment,
                req.by,
                req.direction_id,
                Jsonb(
                    {"images": len(req.images), "learned": learned, "operation_id": operation_id,
                     "prompt_version": PROMPT_VERSION, "backend": req.backend}
                ),
            ),
        )  # fmt: skip
    return {"status": "learned", "learned": learned, "combined": combined}


@DBOS.workflow()
def reference_study(req_fields: dict[str, Any]) -> dict[str, Any]:
    from idea_factory.generation.constraints import extract_json

    req = StudyRequest(**req_fields)
    payload: dict[str, Any] = {
        "prompt": req.prompt,
        "input_images": list(req.images),
        "workflow": WORKFLOW,
    }
    if req.model is not None:
        payload.update(
            {"model": req.model, "effort": req.effort,
             "json_schema": ReferenceStudy.model_json_schema()}
        )  # fmt: skip
    else:
        payload["analyze"] = True
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": payload,
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "learned": 0,
                "detail": str(out.get("reason") or out.get("error") or "")}  # fmt: skip
    result = out["result"]
    data = result.get("structured_output")
    if data is None:
        data = extract_json(str(result.get("text") or ""))
    return store_step(dict(req.__dict__), str(out.get("operation_id") or ""), data)
