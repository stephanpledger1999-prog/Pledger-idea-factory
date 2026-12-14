"""Rewrite one brand identity section with the reasoning backend (ADR 0037).

One call per request through durable dispatch (controls, usage gates and routes apply). The
result is stored as a new version of that section only, marked as an AI draft and NOT made
current: the person compares it and chooses. A section locked against AI is never written,
even if it was locked while the call ran.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge import brand_studio as bs
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "brand_writing"

SYSTEM_PROMPT = (
    "You are the creative director of an independent apparel brand studio. You rewrite one "
    "section of a brand's identity at a time, keeping it consistent with everything else the "
    "brand has decided. You write plainly and specifically; no clichés, no famous slogans, "
    "lyrics or trademarks. Reply with JSON that matches the provided schema and nothing else."
)


class Swatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    name: str = Field(default="", max_length=60)
    role: str = Field(default="", max_length=60)


class Font(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(default="", max_length=60)
    family: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=300)


class SectionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(default="", max_length=4000)
    items: list[str] = Field(default_factory=list, max_length=24)
    swatches: list[Swatch] = Field(default_factory=list, max_length=12)
    fonts: list[Font] = Field(default_factory=list, max_length=6)
    why: str = Field(default="", max_length=400)


SHAPE = {
    "text": 'Fill "text" with one short line.',
    "longtext": 'Fill "text" with a few short paragraphs.',
    "list": 'Fill "items" with short entries, one idea each.',
    "palette": 'Fill "swatches" with hex colours, a name and a role for each.',
    "fonts": 'Fill "fonts" with a role, a family (a real, licensable typeface or a '
    "description of custom lettering) and notes for each.",
}


@dataclass
class SectionRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    brand_id: str
    section: str
    prompt: str
    by: str
    effort: str | None = None


def build_prompt(
    conn: psycopg.Connection, business: UUID, brand: UUID, section: str, instruction: str
) -> str:
    if section not in bs.SECTION:
        raise LookupError(f"no section {section!r}")
    if bs.section_locked(conn, brand, section):
        raise bs.LockedError(f"{bs.SECTION[section].label} is locked against AI changes")
    spec = bs.SECTION[section]
    cur = bs.current_sections(conn, brand)
    guide = bs.brand_guidance(conn, business, brand)["text"]
    others = []
    for key, other in bs.SECTION.items():
        if key == section or not cur.get(key):
            continue
        lock = " [LOCKED: final]" if bs.section_locked(conn, brand, key) else ""
        others.append(f"- {other.label}{lock}: {json.dumps(cur[key], ensure_ascii=False)}")
    parts = [
        f"BRAND SECTION. Rewrite the brand's “{spec.label}” section ({spec.help}).",
        "Everything the brand has decided so far (keep consistent with it; locked sections "
        "are final):\n" + guide,
        "Every other identity section as it stands now:\n" + ("\n".join(others) or "(none yet)"),
        f"The current “{spec.label}”: {cur.get(section) or 'not written yet'}",
    ]
    if instruction.strip():
        parts.append(
            "The person asks (change what they ask, keep the rest): "
            + " ".join(instruction.split())[:800]
        )
    parts.append(SHAPE[spec.kind] + ' Leave other fields empty. "why" says in one sentence '
                 "what changed and why.")  # fmt: skip
    return "\n\n".join(parts)


@DBOS.step()
def store_section_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> int:
    req = SectionRequest(**req_fields)
    try:
        draft = SectionDraft.model_validate(result.get("structured_output"))
    except ValidationError:
        return -1
    content = draft.model_dump(exclude={"why"})
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn, conn.transaction():
        conn.execute("SELECT set_config('app.business_id', %s, true)", (req.business_id,))
        try:
            return bs.save_section(
                conn,
                UUID(req.business_id),
                UUID(req.brand_id),
                req.section,
                content,
                source="ai",
                by=req.by,
                note=("AI draft: " + draft.why)[:500],
                operation_id=UUID(operation_id),
                make_current=False,
            )
        except bs.LockedError:
            return -2
        except bs.BrandError:
            return -1


@DBOS.workflow()
def brand_section_writing(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = SectionRequest(**req_fields)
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
                "json_schema": SectionDraft.model_json_schema(),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status"), "version": None}
    v = store_section_step(dict(req.__dict__), outcome["operation_id"], outcome["result"])
    if v == -2:
        return {"status": "locked", "version": None}
    if v < 0:
        return {"status": "unusable_output", "version": None}
    return {"status": "written", "version": v}
