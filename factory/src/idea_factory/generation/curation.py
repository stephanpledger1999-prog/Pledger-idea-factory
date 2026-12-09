"""Theme curation: the model groups many narrow themes into broad ones (V-03).

Generation tends to suggest evocative collection names ("Still Saying Yes", "Quiet
Tribute") that no string match can group. Curation shows the model every active theme
with sample ideas and asks for broad groups; each group becomes (or reuses) one theme and
its members are merged into it. Every merge is a logged, undoable theme change that names
the operation that proposed it. Unmentioned themes stay as they are.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge.themes import create_theme, find_theme, merge_themes
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "theme_curation"
PROMPT_VERSION = "theme-curation-v2"

SYSTEM_PROMPT = (
    "You organize the idea library of a customization, engraving and printing business. "
    "You group narrow themes into broad, plainly named themes that a shop owner would use "
    "to browse ideas. Reply with JSON matching the schema and nothing else."
)


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=40)
    description: str = Field(min_length=10, max_length=200)
    members: list[str] = Field(min_length=1)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    groups: list[Group] = Field(min_length=1)


def plan_schema() -> dict[str, Any]:
    return Plan.model_json_schema()


@dataclass(frozen=True)
class CurationRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    effort: str | None = None
    target_themes: int = 15


def theme_overview(conn: psycopg.Connection, business_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT t.name, count(m.idea_id),
                  (array_agg(v.title ORDER BY v.title))[1:3]
           FROM theme t
           LEFT JOIN theme_membership m ON m.theme_id = t.id AND m.removed_at IS NULL
           LEFT JOIN idea i ON i.id = m.idea_id
           LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE t.business_id = %s AND t.status = 'active'
           GROUP BY t.id, t.name ORDER BY t.name""",
        (business_id,),
    ).fetchall()
    return [{"theme": r[0], "ideas": int(r[1]), "examples": [x for x in r[2] if x]} for r in rows]


def build_prompt(overview: list[dict[str, Any]], target: int) -> str:
    return (
        f"Here are the current themes, with idea counts and example idea titles:\n"
        f"{json.dumps(overview, ensure_ascii=False)}\n\n"
        f"Group them into about {target} broad themes. Name each group in plain words of "
        "two to four words that describe the kind of idea, occasion or customer (for "
        "example 'Memorial keepsakes', 'Church milestones', 'Business openings'), not a "
        "poetic collection name. Every current theme should appear in exactly one group's "
        "members, spelled exactly as given. Keep existing themes stable: when a theme "
        "already has a broad, plain name, keep that exact name as the group name and add "
        "narrower themes to it, rather than renaming or reshaping it."
    )


@dataclass
class ParsedPlan:
    plan: Plan | None
    errors: list[str]


def parse_plan(structured: Any, text: str | None, known: set[str]) -> ParsedPlan:
    data = structured
    if data is None and text:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            return ParsedPlan(None, [f"invalid json: {exc}"])
    try:
        plan = Plan.model_validate(data)
    except ValidationError as exc:
        return ParsedPlan(None, [str(e["msg"]) for e in exc.errors(include_url=False)])
    errors: list[str] = []
    seen: set[str] = set()
    for g in plan.groups:
        kept = []
        for m in g.members:
            if m not in known:
                errors.append(f"unknown theme {m!r} ignored")
            elif m in seen:
                errors.append(f"theme {m!r} listed twice; first group kept")
            else:
                kept.append(m)
                seen.add(m)
        g.members = kept
    plan.groups = [g for g in plan.groups if g.members]
    return ParsedPlan(plan if plan.groups else None, errors)


def apply_plan(
    conn: psycopg.Connection, business_id: UUID, plan: Plan, *, operation_id: str
) -> dict[str, Any]:
    """Create or reuse each group's theme and merge its members into it. Idempotent."""
    with conn.transaction():
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"curate:{operation_id}",)
        )
        marker = f"curation {operation_id}"
        done = conn.execute(
            "SELECT count(*) FROM theme_change WHERE business_id = %s AND reason LIKE %s",
            (business_id, f"%{marker}%"),
        ).fetchone()
        if done and done[0]:
            return {"merges": int(done[0]), "replayed": True}
        actor = f"{WORKFLOW}:{PROMPT_VERSION}"
        merges = created = 0
        for g in plan.groups:
            target = find_theme(conn, business_id, g.name)
            if target is None:
                target = create_theme(
                    conn,
                    business_id,
                    g.name,
                    actor=actor,
                    reason=f"group from {marker}",
                    description=g.description,
                )
                created += 1
            for member in g.members:
                source = find_theme(conn, business_id, member)
                if source is None or source == target:
                    continue
                merge_themes(
                    conn, source, target, actor=actor, reason=f"grouped into {g.name!r} by {marker}"
                )
                merges += 1
        return {"merges": merges, "created": created, "replayed": False}


@DBOS.step()
def apply_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    req = CurationRequest(**req_fields)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        known = {t["theme"] for t in theme_overview(conn, UUID(req.business_id))}
        parsed = parse_plan(result.get("structured_output"), result.get("text"), known)
        if parsed.plan is None:
            return {"status": "unusable_output", "errors": parsed.errors[:20]}
        applied = apply_plan(conn, UUID(req.business_id), parsed.plan, operation_id=operation_id)
        return {"status": "applied", "warnings": parsed.errors[:20], **applied}


@DBOS.step()
def overview_step(business_id: str) -> list[dict[str, Any]]:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        return theme_overview(conn, UUID(business_id))


@DBOS.workflow()
def curate_themes(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = CurationRequest(**req_fields)
    overview = overview_step(req.business_id)
    # Only curate when new themes pushed the count clearly past the target, so stable
    # themes are not reshaped on every run.
    if len(overview) <= req.target_themes + max(3, req.target_themes // 5):
        return {"status": "nothing_to_do", "themes": len(overview)}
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
                "prompt": build_prompt(overview, req.target_themes),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": plan_schema(),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status"), "detail": outcome.get("reason")}
    return apply_step(asdict(req), outcome["operation_id"], outcome["result"])
