"""Structured output contract for idea generation and its validation (V-01).

A model returns a batch: {"ideas": [...]}. Each item is validated on its own, so one
bad item does not discard a good batch. Invalid items, and outputs that are not a batch
at all, become `generation_failure` rows; they are never stored as ideas.

Generation runs with tools disabled, so the model has no way to look anything up.
It may therefore only make assumption, speculation or estimate claims. `sourced` and
`verified` are excluded from the contract: a link a model produced without retrieval
would be unverifiable, and only a person can verify.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    model_validator,
)

ProductType = Literal[
    "drinkware",
    "signage",
    "apparel",
    "home_decor",
    "jewelry_accessory",
    "stationery_print",
    "keepsake",
    "gift_set",
    "digital_product",
    "service",
    "wall_art",
    "fine_art_print",
    "headwear",
    "apparel_top",
    "apparel_bottom",
    "outerwear",
    "activewear",
    "original_garment",
    "bags",
    "socks_footwear",
    "sticker_decal",
    "phone_tech_accessory",
    "furniture",
    "lighting",
    "toys_games",
    "tools_gear",
    "packaging",
    "collection",
    "brand_concept",
    "artwork",
    "other",
]
Occasion = Literal[
    "wedding",
    "anniversary",
    "birthday",
    "memorial",
    "holiday",
    "religious_milestone",
    "corporate",
    "everyday",
    "none",
    "other",
]
Audience = Literal[
    "individuals",
    "couples",
    "families",
    "churches",
    "businesses",
    "schools_teams",
    "collectors",
    "fans",
    "athletes",
    "creators",
    "general_public",
    "other",
]
Medium = Literal[
    "laser_engraving",
    "laser_cutting",
    "uv_printing",
    "sublimation",
    "vinyl",
    "embroidery",
    "screen_printing",
    "3d_printing",
    "woodworking",
    "digital_only",
    "dtf_transfer",
    "heat_transfer",
    "patches",
    "cut_and_sew",
    "knitting",
    "leatherwork",
    "metal_fabrication",
    "cnc",
    "resin_casting",
    "ceramics",
    "glass",
    "textile_printing",
    "outsourced",
    "other",
]
PriceBand = Literal["under_25", "25_to_75", "75_to_200", "over_200"]


class GeneratedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=60)
    statement: str = Field(min_length=3, max_length=500)
    provenance: Literal["assumption", "speculation", "estimate"]
    confidence: float = Field(ge=0, le=1)
    inputs: dict[str, Any] | None = None

    _relabelled: bool = PrivateAttr(default=False)

    @model_validator(mode="after")
    def _estimate_shows_inputs(self) -> GeneratedClaim:
        # An "estimate" without the inputs it was calculated from is, by definition, an
        # assumption. Relabel it honestly (and record that) instead of discarding the idea.
        if self.provenance == "estimate" and not self.inputs:
            self.provenance = "assumption"
            self._relabelled = True
        return self

    @property
    def relabelled(self) -> bool:
        return self._relabelled


class OfferItem(BaseModel):
    """One thing a business concept sells, and the equipment that makes it."""

    model_config = ConfigDict(extra="forbid")

    item: str = Field(min_length=2, max_length=120)
    design: str = Field(min_length=3, max_length=300)
    equipment: list[str] = Field(min_length=1, max_length=4)


class Offer(BaseModel):
    """What a business concept sells: buyers, design direction, items and their machines."""

    model_config = ConfigDict(extra="forbid")

    buyers: str = Field(min_length=10, max_length=400)
    design_direction: str = Field(min_length=10, max_length=600)
    items: list[OfferItem] = Field(min_length=1, max_length=8)
    services: list[str] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _clean(self) -> Offer:
        for it in self.items:
            it.equipment = [e.strip() for e in it.equipment if e.strip()]
            if not it.equipment:
                raise ValueError(f"name the machine or add-on that makes '{it.item}'")
        return self


class GeneratedIdea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=5, max_length=120)
    summary: str = Field(min_length=20, max_length=400)
    description: str = Field(min_length=40, max_length=2500)
    product_type: ProductType
    occasions: list[Occasion] = Field(min_length=1, max_length=4)
    audiences: list[Audience] = Field(min_length=1, max_length=4)
    media: list[Medium] = Field(min_length=1, max_length=4)
    price_band: PriceBand
    suggested_themes: list[str] = Field(min_length=1, max_length=2)
    claims: list[GeneratedClaim] = Field(min_length=1, max_length=8)
    # Business concepts on selected equipment: who buys, the designs, the items and the
    # machine or add-on that makes each item.
    offer: Offer | None = None

    @model_validator(mode="after")
    def _clean_themes(self) -> GeneratedIdea:
        themes = [t.strip() for t in self.suggested_themes if t.strip()]
        if not themes or any(len(t) > 60 for t in themes):
            raise ValueError("suggested_themes need 1 or 2 short names (60 characters or fewer)")
        self.suggested_themes = themes
        return self


class _Batch(BaseModel):
    """Envelope only; items are validated one by one."""

    ideas: list[dict[str, Any]] = Field(min_length=1)


def batch_json_schema(max_items: int, *, offer: bool = False) -> dict[str, Any]:
    """JSON Schema passed to the backend (for example `claude -p --json-schema`). With
    `offer`, every idea must say what it sells and which equipment makes each item."""
    item = GeneratedIdea.model_json_schema()
    defs = item.pop("$defs", {})
    if offer:
        item["properties"]["offer"] = {"$ref": "#/$defs/Offer"}
        item["required"] = [*item.get("required", []), "offer"]
    else:
        item["properties"].pop("offer", None)
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["ideas"],
        "properties": {
            "ideas": {"type": "array", "minItems": 1, "maxItems": max_items, "items": item}
        },
        "$defs": defs,
    }


@dataclass(frozen=True)
class ItemError:
    index: int
    raw: dict[str, Any]
    errors: list[dict[str, Any]]


@dataclass
class BatchParse:
    valid: list[GeneratedIdea] = field(default_factory=list)
    invalid: list[ItemError] = field(default_factory=list)
    fatal: list[dict[str, Any]] | None = None  # the output was not a usable batch at all

    @property
    def usable(self) -> bool:
        return self.fatal is None and bool(self.valid)


def _errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [
        {"loc": [str(p) for p in e["loc"]], "type": e["type"], "msg": e["msg"]}
        for e in exc.errors(include_url=False, include_input=False)
    ]


def parse_batch(
    structured: Any,
    text: str | None = None,
    *,
    max_items: int | None = None,
    offer: bool = False,
) -> BatchParse:
    """Validate a backend result: prefer its structured output, fall back to JSON in text."""
    data = structured
    if data is None:
        if not text:
            return BatchParse(fatal=[{"type": "empty_output", "msg": "no output"}])
        try:
            data = json.loads(_strip_fence(text))
        except json.JSONDecodeError as exc:
            return BatchParse(fatal=[{"type": "invalid_json", "msg": str(exc)}])
    try:
        envelope = _Batch.model_validate(data)
    except ValidationError as exc:
        return BatchParse(fatal=_errors(exc))
    items = envelope.ideas
    result = BatchParse()
    if max_items is not None and len(items) > max_items:
        for i, raw in enumerate(items[max_items:], start=max_items):
            result.invalid.append(
                ItemError(i, raw, [{"type": "too_many_items", "msg": f"limit {max_items}"}])
            )
        items = items[:max_items]
    for i, raw in enumerate(items):
        try:
            idea = GeneratedIdea.model_validate(raw)
        except ValidationError as exc:
            result.invalid.append(ItemError(i, raw, _errors(exc)))
            continue
        if offer and idea.offer is None:
            result.invalid.append(
                ItemError(
                    i, raw, [{"loc": ["offer"], "type": "missing", "msg": "offer is required"}]
                )
            )
            continue
        if not offer:
            idea.offer = None
        result.valid.append(idea)
    return result


def _strip_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()
