"""Topic discovery for themed art, for example gym apparel (ADR 0019).

How topics are found and chosen:
1. Discovery (reasoning backend): for a niche and an audience, the model proposes topics
   across fixed categories (anime training arcs and power moments, mythology and legends,
   combat and martial-arts culture, iron-sport culture, animals and beasts, original
   concepts), each with why it resonates, visual motifs, original phrases, its IP basis
   and an original route that evokes it without using anyone's characters. It is told
   every topic already in the library so it proposes new ground.
2. Storage: topics are kept per niche with the model's resonance score (1-5, a judgement)
   and how often they have been used.
3. Picking is code: a score favours resonance and penalises use (recently and often used
   topics sink), and picks round-robin across categories so one kind of topic cannot take
   over a run.

Topics come from the model's knowledge, not from live trend data; popularity claims are
labelled speculation. Fan-art topics produce exploration-only artwork; the original route
is how a topic becomes something that could be sold after a person's rights review.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.ops.dispatch import dispatch

WORKFLOW = "topic_discovery"
PROMPT_VERSION = "topics-v1"

CATEGORIES = (
    "anime_training_arc",
    "anime_power_moment",
    "mythology_legend",
    "martial_arts_combat",
    "iron_sport_culture",
    "beast_animal",
    "history_warrior",
    "original_concept",
)

NICHES: dict[str, str] = {
    "gym_apparel": "Gym and strength-training apparel (tees, hoodies, tanks, stringers, "
    "caps) for people who lift, train combat sports or run hard. Designs must read from a "
    "distance, look bold on black, and carry discipline, struggle, power and becoming "
    "stronger. Typical placements: big back print, chest hit, sleeve.",
}

SYSTEM_PROMPT = (
    "You are a creative researcher for an apparel studio. You know anime, manga, games, "
    "mythology and training culture deeply. You propose topics an artist can turn into "
    "striking designs. You are honest about intellectual property: anything from an "
    "existing franchise is fan art and names its owner, and you always give an original "
    "route that captures the same feeling with invented characters and no protected "
    "names, logos or quotes. The original route also drops the source's signature moves, "
    "routines, catchphrases, costumes and hairstyles. A topic marked original or "
    "public_domain must not name a real person, gym, brand, company or trademark; a topic "
    "built on one is reference_inspired. Reply with JSON that matches the schema and "
    "nothing else."
)


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=80)
    category: Literal[
        "anime_training_arc",
        "anime_power_moment",
        "mythology_legend",
        "martial_arts_combat",
        "iron_sport_culture",
        "beast_animal",
        "history_warrior",
        "original_concept",
    ]
    franchise: str = Field(default="", max_length=80)
    owner: str = Field(default="", max_length=80)
    why_it_resonates: str = Field(min_length=20, max_length=400)
    visual_motifs: list[str] = Field(min_length=2, max_length=6)
    original_phrases: list[str] = Field(default_factory=list, max_length=4)
    ip_basis: Literal["original", "fan_art", "public_domain", "reference_inspired"]
    original_route: str = Field(min_length=20, max_length=400)
    resonance: int = Field(ge=1, le=5)
    popularity_note: str = Field(default="", max_length=200)


class _Topics(BaseModel):
    topics: list[Topic]


def topics_json_schema(n: int) -> dict[str, Any]:
    item = Topic.model_json_schema()
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["topics"],
        "properties": {"topics": {"type": "array", "minItems": 1, "maxItems": n, "items": item}},
    }


def build_prompt(niche: str, count: int, known: list[str], direction: str = "") -> str:
    parts = [
        f"Niche: {NICHES.get(niche, niche)}",
        f"Propose {count} topics, spread across these categories: {', '.join(CATEGORIES)}. "
        "Favour specific, emotionally loaded moments over generic subjects (a training "
        "montage at its lowest point, a power awakening, a mythic labour) and topics a "
        "dedicated fan would recognise but a casual buyer still finds striking.",
        "For franchise topics set ip_basis 'fan_art' and name the franchise and its owner. "
        "original_route always describes an original design that evokes the topic with "
        "invented characters, symbols and words (no protected names, logos or quotes). "
        "original_phrases are short original slogans, never quotes from a work.",
        "resonance is your judgement (1-5) of how strongly gym-goers would connect with "
        "it. popularity_note may describe why it is popular; it is speculation.",
    ]
    if known:
        parts.append(
            "Already in the library, propose different ones: " + "; ".join(known[:120]) + "."
        )
    if direction:
        parts.append(f"Direction: {direction}")
    return "\n\n".join(parts)


def _norm(name: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in name).split())


@dataclass(frozen=True)
class TopicRequest:
    business_id: str
    environment: str
    niche: str
    count: int
    backend: str
    model: str
    category: str
    idempotency_key: str
    known: tuple[str, ...] = ()
    direction: str = ""
    effort: str | None = None


@DBOS.step()
def store_topics_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, int]:
    req = TopicRequest(**req_fields)
    try:
        topics = _Topics.model_validate(result.get("structured_output")).topics
    except ValidationError:
        return {"stored": 0, "repeats": 0, "invalid": 1}
    known = {_norm(k) for k in req.known}
    stored = repeats = 0
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        for t in topics:
            if _norm(t.name) in known:
                repeats += 1
                continue
            if t.ip_basis == "fan_art" and not (t.franchise and t.owner):
                repeats += 1  # unusable: fan art must name what it draws on
                continue
            known.add(_norm(t.name))
            cur = conn.execute(
                """INSERT INTO art_topic (business_id, niche, name, category, spec, ip_basis,
                       resonance, operation_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT DO NOTHING""",
                (
                    UUID(req.business_id),
                    req.niche,
                    t.name,
                    t.category,
                    Jsonb(t.model_dump() | {"prompt_version": PROMPT_VERSION}),
                    t.ip_basis,
                    t.resonance,
                    UUID(operation_id),
                ),
            )
            stored += cur.rowcount
    return {"stored": stored, "repeats": repeats, "invalid": 0}


@DBOS.workflow()
def discover_topics(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = TopicRequest(**req_fields)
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
                "prompt": build_prompt(req.niche, req.count, list(req.known), req.direction),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": topics_json_schema(req.count),
                "model": req.model,
                "effort": req.effort,
                "workflow": WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        return {"status": outcome.get("status")}
    counts = store_topics_step(dict(req.__dict__), outcome["operation_id"], outcome["result"])
    return {"status": "stored" if not counts["invalid"] else "unusable_output", **counts}


def score(resonance: int, used_count: int, days_since_use: float | None) -> float:
    """Resonance discounted by use: more uses lower it for good, a recent use lowers it
    further for about a month (a topic used today keeps a quarter of its appeal)."""
    recency = 1.0 if days_since_use is None else min(1.0, 0.25 + days_since_use / 40)
    return resonance * recency / (1 + used_count)


def pick(
    conn: psycopg.Connection,
    business_id: UUID,
    niche: str,
    n: int,
    route: Literal["any", "original", "fan_art"] = "any",
) -> list[dict[str, Any]]:
    """Choose n topics: best score first, round-robin across categories."""
    rows = conn.execute(
        """SELECT id, name, category, spec, ip_basis, resonance, used_count,
                  extract(epoch FROM now() - last_used_at) / 86400
           FROM art_topic WHERE business_id = %s AND niche = %s AND status = 'active'""",
        (business_id, niche),
    ).fetchall()
    if route == "original":
        rows = [r for r in rows if r[4] != "fan_art" or r[3].get("original_route")]
    elif route == "fan_art":
        rows = [r for r in rows if r[4] == "fan_art"]
    by_cat: dict[str, list[tuple[float, Any]]] = {}
    for r in rows:
        days = None if r[7] is None else float(r[7])
        by_cat.setdefault(r[2], []).append((score(r[5], r[6], days), r))
    for items in by_cat.values():
        items.sort(key=lambda x: (-x[0], x[1][1]))
    order = sorted(by_cat, key=lambda c: -by_cat[c][0][0])
    chosen: list[dict[str, Any]] = []
    while len(chosen) < n and any(by_cat.values()):
        for cat in order:
            if by_cat[cat] and len(chosen) < n:
                s, r = by_cat[cat].pop(0)
                chosen.append(
                    {
                        "id": str(r[0]),
                        "name": r[1],
                        "category": r[2],
                        "spec": r[3],
                        "ip_basis": r[4],
                        "score": round(s, 2),
                    }
                )
    return chosen


def mark_used(conn: psycopg.Connection, topic_ids: list[str]) -> None:
    conn.execute(
        """UPDATE art_topic SET used_count = used_count + 1, last_used_at = now()
           WHERE id = ANY(%s::uuid[])""",
        (topic_ids,),
    )


def reserve(
    conn: psycopg.Connection,
    business_id: UUID,
    niche: str,
    n: int,
    route: Literal["any", "original", "fan_art"] = "any",
) -> list[dict[str, Any]]:
    """Pick topics and mark them used in one transaction, before any art is made.

    A lock per niche serialises overlapping runs, so two runs never take the same topics,
    and a run that fails later has still used its topics (they recover with time)."""
    with conn.transaction():
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext('art_topic:' || %s || ':' || %s))",
            (str(business_id), niche),
        )
        chosen = pick(conn, business_id, niche, n, route=route)
        mark_used(conn, [t["id"] for t in chosen])
    return chosen


def topic_route(topic: dict[str, Any], route: str) -> Literal["original", "fan_art"]:
    """How this topic is drawn in this run. `any` draws fan-art topics as fan art."""
    if topic["ip_basis"] == "fan_art" and route in ("fan_art", "any"):
        return "fan_art"
    return "original"


def art_direction(topics: list[dict[str, Any]], route: str) -> str:
    """Extra direction for art briefs: one brief per topic, in the given order."""
    lines = []
    for n, t in enumerate(topics, start=1):
        s = t["spec"]
        if topic_route(t, route) == "fan_art":
            how = f"Fan art of {s['franchise']} (owner {s['owner']}); name it in ip_references."
        else:
            how = (
                f"Original only: {s['original_route']} No protected names, logos, quotes, "
                "signature moves, routines or costumes, and no real brand or gym names. The "
                "character must not be recognisable as the source's: change the silhouette, "
                "hairstyle, outfit, pose and signature attack, and say so in the render "
                "prompt."
            )
        phrases = "; ".join(s.get("original_phrases") or []) or "none"
        lines.append(
            f"{n}. Topic '{t['name']}' ({t['category']}): {s['why_it_resonates']} "
            f"Motifs: {', '.join(s['visual_motifs'])}. Possible original phrases: {phrases}. "
            f"{how}"
        )
    tail = (
        "Write one brief per topic, in this order, and set each brief's `topic` to the "
        "topic's exact name."
    )
    return "Topics for this run:\n" + "\n".join(lines) + "\n" + tail
