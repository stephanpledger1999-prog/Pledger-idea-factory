"""Development: qualified -> developed -> human review (pipeline layers 3 and 4, ADR 0008).

1. The reasoning backend writes a development packet for one qualified idea: the refined
   concept, a product specification, the capabilities it needs (with their class; no
   equipment is assumed owned), variants, a visual brief, production steps, cost estimates
   and a price hypothesis (both labelled), risks, open questions and the next validation
   step. The packet is stored as a version and the idea moves to `developed`.
2. Sending to review is code, not the model: the best developed ideas move to
   `human_review` only while the weekly review capacity has room (default 10 a week, the
   same setting and count the command center uses), and a Markdown packet is written for
   the person reviewing.

Nothing here authorizes production, purchases or contact with anyone.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge.ideas import Layer, move_layer
from idea_factory.ops.dispatch import dispatch

WORKFLOW = "development"
PROMPT_VERSION = "develop-v1"
DEFAULT_REVIEW_CAPACITY = 10
MIN_MARKUP = 2.0  # below this, a packet's low price is flagged as a thin margin

SYSTEM_PROMPT = (
    "You are the product development lead of a small creative manufacturing studio. You "
    "turn a promising idea into a plan a maker could follow. Be concrete. Never present "
    "a guess as a fact: costs are estimates, prices are speculation, and the studio owns "
    "no equipment until someone verifies it. Reply with JSON that matches the provided "
    "schema and nothing else."
)


class Capability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability: str = Field(min_length=3, max_length=120)
    capability_class: Literal["current", "planned", "future_experimental", "outsourced"]
    note: str = Field(default="", max_length=200)


class CostLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: str = Field(min_length=2, max_length=120)
    estimate_usd: float = Field(ge=0)
    basis: str = Field(min_length=5, max_length=200)


class Packet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refined_concept: str = Field(min_length=60, max_length=1500)
    audience: str = Field(min_length=10, max_length=300)
    product_spec: str = Field(min_length=40, max_length=1200)
    materials: list[str] = Field(min_length=1, max_length=10)
    capabilities: list[Capability] = Field(min_length=1, max_length=8)
    variants: list[str] = Field(default_factory=list, max_length=6)
    personalization: str = Field(default="", max_length=400)
    visual_brief: str = Field(min_length=40, max_length=800)
    production_steps: list[str] = Field(min_length=2, max_length=12)
    unit_cost_estimate: list[CostLine] = Field(min_length=1, max_length=10)
    price_hypothesis_usd: list[float] = Field(min_length=2, max_length=2)
    risks: list[str] = Field(min_length=1, max_length=8)
    open_questions: list[str] = Field(min_length=1, max_length=8)
    next_validation_step: str = Field(min_length=10, max_length=300)


def packet_json_schema() -> dict[str, Any]:
    return Packet.model_json_schema()


def build_prompt(idea: dict[str, Any], profile: str) -> str:
    return "\n\n".join(
        [
            f"Business profile:\n{profile}",
            f"Idea ({idea['lane']} lane, {idea['product_type']}): {idea['title']}\n"
            f"{idea['summary']}\n{idea['description']}",
            f"Reviewer score {idea['overall']}: {idea['rationale']}",
            *(
                [
                    "A person reviewed the previous plan and sent it back with this note. "
                    f"Revise the plan to answer it: {idea['reviewer_note']}"
                ]
                if idea.get("reviewer_note")
                else []
            ),
            "Write the development packet. capability_class: 'current' only if the profile "
            "says the capability is verified; otherwise 'planned', 'future_experimental' or "
            "'outsourced' (a partner would make it). unit_cost_estimate lines are estimates "
            "with their basis; price_hypothesis_usd is [low, high] and is speculation. "
            "next_validation_step is the cheapest way to learn whether anyone wants it, "
            "without spending money or contacting anyone until a person approves.",
        ]
    )


_LATEST_PACKET = """SELECT packet, created_at FROM idea_development
                    WHERE idea_id = i.id ORDER BY version DESC LIMIT 1"""
# The latest "return" decision made after the latest packet, if any.
_RETURNED_SINCE_PACKET = """SELECT rd.note FROM review_decision rd
                    WHERE rd.idea_id = i.id AND rd.decision = 'return'
                      AND rd.created_at > coalesce(d.created_at, '-infinity')
                    ORDER BY rd.id DESC LIMIT 1"""


def candidates(conn: psycopg.Connection, business_id: UUID, limit: int) -> list[dict[str, Any]]:
    """Qualified ideas without a packet, and developed ideas a reviewer sent back after their
    latest packet (they get a new version that answers the reviewer); best score first."""
    rows = conn.execute(
        f"""SELECT i.id, i.lane::text, v.title, v.summary,
                  coalesce(v.body->>'description', ''),
                  coalesce((SELECT f.value FROM idea_facet f WHERE f.idea_id = i.id
                            AND f.facet = 'product_type' ORDER BY f.value LIMIT 1), 'other'),
                  s.overall, s.rationale, r.note
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           LEFT JOIN LATERAL (SELECT overall, rationale FROM idea_score
                              WHERE idea_id = i.id ORDER BY id DESC LIMIT 1) s ON true
           LEFT JOIN LATERAL ({_LATEST_PACKET}) d ON true
           LEFT JOIN LATERAL ({_RETURNED_SINCE_PACKET}) r ON true
           WHERE i.business_id = %s AND i.status = 'active'
             AND ((i.layer = 'qualified' AND d.created_at IS NULL)
                  OR (i.layer = 'developed' AND r.note IS NOT NULL))
           ORDER BY s.overall DESC NULLS LAST, i.created_at LIMIT %s""",  # noqa: S608
        (business_id, limit),
    ).fetchall()
    return [
        {
            "idea_id": str(r[0]),
            "lane": r[1],
            "title": r[2],
            "summary": r[3],
            "description": r[4][:1500],
            "product_type": r[5],
            "overall": str(r[6]) if r[6] is not None else "none",
            "rationale": r[7] or "",
            "reviewer_note": r[8] or "",
        }
        for r in rows
    ]


@dataclass(frozen=True)
class DevelopRequest:
    business_id: str
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    idea: dict[str, Any]
    profile: str
    effort: str | None = None


@DBOS.step()
def store_packet_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    req = DevelopRequest(**req_fields)
    try:
        packet = Packet.model_validate(result.get("structured_output"))
    except ValidationError as exc:
        return {"error": str(exc.errors(include_url=False))[:800]}
    low, high = sorted(packet.price_hypothesis_usd)
    data = packet.model_dump() | {
        "price_hypothesis_usd": [low, high],
        "provenance": {
            "unit_cost_estimate": "estimate",
            "price_hypothesis_usd": "speculation",
            "capabilities": "no equipment assumed owned",
        },
    }
    idea_id = UUID(req.idea["idea_id"])
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        found = conn.execute(
            "SELECT version FROM idea_development WHERE operation_id = %s",
            (UUID(operation_id),),
        ).fetchone()
        if found is None:
            with conn.transaction():
                version = conn.execute(
                    "SELECT coalesce(max(version), 0) + 1 FROM idea_development WHERE idea_id = %s",
                    (idea_id,),
                ).fetchone()
                assert version is not None  # noqa: S101
                conn.execute(
                    """INSERT INTO idea_development (idea_id, business_id, version, packet,
                           prompt_version, operation_id) VALUES (%s, %s, %s, %s, %s, %s)""",
                    (
                        idea_id,
                        UUID(req.business_id),
                        version[0],
                        Jsonb(data),
                        PROMPT_VERSION,
                        UUID(operation_id),
                    ),
                )
        layer = conn.execute("SELECT layer FROM idea WHERE id = %s", (idea_id,)).fetchone()
        if layer is None or layer[0] != Layer.QUALIFIED.value:
            # A revised packet for a returned idea (it stays developed), a retry, or a
            # person moved it meanwhile: the packet is kept, the layer is left alone.
            return {"stored": True, "moved": False}
        move_layer(
            conn,
            idea_id,
            Layer.DEVELOPED,
            reason=f"{PROMPT_VERSION} packet written; next: {packet.next_validation_step}",
            actor=WORKFLOW,
        )
    return {"stored": True, "moved": True}


@DBOS.workflow()
def develop_idea(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = DevelopRequest(**req_fields)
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
                "prompt": build_prompt(req.idea, req.profile),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": packet_json_schema(),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status")}
    stored = store_packet_step(dict(req.__dict__), outcome["operation_id"], outcome["result"])
    if "error" in stored:
        return {"status": "unusable_output", "error": stored["error"]}
    return {"status": "developed"}


def review_room(conn: psycopg.Connection, business_id: UUID, capacity: int) -> int:
    """Slots left this week: capacity minus ideas sent to review in the last 7 days."""
    row = conn.execute(
        """SELECT count(*) FROM idea_layer_event WHERE business_id = %s
           AND to_layer = 'human_review' AND created_at > now() - interval '7 days'""",
        (business_id,),
    ).fetchone()
    return max(0, capacity - (int(row[0]) if row else 0))


def send_to_review(
    conn: psycopg.Connection, business_id: UUID, capacity: int, limit: int, actor: str
) -> list[dict[str, Any]]:
    """Move the best developed ideas to human review, within the weekly capacity.

    One transaction under the same advisory lock the command center takes, so the app and
    this command cannot both take the last slot. Ideas sent back since their latest packet
    wait for a revised packet instead of going straight back."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('review_capacity'))")
        return _send_locked(conn, business_id, capacity, limit, actor)


