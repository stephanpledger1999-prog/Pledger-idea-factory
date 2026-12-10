"""Creative (concept) profiles: what a project, artwork, idea or brand is about (ADR 0020).

1. Gather: the members' titles, descriptions, prompts, styles, measured palettes, tags,
   ratings and written directions (local, no model).
2. Look: where an image backend is authorized, the images themselves go to the image
   model's vision (Codex with the images attached), which describes style, composition,
   colors, typography, symbols and mood from the pixels, not from titles.
3. Synthesize: the reasoning model writes the profile from both, including conflicts
   between references, gaps, and directions for new work. The profile records whether
   images were actually looked at (`visual`).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.constraints import extract_json
from idea_factory.knowledge import projects as pj
from idea_factory.ops.dispatch import dispatch

LOOK_WORKFLOW = "visual_analysis"
PROFILE_WORKFLOW = "creative_profile"
MAX_IMAGES = 6


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=20, max_length=800)
    subject_matter: list[str] = Field(max_length=10)
    styles: list[str] = Field(max_length=8)
    composition: str = Field(max_length=500)
    color_palette: list[str] = Field(max_length=10)
    emotional_tone: str = Field(max_length=300)
    visual_identity: str = Field(max_length=600)
    typography: str = Field(default="", max_length=300)
    recurring_symbols: list[str] = Field(max_length=10)
    themes: list[str] = Field(max_length=10)
    characters: list[str] = Field(default_factory=list, max_length=8)
    design_language: str = Field(max_length=500)
    creative_philosophy: str = Field(default="", max_length=500)
    target_audience: str = Field(default="", max_length=400)
    commercial_applications: list[str] = Field(max_length=12)
    relationships: str = Field(default="", max_length=600)
    reference_conflicts: list[str] = Field(default_factory=list, max_length=6)
    gaps: list[str] = Field(default_factory=list, max_length=8)
    related_directions: list[str] = Field(default_factory=list, max_length=12)
    feedback_summary: str = Field(default="", max_length=300)


SYSTEM = (
    "You are the creative director of a studio. You describe the shared creative identity "
    "of a body of work precisely enough that new work can keep it recognisable without "
    "copying it. Prefer what the visual analysis says the images show over what titles "
    "claim. Reply with JSON that matches the schema and nothing else."
)


@dataclass(frozen=True)
class AnalysisRequest:
    business_id: str
    environment: str
    subject_kind: str  # project | artwork | idea | brand
    subject_id: str
    reasoning_backend: str
    reasoning_model: str
    idempotency_key: str
    asset_root: str
    by: str
    reasoning_effort: str | None = None
    image_backend: str | None = None  # None: text-only analysis (said so in the profile)
    member_ids: list[str] = field(default_factory=list)


def gather(conn: psycopg.Connection, req: AnalysisRequest) -> dict[str, Any]:
    sid = UUID(req.subject_id)
    refs: list[pj.Reference]
    if req.subject_kind == "project":
        refs = pj.references(conn, sid, [UUID(m) for m in req.member_ids] or None)
    else:
        refs = _single_refs(conn, req.subject_kind, sid)
    art_ids = [r.item_id for r in refs if r.kind == "artwork" and r.item_id]
    palettes = [
        p[0]
        for p in conn.execute(
            "SELECT palette FROM artwork WHERE id = ANY(%s)", (art_ids,)
        ).fetchall()
    ]
    tags = conn.execute(
        """SELECT kind, value, count(*) FROM artwork_tag WHERE artwork_id = ANY(%s)
           GROUP BY kind, value ORDER BY count(*) DESC LIMIT 40""",
        (art_ids,),
    ).fetchall()
    notes = conn.execute(
        "SELECT rating, note FROM artwork_feedback WHERE artwork_id = ANY(%s) "
        "ORDER BY created_at DESC LIMIT 20",
        (art_ids,),
    ).fetchall()
    root = Path(req.asset_root)
    images = pj.image_references(refs, root, MAX_IMAGES)
    return {
        "refs": [
            {
                "member_id": str(r.member_id),
                "kind": r.kind,
                "title": r.title,
                "text": r.text[:900],
                "role": r.role,
                "strength": r.strength,
                "rating": r.rating,
            }
            for r in refs
        ],
        "images": [{"title": r.title, "path": str(root / r.image)} for r in images if r.image],
        "local": pj.local_profile(refs, palettes),
        "tags": [f"{k}:{v} ({n})" for k, v, n in tags],
        "feedback": [f"{r}/5 {n}".strip() for r, n in notes if r or n],
        "member_ids": [str(r.member_id) for r in refs],
    }


def _single_refs(conn: psycopg.Connection, kind: str, sid: UUID) -> list[pj.Reference]:
    """A single artwork, idea or brand (with its artwork) as references."""
    if kind == "artwork":
        rows = conn.execute(
            """SELECT w.id, w.title, concat_ws(' | ', w.description, 'style: ' || w.style,
                      'subject: ' || w.subject, 'mood: ' || w.mood, 'prompt: ' || w.prompt,
                      'applications: ' || w.product_applications::text),
                      a.storage_path, w.ip_basis, w.ip_references,
                      (SELECT avg(rating) FROM artwork_feedback f WHERE f.artwork_id = w.id)
               FROM artwork w JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s""",
            (sid,),
        ).fetchall()
    elif kind == "brand":
        rows = conn.execute(
            """SELECT w.id, w.title, concat_ws(' | ', w.description, 'style: ' || w.style),
                      a.storage_path, w.ip_basis, w.ip_references, NULL
               FROM artwork w JOIN asset a ON a.id = w.master_asset_id
               WHERE w.brand_id = %s AND w.status NOT IN ('rejected', 'quarantined')
               ORDER BY w.created_at LIMIT 12""",
            (sid,),
        ).fetchall()
        concept = conn.execute(
            "SELECT concept FROM brand_concept WHERE brand_id = %s ORDER BY version DESC LIMIT 1",
            (sid,),
        ).fetchone()
        out = [
            pj.Reference(
                sid, "artwork", r[0], r[1], r[2], "supporting", 0.6, r[3], r[4], list(r[5] or [])
            )
            for r in rows
        ]
        if concept:
            out.insert(
                0,
                pj.Reference(
                    sid,
                    "brand",
                    sid,
                    "brand concept",
                    json.dumps(concept[0])[:3000],
                    "primary",
                    0.9,
                ),
            )
        return out
    else:
        rows = []
        row = conn.execute(
            """SELECT v.title, concat_ws(' | ', v.summary, v.body::text) FROM idea i
               JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
               WHERE i.id = %s""",
            (sid,),
        ).fetchone()
        if row:
            return [pj.Reference(sid, "idea", sid, row[0], row[1][:3000], "primary", 0.9)]
    return [
        pj.Reference(
            sid,
            "artwork",
            r[0],
            r[1],
            r[2],
            "primary",
            0.9,
            r[3],
            r[4],
            list(r[5] or []),
            float(r[6]) if r[6] is not None else None,
        )
        for r in rows
    ]


def look_prompt(images: list[dict[str, str]]) -> str:
    listing = "; ".join(f"image {n + 1}: “{i['title']}”" for n, i in enumerate(images))
    return (
        "VISUAL ANALYSIS. Look at the attached images only; do not create or edit any image "
        f"and do not run commands. They are, in order: {listing}. For each image describe "
        "what you actually see: subject, artistic style and medium, composition and framing, "
        "dominant colors, typography (exact words if any), symbols and motifs, mood. Then "
        "describe what they share and where they differ. Answer with one JSON object and "
        'nothing else: {"images": [{"n": 1, "subject": "", "style": "", "composition": "", '
        '"colors": [""], "typography": "", "symbols": [""], "mood": ""}], "shared": "", '
        '"differences": ""}'
    )


def profile_prompt(kind: str, data: dict[str, Any], visual: dict[str, Any] | None) -> str:
    parts = [
        f"Write the creative profile of this {kind}.",
        "Members (role, strength, title, details):",
        *(
            f"- [{r['role']} {r['strength']:.2f}] {r['kind']} “{r['title']}”: {r['text']}"
            + (f" (rated {r['rating']:.1f}/5)" if r.get("rating") else "")
            for r in data["refs"][:30]
        ),
        "Measured colors and recurring words (computed from the files): "
        + json.dumps(data["local"]),
        "Tags: " + ", ".join(data["tags"][:30]),
    ]
    if data["feedback"]:
        parts.append("Feedback from people: " + "; ".join(data["feedback"]))
    if visual:
        parts.append(
            "Visual analysis of the actual images (trust it over titles): "
            + json.dumps(visual)[:6000]
        )
    else:
        parts.append(
            "No visual analysis was possible: say so in the summary and rely on "
            "the measured colors and the descriptions."
        )
    parts.append(
        "reference_conflicts: where the members pull in different directions (style, mood, "
        "palette). gaps: what the body of work is missing that would complete it. "
        "related_directions: 6 to 12 specific new directions that keep its identity "
        "(themes, scenes, product lines), not variations of existing pieces."
    )
    return "\n".join(parts)


@DBOS.step()
def gather_step(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = AnalysisRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return gather(conn, req)


@DBOS.step()
def store_profile_step(
    req_fields: dict[str, Any],
    profile: dict[str, Any],
    visual: bool,
    member_ids: list[str],
    operation_ids: list[str],
) -> int:
    req = AnalysisRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        found = conn.execute(
            "SELECT version FROM creative_profile WHERE operation_ids @> %s::jsonb",
            (json.dumps(operation_ids[-1:]),),
        ).fetchone()
        if found:
            return int(found[0])
        return pj.save_profile(
            conn,
            UUID(req.business_id),
            req.subject_kind,
            UUID(req.subject_id),
            profile,
            source="analysis",
            by=req.by,
            visual=visual,
            member_ids=member_ids,
            operation_ids=operation_ids,
        )


@DBOS.workflow()
def analyze_subject(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = AnalysisRequest(**req_fields)
    data = gather_step(asdict(req))
    if not data["refs"]:
        return {"status": "empty", "detail": "nothing to analyse"}
    visual: dict[str, Any] | None = None
    ops: list[str] = []
    summary: dict[str, Any] = {"status": "not_started", "images_seen": 0}
    if req.image_backend and data["images"]:
        out = dispatch(
            {
                "environment": req.environment,
                "backend": req.image_backend,
                "category": "subscription_usage",
                "workflow": LOOK_WORKFLOW,
                "estimate_usd": "0",
                "budget_ids": [],
                "idempotency_key": f"{req.idempotency_key}/look",
                "payload": {
                    "prompt": look_prompt(data["images"]),
                    "input_images": [i["path"] for i in data["images"]],
                    "workflow": LOOK_WORKFLOW,
                    "analyze": True,
                },
                "max_attempts": 1,
            }
        )
        if out.get("status") == "succeeded":
            parsed = extract_json(str(out["result"].get("text") or ""))
            if isinstance(parsed, dict):
                visual = parsed
                summary["images_seen"] = len(data["images"])
                ops.append(out["operation_id"])
            else:
                summary["visual_note"] = "the image model's answer was not readable JSON"
        elif out.get("status") in ("deferred", "stopped_by_controls", "not_reserved"):
            summary["status"] = f"look_{out.get('status')}"
            return summary
        else:
            summary["visual_note"] = f"visual analysis {out.get('status')}"
    elif not req.image_backend:
        summary["visual_note"] = "text-only: no image backend authorized for this run"
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": "subscription_usage",
            "workflow": PROFILE_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/profile",
            "payload": {
                "prompt": profile_prompt(req.subject_kind, data, visual),
                "system_prompt": SYSTEM,
                "json_schema": Profile.model_json_schema(),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": PROFILE_WORKFLOW,
            },
        }
    )
    if out.get("status") != "succeeded":
        summary["status"] = f"profile_{out.get('status')}"
        return summary
    try:
        prof = Profile.model_validate(out["result"].get("structured_output"))
    except ValidationError as exc:
        summary["status"] = "profile_invalid"
        summary["error"] = str(exc.errors(include_url=False))[:500]
        return summary
    ops.append(out["operation_id"])
    full = prof.model_dump() | {"measured": data["local"], "visual_analysis": visual}
    version = store_profile_step(asdict(req), full, visual is not None, data["member_ids"], ops)
    summary.update(status="done", version=version, visual=visual is not None)
    return summary
