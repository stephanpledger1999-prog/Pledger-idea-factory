"""Equipment-driven generation (ADR 0021): the Equipment Selection of a run, how it shapes
slices and directions, manufacturing plans for generated concepts, and equipment research.

The selection is part of the run's configuration (`GenerationConfig.equipment`), so presets,
projects and contextual actions carry it like every other control. Category and type picks
become ordinary area rules at run scope (so every exclusion layer sees them); machine and
manufacturer picks, ownership filters and the strategy are resolved by
`knowledge.equipment.resolve_selection`, together with the rules stored for the run's
global, brand, project and mode scopes.

A model drafts manufacturing plans; `knowledge.equipment.check_plan` decides, without any
model, whether a plan is safe, compatible, outside the selection or unknown.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from idea_factory.knowledge import equipment as eq
from idea_factory.ops.dispatch import dispatch

if TYPE_CHECKING:
    from idea_factory.generation.runs import Slice

PLAN_WORKFLOW = "manufacturing_plan"
RESEARCH_WORKFLOW = "equipment_research"
SLUG = r"^[a-z0-9][a-z0-9_]{0,79}$"

# Output types equipment shapes, and how.
IDEA_TYPES = {
    "ideas", "product_concepts", "business_opportunities", "brands", "product_mockups",
    "customization", "inventions",
}  # fmt: skip
ART_TYPES = {"artwork", "apparel", "headwear", "collections", "graphic_design", "merch_design"}
BRAND_TYPES = {"brand_identities"}
EQUIPMENT_TYPES = IDEA_TYPES | ART_TYPES | BRAND_TYPES


class EquipmentPick(BaseModel):
    """One equipment choice: a category or type (an equipment area slug), a manufacturer
    (its name) or a machine model (its id), included or excluded."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["category", "type", "manufacturer", "model"]
    ref: str = Field(min_length=1, max_length=80)
    state: Literal["include", "exclude"] = "include"

    @model_validator(mode="after")
    def _ref(self) -> EquipmentPick:
        import re

        if self.kind in ("category", "type") and not re.fullmatch(SLUG, self.ref):
            raise ValueError("a category or type pick names an equipment area slug")
        if self.kind == "model":
            UUID(self.ref)
        return self


class EquipmentSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal[
        "none", "individual", "combined", "strict", "current", "planned", "future",
        "outsourced", "unrestricted",
    ] = "none"  # fmt: skip
    picks: list[EquipmentPick] = Field(default_factory=list, max_length=60)
    # Keep only equipment that is owned / planned / future / outsourced / registry-only.
    ownership: list[Literal["owned", "planned", "future", "outsourced", "registry"]] = Field(
        default_factory=list, max_length=5
    )
    strict: bool = False  # only the selection (and authorized supporting processes)
    supporting_processes: list[str] = Field(default_factory=list, max_length=12)
    plan_manufacturing: bool = True  # draft and check a plan for every generated concept
    preset_id: UUID | None = None  # equipment preset it was loaded from (informational)

    @model_validator(mode="after")
    def _unique(self) -> EquipmentSelection:
        keys = [(p.kind, p.ref.lower()) for p in self.picks]
        if len(set(keys)) != len(keys):
            raise ValueError("each equipment pick may appear once (include or exclude)")
        return self


def area_rules(sel: EquipmentSelection | None, scope: str) -> list[Any]:
    """Category and type picks as area rules of the run (or preset) scope."""
    from idea_factory.generation.constraints import Rule

    if sel is None:
        return []
    return [
        Rule(scope=scope, effect=p.state, area=p.ref, strength="strict")
        for p in sel.picks
        if p.kind in ("category", "type")
    ]


def machine_picks(sel: EquipmentSelection | None) -> list[dict[str, str]]:
    if sel is None:
        return []
    return [p.model_dump() for p in sel.picks if p.kind in ("manufacturer", "model")]


def split_slices(slices: list[Slice], ctx: eq.EquipmentContext) -> list[Slice]:
    """Individual exploration: each equipment-shaped slice is shared out across the units
    (one slice per unit); every other strategy attaches all units to each slice."""
    if not ctx.active or not ctx.units:
        return slices
    keys = [u.key for u in ctx.units]
    out: list[Slice] = []
    for s in slices:
        if s.output_type not in EQUIPMENT_TYPES:
            out.append(s)
            continue
        if ctx.strategy == "individual" and len(keys) > 1:
            from idea_factory.generation.runs import _split

            for key, n in _split(s.count, dict.fromkeys(keys, 1.0)).items():
                if n:
                    out.append(replace(s, count=n, equipment=[key]))
        else:
            out.append(replace(s, equipment=list(keys)))
    return out