def _send_locked(
    conn: psycopg.Connection, business_id: UUID, capacity: int, limit: int, actor: str
) -> list[dict[str, Any]]:
    room = min(limit, review_room(conn, business_id, capacity))
    if room <= 0:
        return []
    rows = conn.execute(
        f"""SELECT i.id, v.title, i.lane::text, s.overall, d.packet
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           JOIN LATERAL ({_LATEST_PACKET}) d ON true
           LEFT JOIN LATERAL ({_RETURNED_SINCE_PACKET}) r ON true
           LEFT JOIN LATERAL (SELECT overall FROM idea_score WHERE idea_id = i.id
                              ORDER BY id DESC LIMIT 1) s ON true
           WHERE i.business_id = %s AND i.status = 'active' AND i.layer = 'developed'
             AND r.note IS NULL
           ORDER BY s.overall DESC NULLS LAST, i.created_at LIMIT %s""",  # noqa: S608
        (business_id, room),
    ).fetchall()
    sent = []
    for idea_id, title, lane, score, packet in rows:
        move_layer(
            conn,
            idea_id,
            Layer.HUMAN_REVIEW,
            reason=f"developed, score {score}; weekly review capacity {capacity}",
            actor=actor,
        )
        sent.append(
            {"idea_id": str(idea_id), "title": title, "lane": lane, "score": score, **packet}
        )
    return sent


