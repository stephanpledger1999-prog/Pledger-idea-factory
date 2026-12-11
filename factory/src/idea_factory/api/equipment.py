"""Equipment registry, My Equipment, equipment rules and presets, compatibility, opportunity
reports, research and readiness (ADR 0021).

Everything a person decides is written with `app.person` set in the request's transaction
after the operator is checked: owning a machine, verifying a specification or a material
rule, marking art manufacturing-ready and authorizing production. The database refuses
the factory's own code when it tries any of those.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from idea_factory.api.context import Ctx, database_url, open_ctx
from idea_factory.api.generation import _check_scope
from idea_factory.api.jobs import JOBS, JobError, active_operations, command_args
from idea_factory.api.models import Acting, JobRequest
from idea_factory.api.routes import asset_root
from idea_factory.generation import equipment_gen as eg
from idea_factory.knowledge import equipment as eq
from idea_factory.knowledge import taxonomy as taxo
from idea_factory.knowledge.equipment_seed import SPEC_FIELDS
from idea_factory.ops.controls import Mode, current_mode

DB = Annotated[Ctx, Depends(open_ctx, scope="function")]
router = APIRouter(prefix="/api/equipment")

Evidence = Literal["verified", "sourced", "estimate", "assumption", "ai_generated", "unknown"]
CLASS_OF = {"owned": "current", "planned": "planned", "future": "future_experimental",
            "outsourced": "outsourced"}  # fmt: skip


def _registry(ctx: Ctx) -> eq.Registry:
    taxo.ensure_seed(ctx.conn, ctx.business_id)
    return eq.load(ctx.conn, ctx.business_id)


def _person(ctx: Ctx, actor: str) -> None:
    eq.set_person(ctx.conn, actor)


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


# ---- overview ------------------------------------------------------------------------------


def _model_row(reg: eq.Registry, m: eq.Model) -> dict[str, Any]:
    ev: dict[str, int] = {}
    for s in m.specs.values():
        ev[s.get("evidence", "unknown")] = ev.get(s.get("evidence", "unknown"), 0) + 1
    cat = reg.category_of(m.type_slug)
    return {
        "id": m.id,
        "name": m.name,
        "manufacturer": m.manufacturer,
        "model": m.model,
        "variant": m.variant,
        "summary": m.summary,
        "type": m.type_slug,
        "type_name": reg.tax.by_slug[m.type_slug].name if m.type_slug in reg.tax.by_slug else "",
        "category": cat,
        "category_name": reg.tax.by_slug[cat].name if cat else "",
        "processes": m.processes,
        "status": m.status,
        "ownership": reg.ownership(m.id),
        "price": m.specs.get("purchase_price"),
        "evidence": ev,
    }


@router.get("")
def overview(ctx: DB) -> dict[str, Any]:
    """Everything the equipment dashboard lists: taxonomy, library, My Equipment, processes,
    materials, relations, rules, presets and research requests."""
    reg = _registry(ctx)
    root = reg.tax.by_slug[eq.ROOT]
    models_by_type: dict[str, int] = {}
    for m in reg.models.values():
        models_by_type[m.type_slug] = models_by_type.get(m.type_slug, 0) + 1
    categories = []
    for cid in reg.tax.children.get(root.id, []):
        cat = reg.tax.by_id[cid]
        if cat.status != "active" or cat.kind != "equipment_category":
            continue
        types = []
        for tid in reg.tax.children.get(cid, []):
            t = reg.tax.by_id[tid]
            # Process areas filed under a category (laser engraving...) aren't equipment.
            if t.status != "active" or t.kind != "equipment_type":
                continue
            types.append({"slug": t.slug, "name": t.name, "origin": t.origin,
                          "processes": reg.type_processes(t.slug),
                          "models": models_by_type.get(t.slug, 0)})  # fmt: skip
        categories.append({"slug": cat.slug, "name": cat.name, "origin": cat.origin,
                           "synonyms": list(cat.synonyms), "types": types})  # fmt: skip
    holdings = ctx.conn.execute(
        """SELECT i.id, i.model_id, a.slug, a.name, i.label, i.capability_class, i.verified_by,
                  i.verified_at, i.supplier, i.supplier_verified_by, i.supplier_expires_at,
                  i.purchase_price, i.price_evidence, i.acquired_on, i.quantity, i.notes,
                  i.status, i.updated_by, i.updated_at
           FROM equipment_inventory i JOIN creative_area a ON a.id = i.type_area_id
           WHERE i.business_id = %s ORDER BY i.capability_class, i.label""",
        (ctx.business_id,),
    ).fetchall()
    research = ctx.conn.execute(
        """SELECT id, query, status, model_id, requested_by, created_at, finished_at,
                  result ->> 'detail'
           FROM equipment_research WHERE business_id = %s ORDER BY created_at DESC LIMIT 30""",
        (ctx.business_id,),
    ).fetchall()
    presets = ctx.conn.execute(
        """SELECT id, name, description, selection, updated_by, updated_at FROM equipment_preset
           WHERE business_id = %s ORDER BY name""",
        (ctx.business_id,),
    ).fetchall()
    return {
        "categories": categories,
        "models": [_model_row(reg, m) for m in sorted(reg.models.values(), key=lambda m: m.name)],
        "holdings": [
            {
                "id": str(r[0]),
                "model_id": str(r[1]) if r[1] else None,
                "type": r[2],
                "type_name": r[3],
                "label": r[4],
                "capability_class": r[5],
                "verified_by": r[6],
                "verified_at": r[7],
                "supplier": r[8],
                "supplier_verified_by": r[9],
                "supplier_expires_at": r[10],
                "purchase_price": float(r[11]) if r[11] is not None else None,
                "price_evidence": r[12],
                "acquired_on": r[13],
                "quantity": r[14],
                "notes": r[15],
                "status": r[16],
                "updated_by": r[17],
                "updated_at": r[18],
            }
            for r in holdings
        ],
        "processes": [
            {
                "slug": k,
                "name": p["name"],
                "category": p["category_slug"],
                "food_safe": p["food_safe"],
                "art": p["art"],
            }
            for k, p in sorted(reg.processes.items(), key=lambda kv: kv[1]["name"])
        ],
        "materials": [
            {"slug": k, "name": v["name"], "family": v["family"], "hazards": v["hazards"]}
            for k, v in sorted(reg.materials.items(), key=lambda kv: kv[1]["name"])
        ],
        "relations": reg.relations,
        "rules": equipment_rules(ctx),
        "presets": [
            {
                "id": str(r[0]),
                "name": r[1],
                "description": r[2],
                "selection": r[3],
                "updated_by": r[4],
                "updated_at": r[5],
            }
            for r in presets
        ],
        "research": [
            {
                "id": str(r[0]),
                "query": r[1],
                "status": r[2],
                "model_id": str(r[3]) if r[3] else None,
                "requested_by": r[4],
                "created_at": r[5],
                "finished_at": r[6],
                "detail": r[7],
            }
            for r in research
        ],
        "spec_fields": [{"key": k, "label": label} for k, label in SPEC_FIELDS],
        "strategies": [{"key": k, "label": v} for k, v in eq.STRATEGY_LABELS.items()],
    }


# ---- machines ------------------------------------------------------------------------------


def _related(ctx: Ctx, reg: eq.Registry, model_id: str) -> dict[str, Any]:
    m = reg.models[model_id]
    tid = reg.tax.by_slug[m.type_slug].id
    ideas = ctx.conn.execute(
        """SELECT DISTINCT ON (l.idea_id) l.idea_id, v.title, l.role, l.requirement, l.fit
           FROM equipment_link l JOIN idea i ON i.id = l.idea_id
           JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE l.business_id = %s AND (l.model_id = %s OR l.type_area_id = %s)
           ORDER BY l.idea_id, l.created_at DESC LIMIT 100""",
        (ctx.business_id, model_id, tid),
    ).fetchall()
    art = ctx.conn.execute(
        """SELECT DISTINCT ON (w.id) w.id, w.title, r.process_slug, r.level
           FROM artwork w JOIN artwork_readiness r ON r.artwork_id = w.id
           WHERE w.business_id = %s AND (r.model_id = %s OR r.process_slug = ANY(%s))
           ORDER BY w.id, r.updated_at DESC LIMIT 100""",
        (ctx.business_id, model_id, m.processes or reg.type_processes(m.type_slug)),
    ).fetchall()
    brands = ctx.conn.execute(
        """SELECT DISTINCT b.id, b.name FROM equipment_link l JOIN brand b ON b.id = l.brand_id
           WHERE l.business_id = %s AND (l.model_id = %s OR l.type_area_id = %s)""",
        (ctx.business_id, model_id, tid),
    ).fetchall()
    return {
        "ideas": [
            {"id": str(r[0]), "title": r[1], "role": r[2], "requirement": r[3], "fit": r[4]}
            for r in ideas
        ],
        "artwork": [{"id": str(r[0]), "title": r[1], "process": r[2], "level": r[3]} for r in art],
        "brands": [{"id": str(r[0]), "name": r[1]} for r in brands],
    }


@router.get("/models/{model_id}")
def model_detail(model_id: UUID, ctx: DB) -> dict[str, Any]:
    reg = _registry(ctx)
    m = reg.models.get(str(model_id))
    if m is None:
        raise HTTPException(404, "no such machine")
    row = ctx.conn.execute(
        "SELECT documentation, origin, created_by, updated_by, updated_at FROM equipment_model"
        " WHERE id = %s",
        (model_id,),
    ).fetchone()
    assert row is not None  # noqa: S101
    history = ctx.conn.execute(
        """SELECT field, old_value, new_value, changed_by, created_at FROM equipment_spec_change
           WHERE model_id = %s ORDER BY created_at DESC LIMIT 50""",
        (model_id,),
    ).fetchall()
    rules = [
        {**r, "material": reg.materials.get(r["material_slug"], {}).get("name", r["material_slug"])}
        for r in reg.rules
        if (r["equipment_type_slug"] in (None, m.type_slug))
        and (r["process_slug"] is None or r["process_slug"] in m.processes)
        and (r["equipment_type_slug"] or r["process_slug"])
    ]
    return {
        **_model_row(reg, m),
        "specs": m.specs,
        "documentation": row[0],
        "origin": row[1],
        "created_by": row[2],
        "updated_by": row[3],
        "updated_at": row[4],
        "history": [
            {"field": h[0], "old": h[1], "new": h[2], "by": h[3], "at": h[4]} for h in history
        ],
        "material_rules": rules,
        "holdings": [h.__dict__ for h in reg.holdings if h.model_id == m.id],
        "related": _related(ctx, reg, m.id),
        "opportunity": eq.opportunity(ctx.conn, ctx.business_id, reg, model_id=m.id),
    }


class SpecIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Any = None
    evidence: Evidence = "unknown"
    source: str | None = Field(default=None, max_length=600)
    note: str | None = Field(default=None, max_length=600)


class NewModel(Acting):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(pattern=eg.SLUG)
    manufacturer: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=120)
    variant: str = Field(default="", max_length=60)
    summary: str = Field(default="", max_length=600)
    processes: list[str] = Field(default_factory=list, max_length=12)
    specs: dict[str, SpecIn] = Field(default_factory=dict)
    documentation: list[dict[str, str]] = Field(default_factory=list, max_length=12)


@router.post("/models")
def register(body: NewModel, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _registry(ctx)
    try:
        mid = eq.register_model(
            ctx.conn, ctx.business_id, type_slug=body.type, manufacturer=body.manufacturer,
            model=body.model, variant=body.variant, summary=body.summary,
            processes=body.processes,
            specs={k: v.model_dump(exclude_none=True) for k, v in body.specs.items()},
            documentation=body.documentation, status="active", origin="custom", by=actor,
            person=actor,
        )  # fmt: skip
    except eq.EquipmentError as exc:
        raise _bad(exc) from exc
    ctx.audit(actor, "equipment.register", str(mid), {"name": f"{body.manufacturer} {body.model}"})
    return model_detail(mid, ctx)


class SpecChanges(Acting):
    changes: dict[str, SpecIn | None]


@router.put("/models/{model_id}/specs")
def update_specs(model_id: UUID, body: SpecChanges, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    try:
        eq.update_specs(
            ctx.conn, ctx.business_id, model_id,
            {k: (v.model_dump(exclude_none=True) if v else None)  # type: ignore[misc]
             for k, v in body.changes.items()},
            by=actor, person=actor,
        )  # fmt: skip
    except eq.EquipmentError as exc:
        raise _bad(exc) from exc
    ctx.audit(actor, "equipment.specs", str(model_id), {"fields": sorted(body.changes)})
    return model_detail(model_id, ctx)


class ModelStatus(Acting):
    status: Literal["active", "retired", "proposed"]


@router.post("/models/{model_id}/status")
def set_status(model_id: UUID, body: ModelStatus, ctx: DB) -> dict[str, Any]:
    """Accept a researched (proposed) machine into the library, or retire one. Accepting
    doesn't verify anything: its fields stay AI-generated until a person checks them."""
    actor = ctx.actor(body.actor)
    done = ctx.conn.execute(
        """UPDATE equipment_model SET status = %s, updated_by = %s, updated_at = now()
           WHERE id = %s AND business_id = %s RETURNING id""",
        (body.status, actor, model_id, ctx.business_id),
    ).fetchone()
    if done is None:
        raise HTTPException(404, "no such machine")
    ctx.audit(actor, "equipment.status", str(model_id), {"status": body.status})
    return model_detail(model_id, ctx)


