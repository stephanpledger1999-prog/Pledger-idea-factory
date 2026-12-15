"""Slogans for one artwork, kept apart from the picture (ADR 0031).

"Keep artwork, try new slogans": the reasoning backend writes new slogan lines for an
existing artwork in a saved direction's tone. The artwork is never changed; slogans are
stored as `design_slogan` rows and set on a garment as their own text layer. One call per
request, through durable dispatch (controls, usage gates and routes apply).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.creative import ambition as amb
from idea_factory.knowledge import directions as dr
from idea_factory.knowledge import taste
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "slogan_writing"
PROMPT_VERSION = "slogans-v2"

SYSTEM_PROMPT = (
    "You are the copywriter of an independent streetwear and design studio. You write short, "
    "original lines that people would actually wear. You never reuse famous slogans, song "
    "lyrics, film quotes or trademarks. Reply with JSON that matches the provided schema and "
    "nothing else."
)


class SloganLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=60)
    why: str = Field(default="", max_length=200)


class SloganBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slogans: list[SloganLine] = Field(min_length=1, max_length=12)


@dataclass
class SloganRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    artwork_id: str
    prompt: str
    by: str
    direction_id: str | None = None
    project_id: str | None = None
    effort: str | None = None


def build_prompt(
    conn: psycopg.Connection,
    business: UUID,
    artwork_id: UUID,
    *,
    count: int,
    by: str,
    direction: dr.Direction | None,
    project_id: UUID | None,
    note: str = "",
) -> str:
    """Everything the copywriter needs, read once (the workflow itself never reads)."""
    row = conn.execute(
        "SELECT title, subject, style, mood, brief FROM artwork WHERE id = %s AND business_id = %s",
        (artwork_id, business),
    ).fetchone()
    if row is None:
        raise LookupError("no such artwork")
    title, subject, style, mood, brief = row
    brief = brief or {}
    concept = conn.execute(
        """SELECT concept FROM creative_concept
           WHERE artwork_id = %s OR id::text = %s LIMIT 1""",
        (artwork_id, str(brief.get("concept_id") or "")),
    ).fetchone()
    c = (concept[0] if concept else None) or {}
    tried = [s["text"] for s in dr.slogans(conn, artwork_id, project_id)]
    parts = [
        f"SLOGAN WRITING. Write {count} new slogan lines for this artwork. The artwork stays "
        "exactly as it is; each line is printed with it as separate lettering.",
        f"Artwork: {title}. Subject: {subject or brief.get('subject', '')}. Style: "
        f"{style or brief.get('style', '')}. Mood: {mood or brief.get('mood', '')}.",
    ]
    if c:
        parts.append(
            f"Its concept: {c.get('core_idea', '')} Message: {c.get('message', '')} "
            f"Audience: {c.get('audience', '')}"
        )
    if direction is not None:
        tone = direction.slogan_tone.strip() or "fits the artwork and its audience"
        parts.append(f"Creative direction “{direction.name}”. Slogan tone: {tone}.")
        if direction.avoid:
            parts.append(f"Avoid: {', '.join(direction.avoid)}.")
    feedback = dr.design_feedback(
        conn, artwork_id, project_id, direction.id if direction is not None else None
    )
    if feedback:
        parts.append(f"Feedback on this design so far: {'; '.join(feedback)}.")
    profiles = [(f"{by}'s taste", taste.profile(conn, business, actor=by))]
    if project_id is not None:
        profiles.append(
            ("The project's direction", taste.profile(conn, business, project_id=project_id))
        )
    liked: list[str] = []
    disliked: list[str] = []
    for _, p in profiles:
        v = p["aspects"].get("slogan") or {}
        liked += [x[0] for x in v.get("like", [])[:4]]
        disliked += [x[0] for x in v.get("dislike", [])[:4]]
    if liked:
        parts.append(f"Lines this person liked before (learn the reasons, do not copy): {liked}")
    if disliked:
        parts.append(f"Lines they found weak: {disliked}")
    if tried:
        parts.append(f"Already tried for this artwork (do not repeat or lightly reword): {tried}")
    if note.strip():
        parts.append(f"The person adds: {' '.join(note.split())[:300]}")
    parts.append(amb.SLOGAN_RULES)
    parts.append(
        "Explore different kinds of line across the set: a narrative fragment, a "
        "philosophical statement, an emotional observation, a line spoken from inside the "
        "story, culturally precise language. Never: "
        + ", ".join(f'"{g}"' for g in amb.GENERIC_SLOGANS[:14])
        + " or anything like them."
    )
    parts.append(
        "Rules: original lines only, under 9 words each, no famous slogans, lyrics, film "
        "quotes, brand names or trademarks. Make the lines genuinely different from each "
        "other (structure, angle, voice), not variations of one line. For each, `why` says "
        "in one sentence what the line adds to the artwork that the image does not already "
        'say. Return {"slogans": [...]}.'
    )
    return "\n\n".join(parts)


@DBOS.step()
def store_slogans_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> int:
    req = SloganRequest(**req_fields)
    try:
        batch = SloganBatch.model_validate(result.get("structured_output"))
    except ValidationError:
        return -1
    stored = 0
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        for s in batch.slogans:
            text = " ".join(s.text.split()).strip(" \"'“”")
            if not text or amb.generic_slogan(text):
                continue  # a generic motivational phrase is not kept (ADR 0038)
            cur = conn.execute(
                """INSERT INTO design_slogan (business_id, artwork_id, text, why, source,
                       direction_id, project_id, operation_id, created_by)
                   VALUES (%s, %s, %s, %s, 'written', %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (
                    UUID(req.business_id),
                    UUID(req.artwork_id),
                    text[:80],
                    s.why[:300],
                    UUID(req.direction_id) if req.direction_id else None,
                    UUID(req.project_id) if req.project_id else None,
                    UUID(operation_id),
                    req.by,
                ),
            )
            stored += cur.rowcount
    return stored


@DBOS.workflow()
def slogan_writing(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = SloganRequest(**req_fields)
    outcome = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {
                "prompt": req.prompt,
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": SloganBatch.model_json_schema(),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status"), "stored": 0}
    stored = store_slogans_step(dict(req.__dict__), outcome["operation_id"], outcome["result"])
    if stored < 0:
        return {"status": "unusable_output", "stored": 0}
    return {"status": "written", "stored": stored}