def _art_lines(reg: eq.Registry, units: list[eq.Unit]) -> list[str]:
    lines = []
    seen: set[str] = set()
    for u in units:
        for p in u.processes[:3]:
            if p in seen or p not in reg.processes:
                continue
            seen.add(p)
            art = reg.processes[p].get("art") or {}
            if art.get("guidance"):
                lines.append(f"- {reg.processes[p]['name']}: {art['guidance']}")
    return lines


STRATEGY_DIRECTION = {
    "individual": "Design specifically for this equipment: concepts that make the most of "
    "what it does well, not generic products that happen to be possible.",
    "combined": "Design products that need several of these processes together (name the "
    "sequence): the combination should be the point of the product, not decoration.",
    "strict": "STRICT: every concept must be completable with ONLY the listed equipment, "
    "compatible materials and the authorized supporting processes. Never require other "
    "equipment; leave out any concept that would.",
    "current": "STRICT: only equipment that is owned and verified is listed. Every concept "
    "must be completable with it alone, plus authorized supporting processes.",
    "planned": "These are planned purchases (not owned yet): explore what would become "
    "possible once they arrive, alone or with anything owned.",
    "future": "Explore products that would need equipment the business does not own: say "
    "which equipment each concept needs and why it is worth having.",
    "outsourced": "Products made through authorized third-party or partner manufacturing: "
    "say what the partner makes and what is done in-house.",
    "unrestricted": "Discover equipment, manufacturing methods and product opportunities "
    "freely: name the equipment and processes each concept needs.",
}


def direction(
    reg: eq.Registry, ctx: eq.EquipmentContext, slice_keys: list[str], output_type: str
) -> str:
    """The equipment part of a slice's creative direction."""
    if not ctx.active or output_type not in EQUIPMENT_TYPES:
        return ""
    units = [u for u in ctx.units if u.key in slice_keys] or (
        ctx.units if ctx.strategy != "individual" else []
    )
    parts = [f"EQUIPMENT ({eq.STRATEGY_LABELS[ctx.strategy]})."]
    parts.append(STRATEGY_DIRECTION.get(ctx.strategy, ""))
    if units:
        parts.append("Equipment to design for (from the registry; [evidence] after each fact):")
        parts += [f"- {eq.unit_profile(reg, u)}" for u in units]
        procs = {p for u in units for p in u.processes}
        combos = [
            f"- {reg.processes[r['from']]['name']} + {reg.processes[r['to']]['name']}: {r['note']}"
            for r in reg.relations
            if r["from"] in procs and r["to"] in procs and r["from"] in reg.processes
            and r["to"] in reg.processes
        ]  # fmt: skip
        if combos and (ctx.strategy in ("combined", "strict", "current") or len(units) > 1):
            parts.append("Known combinations of these processes:")
            parts += combos[:8]
    if ctx.supporting_processes:
        parts.append(
            "Authorized supporting processes: "
            + ", ".join(reg.processes[p]["name"] for p in ctx.supporting_processes)
            + "."
        )
    if ctx.excluded_types or ctx.excluded_models:
        names = [reg.tax.by_slug[t].name for t in ctx.excluded_types if t in reg.tax.by_slug]
        names += [reg.models[m].name for m in ctx.excluded_models if m in reg.models]
        parts.append("EXCLUDED EQUIPMENT (never require it): " + ", ".join(names[:30]) + ".")
    if output_type in ART_TYPES and units:
        parts.append(
            "The artwork must suit these manufacturing processes (an artistic concept made "
            "for them; it is not a production file):"
        )
        parts += _art_lines(reg, units)
    if output_type in IDEA_TYPES:
        parts.append(
            "For each concept say which equipment is primary and which is supporting, and "
            "never use a material the equipment must NEVER use."
        )
        if units and ctx.strategy not in ("future", "unrestricted"):
            parts.append(
                "Stay within what this equipment can do. Do not invent new tools, machines "
                "or processes, and do not rely on equipment that is not listed here."
            )
    return "\n".join(p for p in parts if p)


# Manufacturing plans (drafted by the reasoning model, checked deterministically) --------


class PlanEquipment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str = Field(min_length=1, max_length=160)  # a unit key, or the equipment's name
    name: str = Field(min_length=1, max_length=120)
    requirement: Literal["required", "optional"] = "required"
    why: str = Field(default="", max_length=300)


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order: int = Field(ge=1, le=30)
    process: str = Field(min_length=2, max_length=80)
    equipment: str = Field(default="", max_length=160)
    materials: list[str] = Field(default_factory=list, max_length=6)
    description: str = Field(default="", max_length=300)