@router.get("/compare")
def compare(ctx: DB, ids: Annotated[list[UUID], Query(max_length=6)]) -> dict[str, Any]:
    reg = _registry(ctx)
    models = [reg.models[str(i)] for i in ids if str(i) in reg.models]
    if len(models) < 2:
        raise HTTPException(422, "choose at least two machines")
    fields = [k for k, _ in SPEC_FIELDS if any(k in m.specs for m in models)]
    fields += sorted({k for m in models for k in m.specs} - set(fields))
    return {
        "models": [_model_row(reg, m) for m in models],
        "fields": fields,
        "labels": dict(SPEC_FIELDS),
        "rows": {k: [m.specs.get(k) for m in models] for k in fields},
        "processes": {m.id: m.processes for m in models},
    }


# ---- My Equipment ----------------------------------------------------------------------


class HoldingIn(Acting):
    model_config = ConfigDict(extra="forbid")

    model_id: UUID | None = None
    type: str | None = Field(default=None, pattern=eg.SLUG)
    label: str = Field(min_length=2, max_length=120)
    capability_class: Literal["current", "planned", "future_experimental", "outsourced"]
    # "I checked that we own this machine" (needed for current): recorded under the actor.
    verified: bool = False
    supplier: str | None = Field(default=None, max_length=200)
    supplier_verified: bool = False
    purchase_price: float | None = Field(default=None, ge=0, le=10_000_000)
    price_evidence: Evidence | None = None
    acquired_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    quantity: int = Field(default=1, ge=1, le=1000)
    notes: str = Field(default="", max_length=1000)
    status: Literal["active", "retired"] = "active"