def _money(x: float | Decimal) -> str:
    return f"${float(x):,.2f}"


def packet_markdown(items: list[dict[str, Any]]) -> str:
    out = [
        "# Review packet",
        "",
        "Each idea below was scored, developed and sent for your review by the factory. "
        "Scores are a model's judgement, costs are estimates and prices are speculation; "
        "none of it is evidence of demand. Approving here is not a production authorization.",
    ]
    for n, it in enumerate(items, start=1):
        costs = sum(c["estimate_usd"] for c in it["unit_cost_estimate"])
        low, high = it["price_hypothesis_usd"]
        out += [
            "",
            f"## {n}. {it['title']}",
            f"Lane: {it['lane']} · score {it['score']} · idea `{it['idea_id']}`",
            "",
            it["refined_concept"],
            "",
            f"**For:** {it['audience']}",
            f"**Product:** {it['product_spec']}",
            f"**Materials:** {', '.join(it['materials'])}",
            "**Needs:** "
            + "; ".join(
                f"{c['capability']} ({c['capability_class'].replace('_', ' ')})"
                for c in it["capabilities"]
            ),
            f"**Unit cost (estimate):** {_money(costs)} · **price (speculation):** "
            f"{_money(low)} to {_money(high)}",
            *(
                [
                    f"**Margin warning:** the low price is under {MIN_MARKUP:g} times the "
                    "estimated unit cost; at that price the idea barely covers its costs."
                ]
                if costs and low < MIN_MARKUP * costs
                else []
            ),
            f"**Visual:** {it['visual_brief']}",
            "**Risks:** " + "; ".join(it["risks"]),
            "**Open questions:** " + "; ".join(it["open_questions"]),
            f"**Cheapest next test:** {it['next_validation_step']}",
        ]
    return "\n".join(out) + "\n"


def write_packet(items: list[dict[str, Any]], out_dir: Path, stamp: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"review-packet-{stamp}.md"
    path.write_text(packet_markdown(items), "utf-8")
    return path
