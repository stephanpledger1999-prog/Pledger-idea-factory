"""Structural labels for ideas, and structural repetition (ADR 0018).

Wording-based similarity cannot see that "engraved tag set for retired K9 handlers" and
"embroidered patch set for retired firefighters" are the same idea shape. A separate
labelling pass (not the generator) assigns each idea a structure, and ideas are compared
on that structure.

Signature = archetype | personalization | object count | audience specificity |
value driver | product type. An idea is a *structural repeat* when at least
`REPEAT_AFTER` earlier ideas share its full signature.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, ConfigDict, Field

REPEAT_AFTER = 5

Archetype = Literal[
    "personalized_keepsake",  # an object whose main value is names, dates, photos
    "matched_set_or_bundle",  # several objects sold together as a set or kit
    "standalone_artwork",  # art valued for itself
    "art_led_product",  # an everyday product carrying original art
    "signature_design_object",  # a distinctive non-personalized design
    "functional_innovation",  # a new mechanism, function or category
    "apparel_graphic",  # graphic decoration on garments or headwear
    "garment_construction",  # an original garment or headwear construction
    "collection",  # several distinct products sharing one design language
    "brand_concept",  # a whole brand
    "service_or_program",  # a service, subscription, program or business model
    "experience_or_event",  # an event, workshop or installation
    "signage_or_display",  # signs, displays, wayfinding
    "material_or_process_play",  # an unusual use of a material or process
    "other",
]
Personalization = Literal["none", "name_or_text", "photo_or_likeness", "custom_design", "data"]
ObjectCount = Literal["one", "two", "three_plus", "none"]
AudienceSpecificity = Literal["broad", "segment", "niche"]
ValueDriver = Literal[
    "sentimental",
    "aesthetic",
    "functional",
    "status_luxury",
    "identity_belonging",
    "humor_play",
    "business_utility",
    "collectible",
]
NoveltyAxis = Literal[
    "none",
    "new_audience",
    "new_occasion",
    "new_object",
    "new_material",
    "new_process",
    "new_combination",
    "new_business_model",
    "new_art",
]

PROMPT_VERSION = "structure-label-v1"
SYSTEM_PROMPT = (
    "You label the structure of product and creative ideas so that repeated idea shapes "
    "can be detected even when the wording differs. Judge the shape, not the topic. "
    "Reply with JSON that matches the provided schema and nothing else."
)


class StructureLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int = Field(ge=0)
    archetype: Archetype
    personalization: Personalization
    object_count: ObjectCount
    audience_specificity: AudienceSpecificity
    value_driver: ValueDriver
    novelty_axis: NoveltyAxis


class _Labels(BaseModel):
    labels: list[StructureLabel]


def labels_json_schema(n: int) -> dict[str, Any]:
    item = StructureLabel.model_json_schema()
    defs = item.pop("$defs", {})
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["labels"],
        "properties": {"labels": {"type": "array", "minItems": n, "maxItems": n, "items": item}},
        "$defs": defs,
    }


def build_label_prompt(items: list[dict[str, Any]]) -> str:
    lines = [
        "Label the structure of each idea below. Definitions:",
        "- archetype: the kind of thing it fundamentally is (a personalized keepsake, a "
        "matched set or bundle of several objects, standalone artwork, an everyday product "
        "carrying original art, a signature non-personalized design, a functional "
        "innovation, an apparel graphic, an original garment construction, a collection, a "
        "brand concept, a service or program, an experience, signage, a material or "
        "process play, other). A 'set' of a tag + a box + a card is matched_set_or_bundle.",
        "- personalization: what is customized per buyer, if anything.",
        "- object_count: how many distinct physical objects are sold together.",
        "- audience_specificity: broad (most people), segment (a large group such as "
        "parents or businesses) or niche (a narrow group such as retired K9 handlers).",
        "- value_driver: the main reason someone buys it.",
        "- novelty_axis: what is new about it compared with common products, or none.",
        "Return one label per idea, with ref equal to the idea's ref number.",
        "",
    ]
    for it in items:
        lines.append(f"ref {it['ref']}: {it['title']} [{it['product_type']}] - {it['summary']}")
    return "\n".join(lines)


def parse_labels(data: Any, refs: set[int]) -> list[StructureLabel]:
    labels = _Labels.model_validate(data).labels
    return [lab for lab in labels if lab.ref in refs]


def signature(label: StructureLabel | dict[str, Any], product_type: str) -> str:
    d = label.model_dump() if isinstance(label, StructureLabel) else label
    return "|".join(
        [
            d["archetype"],
            d["personalization"],
            d["object_count"],
            d["audience_specificity"],
            d["value_driver"],
            product_type,
        ]
    )


def describe(sig: str) -> str:
    """Plain words for a signature, used to steer the generator away from it."""
    arche, pers, count, aud, value, ptype = sig.split("|")
    bits = [arche.replace("_", " ")]
    if pers != "none":
        bits.append(f"personalized with {pers.replace('_', ' ')}")
    if count in ("two", "three_plus"):
        bits.append("sold as several objects together")
    bits.append(f"for a {aud} audience")
    bits.append(f"bought for {value.replace('_', ' ')} value")
    bits.append(f"({ptype.replace('_', ' ')})")
    return " ".join(bits)


def store_labels(
    conn: psycopg.Connection,
    business_id: UUID,
    labels: list[StructureLabel],
    ref_to_idea: dict[int, tuple[UUID, str]],
    *,
    labelled_by: str,
    operation_id: UUID | None,
) -> int:
    n = 0
    for lab in labels:
        idea_id, ptype = ref_to_idea[lab.ref]
        cur = conn.execute(
            """INSERT INTO idea_structure (idea_id, business_id, archetype, personalization,
                   object_count, audience_specificity, value_driver, novelty_axis, signature,
                   labelled_by, prompt_version, operation_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (idea_id) DO NOTHING""",
            (
                idea_id,
                business_id,
                lab.archetype,
                lab.personalization,
                lab.object_count,
                lab.audience_specificity,
                lab.value_driver,
                lab.novelty_axis,
                signature(lab, ptype),
                labelled_by,
                PROMPT_VERSION,
                operation_id,
            ),
        )
        n += cur.rowcount
    return n


def unlabelled(conn: psycopg.Connection, business_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT i.id, v.title, v.summary,
                  coalesce((SELECT f.value FROM idea_facet f WHERE f.idea_id = i.id
                            AND f.facet = 'product_type' ORDER BY f.value LIMIT 1), 'other')
           FROM idea i JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE i.business_id = %s AND i.status = 'active'
             AND NOT EXISTS (SELECT 1 FROM idea_structure s WHERE s.idea_id = i.id)
           ORDER BY i.created_at LIMIT %s""",
        (business_id, limit),
    ).fetchall()
    return [
        {"ref": n, "idea_id": r[0], "title": r[1], "summary": r[2], "product_type": r[3]}
        for n, r in enumerate(rows)
    ]