def _holding_type(ctx: Ctx, reg: eq.Registry, body: HoldingIn) -> UUID:
    if body.model_id is not None:
        m = reg.models.get(str(body.model_id))
        if m is None:
            raise HTTPException(404, "no such machine")
        return reg.tax.by_slug[m.type_slug].id
    if not body.type or body.type not in reg.tax.by_slug or not reg.is_equipment(body.type):
        raise HTTPException(422, "choose a machine from the library or an equipment type")
    return reg.tax.by_slug[body.type].id


def _holding_values(body: HoldingIn, actor: str) -> tuple[Any, ...]:
    if body.capability_class == "current" and not body.verified:
        raise HTTPException(
            422, "owned equipment must be verified: confirm you checked that it is owned"
        )
    if body.capability_class == "outsourced" and not body.supplier:
        raise HTTPException(422, "outsourced equipment needs its supplier")
    return (
        actor if body.verified else None,
        body.supplier,
        actor if body.supplier_verified and body.supplier else None,
        body.purchase_price,
        body.price_evidence if body.purchase_price is not None else None,
        body.acquired_on,
        body.quantity,
        body.notes,
        body.status,
    )


@router.post("/inventory")
def add_holding(body: HoldingIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    reg = _registry(ctx)
    tid = _holding_type(ctx, reg, body)
    vals = _holding_values(body, actor)
    _person(ctx, actor)
    ctx.conn.execute(
        """INSERT INTO equipment_inventory (business_id, model_id, type_area_id, label,
               capability_class, verified_by, verified_at, supplier, supplier_verified_by,
               supplier_verified_at, purchase_price, price_evidence, acquired_on, quantity,
               notes, status, created_by, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END,
                   %s, %s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END, %s, %s, %s,
                   %s, %s, %s, %s, %s)""",
        (ctx.business_id, body.model_id, tid, body.label.strip(), body.capability_class,
         vals[0], vals[0], vals[1], vals[2], vals[2], *vals[3:], actor, actor),
    )  # fmt: skip
    ctx.audit(actor, "equipment.own", body.label, {"class": body.capability_class})
    return overview(ctx)


@router.put("/inventory/{holding_id}")
def update_holding(holding_id: UUID, body: HoldingIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    reg = _registry(ctx)
    tid = _holding_type(ctx, reg, body)
    vals = _holding_values(body, actor)
    _person(ctx, actor)
    done = ctx.conn.execute(
        """UPDATE equipment_inventory SET model_id = %s, type_area_id = %s, label = %s,
               capability_class = %s,
               verified_by = %s,
               verified_at = CASE WHEN %s::text IS NULL THEN NULL
                                  ELSE coalesce(verified_at, now()) END,
               supplier = %s, supplier_verified_by = %s,
               supplier_verified_at = CASE WHEN %s::text IS NULL THEN NULL
                                           ELSE coalesce(supplier_verified_at, now()) END,
               purchase_price = %s, price_evidence = %s, acquired_on = %s, quantity = %s,
               notes = %s, status = %s, updated_by = %s, updated_at = now()
           WHERE id = %s AND business_id = %s RETURNING id""",
        (body.model_id, tid, body.label.strip(), body.capability_class, vals[0], vals[0],
         vals[1], vals[2], vals[2], *vals[3:], actor, holding_id, ctx.business_id),
    ).fetchone()  # fmt: skip
    if done is None:
        raise HTTPException(404, "no such equipment")
    ctx.audit(actor, "equipment.own.update", str(holding_id), {"class": body.capability_class})
    return overview(ctx)


@router.post("/inventory/{holding_id}/remove")
def remove_holding(holding_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _person(ctx, actor)
    done = ctx.conn.execute(
        "DELETE FROM equipment_inventory WHERE id = %s AND business_id = %s RETURNING label",
        (holding_id, ctx.business_id),
    ).fetchone()
    if done is None:
        raise HTTPException(404, "no such equipment")
    ctx.audit(actor, "equipment.own.remove", str(holding_id), {"label": done[0]})
    return overview(ctx)


# ---- machine and manufacturer rules ------------------------------------------------------


def equipment_rules(ctx: Ctx) -> list[dict[str, Any]]:
    rows = ctx.conn.execute(
        """SELECT r.id, r.scope, r.scope_ref, r.effect, r.model_id,
                  m.manufacturer || ' ' || m.model, r.manufacturer, r.state, r.note,
                  r.created_by, r.updated_at
           FROM equipment_rule r LEFT JOIN equipment_model m ON m.id = r.model_id
           WHERE r.business_id = %s ORDER BY r.scope, r.created_at""",
        (ctx.business_id,),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "scope": r[1],
            "scope_ref": r[2],
            "effect": r[3],
            "model_id": str(r[4]) if r[4] else None,
            "model_name": r[5],
            "manufacturer": r[6],
            "state": r[7],
            "note": r[8],
            "created_by": r[9],
            "updated_at": r[10],
        }
        for r in rows
    ]


class NewEquipmentRule(Acting):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["global", "project", "mode", "brand"]
    scope_ref: str = Field(default="", max_length=80)
    effect: Literal["include", "exclude"]
    model_id: UUID | None = None
    manufacturer: str | None = Field(default=None, min_length=1, max_length=80)
    note: str = Field(default="", max_length=300)


@router.get("/rules")
def list_rules(ctx: DB) -> list[dict[str, Any]]:
    return equipment_rules(ctx)


@router.post("/rules")
def add_rule(body: NewEquipmentRule, ctx: DB) -> list[dict[str, Any]]:
    """A machine or manufacturer rule. (Categories and types use the creative area rules,
    so their inheritance and precedence are the same as every other area.)"""
    actor = ctx.actor(body.actor)
    if (body.model_id is None) == (body.manufacturer is None):
        raise HTTPException(422, "name either a machine or a manufacturer")
    _check_scope(ctx, body.scope, body.scope_ref)
    _person(ctx, actor)
    ctx.conn.execute(
        """INSERT INTO equipment_rule (business_id, scope, scope_ref, effect, model_id,
               manufacturer, note, created_by, created_by_kind, updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'person', %s)
           ON CONFLICT (business_id, scope, scope_ref,
                        coalesce(model_id::text, lower(manufacturer)))
           DO UPDATE SET effect = EXCLUDED.effect, note = EXCLUDED.note, state = 'active',
                         updated_by = EXCLUDED.updated_by, updated_at = now()""",
        (ctx.business_id, body.scope, body.scope_ref, body.effect, body.model_id,
         body.manufacturer.strip() if body.manufacturer else None, body.note, actor, actor),
    )  # fmt: skip
    ctx.audit(actor, "equipment.rule.add", str(body.model_id or body.manufacturer),
              body.model_dump(mode="json", exclude={"actor"}))  # fmt: skip
    return equipment_rules(ctx)


@router.post("/rules/{rule_id}/remove")
def remove_rule(rule_id: UUID, body: Acting, ctx: DB) -> list[dict[str, Any]]:
    actor = ctx.actor(body.actor)
    _person(ctx, actor)
    done = ctx.conn.execute(
        "DELETE FROM equipment_rule WHERE id = %s AND business_id = %s RETURNING id",
        (rule_id, ctx.business_id),
    ).fetchone()
    if done is None:
        raise HTTPException(404, "no such rule")
    ctx.audit(actor, "equipment.rule.remove", str(rule_id), {})
    return equipment_rules(ctx)


# ---- equipment presets ---------------------------------------------------------------------


class PresetIn(Acting):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=300)
    selection: eg.EquipmentSelection


@router.post("/presets")
def save_preset(body: PresetIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    ctx.conn.execute(
        """INSERT INTO equipment_preset (business_id, name, description, selection, created_by,
               updated_by) VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (business_id, name) DO UPDATE SET description = EXCLUDED.description,
               selection = EXCLUDED.selection, updated_by = EXCLUDED.updated_by,
               updated_at = now()""",
        (ctx.business_id, body.name.strip(), body.description,
         Jsonb(body.selection.model_dump(mode="json", exclude={"preset_id"})), actor, actor),
    )  # fmt: skip
    ctx.audit(actor, "equipment.preset.save", body.name, {})
    return overview(ctx)


@router.post("/presets/{preset_id}/remove")
def remove_preset(preset_id: UUID, body: Acting, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    done = ctx.conn.execute(
        "DELETE FROM equipment_preset WHERE id = %s AND business_id = %s RETURNING name",
        (preset_id, ctx.business_id),
    ).fetchone()
    if done is None:
        raise HTTPException(404, "no such preset")
    ctx.audit(actor, "equipment.preset.remove", done[0], {})
    return overview(ctx)


# ---- processes and materials ---------------------------------------------------------------


@router.get("/compatibility")
def compatibility(
    ctx: DB, process: str | None = None, type: str | None = None, material: str | None = None
) -> dict[str, Any]:
    """Material rules, filtered. Every row says how it is known."""
    reg = _registry(ctx)
    rows = [
        {
            **r,
            "material": reg.materials.get(r["material_slug"], {}).get("name"),
            "process": reg.processes.get(r["process_slug"] or "", {}).get("name"),
            "type_name": reg.tax.by_slug[r["equipment_type_slug"]].name
            if r["equipment_type_slug"] in reg.tax.by_slug
            else None,
        }
        for r in reg.rules
        if (process is None or r["process_slug"] == process)
        and (type is None or r["equipment_type_slug"] == type)
        and (material is None or r["material_slug"] == material)
    ]
    return {"rules": rows}


class NewMaterialRule(Acting):
    model_config = ConfigDict(extra="forbid")

    process: str | None = Field(default=None, pattern=eg.SLUG)
    type: str | None = Field(default=None, pattern=eg.SLUG)
    material: str = Field(pattern=eg.SLUG)
    verdict: Literal["compatible", "conditional", "incompatible", "prohibited"]
    reason: str = Field(min_length=3, max_length=500)
    conditions: str = Field(default="", max_length=500)
    evidence: Evidence
    source_url: str | None = Field(default=None, max_length=600)
    source_title: str | None = Field(default=None, max_length=200)


@router.post("/material-rules")
def add_material_rule(body: NewMaterialRule, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    reg = _registry(ctx)
    if not body.process and not body.type:
        raise HTTPException(422, "name a process or an equipment type")
    if body.process and body.process not in reg.processes:
        raise HTTPException(404, "no such process")
    if body.type and not (
        body.type in reg.tax.by_slug and reg.tax.by_slug[body.type].kind == "equipment_type"
    ):
        raise HTTPException(404, "no such equipment type")
    if body.material not in reg.materials:
        raise HTTPException(404, "no such material")
    if ctx.conn.execute(
        """SELECT 1 FROM material_rule WHERE business_id = %s AND material_slug = %s
             AND coalesce(process_slug, '') = %s AND coalesce(equipment_type_slug, '') = %s""",
        (ctx.business_id, body.material, body.process or "", body.type or ""),
    ).fetchone():
        raise HTTPException(409, "a rule for this material and process already exists")
    _person(ctx, actor)
    verified = body.evidence == "verified"
    ctx.conn.execute(
        """INSERT INTO material_rule (business_id, process_slug, equipment_type_slug,
               material_slug, verdict, reason, conditions, evidence, source_url, source_title,
               verified_by, verified_at, origin, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   CASE WHEN %s THEN now() END, 'custom', %s)""",
        (ctx.business_id, body.process, body.type, body.material, body.verdict, body.reason,
         body.conditions, body.evidence, body.source_url, body.source_title,
         actor if verified else None, verified, actor),
    )  # fmt: skip
    ctx.audit(actor, "equipment.material_rule", body.material, {"verdict": body.verdict})
    return compatibility(ctx, process=body.process, type=body.type)


class VerifyRule(Acting):
    source_url: str | None = Field(default=None, max_length=600)


@router.post("/material-rules/{rule_id}/verify")
def verify_material_rule(rule_id: UUID, body: VerifyRule, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    _person(ctx, actor)
    done = ctx.conn.execute(
        """UPDATE material_rule SET evidence = 'verified', verified_by = %s, verified_at = now(),
               source_url = coalesce(%s, source_url), updated_at = now()
           WHERE id = %s AND business_id = %s RETURNING material_slug""",
        (actor, body.source_url, rule_id, ctx.business_id),
    ).fetchone()
    if done is None:
        raise HTTPException(404, "no such rule")
    ctx.audit(actor, "equipment.material_rule.verify", str(rule_id), {})
    return compatibility(ctx, material=done[0])


# ---- opportunities -------------------------------------------------------------------------


@router.get("/opportunities")
def opportunities(ctx: DB, limit: int = 30) -> dict[str, Any]:
    reg = _registry(ctx)
    ranked = eq.rank_opportunities(ctx.conn, ctx.business_id, reg)
    return {
        "opportunities": ranked[: max(1, min(limit, 200))],
        "note": "Ranked by a heuristic over what is already in the factory. Revenue figures "
        "are model estimates; nothing here is verified demand.",
    }


@router.get("/opportunities/type/{slug}")
def type_opportunity(slug: str, ctx: DB) -> dict[str, Any]:
    reg = _registry(ctx)
    try:
        return eq.opportunity(ctx.conn, ctx.business_id, reg, type_slug=slug)
    except eq.EquipmentError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---- jobs: research and plans --------------------------------------------------------------


def _start(ctx: Ctx, req: JobRequest, actor: str, count: int) -> tuple[Any, str]:
    mode, _ = current_mode(ctx.conn, ctx.env)
    if mode is not Mode.RUNNING:
        return None, f"Recorded, not started: the factory is {mode.value}."
    if active_operations(ctx.conn, ctx.env):
        return None, "Recorded, not started: another job is calling a model right now."
    try:
        job = JOBS.start(req.kind, count, actor, command_args(req, actor, asset_root(ctx)))
    except JobError as exc:
        return None, f"Recorded, not started: {exc}"
    return job, "Started."


class ResearchIn(Acting):
    query: str = Field(min_length=3, max_length=300)


@router.post("/research")
def research(body: ResearchIn, ctx: DB) -> dict[str, Any]:
    """Ask the model what it knows about a machine. The answer becomes a proposed machine
    whose every field is AI-generated and unverified until a person checks it."""
    actor = ctx.actor(body.actor)
    # The job's process reads the request: commit it on its own connection first (same
    # role and business).
    with (
        psycopg.connect(database_url(), autocommit=True, connect_timeout=5) as own,
        own.transaction(),
    ):
        own.execute("SET LOCAL ROLE factory_app")
        own.execute("SELECT set_config('app.business_id', %s, true)", (str(ctx.business_id),))
        row = own.execute(
            """INSERT INTO equipment_research (business_id, query, requested_by)
               VALUES (%s, %s, %s) RETURNING id""",
            (ctx.business_id, body.query.strip(), actor),
        ).fetchone()
    assert row is not None  # noqa: S101
    req = JobRequest(actor=actor, kind="research_equipment", research_id=row[0])
    job, message = _start(ctx, req, actor, 1)
    ctx.audit(actor, "equipment.research", body.query, {"started": job is not None})
    return {"research_id": str(row[0]), "job": job, "message": message}


class PlanIdeasIn(Acting):
    idea_ids: list[UUID] = Field(default_factory=list, max_length=48)
    count: int = Field(default=12, ge=1, le=48)
    selection: eg.EquipmentSelection | None = None


@router.post("/plan-ideas")
def plan_ideas(body: PlanIdeasIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    sel = json.dumps(body.selection.model_dump(mode="json")) if body.selection else None
    req = JobRequest(actor=actor, kind="plan_ideas", idea_ids=body.idea_ids, count=body.count,
                     equipment_selection=sel)  # fmt: skip
    job, message = _start(ctx, req, actor, len(body.idea_ids) or body.count)
    return {"job": job, "message": message}


@router.get("/plans/{idea_id}")
def idea_plans(idea_id: UUID, ctx: DB) -> dict[str, Any]:
    rows = ctx.conn.execute(
        """SELECT p.id, p.version, p.run_id, p.strategy, p.plan, p.checks, p.status,
                  p.created_by, p.created_at,
                  (SELECT authorized_by FROM production_authorization a WHERE a.plan_id = p.id
                   LIMIT 1)
           FROM manufacturing_plan p WHERE p.idea_id = %s AND p.business_id = %s
           ORDER BY p.version DESC""",
        (idea_id, ctx.business_id),
    ).fetchall()
    out: dict[str, Any] = {
        "plans": [
            {
                "id": str(r[0]),
                "version": r[1],
                "run_id": str(r[2]) if r[2] else None,
                "strategy": r[3],
                "plan": r[4],
                "checks": r[5],
                "status": r[6],
                "created_by": r[7],
                "created_at": r[8],
                "authorized_by": r[9],
            }
            for r in rows
        ],
        "note": "Plans are a model's draft (times and costs are estimates). The status is "
        "the factory's deterministic check against the registry.",
    }
    # A plan checked compatible (and any authorization on it) goes stale when equipment
    # leaves My Equipment, a safety or material rule changes, or a machine is excluded:
    # check those plans again now and say so, instead of showing the old verdict.
    for p, r in zip(out["plans"], rows, strict=True):
        p["current_status"] = p["status"]
        p["stale"] = False
        if r[6] != "compatible_verified":
            continue
        reg, ectx = _current_context(ctx, r[2])
        now = eq.check_plan(reg, ectx, r[4])["status"]
        p["current_status"] = now
        p["stale"] = now != "compatible_verified"
    return out


class RecheckIn(Acting):
    strategy: str = "unrestricted"


def _current_context(ctx: Ctx, run_id: UUID | None) -> tuple[eq.Registry, eq.EquipmentContext]:
    """The registry and context a stored plan is checked in again: no equipment selection,
    but every persistent rule that applies now (global area exclusions, and the brand,
    project and mode rules of the run that made it)."""
    from pydantic import ValidationError

    from idea_factory.generation import runs

    cfg = runs.GenerationConfig()
    if run_id is not None:
        row = ctx.conn.execute(
            "SELECT config FROM generation_run WHERE id = %s", (run_id,)
        ).fetchone()
        if row is not None:
            try:
                cfg = runs.GenerationConfig.model_validate(row[0])
            except ValidationError:
                cfg = runs.GenerationConfig()
    cfg = cfg.model_copy(update={"equipment": eg.EquipmentSelection(strategy="unrestricted")})
    tax, _rules, eff = runs.resolve_config(ctx.conn, ctx.business_id, cfg)
    return runs.equipment_context(ctx.conn, ctx.business_id, tax, eff, cfg)


@router.post("/plans/{plan_id}/recheck")
def recheck(plan_id: UUID, body: RecheckIn, ctx: DB) -> dict[str, Any]:
    """Check a plan again against the registry as it is now (after a machine was bought or
    a specification verified). Stores a new version; the old one stays."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        """SELECT idea_id, plan, strategy, run_id FROM manufacturing_plan
           WHERE id = %s AND business_id = %s""",
        (plan_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such plan")
    reg, ectx = _current_context(ctx, row[3])
    check = eq.check_plan(reg, ectx, row[1])
    eq.store_plan(ctx.conn, ctx.business_id, reg, idea_id=row[0], plan=row[1], check=check,
                  strategy=row[2], run_id=row[3], by=actor)  # fmt: skip
    return idea_plans(row[0], ctx)


class AuthorizeIn(Acting):
    note: str = Field(default="", max_length=500)


@router.post("/plans/{plan_id}/authorize")
def authorize(plan_id: UUID, body: AuthorizeIn, ctx: DB) -> dict[str, Any]:
    """Production authorization: only for a plan the deterministic check found compatible
    with verified, owned equipment. The database refuses anything else."""
    actor = ctx.actor(body.actor)
    row = ctx.conn.execute(
        "SELECT idea_id, status FROM manufacturing_plan WHERE id = %s AND business_id = %s",
        (plan_id, ctx.business_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no such plan")
    status = row[1]
    if status == "compatible_verified":
        # A past check isn't enough: machines may have left My Equipment or a material
        # rule may have changed since. Check again against the registry as it is now.
        plan = ctx.conn.execute(
            "SELECT plan, strategy, run_id FROM manufacturing_plan WHERE id = %s", (plan_id,)
        ).fetchone()
        assert plan is not None  # noqa: S101 - read in the same request
        reg, ectx = _current_context(ctx, plan[2])
        check = eq.check_plan(reg, ectx, plan[0])
        status = check["status"]
        if status != "compatible_verified":
            eq.store_plan(ctx.conn, ctx.business_id, reg, idea_id=row[0], plan=plan[0],
                          check=check, strategy=plan[1], run_id=plan[2], by=actor)  # fmt: skip
    if status != "compatible_verified":
        raise HTTPException(
            409, f"this plan is {status.replace('_', ' ')}; only a plan checked compatible "
            "with verified, owned equipment can be authorized for production",
        )  # fmt: skip
    _person(ctx, actor)
    ctx.conn.execute(
        """INSERT INTO production_authorization (business_id, idea_id, plan_id, authorized_by,
               note) VALUES (%s, %s, %s, %s, %s)""",
        (ctx.business_id, row[0], plan_id, actor, body.note),
    )
    ctx.audit(actor, "production.authorize", str(plan_id), {"idea": str(row[0])})
    return idea_plans(row[0], ctx)


# ---- artwork readiness ---------------------------------------------------------------------


class ReadinessIn(Acting):
    model_config = ConfigDict(extra="forbid")

    artwork_id: UUID
    process: str = Field(pattern=eg.SLUG)
    model_id: UUID | None = None
    level: Literal["concept", "adapted", "manufacturing_ready"]
    checks: dict[str, dict[str, Any]] = Field(default_factory=dict, max_length=20)
    adaptation_id: UUID | None = None


@router.get("/readiness/{artwork_id}")
def readiness(artwork_id: UUID, ctx: DB) -> dict[str, Any]:
    rows = ctx.conn.execute(
        """SELECT r.id, r.process_slug, p.name, r.model_id, r.level, r.checks, r.adaptation_id,
                  r.set_by, r.updated_at
           FROM artwork_readiness r LEFT JOIN manufacturing_process p
             ON p.business_id = r.business_id AND p.slug = r.process_slug
           WHERE r.artwork_id = %s AND r.business_id = %s ORDER BY r.updated_at DESC""",
        (artwork_id, ctx.business_id),
    ).fetchall()
    return {
        "readiness": [
            {
                "id": str(r[0]),
                "process": r[1],
                "process_name": r[2],
                "model_id": str(r[3]) if r[3] else None,
                "level": r[4],
                "checks": r[5],
                "adaptation_id": str(r[6]) if r[6] else None,
                "set_by": r[7],
                "updated_at": r[8],
            }
            for r in rows
        ],
        "levels": {
            "concept": "artistic concept for the process (not a production file)",
            "adapted": "a file adapted for the process (not yet checked on the machine)",
            "manufacturing_ready": "a person confirmed every technical check passed",
        },
    }


@router.post("/readiness")
def set_readiness(body: ReadinessIn, ctx: DB) -> dict[str, Any]:
    actor = ctx.actor(body.actor)
    reg = _registry(ctx)
    if body.process not in reg.processes:
        raise HTTPException(404, "no such process")
    if body.level == "manufacturing_ready" and (
        not body.checks or not all(c.get("passed") is True for c in body.checks.values())
    ):
        raise HTTPException(
            422, "manufacturing-ready needs every technical check recorded as passed"
        )
    _person(ctx, actor)
    cur = ctx.conn.execute(
        """INSERT INTO artwork_readiness (business_id, artwork_id, process_slug, model_id, level,
               checks, adaptation_id, set_by)
           SELECT business_id, id, %s, %s, %s, %s, %s, %s FROM artwork
           WHERE id = %s AND business_id = %s
           ON CONFLICT (artwork_id, process_slug, coalesce(model_id::text, ''))
           DO UPDATE SET level = EXCLUDED.level, checks = EXCLUDED.checks,
               adaptation_id = coalesce(EXCLUDED.adaptation_id, artwork_readiness.adaptation_id),
               set_by = EXCLUDED.set_by, updated_at = now()""",
        (body.process, body.model_id, body.level, Jsonb(body.checks), body.adaptation_id,
         actor, body.artwork_id, ctx.business_id),
    )  # fmt: skip
    if cur.rowcount == 0:
        raise HTTPException(404, "no such artwork")
    ctx.audit(actor, "artwork.readiness", str(body.artwork_id),
              {"process": body.process, "level": body.level})  # fmt: skip
    return readiness(body.artwork_id, ctx)


# ---- links for other pages ----------------------------------------------------------------


@router.get("/for/{kind}/{item_id}")
def equipment_for(
    kind: Literal["idea", "artwork", "brand"], item_id: UUID, ctx: DB
) -> dict[str, Any]:
    """The equipment linked to an idea, artwork or brand (shown on their pages)."""
    col = {"idea": "idea_id", "artwork": "artwork_id", "brand": "brand_id"}[kind]
    rows = ctx.conn.execute(
        f"""SELECT l.role, l.requirement, l.process_slug, l.fit, l.model_id,
                   m.manufacturer || ' ' || m.model, a.slug, a.name, l.created_at
            FROM equipment_link l LEFT JOIN equipment_model m ON m.id = l.model_id
            LEFT JOIN creative_area a ON a.id = l.type_area_id
            WHERE l.business_id = %s AND l.{col} = %s ORDER BY l.created_at DESC""",  # noqa: S608
        (ctx.business_id, item_id),
    ).fetchall()
    return {
        "links": [
            {
                "role": r[0],
                "requirement": r[1],
                "process": r[2],
                "fit": r[3],
                "model_id": str(r[4]) if r[4] else None,
                "model_name": r[5],
                "type": r[6],
                "type_name": r[7],
                "created_at": r[8],
            }
            for r in rows
        ]
    }