class Size(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x_mm: float | None = None
    y_mm: float | None = None
    z_mm: float | None = None


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int
    primary_equipment: list[PlanEquipment] = Field(min_length=1, max_length=3)
    supporting_equipment: list[PlanEquipment] = Field(default_factory=list, max_length=6)
    processes: list[str] = Field(min_length=1, max_length=8)
    sequence: list[PlanStep] = Field(min_length=1, max_length=12)
    materials: list[str] = Field(min_length=1, max_length=10)
    accessories: list[str] = Field(default_factory=list, max_length=8)
    production_time_minutes: float = Field(ge=0, le=100000)
    production_cost_usd: float = Field(ge=0, le=100000)
    manual_labor: str = Field(max_length=300)
    bottlenecks: list[str] = Field(default_factory=list, max_length=6)
    alternatives: list[str] = Field(default_factory=list, max_length=6)
    object_size_mm: Size | None = None
    food_contact_processes: list[str] = Field(default_factory=list, max_length=6)
    children_product: bool = False
    verification_needed: list[str] = Field(default_factory=list, max_length=8)


class Plans(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: list[Plan]


PLAN_SYSTEM = (
    "You are a production engineer for a small custom-manufacturing studio. You draft "
    "manufacturing plans for product concepts using the studio's equipment registry. Times "
    "and costs are estimates. Never invent machine capabilities: use only what the registry "
    "says. Reply with JSON that matches the schema and nothing else."
)


def plan_prompt(
    reg: eq.Registry, ctx: eq.EquipmentContext, units: list[eq.Unit], items: list[dict[str, Any]]
) -> str:
    lines = [
        "MANUFACTURING PLAN.",
        f"Strategy: {eq.STRATEGY_LABELS[ctx.strategy]}.",
        STRATEGY_DIRECTION.get(ctx.strategy, ""),
    ]
    if units:
        lines.append("Selected equipment (use the key as ref when you use it):")
        lines += [f"- {eq.unit_profile(reg, u)}" for u in units]
    for r in ctx.restrictions:
        # Brand, project, mode or global restrictions bind every plan, strict or not.
        lines.append(f"Equipment restriction ({r['scope']}): only this equipment may be "
                     "required (use the key as ref):")  # fmt: skip
        lines += [f"- {reg.tax.by_slug[t].name} (equipment type; key type:{t})"
                  for t in r["types"][:40] if t in reg.tax.by_slug]  # fmt: skip
        lines += [f"- {reg.models[m].name} (machine; key model:{m})"
                  for m in r["models"][:20] if m in reg.models]  # fmt: skip
    if ctx.supporting_processes:
        lines.append("Authorized supporting processes: " + ", ".join(ctx.supporting_processes))
    if ctx.excluded_types or ctx.excluded_models:
        names = [reg.tax.by_slug[t].name for t in ctx.excluded_types if t in reg.tax.by_slug]
        names += [reg.models[m].name for m in ctx.excluded_models if m in reg.models]
        lines.append("Excluded equipment (never required): " + ", ".join(names[:30]))
    lines += [
        "Processes in the registry (use these ids in processes and sequence): "
        + ", ".join(sorted(reg.processes)),
        "Materials in the registry (use these names): "
        + ", ".join(sorted(m["name"] for m in reg.materials.values())),
        "For any other equipment, give its common name as ref (for example 'heat press').",
        "Mark equipment 'optional' only when the product can be finished without it.",
        "List in food_contact_processes every process applied to a surface that touches "
        "food or drink; set children_product when the product is for children.",
        "Items:",
    ]
    for it in items:
        lines.append(f"ref {it['ref']}: {it['text'][:900]}")
        offer = it.get("offer")
        if isinstance(offer, dict) and offer.get("items"):
            lines.append(
                "  It sells these products; the plan must cover every one and the equipment "
                "named for it:"
            )
            for o in offer["items"][:8]:
                if isinstance(o, dict):
                    lines.append(
                        f"  - {str(o.get('item', ''))[:120]}: {str(o.get('design', ''))[:160]}"
                        f" [made with: {', '.join(str(e) for e in o.get('equipment') or [])}]"
                    )
    lines.append('Return {"plans": [...]} with one plan per ref.')
    return "\n".join(lines)


def with_offer_equipment(reg: eq.Registry, plan: dict[str, Any], offer: Any) -> dict[str, Any]:
    """Make every machine or add-on an idea's offer names required in its plan: entries
    the plan already lists are promoted to required, missing ones are added as required
    supporting equipment. The deterministic check then covers all the products the idea
    says it sells. An added entry carries `offer_item`: the plan's object size describes
    the plan's own product, so it isn't applied to that entry (the check notes the size as
    unconfirmed instead)."""
    if not isinstance(offer, dict):
        return plan

    def key(name: str) -> Any:
        got = reg.equipment(name)
        return got if got != (None, None) else name.strip().lower()

    def ident(e: dict[str, Any]) -> set[Any]:
        # The machine the checker will use: the ref first, the name only when the ref is
        # unknown (so an entry can't cover a machine the check never looks at).
        ref, nm = str(e.get("ref") or ""), str(e.get("name") or "")
        for raw in (ref, nm):
            got = reg.equipment(raw) if raw.strip() else (None, None)
            if got != (None, None):
                return {got}
        return {x.strip().lower() for x in (ref, nm) if x.strip()}

    # Machines the plan's own steps already use belong to the plan's product.
    in_steps = {key(str(st.get("equipment"))) for st in plan.get("sequence") or []
                if isinstance(st, dict) and str(st.get("equipment") or "").strip()}  # fmt: skip
    named: dict[Any, tuple[str, str]] = {}
    for item in offer.get("items") or []:
        for name in (item.get("equipment") or []) if isinstance(item, dict) else []:
            name = str(name).strip()[:160]
            if name:
                named.setdefault(key(name), (name, str(item.get("item", ""))[:80]))
    if not named:
        return plan
    out = {**plan}
    seen: set[Any] = set()
    for role in ("primary_equipment", "supporting_equipment"):
        entries = []
        for e in plan.get(role, []) or []:
            if isinstance(e, dict):
                hit = ident(e) & set(named)
                if hit:
                    seen |= hit
                    e = {**e, "requirement": "required"}
            entries.append(e)
        out[role] = entries
    for k, (name, item) in named.items():
        if k not in seen:
            entry: dict[str, Any] = {"ref": name, "name": name[:120], "requirement": "required",
                                     "why": f"named in the offer for {item}"}  # fmt: skip
            if k not in in_steps:
                entry["offer_item"] = item or name
            out["supporting_equipment"] = [*out.get("supporting_equipment", []), entry]
    return out


def parse_plans(data: Any) -> dict[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return {}
    out: dict[int, dict[str, Any]] = {}
    for raw in data.get("plans", []) if isinstance(data.get("plans"), list) else []:
        try:
            p = Plan.model_validate(raw)
        except ValidationError:
            continue
        out[p.ref] = p.model_dump(mode="json")
    return out


@DBOS.workflow()
def draft_plans(req: dict[str, Any]) -> dict[str, Any]:
    out = dispatch(
        {
            "environment": req["environment"],
            "backend": req["backend"],
            "category": req["category"],
            "workflow": PLAN_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req["idempotency_key"],
            "payload": {
                "prompt": req["prompt"],
                "system_prompt": PLAN_SYSTEM,
                "json_schema": Plans.model_json_schema(),
                "model": req["model"],
                "effort": req.get("effort"),
                "workflow": PLAN_WORKFLOW,
            },
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "detail": out.get("reason") or out.get("error")}
    return {
        "status": "succeeded",
        "structured": out["result"].get("structured_output"),
        "operation_id": out.get("operation_id"),
    }


# Equipment research ----------------------------------------------------------------------


class ResearchSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    value: str = Field(max_length=400)
    confidence: Literal["low", "medium", "high"]


class ResearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manufacturer: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    variant: str = Field(default="", max_length=60)
    category: str = Field(pattern=SLUG)  # existing equipment category slug
    equipment_type: str = Field(min_length=2, max_length=80)  # existing slug or a new name
    summary: str = Field(max_length=500)
    processes: list[str] = Field(default_factory=list, max_length=8)
    specs: list[ResearchSpec] = Field(default_factory=list, max_length=30)
    documentation_hints: list[str] = Field(default_factory=list, max_length=5)
    caveats: str = Field(default="", max_length=500)


RESEARCH_SYSTEM = (
    "You draft equipment profiles for a manufacturing registry from what you know. You "
    "cannot browse: everything you write will be stored as AI-generated and unverified "
    "until a person checks it against the manufacturer. Leave out anything you are unsure "
    "of rather than guess. Reply with JSON that matches the schema and nothing else."
)


def research_prompt(reg: eq.Registry, query: str) -> str:
    cats = [a for a in reg.tax.by_id.values() if a.kind == "equipment_category"]
    lines = [
        "EQUIPMENT RESEARCH.",
        f"Research this equipment: {query}",
        "Equipment categories (use one of these ids for category): "
        + ", ".join(sorted(a.slug for a in cats)),
        "Equipment types (use an existing id, or name a new type): "
        + ", ".join(sorted(a.slug for a in reg.tax.by_id.values() if a.kind == "equipment_type")),
        "Processes (ids): " + ", ".join(sorted(reg.processes)),
        "Spec fields to use where you can: "
        + ", ".join(k for k, _ in __import__(
            "idea_factory.knowledge.equipment_seed", fromlist=["SPEC_FIELDS"]
        ).SPEC_FIELDS),
    ]  # fmt: skip
    return "\n".join(lines)


@DBOS.workflow()
def research_equipment(req: dict[str, Any]) -> dict[str, Any]:
    out = dispatch(
        {
            "environment": req["environment"],
            "backend": req["backend"],
            "category": req["category"],
            "workflow": RESEARCH_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req["idempotency_key"],
            "payload": {
                "prompt": req["prompt"],
                "system_prompt": RESEARCH_SYSTEM,
                "json_schema": ResearchResult.model_json_schema(),
                "model": req["model"],
                "effort": req.get("effort"),
                "workflow": RESEARCH_WORKFLOW,
            },
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "detail": out.get("reason") or out.get("error")}
    return {
        "status": "succeeded",
        "structured": out["result"].get("structured_output"),
        "operation_id": out.get("operation_id"),
    }


def store_research(
    conn: Any, business: UUID, reg: eq.Registry, research_id: UUID, data: Any,
    operation_id: str | None,
) -> UUID | None:  # fmt: skip
    """Store a research answer as a proposed machine, every field ai_generated."""
    from idea_factory.knowledge import taxonomy as taxo

    try:
        r = ResearchResult.model_validate(data)
    except ValidationError as exc:
        conn.execute(
            """UPDATE equipment_research SET status = 'failed', finished_at = now(),
                   result = %s WHERE id = %s""",
            (__import__("psycopg").types.json.Jsonb({"error": str(exc)[:500]}), research_id),
        )
        return None
    cat = reg.tax.by_slug.get(r.category)
    if cat is None or cat.kind != "equipment_category":
        cat = reg.tax.by_slug["industrial_manufacturing"]
    type_slug = r.equipment_type if r.equipment_type in reg.tax.by_slug else None
    if type_slug is None or reg.tax.by_slug[type_slug].kind != "equipment_type":
        # A type the registry didn't know: discovered under the category (a person can
        # rename, move or retire it).
        tid = taxo.add_area(
            conn, business, name=r.equipment_type, parent=cat.slug, kind="equipment_type",
            origin="discovered", by="equipment research",
        )  # fmt: skip
        type_slug = str(
            conn.execute("SELECT slug FROM creative_area WHERE id = %s", (tid,)).fetchone()[0]
        )
    specs = {
        s.field: {
            "value": s.value,
            "evidence": "ai_generated",
            "note": f"confidence {s.confidence}",
        }
        for s in r.specs
    }
    procs = [p for p in r.processes if p in reg.processes]
    mid: UUID | None
    try:
        mid = eq.register_model(
            conn, business, type_slug=type_slug, manufacturer=r.manufacturer, model=r.model,
            variant=r.variant, summary=r.summary, processes=procs, specs=specs,
            documentation=[{"title": h, "url": "", "kind": "hint"} for h in r.documentation_hints],
            status="proposed", origin="research", by="equipment research", person=None,
        )  # fmt: skip
    except eq.EquipmentError as exc:
        found = conn.execute(
            """SELECT id FROM equipment_model WHERE business_id = %s
                 AND lower(manufacturer) = lower(%s) AND lower(model) = lower(%s)
                 AND lower(variant) = lower(%s)""",
            (business, r.manufacturer.strip(), r.model.strip(), (r.variant or "").strip()),
        ).fetchone()
        mid = UUID(str(found[0])) if found else None
        detail = str(exc)
    else:
        detail = "proposed: every field is AI-generated and unverified"
    from psycopg.types.json import Jsonb

    conn.execute(
        """UPDATE equipment_research SET status = 'done', finished_at = now(), model_id = %s,
               result = %s, operation_id = %s WHERE id = %s""",
        (mid, Jsonb({**r.model_dump(), "detail": detail}), operation_id, research_id),
    )
    return mid