@dataclass
class StructureStats:
    labelled: int
    structures: int
    effective_structures: float
    top_share: float
    top: list[tuple[str, int]]
    repeats: set[UUID]


def stats(conn: psycopg.Connection, business_id: UUID) -> StructureStats:
    rows = conn.execute(
        """SELECT s.idea_id, s.signature FROM idea_structure s JOIN idea i ON i.id = s.idea_id
           WHERE s.business_id = %s AND i.status = 'active' ORDER BY i.created_at, i.id""",
        (business_id,),
    ).fetchall()
    seen: Counter[str] = Counter()
    repeats: set[UUID] = set()
    for idea_id, sig in rows:
        if seen[sig] >= REPEAT_AFTER:
            repeats.add(idea_id)
        seen[sig] += 1
    total = len(rows)
    entropy = -sum((c / total) * math.log(c / total) for c in seen.values()) if total else 0.0
    top = seen.most_common(8)
    return StructureStats(
        labelled=total,
        structures=len(seen),
        effective_structures=math.exp(entropy) if total else 0.0,
        top_share=(top[0][1] / total) if total else 0.0,
        top=top,
        repeats=repeats,
    )


def overused(conn: psycopg.Connection, business_id: UUID, min_share: float = 0.04) -> list[str]:
    s = stats(conn, business_id)
    if s.labelled < 20:
        return []
    return [describe(sig) for sig, c in s.top if c / s.labelled >= min_share][:6]
