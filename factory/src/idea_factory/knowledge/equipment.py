"""Equipment and Manufacturing Registry (ADR 0021).

- Equipment categories and types are creative areas under the root area `equipment`, so
  inclusion/exclusion rules, precedence and descendant inheritance are shared with every
  other creative area. Machine models, manufacturers, processes, materials, material rules,
  My Equipment, manufacturing plans and equipment links are their own tables.
- Every specification and rule carries its evidence (verified, sourced, estimate,
  assumption, ai_generated, unknown). Only a person marks anything verified.
- Compatibility is decided here, deterministically, from the registry: material rules,
  supported processes, working areas and ownership. A model may draft a manufacturing plan,
  but it never decides whether the plan is safe or compatible.
- Nothing is owned unless a person put it in My Equipment as current and verified it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.knowledge import equipment_seed as seed
from idea_factory.knowledge.taxonomy import Taxonomy

ROOT = "equipment"
SEED_VERSION = 1
EVIDENCE = ("verified", "sourced", "estimate", "assumption", "ai_generated", "unknown")
CLASSES = ("current", "planned", "future_experimental", "outsourced")
# Overall plan status, worst first.
STATUS_ORDER = (
    "unsafe",
    "incompatible",
    "outside_selection",
    "unknown",
    "compatible_unverified",
    "compatible_verified",
)
STRATEGIES = (
    "none",
    "individual",
    "combined",
    "strict",
    "current",
    "planned",
    "future",
    "outsourced",
    "unrestricted",
)
# Strategies that must have equipment to work with (else the run is blocked).
NEEDS_UNITS = {"individual", "combined", "strict", "current", "planned", "outsourced"}
# Strategies where every concept must be made with the selection only.
STRICT_STRATEGIES = {"strict", "current"}
STRATEGY_LABELS = {
    "none": "No equipment focus",
    "individual": "Individual equipment exploration",
    "combined": "Combined equipment exploration",
    "strict": "Strict equipment compatibility",
    "current": "Current capability exploration (owned and verified)",
    "planned": "Planned capability exploration",
    "future": "Future capability exploration",
    "outsourced": "Outsourced manufacturing exploration",
    "unrestricted": "Unrestricted exploration",
}


class EquipmentError(ValueError):
    pass


# Seeding --------------------------------------------------------------------------------


def _area(
    conn: psycopg.Connection,
    business: UUID,
    slug: str,
    name: str,
    kind: str,
    parent: UUID | None,
    synonyms: Iterable[str] = (),
) -> UUID:
    conn.execute(
        """INSERT INTO creative_area (business_id, parent_id, slug, name, kind, synonyms,
               origin, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, 'seed', 'seed') ON CONFLICT DO NOTHING""",
        (business, parent, slug, name, kind, list(synonyms)),
    )
    row = conn.execute(
        "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s", (business, slug)
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def ensure_seed(conn: psycopg.Connection, business: UUID) -> int:
    """Create the starting registry once per business (idempotent; people's edits kept)."""
    done = conn.execute(
        """SELECT 1 FROM creative_area WHERE business_id = %s AND slug = %s
             AND EXISTS (SELECT 1 FROM equipment_relation WHERE business_id = %s)""",
        (business, ROOT, business),
    ).fetchone()
    if done:
        return 0
    made = 0
    root = _area(conn, business, ROOT, "Equipment and Manufacturing", "category", None,
                 ("equipment", "machines", "manufacturing equipment"))  # fmt: skip
    cats: dict[str, UUID] = {}
    for cslug, cname, csyn, types in seed.CATEGORIES:
        cats[cslug] = _area(conn, business, cslug, cname, "equipment_category", root, csyn)
        for tslug, tname, tsyn in types:
            _area(conn, business, tslug, tname, "equipment_type", cats[cslug], tsyn)
            made += 1
    old = {
        "laser_engraving": ("Laser engraving", ("engraving", "laser cut")),
        "screen_printing": ("Screen printing", ("screen print",)),
        "embroidery": ("Embroidery", ("embroidered",)),
    }
    for slug, cat in seed.REPARENT.items():
        name, syn = old[slug]
        conn.execute(
            """INSERT INTO creative_area (business_id, parent_id, slug, name, kind, synonyms,
                   origin, created_by)
               VALUES (%s, %s, %s, %s, 'process', %s, 'seed', 'seed')
               ON CONFLICT (business_id, slug) DO UPDATE SET parent_id = EXCLUDED.parent_id
               WHERE creative_area.origin = 'seed'""",
            (business, cats[cat], slug, name, list(syn)),
        )
    for slug, name, cat, desc, food, art in seed.PROCESSES:
        conn.execute(
            """INSERT INTO manufacturing_process (business_id, slug, name, category_slug,
                   description, art, food_safe, origin, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'seed', 'seed') ON CONFLICT DO NOTHING""",
            (business, slug, name, cat, desc, Jsonb(art), food),
        )
    for slug, name, fam, syn, hazards in seed.MATERIALS:
        conn.execute(
            """INSERT INTO material (business_id, slug, name, family, synonyms, hazards,
                   origin, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, 'seed', 'seed') ON CONFLICT DO NOTHING""",
            (business, slug, name, fam, list(syn), hazards),
        )
    for proc, etype, mat, verdict, reason, cond, ev, src in seed.RULES:
        conn.execute(
            """INSERT INTO material_rule (business_id, process_slug, equipment_type_slug,
                   material_slug, verdict, reason, conditions, evidence, source_url,
                   source_title, origin, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'seed', 'seed')
               ON CONFLICT DO NOTHING""",
            (business, proc, etype, mat, verdict, reason, cond, ev,
             src[0] if src else None, src[1] if src else None),
        )  # fmt: skip
    for m in seed.MODELS:
        type_id = conn.execute(
            "SELECT id FROM creative_area WHERE business_id = %s AND slug = %s",
            (business, m["type"]),
        ).fetchone()
        assert type_id is not None  # noqa: S101
        conn.execute(
            """INSERT INTO equipment_model (business_id, type_area_id, manufacturer, model,
                   variant, summary, processes, specs, documentation, origin, created_by,
                   updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'seed', 'seed', 'seed')
               ON CONFLICT DO NOTHING""",
            (
                business,
                type_id[0],
                m["manufacturer"],
                m["model"],
                m.get("variant", ""),
                m["summary"],
                m["processes"],
                Jsonb(m["specs"]),
                Jsonb([{"title": t, "url": u, "kind": "manufacturer"} for t, u in m["docs"]]),
            ),
        )
    for a, b, kind, note in seed.RELATIONS:
        conn.execute(
            """INSERT INTO equipment_relation (business_id, from_process, to_process, kind,
                   note, origin)
               VALUES (%s, %s, %s, %s, %s, 'seed') ON CONFLICT DO NOTHING""",
            (business, a, b, kind, note),
        )
    return made


# The registry, loaded once per check ----------------------------------------------------


@dataclass
class Model:
    id: str
    manufacturer: str
    model: str
    variant: str
    type_slug: str
    processes: list[str]
    specs: dict[str, Any]
    status: str
    summary: str = ""

    @property
    def name(self) -> str:
        return " ".join(x for x in (self.manufacturer, self.model, self.variant) if x)


@dataclass
class Holding:
    id: str
    model_id: str | None
    type_slug: str
    label: str
    capability_class: str
    verified: bool
    supplier_verified: bool


@dataclass
class Registry:
    tax: Taxonomy
    models: dict[str, Model]
    processes: dict[str, dict[str, Any]]
    materials: dict[str, dict[str, Any]]
    rules: list[dict[str, Any]]
    relations: list[dict[str, Any]]
    holdings: list[Holding]

    # taxonomy helpers
    def root_id(self) -> UUID | None:
        a = self.tax.by_slug.get(ROOT)
        return a.id if a else None

    def is_equipment(self, slug: str) -> bool:
        a = self.tax.by_slug.get(slug)
        root = self.root_id()
        if a is None or root is None:
            return False
        # Process areas that sit under an equipment category (laser engraving, screen
        # printing, embroidery) stay creative areas.
        return a.id == root or (
            a.kind in ("equipment_category", "equipment_type") and root in self.tax.ancestors(a.id)
        )

    def types_under(self, slug: str) -> list[str]:
        """Equipment types at or under an equipment area."""
        a = self.tax.by_slug.get(slug)
        if a is None:
            return []
        ids = [a.id, *self.tax.descendants(a.id)]
        return [self.tax.by_id[i].slug for i in ids if self.tax.by_id[i].kind == "equipment_type"]

    def category_of(self, type_slug: str) -> str | None:
        a = self.tax.by_slug.get(type_slug)
        if a is None:
            return None
        for i in [a.id, *self.tax.ancestors(a.id)]:
            if self.tax.by_id[i].kind == "equipment_category":
                return self.tax.by_id[i].slug
        return None

    def type_processes(self, type_slug: str) -> list[str]:
        """Processes a type can perform: what its registered machines support, or (with no
        machine registered yet) every process of its category, which is only a guess."""
        out: list[str] = []
        for m in self.models.values():
            if m.type_slug == type_slug:
                out += [p for p in m.processes if p not in out]
        if out:
            return out
        cat = self.category_of(type_slug)
        return [s for s, p in self.processes.items() if p["category_slug"] == cat]

    def type_processes_known(self, type_slug: str) -> bool:
        return any(m.type_slug == type_slug and m.processes for m in self.models.values())

    def ownership(self, model_id: str | None = None, type_slug: str | None = None) -> str:
        """Best capability class held for a model (or any model of a type): 'registry' when
        it is not in My Equipment at all."""
        rank = {"current": 0, "outsourced": 1, "planned": 2, "future_experimental": 3}
        found = [
            h
            for h in self.holdings
            if (model_id and h.model_id == model_id)
            or (type_slug and not model_id and h.type_slug == type_slug)
        ]
        usable = [h for h in found if h.capability_class != "current" or h.verified]
        if not usable:
            return "registry"
        return min((h.capability_class for h in usable), key=lambda c: rank[c])

    def production_ready_holding(
        self,
        model_id: str | None,
        type_slug: str | None,
        *,
        excluded_models: set[str] | None = None,
        processes: set[str] | None = None,
        size: dict[str, float] | None = None,
        materials: set[str] | None = None,
    ) -> bool:
        """Whether a production-ready holding meets this requirement. Named by type, the
        holding must be a machine that isn't excluded and is recorded as doing every
        process asked of it (a holding recorded only by type can't confirm processes)."""
        types = set(self.types_under(type_slug) or [type_slug]) if type_slug else set()
        for h in self.holdings:
            if model_id:
                if h.model_id != model_id:
                    continue
            else:
                if not type_slug or h.type_slug not in types:
                    continue
                if h.model_id and h.model_id in (excluded_models or set()):
                    continue
                m = self.models.get(h.model_id or "")
                if processes and (m is None or not processes <= set(m.processes)):
                    continue
                # The same machine must also take the object's size.
                if size and (m is None or _too_large(m, size)):
                    continue
                # ... and permit every material it would work.
                if materials and m is not None and materials & set(self.prohibited_for(m)):
                    continue
            if h.capability_class == "current" and h.verified:
                return True
            if h.capability_class == "outsourced" and h.supplier_verified:
                return True
        return False

    def material(self, text: str) -> str | None:
        t = text.strip().lower().replace("-", " ")
        if not t:
            return None
        if t.replace(" ", "_") in self.materials:
            return t.replace(" ", "_")
        best: tuple[int, str] | None = None
        for slug, m in self.materials.items():
            for term in [m["name"].lower(), slug.replace("_", " "), *m["synonyms"]]:
                term = term.lower()
                if t == term:
                    return slug
                if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", t) and (
                    best is None or len(term) > best[0]
                ):
                    best = (len(term), slug)
        return best[1] if best else None

    def material_parts(self, text: str) -> list[str]:
        """Every registry material a description names ("PVC-backed cast acrylic" names
        PVC and cast acrylic), so a hazardous component is never dropped."""
        main = self.material(text)
        if main is None:
            return []
        t = text.strip().lower().replace("-", " ")
        out = [main]
        for slug, m in self.materials.items():
            if slug in out:
                continue
            for term in [m["name"].lower(), slug.replace("_", " "), *m["synonyms"]]:
                term = term.lower()
                if len(term) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", t):
                    # Skip a term that is only part of a longer recognized name.
                    if not any(term in n and term != n for n in self._names(out)):
                        out.append(slug)
                    break
        return out

    def prohibited_for(self, m: Model) -> list[str]:
        """Registry materials a machine's prohibited_materials specification names, whatever
        its evidence: a recorded prohibition is never ignored."""
        sp = m.specs.get("prohibited_materials")
        val = sp.get("value") if isinstance(sp, dict) else sp
        items = val if isinstance(val, list) else re.split(r"[;,\n]", str(val or ""))
        out: list[str] = []
        for it in items:
            for slug in self.material_parts(str(it)) if str(it).strip() else []:
                if slug not in out:
                    out.append(slug)
        return out

    def _names(self, slugs: list[str]) -> list[str]:
        out: list[str] = []
        for s in slugs:
            m = self.materials[s]
            out += [n.lower() for n in (m["name"], s.replace("_", " "), *m["synonyms"])]
        return out

    def process(self, text: str) -> str | None:
        t = text.strip().lower()
        if t.replace(" ", "_") in self.processes:
            return t.replace(" ", "_")
        for slug, p in self.processes.items():
            if t == p["name"].lower():
                return slug
        for slug, p in self.processes.items():
            if p["name"].lower() in t or slug.replace("_", " ") in t:
                return slug
        return None

    def equipment(self, text: str) -> tuple[str | None, str | None]:
        """(model id, type slug) a reference names; unit keys or free text."""
        t = text.strip()
        if t.startswith("model:"):
            m = self.models.get(t[6:])
            return (m.id, m.type_slug) if m else (None, None)
        if t.startswith(("type:", "category:")):
            slug = t.split(":", 1)[1]
            if slug in self.tax.by_slug and self.is_equipment(slug):
                # A category stays a category: picking one of its types would be arbitrary.
                return None, slug
            return None, None
        low = t.lower()
        live = sorted(
            (m for m in self.models.values() if m.status != "retired"), key=lambda m: -len(m.name)
        )
        # The full name (with its variant) first; a bare manufacturer + model only when it
        # names exactly one machine, so one variant is never mistaken for another.
        for m in live:
            if m.name.lower() in low:
                return m.id, m.type_slug
        generic = [m for m in live if f"{m.manufacturer} {m.model}".lower() in low]
        if len(generic) == 1:
            return generic[0].id, generic[0].type_slug
        # A model name without its manufacturer ("OR1 Rotary"), when it is distinctive
        # (five characters or more) and names exactly one machine.
        named = [
            m
            for m in live
            if len(m.model) >= 5
            and re.search(rf"(?<![a-z0-9]){re.escape(m.model.lower())}(?![a-z0-9])", low)
        ]
        if named:
            longest = max(len(m.model) for m in named)
            top = [m for m in named if len(m.model) == longest]
            if len({m.model.lower() for m in top}) == 1 and len(top) == 1:
                return top[0].id, top[0].type_slug
        best: tuple[int, str] | None = None
        for a in self.tax.by_id.values():
            if a.kind not in ("equipment_type", "equipment_category"):
                continue
            for term in self.tax.terms(a.id):
                if len(term) >= 3 and re.search(
                    rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", low
                ):
                    # A type beats a category named by an equally long term.
                    score = len(term) * 2 + (a.kind == "equipment_type")
                    if best is None or score > best[0]:
                        best = (score, a.slug)
        return (None, best[1]) if best else (None, None)

    def covers(self, slug: str | None, types: set[str]) -> bool:
        """Whether an equipment type (or every type of a category) is within `types`."""
        if not slug:
            return False
        under = self.types_under(slug) or [slug]
        return all(t in types for t in under)

    def rules_for(
        self, process: str | None, type_slug: str | None, material: str
    ) -> list[dict[str, Any]]:
        """Rules for a material that apply here: a rule naming a process and/or an equipment
        type applies when everything it names matches."""
        return [
            r
            for r in self.rules
            if r["material_slug"] == material
            and (r["process_slug"] is None or r["process_slug"] == process)
            and (r["equipment_type_slug"] is None or r["equipment_type_slug"] == type_slug)
        ]


def load(conn: psycopg.Connection, business: UUID, tax: Taxonomy | None = None) -> Registry:
    from idea_factory.knowledge import taxonomy as taxo

    if tax is None:
        tax = taxo.load(conn, business, include_retired=True)
    by_id = {a.id: a.slug for a in tax.by_id.values()}
    models = {
        str(r[0]): Model(str(r[0]), r[1], r[2], r[3], by_id.get(r[4], ""), list(r[5]), r[6],
                         r[7], r[8])
        for r in conn.execute(
            """SELECT id, manufacturer, model, variant, type_area_id, processes, specs, status,
                      summary
               FROM equipment_model WHERE business_id = %s""",
            (business,),
        )
    }  # fmt: skip
    processes = {
        r[0]: {"name": r[1], "category_slug": r[2], "art": r[3], "food_safe": r[4],
               "description": r[5]}
        for r in conn.execute(
            """SELECT slug, name, category_slug, art, food_safe, description
               FROM manufacturing_process WHERE business_id = %s""",
            (business,),
        )
    }  # fmt: skip
    materials = {
        r[0]: {"name": r[1], "family": r[2], "synonyms": list(r[3]), "hazards": r[4]}
        for r in conn.execute(
            "SELECT slug, name, family, synonyms, hazards FROM material WHERE business_id = %s",
            (business,),
        )
    }
    rules = [
        {"id": str(r[0]), "process_slug": r[1], "equipment_type_slug": r[2],
         "material_slug": r[3], "verdict": r[4], "reason": r[5], "conditions": r[6],
         "evidence": r[7], "source_url": r[8], "source_title": r[9], "verified_by": r[10],
         "origin": r[11]}
        for r in conn.execute(
            """SELECT id, process_slug, equipment_type_slug, material_slug, verdict, reason,
                      conditions, evidence, source_url, source_title, verified_by, origin
               FROM material_rule WHERE business_id = %s ORDER BY material_slug""",
            (business,),
        )
    ]  # fmt: skip
    relations = [
        {"from": r[0], "to": r[1], "kind": r[2], "note": r[3]}
        for r in conn.execute(
            "SELECT from_process, to_process, kind, note FROM equipment_relation "
            "WHERE business_id = %s",
            (business,),
        )
    ]
    holdings = [
        Holding(
            str(r[0]),
            str(r[1]) if r[1] else None,
            by_id.get(r[2], ""),
            r[3],
            r[4],
            r[5] is not None,
            r[6] is not None and (r[7] is None or r[7] > datetime.now(UTC)),
        )
        for r in conn.execute(
            """SELECT id, model_id, type_area_id, label, capability_class, verified_at,
                      supplier_verified_at, supplier_expires_at
               FROM equipment_inventory WHERE business_id = %s AND status = 'active'""",
            (business,),
        )
    ]
    return Registry(tax, models, processes, materials, rules, relations, holdings)


# Selection resolution -------------------------------------------------------------------


@dataclass
class Unit:
    key: str  # model:<id> | type:<slug> | category:<slug>
    kind: str
    name: str
    types: list[str]
    model_id: str | None = None
    manufacturer: str | None = None
    ownership: str = "registry"
    processes: list[str] = field(default_factory=list)


@dataclass
class EquipmentContext:
    strategy: str = "none"
    strict: bool = False
    units: list[Unit] = field(default_factory=list)
    excluded_types: list[str] = field(default_factory=list)
    excluded_models: list[str] = field(default_factory=list)
    excluded_manufacturers: list[str] = field(default_factory=list)
    restrictions: list[dict[str, Any]] = field(default_factory=list)
    supporting_processes: list[str] = field(default_factory=list)
    plan_manufacturing: bool = True
    conflicts: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.strategy != "none"

    @property
    def blocked(self) -> bool:
        return any(c.get("kind") == "equipment_unsatisfiable" for c in self.conflicts)

    def allowed_types(self) -> set[str]:
        out: set[str] = set()
        for u in self.units:
            if u.kind != "model":
                out.update(u.types)
        return out

    def allowed_models(self) -> set[str]:
        return {u.model_id for u in self.units if u.model_id}

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["active"] = self.active
        d["blocked"] = self.blocked
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> EquipmentContext:
        if not d:
            return cls()
        d = {k: v for k, v in d.items() if k not in ("active", "blocked")}
        d["units"] = [Unit(**u) for u in d.get("units", [])]
        return cls(**d)


def _model_unit(reg: Registry, m: Model) -> Unit:
    return Unit(
        f"model:{m.id}",
        "model",
        m.name,
        [m.type_slug],
        m.id,
        m.manufacturer,
        reg.ownership(model_id=m.id),
        list(m.processes),
    )


def _area_unit(reg: Registry, slug: str) -> Unit:
    a = reg.tax.by_slug[slug]
    kind = "type" if a.kind == "equipment_type" else "category"
    types = reg.types_under(slug) if kind == "category" else [slug]
    procs: list[str] = []
    for t in types:
        procs += [p for p in reg.type_processes(t) if p not in procs]
    if kind == "category":
        cat_procs = [s for s, p in reg.processes.items() if p["category_slug"] == slug]
        procs = cat_procs + [p for p in procs if p not in cat_procs]
    own = min(
        (reg.ownership(type_slug=t) for t in types),
        key=lambda c: ["current", "outsourced", "planned", "future_experimental", "registry"]
        .index(c),
        default="registry",
    )  # fmt: skip
    return Unit(f"{kind}:{slug}", kind, a.name, types, ownership=own, processes=procs)


def stored_equipment_rules(
    conn: psycopg.Connection,
    business: UUID,
    *,
    project_id: UUID | None,
    mode_names: list[str],
    brand_id: UUID | None,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id, scope, scope_ref, effect, model_id, manufacturer FROM equipment_rule
           WHERE business_id = %s AND state = 'active'
             AND (scope = 'global'
                  OR (scope = 'project' AND scope_ref = %s)
                  OR (scope = 'mode' AND scope_ref = ANY(%s))
                  OR (scope = 'brand' AND scope_ref = %s))
           ORDER BY created_at""",
        (business, str(project_id or ""), mode_names, str(brand_id or "")),
    ).fetchall()
    return [
        {"id": str(r[0]), "scope": r[1], "scope_ref": r[2], "effect": r[3],
         "model_id": str(r[4]) if r[4] else None, "manufacturer": r[5]}
        for r in rows
    ]  # fmt: skip


def resolve_selection(
    reg: Registry,
    *,
    strategy: str,
    strict: bool,
    picks: list[dict[str, str]],
    ownership: list[str],
    supporting_processes: list[str],
    plan_manufacturing: bool,
    excluded_areas: dict[str, list[Any]],
    included_areas: dict[str, dict[str, Any]],
    stored_rules: list[dict[str, Any]],
) -> EquipmentContext:
    """Turn a selection into the equipment a run may use.

    `excluded_areas` / `included_areas` come from the resolved area rules (every scope),
    so category and type exclusions follow the usual precedence and inheritance;
    `stored_rules` are machine and manufacturer rules of every scope; `picks` are this
    run's (and its preset's) machine and manufacturer picks plus area includes.
    """
    ctx = EquipmentContext(
        strategy=strategy,
        strict=strict or strategy in STRICT_STRATEGIES,
        supporting_processes=[p for p in supporting_processes if p in reg.processes],
        plan_manufacturing=plan_manufacturing,
    )
    # Exclusions -------------------------------------------------------------------------
    # The resolver already spreads exclusions to every type below an excluded area and
    # lifts valid exceptions, so take its type entries as they are.
    ex_types = sorted(
        s
        for s in excluded_areas
        if reg.is_equipment(s) and reg.tax.by_slug[s].kind == "equipment_type"
    )
    ex_models = {r["model_id"] for r in stored_rules if r["effect"] == "exclude" and r["model_id"]}
    ex_makers = {
        r["manufacturer"].lower()
        for r in stored_rules
        if r["effect"] == "exclude" and r["manufacturer"]
    }
    for p in picks:
        if p["state"] != "exclude":
            continue
        if p["kind"] == "model":
            ex_models.add(p["ref"])
        elif p["kind"] == "manufacturer":
            ex_makers.add(p["ref"].lower())
    for m in reg.models.values():
        if m.manufacturer.lower() in ex_makers:
            ex_models.add(m.id)
    ctx.excluded_types = ex_types
    ctx.excluded_models = sorted(ex_models)
    ctx.excluded_manufacturers = sorted(ex_makers)
    if strategy == "none":
        return ctx

    # Persistent restrictions (brand, project, mode, global includes) ------------------
    by_scope: dict[str, dict[str, set[str]]] = {}
    for slug, inc in included_areas.items():
        if not reg.is_equipment(slug):
            continue
        # Each persistent scope that includes the area restricts to it (an area included
        # at two scopes counts for both; taking only the highest made overlapping
        # restrictions look disjoint).
        for scope in inc.get("scopes") or [inc.get("scope")]:
            if scope in ("run", "preset", None):
                continue
            by_scope.setdefault(scope, {"types": set(), "models": set()})["types"].update(
                reg.types_under(slug)
            )
    for r in stored_rules:
        if r["effect"] != "include":
            continue
        entry = by_scope.setdefault(r["scope"], {"types": set(), "models": set()})
        if r["model_id"]:
            entry["models"].add(r["model_id"])
        else:
            entry["models"].update(
                m.id
                for m in reg.models.values()
                if m.manufacturer.lower() == r["manufacturer"].lower()
            )
    ctx.restrictions = [
        {"scope": s, "types": sorted(v["types"]), "models": sorted(v["models"])}
        for s, v in sorted(by_scope.items())
    ]

    def within(u: Unit) -> str | None:
        for r in ctx.restrictions:
            if u.model_id:
                ok = u.model_id in r["models"] or u.types[0] in r["types"]
            else:
                ok = bool(u.types) and set(u.types) <= set(r["types"])
                if not ok and u.kind == "category":
                    # A category is allowed in part: narrow it to the permitted types.
                    keep = [t for t in u.types if t in r["types"]]
                    if keep:
                        u.types = keep
                        ok = True
            if not ok:
                return str(r["scope"])
        return None

    # Units from the run's picks --------------------------------------------------------
    units: list[Unit] = []
    for slug, inc in included_areas.items():
        if (
            reg.is_equipment(slug)
            and set(inc.get("scopes") or [inc.get("scope")]) & {"run", "preset"}
            and slug != ROOT
        ):
            units.append(_area_unit(reg, slug))
    for p in picks:
        if p["state"] != "include":
            continue
        if p["kind"] == "model":
            picked = reg.models.get(p["ref"])
            if picked is None:
                ctx.conflicts.append(
                    {
                        "kind": "unknown_equipment",
                        "message": f"no machine {p['ref']} in the registry",
                    }
                )
                continue
            units.append(_model_unit(reg, picked))
        elif p["kind"] == "manufacturer":
            found = [
                m
                for m in reg.models.values()
                if m.manufacturer.lower() == p["ref"].lower() and m.status == "active"
            ]
            if not found:
                ctx.conflicts.append(
                    {
                        "kind": "unknown_equipment",
                        "message": f"no machines by {p['ref']} in the registry",
                    }
                )
            units += [_model_unit(reg, m) for m in found]
    wanted_class = {"current": "current", "planned": "planned", "outsourced": "outsourced"}
    if strategy in wanted_class:
        cls = wanted_class[strategy]
        held = [
            h
            for h in reg.holdings
            if h.capability_class == cls and (cls != "current" or h.verified)
        ]
        if units:
            kept = []
            for u in units:
                match = [
                    h
                    for h in held
                    if (u.model_id and h.model_id == u.model_id)
                    or (not u.model_id and h.type_slug in u.types)
                ]
                if match and u.model_id:
                    kept.append(u)
                elif match:
                    # A type or category pick narrows to the machines actually held, so
                    # models of that type the business doesn't hold stay out.
                    for h in match:
                        if h.model_id and h.model_id in reg.models:
                            kept.append(_model_unit(reg, reg.models[h.model_id]))
                        elif h.type_slug:
                            kept.append(_area_unit(reg, h.type_slug))
                else:
                    ctx.conflicts.append(
                        {
                            "kind": "equipment_not_held",
                            "message": f"{u.name} is not in My Equipment as {cls}",
                        }
                    )
            units = list({u.key: u for u in kept}.values())
        else:
            for h in held:
                if h.model_id and h.model_id in reg.models:
                    units.append(_model_unit(reg, reg.models[h.model_id]))
                elif h.type_slug:
                    units.append(_area_unit(reg, h.type_slug))
    elif not units and ctx.restrictions and strategy in NEEDS_UNITS:
        # No picks: work within what the brand, project or mode allows.
        first = ctx.restrictions[0]
        units = [_model_unit(reg, reg.models[m]) for m in first["models"] if m in reg.models]
        units += [_area_unit(reg, t) for t in first["types"]]
    if ownership:
        want = {
            "owned": "current",
            "planned": "planned",
            "future": "future_experimental",
            "outsourced": "outsourced",
            "registry": "registry",
        }
        allowed = {want[o] for o in ownership if o in want}
        kept = []
        for u in units:
            if u.ownership in allowed:
                kept.append(u)
            else:
                ctx.conflicts.append(
                    {
                        "kind": "ownership_filter",
                        "message": f"{u.name} left out: it is {_own_label(u.ownership)}",
                    }
                )
        units = kept
    # Exclusions and restrictions win over picks -----------------------------------------
    final: list[Unit] = []
    seen: set[str] = set()
    for u in units:
        if u.key in seen:
            continue
        seen.add(u.key)
        if u.model_id and u.model_id in ex_models:
            ctx.conflicts.append(
                {
                    "kind": "excluded_equipment",
                    "message": f"{u.name} is selected but excluded; the exclusion wins",
                }
            )
            continue
        bad = [t for t in u.types if t in ex_types]
        if bad and (u.model_id or set(u.types) <= set(ex_types)):
            ctx.conflicts.append(
                {
                    "kind": "excluded_equipment",
                    "message": f"{u.name} is selected but its equipment type is "
                    "excluded; the exclusion wins",
                }
            )
            continue
        if bad:
            u.types = [t for t in u.types if t not in ex_types]
            ctx.notes.append(f"{u.name}: excluded types left out ({', '.join(bad)})")
        scope = within(u)
        if scope:
            ctx.conflicts.append(
                {
                    "kind": "outside_restriction",
                    "message": f"{u.name} is outside the {scope}'s equipment restriction; left out",
                }
            )
            continue
        final.append(u)
    ctx.units = final
    if (strategy in NEEDS_UNITS or ctx.strict) and not final:
        why = {
            "current": "no equipment is in My Equipment as owned and verified by a person",
            "planned": "no equipment is in My Equipment as a planned purchase",
            "outsourced": "no outsourced or partner capability is in My Equipment",
        }.get(strategy, "no equipment is left to work with after the exclusions and "
                        "restrictions" if strategy in NEEDS_UNITS
                        else "strict compatibility needs at least one selected piece of "
                        "equipment")  # fmt: skip
        ctx.conflicts.append(
            {"kind": "equipment_unsatisfiable",
             "message": f"{STRATEGY_LABELS[strategy]}: {why}; nothing would be generated"}
        )  # fmt: skip
    if strategy == "combined" and len(final) == 1:
        ctx.notes.append("Combined exploration with one piece of equipment: the concepts "
                         "combine its processes with authorized supporting processes")  # fmt: skip
    return ctx


def _own_label(o: str) -> str:
    return {
        "current": "owned and verified",
        "planned": "a planned purchase",
        "future_experimental": "future/experimental",
        "outsourced": "outsourced",
        "registry": "not in My Equipment",
    }.get(o, o)


def _fmt_spec(s: dict[str, Any]) -> str:
    v = s.get("value")
    if isinstance(v, dict):
        dims = [f"{v[k]}" for k in ("x_mm", "y_mm", "z_mm") if k in v]
        txt = " x ".join(dims) + " mm" if dims else ""
        if v.get("usd") is not None:
            txt = f"${v['usd']}"
        if v.get("note"):
            txt = (txt + " " if txt else "") + f"({v['note']})"
        v = txt
    elif isinstance(v, list):
        v = ", ".join(map(str, v))
    return f"{v} [{s.get('evidence', 'unknown')}]"


def unit_profile(reg: Registry, u: Unit) -> str:
    """One line about a unit for a prompt: what it can do, from the registry."""
    procs = ", ".join(reg.processes[p]["name"] for p in u.processes if p in reg.processes)
    parts = [f"{u.name} ({u.kind}; {_own_label(u.ownership)}; key {u.key})"]
    if procs:
        parts.append(f"processes: {procs}")
    if u.model_id:
        m = reg.models[u.model_id]
        for key in (
            "working_area",
            "max_object_dimensions",
            "compatible_materials",
            "supported_colors_finishes",
            "limitations",
        ):
            if key in m.specs:
                parts.append(f"{key.replace('_', ' ')}: {_fmt_spec(m.specs[key])}")
    mats_ok: list[str] = []
    mats_no: list[str] = []
    cannot: dict[str, list[str]] = {}
    for r in reg.rules:
        if r["equipment_type_slug"] and r["equipment_type_slug"] not in u.types:
            continue
        if r["process_slug"] and r["process_slug"] not in u.processes:
            continue
        name = reg.materials.get(r["material_slug"], {}).get("name", r["material_slug"])
        if r["verdict"] == "prohibited":
            if name not in mats_no:
                mats_no.append(name)
        elif r["verdict"] == "incompatible":
            proc = reg.processes.get(r["process_slug"] or "", {}).get("name", "this equipment")
            cannot.setdefault(proc, []).append(name)
        elif r["verdict"] == "compatible" and name not in mats_ok:
            mats_ok.append(name)
    if mats_ok:
        parts.append("works with: " + ", ".join(mats_ok[:12]))
    if mats_no:
        parts.append("NEVER use (unsafe): " + ", ".join(mats_no[:12]))
    for proc, names in cannot.items():
        parts.append(f"can't do {proc} on: " + ", ".join(names[:8]))
    return "; ".join(parts)


# Deterministic plan check ---------------------------------------------------------------


def _dims(v: Any) -> dict[str, float]:
    """Millimetre dimensions from {"x_mm": .., "y_mm": ..} or from text a person typed:
    "600 x 305 mm", "600 x 305 x 100" (or with a multiplication sign) or
    "x mm: 600; y mm: 305"."""
    if isinstance(v, str):
        named = dict(re.findall(r"\b([xyz])[\s_]*mm\s*[:=]\s*(\d+(?:\.\d+)?)", v.lower()))
        if named:
            return {f"{k}_mm": float(n) for k, n in named.items()}
        nums = re.findall(r"\d+(?:\.\d+)?", v)
        factor = _unit_factor(v.lower())
        if (
            factor is not None
            and 2 <= len(nums) <= 3
            and re.search(r"\d\s*(?:mm|cm|in|\"|m)?\s*[x\u00d7*]\s*\d", v.lower())
        ):
            return {f"{k}_mm": float(n) * factor for k, n in zip("xyz", nums, strict=False)}
        return {}
    if not isinstance(v, dict):
        return {}
    out = {}
    for k in ("x_mm", "y_mm", "z_mm"):
        try:
            if v.get(k) is not None:
                out[k] = float(v[k])
        except (TypeError, ValueError):
            pass
    return out


def _unit_factor(t: str) -> float | None:
    """Millimetres per unit named in a dimension text; no unit means millimetres. Units
    that are mixed or not recognised give None, so the size stays unknown."""
    found = set()
    for unit, pat in (
        (1.0, r"\d\s*(?:mm|millimet(?:er|re)s?)\b"),
        (10.0, r"\d\s*(?:cm|centimet(?:er|re)s?)\b"),
        (25.4, r"\d\s*(?:in|inch|inches)\b|\d\s*\""),
        (304.8, r"\d\s*(?:ft|feet|foot)\b|\d\s*'"),
        (1000.0, r"\d\s*(?:m|met(?:er|re)s?)\b"),
    ):
        if re.search(pat, t):
            found.add(unit)
    if len(found) > 1:
        return None
    if found:
        return found.pop()
    # A unit word that isn't recognised (yards, px, ...) leaves the size unknown.
    return None if re.search(r"\d\s*[a-z]{2,}", t.replace("x", " ")) else 1.0


def _too_large(m: Model, size: dict[str, float]) -> bool:
    for key in ("max_object_dimensions", "working_area"):
        s = m.specs.get(key)
        lim = _dims(s.get("value")) if s else {}
        if lim:
            return any(k in size and size[k] > lim[k] for k in lim)
    return False


def check_plan(reg: Registry, ctx: EquipmentContext, plan: dict[str, Any]) -> dict[str, Any]:
    """Check a drafted manufacturing plan against the registry. Returns the overall status,
    every finding and the equipment it uses (for links). No model is consulted."""
    findings: list[dict[str, Any]] = []
    uses: list[dict[str, Any]] = []
    allowed_types = ctx.allowed_types()
    allowed_models = ctx.allowed_models()
    # Strict with nothing selected fails closed: no equipment is inside the selection.
    selection_on = ctx.strict

    def add(kind: str, level: str, msg: str, **kw: Any) -> None:
        findings.append({"kind": kind, "level": level, "message": msg, **kw})

    needs = [(e, "primary") for e in plan.get("primary_equipment", [])] + [
        (e, "supporting") for e in plan.get("supporting_equipment", [])
    ]

    # Equipment named only in a step is still used: it gets the same checks as the listed
    # equipment, so a step can't slip an unselected or excluded machine past them.
    def ident(name: str) -> tuple[str | None, str | None] | str:
        got = reg.equipment(name)
        return got if got != (None, None) else name.strip().lower()

    # A machine a step depends on is required, even if the draft called it optional.
    step_ids = {ident(str(st.get("equipment"))) for st in plan.get("sequence") or []
                if str(st.get("equipment") or "").strip()}  # fmt: skip
    needs = [
        ({**e, "requirement": "required"}, role)
        if e.get("requirement", "required") != "required"
        and any(ident(str(n)) in step_ids for n in (e.get("ref"), e.get("name")) if n)
        else (e, role)
        for e, role in needs
    ]
    listed = {ident(str(n)) for e, _ in needs for n in (e.get("ref"), e.get("name")) if n}
    for st in plan.get("sequence") or []:
        ref = str(st.get("equipment") or "").strip()
        if ref and ident(ref) not in listed:
            listed.add(ident(ref))
            # Stored as supporting equipment (the link roles are primary/supporting).
            needs.append(({"ref": ref, "name": ref, "requirement": "required",
                           "from_step": True}, "supporting"))  # fmt: skip
    for e, role in needs:
        ref = str(e.get("ref") or e.get("name") or "")
        req = e.get("requirement", "required")
        mid, tslug = reg.equipment(ref)
        if mid is None and tslug is None:
            mid, tslug = reg.equipment(str(e.get("name", "")))
        use = {"ref": ref, "name": e.get("name", ref), "role": role, "requirement": req,
               "model_id": mid, "type_slug": tslug,
               "from_step": bool(e.get("from_step")),
               "offer_item": str(e.get("offer_item") or "")}  # fmt: skip
        uses.append(use)
        label = e.get("name") or ref
        if mid is None and tslug is None:
            add("unknown_equipment", "unknown", f"{label}: not in the equipment registry")
            continue
        if req != "required":
            continue
        if (mid and mid in ctx.excluded_models) or (
            tslug and reg.covers(tslug, set(ctx.excluded_types))
        ):
            add(
                "excluded_equipment",
                "outside_selection",
                f"{label} is excluded but the plan requires it",
                equipment=ref,
            )
            continue
        for r in ctx.restrictions:
            # Brand, project, mode and global restrictions bind every run, strict or not.
            t = tslug or (reg.models[mid].type_slug if mid else None)
            if not ((mid and mid in r["models"]) or reg.covers(t, set(r["types"]))):
                add(
                    "outside_restriction",
                    "outside_selection",
                    f"{label} is outside the {r['scope']}'s equipment restriction",
                    equipment=ref,
                )
                break
        my_steps = [
            st
            for st in plan.get("sequence") or []
            if (
                str(st.get("equipment") or "").strip() and ident(str(st["equipment"])) == ident(ref)
            )
            or (role == "primary" and not str(st.get("equipment") or "").strip())
        ]
        asked = {p for st in my_steps for p in [reg.process(str(st.get("process", "")))] if p}
        mat_lists = [st.get("materials") for st in my_steps]
        if role == "primary" and not plan.get("sequence"):
            mat_lists.append(None)  # no steps: the primary works the plan's materials
        asked_mats = {
            part
            for ml in mat_lists
            for mt in (ml or plan.get("materials") or [])
            for part in reg.material_parts(
                str(mt.get("material", mt) if isinstance(mt, dict) else mt)
            )
        }
        if selection_on:
            ok = (mid and mid in allowed_models) or reg.covers(tslug, allowed_types)
            # Supporting equipment that only does processes the run authorizes as supporting
            # is allowed (exclusions and restrictions above still apply to it).
            ok = ok or (
                role == "supporting" and bool(asked) and asked <= set(ctx.supporting_processes)
            )
            if not ok:
                add(
                    "outside_selection",
                    "outside_selection",
                    f"{label} is required but not in the selected equipment",
                    equipment=ref,
                )
        if reg.production_ready_holding(
            mid,
            tslug,
            excluded_models=set(ctx.excluded_models),
            processes=asked,
            size=_dims(plan.get("object_size_mm")),
            materials=asked_mats,
        ):
            use["owned"] = True
        else:
            use["owned"] = False
            add(
                "not_held",
                "unverified",
                f"{label} is {_own_label(reg.ownership(mid, tslug if not mid else None))}",
                equipment=ref,
            )
    # Processes, steps and materials -----------------------------------------------------
    plan_mats = [str(m.get("material", m) if isinstance(m, dict) else m)
                 for m in plan.get("materials", [])]  # fmt: skip
    steps = plan.get("sequence") or []
    if not steps:
        steps = [{"process": p, "equipment": "", "materials": plan_mats}
                 for p in plan.get("processes", [])]  # fmt: skip
    proc_used: set[str] = set()
    for st in steps:
        pslug = reg.process(str(st.get("process", "")))
        mid, tslug = (
            reg.equipment(str(st.get("equipment", ""))) if st.get("equipment") else (None, None)
        )
        if pslug is None:
            add(
                "unknown_process",
                "unknown",
                f"process '{st.get('process')}' is not in the registry",
            )
        else:
            proc_used.add(pslug)
        if pslug and not mid and not tslug and not selection_on and pslug != "hand_finishing":
            # A step with no named equipment: some required equipment must be able to do it.
            capable = any(
                u["requirement"] == "required"
                and (
                    (u["model_id"] and pslug in reg.models[u["model_id"]].processes)
                    or (not u["model_id"] and u["type_slug"]
                        and reg.type_processes_known(u["type_slug"])
                        and pslug in reg.type_processes(u["type_slug"]))
                )
                for u in uses
            )  # fmt: skip
            if not capable:
                add(
                    "unconfirmed_process",
                    "unverified",
                    f"step '{st.get('process')}' names no equipment and none of the required "
                    "equipment is known to do it",
                )
        if selection_on and pslug and not mid and not tslug:
            # A step with no named equipment: the process must come from the selection or
            # an authorized supporting process.
            covered = any(pslug in u.processes for u in ctx.units)
            if not covered and pslug not in ctx.supporting_processes and pslug != "hand_finishing":
                add(
                    "outside_selection",
                    "outside_selection",
                    f"step '{st.get('process')}' needs equipment that is not selected",
                )
        if pslug and tslug and not mid:
            # Equipment named by type: check the process against what machines of that type
            # are registered to do; with none registered the capability is unconfirmed.
            tname = reg.tax.by_slug[tslug].name if tslug in reg.tax.by_slug else tslug
            if not reg.type_processes_known(tslug):
                add(
                    "unconfirmed_process",
                    "unverified",
                    f"no registered {tname} confirms it can do {reg.processes[pslug]['name']}",
                )
            elif pslug not in reg.type_processes(tslug):
                add(
                    "unsupported_process",
                    "incompatible",
                    f"no registered {tname} supports {reg.processes[pslug]['name']}",
                )
        if mid and pslug and not reg.models[mid].processes:
            add(
                "unconfirmed_process",
                "unverified",
                f"{reg.models[mid].name} has no recorded processes, so "
                f"{reg.processes[pslug]['name']} is unconfirmed",
                equipment=mid,
            )
        if mid and pslug:
            m = reg.models[mid]
            if m.processes and pslug not in m.processes:
                add(
                    "unsupported_process",
                    "incompatible",
                    f"{m.name} does not support {reg.processes[pslug]['name']}",
                    equipment=mid,
                )
        if mid and not tslug:
            tslug = reg.models[mid].type_slug
        # The equipment types doing this step: the named one, or (for a step that names
        # none) every required machine able to do its process, so their type-specific
        # material rules apply too.
        step_types: list[str | None] = [tslug] if tslug else []
        if not step_types and pslug:
            for u in uses:
                if u["requirement"] != "required":
                    continue
                mdl = reg.models[u["model_id"]] if u["model_id"] else None
                t = u["type_slug"] or (mdl.type_slug if mdl else None)
                can = (
                    pslug in mdl.processes
                    if mdl
                    else bool(t) and pslug in reg.type_processes(str(t))
                )
                if can and t not in step_types:
                    step_types.append(t)
        mats = [str(x) for x in (st.get("materials") or plan_mats)]
        parts: list[str] = []
        for mt in mats:
            found = reg.material_parts(mt)
            if not found:
                add("unknown_material", "unknown", f"material '{mt}' is not in the registry")
            parts += [p for p in found if p not in parts]
        # A machine's own prohibited materials override any generic compatibility rule.
        step_models = [mid] if mid else []
        if not step_models and not tslug and pslug:
            step_models = [
                u["model_id"]
                for u in uses
                if u["requirement"] == "required"
                and u["model_id"]
                and pslug in reg.models[u["model_id"]].processes
            ]
        if tslug and not mid:
            # Named by type: the held machines of that type that would do the work must
            # permit its materials. All of them prohibiting a material makes it unsafe.
            types = set(reg.types_under(tslug) or [tslug])
            held = {
                h.model_id
                for h in reg.holdings
                if h.model_id and h.type_slug in types and h.model_id not in ctx.excluded_models
            }
            for mslug in parts:
                banned = sorted(
                    reg.models[x].name
                    for x in held
                    if x in reg.models and mslug in reg.prohibited_for(reg.models[x])
                )
                if banned:
                    add(
                        "machine_prohibited",
                        "unsafe" if len(banned) == len(held) else "unverified",
                        f"{reg.materials[mslug]['name']} is prohibited on {', '.join(banned)}",
                        material=mslug,
                    )
        for smid in step_models:
            sm = reg.models[smid]
            for mslug in reg.prohibited_for(sm):
                if mslug in parts:
                    add(
                        "machine_prohibited",
                        "unsafe",
                        f"{reg.materials[mslug]['name']} is prohibited on {sm.name}",
                        equipment=smid,
                        material=mslug,
                        evidence=str((sm.specs.get("prohibited_materials") or {}).get("evidence")),
                    )
        for mslug in parts:
            rules = []
            if pslug or step_types:
                seen_rules: set[str] = set()
                for t in step_types or [None]:
                    for r in reg.rules_for(pslug, t, mslug):
                        if str(r["id"]) not in seen_rules:
                            seen_rules.add(str(r["id"]))
                            rules.append(r)
            if not rules:
                if pslug:
                    add(
                        "unknown_compatibility",
                        "unknown",
                        f"no rule yet for {reg.materials[mslug]['name']} with "
                        f"{reg.processes[pslug]['name']}",
                        material=mslug,
                        process=pslug,
                    )
                continue
            for r in rules:
                level = {
                    "prohibited": "unsafe",
                    "incompatible": "incompatible",
                    "conditional": "conditional",
                    "compatible": "ok",
                }[r["verdict"]]
                add(
                    "material_rule",
                    level,
                    f"{reg.materials[mslug]['name']} with "
                    f"{reg.processes.get(r['process_slug'] or '', {}).get('name') or r['equipment_type_slug']}"  # noqa: E501
                    f": {r['verdict']} — {r['reason']}"
                    + (f" ({r['conditions']})" if r["conditions"] else ""),
                    material=mslug,
                    process=r["process_slug"],
                    rule_id=r["id"],
                    evidence=r["evidence"],
                    source=r.get("source_url"),
                )
    # Food contact, children and size ------------------------------------------------------
    for p in plan.get("food_contact_processes", []) or []:
        pslug = reg.process(str(p))
        if pslug is None:
            add("unknown_process", "unknown", f"food-contact process '{p}' is not in the registry")
            continue
        fs = reg.processes[pslug]["food_safe"]
        if fs == "no":
            add(
                "food_contact",
                "unsafe",
                f"{reg.processes[pslug]['name']} is not food-safe but touches food or drink",
            )
        else:
            add(
                "food_contact",
                "unverified",
                f"{reg.processes[pslug]['name']} on a food-contact surface needs a certified "
                "food-safe material and test",
            )
    if plan.get("children_product"):
        add(
            "children_product",
            "unverified",
            "Children's product: needs safety testing and certification before sale",
        )
    size = _dims(plan.get("object_size_mm"))
    if size:
        for u in uses:
            if u["requirement"] != "required" or not (u["model_id"] or u["type_slug"]):
                continue
            if u.get("offer_item"):
                # Added for another product of the offer: the plan's size is not that
                # product's size, so it can't be checked here (nor rejected on it).
                add("size_unconfirmed", "unverified",
                    f"{u['name']}: size of the offered {u['offer_item']} not checked "
                    "(the plan's size is for its own product)", equipment=u["ref"])  # fmt: skip
                continue
            if not u["model_id"]:
                # Named by type: the machines held of that type decide; with none known
                # the size can't be confirmed.
                held = {h.model_id for h in reg.holdings
                        if h.model_id in reg.models
                        and reg.covers(reg.models[h.model_id].type_slug, set(
                            reg.types_under(u["type_slug"]) or [u["type_slug"]]))}  # fmt: skip
                fits = [mid for mid in held if not _too_large(reg.models[mid], size)]
                if not held:
                    add("size_unconfirmed", "unverified",
                        f"{u['name']}: no machine of this type in My Equipment to check a "
                        f"{size} object against", equipment=u["ref"])  # fmt: skip
                elif not fits:
                    add("too_large", "incompatible",
                        f"{u['name']}: object {size} exceeds every machine of this type in "
                        "My Equipment", equipment=u["ref"])  # fmt: skip
                continue
            m = reg.models[u["model_id"]]
            for key in ("max_object_dimensions", "working_area"):
                s = m.specs.get(key)
                lim = _dims(s.get("value")) if s else {}
                if not lim:
                    continue
                over = [k for k in lim if k in size and size[k] > lim[k]]
                if over:
                    add("too_large", "incompatible",
                        f"{m.name}: object {size} exceeds {key.replace('_', ' ')} {lim} "
                        f"[{(s or {}).get('evidence')}]", equipment=u["model_id"])  # fmt: skip
                break
    # Overall status ----------------------------------------------------------------------
    levels = {f["level"] for f in findings}
    if "unsafe" in levels:
        status = "unsafe"
    elif "incompatible" in levels:
        status = "incompatible"
    elif "outside_selection" in levels:
        status = "outside_selection"
    elif "unknown" in levels or not uses:
        status = "unknown"
    else:
        verified_rules = all(
            f.get("evidence") == "verified" for f in findings if f["kind"] == "material_rule"
        )
        all_held = all(u.get("owned") for u in uses if u["requirement"] == "required")
        # A conditional rule ("needs marking spray", "ventilate") is never confirmed for a
        # specific plan by the registry, so such a plan stays unverified.
        status = (
            "compatible_verified"
            if all_held and verified_rules and not levels & {"unverified", "conditional"}
            else "compatible_unverified"
        )
    for u in uses:
        mine = [f for f in findings if f.get("equipment") in (u["ref"], u["model_id"])]
        worst = next(
            (lv for lv in ("unsafe", "incompatible", "outside_selection", "unknown")
             if any(f["level"] == lv for f in mine)),
            None,
        )  # fmt: skip
        if u["model_id"] is None and u["type_slug"] is None:
            worst = "unknown"
        u["fit"] = worst or (
            "unsafe" if status == "unsafe" else
            "incompatible" if status == "incompatible" else
            "verified" if u.get("owned") and status == "compatible_verified" else "unverified"
        )  # fmt: skip
    return {
        "status": status,
        "findings": findings,
        "uses": uses,
        "processes": sorted(proc_used),
        "checked_at": datetime.now(UTC).isoformat(),
        "method": "deterministic registry check (material rules, supported processes, "
        "working areas, ownership); no model involved",
    }


def store_plan(
    conn: psycopg.Connection,
    business: UUID,
    reg: Registry,
    *,
    idea_id: UUID,
    plan: dict[str, Any],
    check: dict[str, Any],
    strategy: str,
    run_id: UUID | None,
    by: str,
    operation_id: UUID | None = None,
) -> UUID:
    row = conn.execute(
        """INSERT INTO manufacturing_plan (business_id, idea_id, version, run_id, strategy, plan,
               checks, status, operation_id, created_by)
           VALUES (%s, %s, (SELECT coalesce(max(version), 0) + 1 FROM manufacturing_plan
                            WHERE idea_id = %s), %s, %s, %s, %s, %s, %s, %s)
           RETURNING id""",
        (business, idea_id, idea_id, run_id, strategy, Jsonb(plan), Jsonb(check),
         check["status"], operation_id, by),
    ).fetchone()  # fmt: skip
    assert row is not None  # noqa: S101
    plan_id = UUID(str(row[0]))
    conn.execute(
        "DELETE FROM equipment_link WHERE idea_id = %s AND plan_id IS NOT NULL", (idea_id,)
    )
    for u in check["uses"]:
        type_id = reg.tax.by_slug[u["type_slug"]].id if u["type_slug"] in reg.tax.by_slug else None
        if not u["model_id"] and not type_id:
            continue
        conn.execute(
            """INSERT INTO equipment_link (business_id, model_id, type_area_id, idea_id, role,
                   requirement, fit, plan_id, run_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (business, u["model_id"], type_id, idea_id, u["role"], u["requirement"],
             u["fit"], plan_id, run_id),
        )  # fmt: skip
    return plan_id


def link_artwork(
    conn: psycopg.Connection,
    business: UUID,
    reg: Registry,
    *,
    artwork_id: UUID,
    units: list[Unit],
    run_id: UUID | None,
    by: str,
) -> int:
    """An artwork made for selected equipment: an artistic concept for its processes, never
    a manufacturing-ready file."""
    n = 0
    for u in units:
        type_slug = u.types[0] if u.types else None
        type_id = reg.tax.by_slug[type_slug].id if type_slug in reg.tax.by_slug else None
        conn.execute(
            """INSERT INTO equipment_link (business_id, model_id, type_area_id, artwork_id,
                   role, requirement, process_slug, fit, run_id)
               VALUES (%s, %s, %s, %s, 'target_process', 'required', %s, 'concept', %s)""",
            (business, u.model_id, type_id, artwork_id,
             u.processes[0] if u.processes else None, run_id),
        )  # fmt: skip
        for p in u.processes[:3]:
            conn.execute(
                """INSERT INTO artwork_readiness (business_id, artwork_id, process_slug,
                       model_id, level, run_id, set_by)
                   VALUES (%s, %s, %s, %s, 'concept', %s, %s) ON CONFLICT DO NOTHING""",
                (business, artwork_id, p, u.model_id, run_id, by),
            )
            n += 1
    return n


# Opportunity intelligence ---------------------------------------------------------------


def _latest_plans(conn: psycopg.Connection, business: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT DISTINCT ON (p.idea_id) p.idea_id, p.id, p.status, p.checks, p.plan,
                  v.title, i.status
           FROM manufacturing_plan p JOIN idea i ON i.id = p.idea_id
           JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           WHERE p.business_id = %s
           ORDER BY p.idea_id, p.version DESC""",
        (business,),
    ).fetchall()
    return [
        {"idea_id": str(r[0]), "plan_id": str(r[1]), "status": r[2], "checks": r[3],
         "plan": r[4], "title": r[5], "idea_status": r[6]}
        for r in rows
    ]  # fmt: skip


def _required(p: dict[str, Any]) -> list[tuple[str | None, str | None]]:
    return [
        (u.get("model_id"), u.get("type_slug"))
        for u in p["checks"].get("uses", [])
        if u.get("requirement") == "required"
    ]


def _matches(need: tuple[str | None, str | None], model_id: str | None, type_slug: str) -> bool:
    mid, tslug = need
    if model_id:
        return mid == model_id or (mid is None and tslug == type_slug)
    return tslug == type_slug


def opportunity(
    conn: psycopg.Connection, business: UUID, reg: Registry, *, model_id: str | None = None,
    type_slug: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    """What one machine (or equipment type) would add, from what is already in the factory.
    Revenue figures are model estimates of price and cost (speculation), never demand."""
    if model_id:
        m = reg.models.get(model_id)
        if m is None:
            raise EquipmentError("no such machine")
        type_slug = m.type_slug
        name = m.name
        processes = m.processes or reg.type_processes(type_slug)
        specs = m.specs
    else:
        if not type_slug or type_slug not in reg.tax.by_slug:
            raise EquipmentError("no such equipment type")
        name = reg.tax.by_slug[type_slug].name
        processes = reg.type_processes(type_slug)
        specs = {}
    assert type_slug is not None  # noqa: S101
    plans = _latest_plans(conn, business)
    requiring, unlocked = [], []
    for p in plans:
        needs = _required(p)
        if not any(_matches(n, model_id, type_slug) for n in needs):
            continue
        requiring.append(p)
        others = [n for n in needs if not _matches(n, model_id, type_slug)]
        if p["status"] in ("unsafe", "incompatible"):
            continue
        if all(reg.production_ready_holding(mid, ts) for mid, ts in others):
            unlocked.append(p)
    art = conn.execute(
        """SELECT DISTINCT w.id, w.title FROM artwork w
           LEFT JOIN artwork_readiness r ON r.artwork_id = w.id
           LEFT JOIN equipment_link l ON l.artwork_id = w.id
           LEFT JOIN product_adaptation a ON a.artwork_id = w.id
           WHERE w.business_id = %s AND w.status NOT IN ('rejected', 'quarantined')
             AND (r.process_slug = ANY(%s) OR l.model_id::text = %s
                  OR l.type_area_id = %s OR a.method = ANY(%s))
           LIMIT 200""",
        (business, processes, model_id or "", reg.tax.by_slug[type_slug].id,
         processes + [_ADAPT_ALIAS.get(p, p) for p in processes]),
    ).fetchall()  # fmt: skip
    brands = conn.execute(
        """SELECT DISTINCT b.id, b.name FROM brand b
           WHERE b.business_id = %s AND b.lifecycle_stage <> 'quarantined' AND (
             b.id::text IN (SELECT scope_ref FROM equipment_rule WHERE scope = 'brand'
                            AND effect = 'include' AND (model_id::text = %s))
             OR b.id::text IN (SELECT r.scope_ref FROM area_rule r JOIN creative_area a
                               ON a.id = r.area_id WHERE r.scope = 'brand'
                               AND r.effect = 'include' AND a.slug = ANY(%s))
             OR b.id IN (SELECT brand_id FROM equipment_link WHERE brand_id IS NOT NULL
                         AND (model_id::text = %s OR type_area_id = %s)))""",
        (business, model_id or "", [type_slug, reg.category_of(type_slug) or ""],
         model_id or "", reg.tax.by_slug[type_slug].id),
    ).fetchall()  # fmt: skip
    markets: dict[str, int] = {}
    if requiring:
        for r in conn.execute(
            """SELECT a.name, count(*) FROM area_assignment s JOIN creative_area a
                 ON a.id = s.area_id
               WHERE s.idea_id = ANY(%s) AND a.kind IN ('audience', 'industry', 'product_type')
               GROUP BY a.name ORDER BY count(*) DESC LIMIT 8""",
            ([UUID(p["idea_id"]) for p in requiring],),
        ):
            markets[r[0]] = int(r[1])
    complementary = []
    for rel in reg.relations:
        if rel["from"] in processes or rel["to"] in processes:
            other = rel["to"] if rel["from"] in processes else rel["from"]
            owned = [h.label for h in reg.holdings
                     if h.capability_class == "current" and h.verified
                     and other in reg.type_processes(h.type_slug)]  # fmt: skip
            complementary.append({"process": other, "note": rel["note"], "owned": owned})
    margins = _speculative_margins(conn, [UUID(p["idea_id"]) for p in requiring])
    ev = _evidence_summary(specs)
    versatility = {
        "processes": len(processes),
        "compatible_materials": len({
            r["material_slug"] for r in reg.rules
            if r["verdict"] in ("compatible", "conditional")
            and (r["process_slug"] in processes or r["equipment_type_slug"] == type_slug)
        }),
    }  # fmt: skip
    score = (
        3 * len(unlocked)
        + len(requiring)
        + len(art) / 4
        + 2 * len(brands)
        + (versatility["processes"] + versatility["compatible_materials"] / 4)
    )
    return {
        "name": name,
        "model_id": model_id,
        "type_slug": type_slug,
        "ownership": _own_label(reg.ownership(model_id, None if model_id else type_slug)),
        "processes": processes,
        "ideas_requiring": [{k: p[k] for k in ("idea_id", "title", "status")} for p in requiring],
        "ideas_unlocked": [{k: p[k] for k in ("idea_id", "title", "status")} for p in unlocked],
        "artwork": [{"id": str(r[0]), "title": r[1]} for r in art],
        "brands": [{"id": str(r[0]), "name": r[1]} for r in brands],
        "markets": markets,
        "complementary": complementary,
        "acquisition_cost": specs.get("purchase_price"),
        "operating_costs": specs.get("operating_costs") or {"value": None, "evidence": "unknown"},
        "production_capacity": specs.get("production_speed")
        or {"value": None, "evidence": "unknown"},
        "versatility": versatility,
        "profitability": margins,
        "outsourcing_savings": {
            "value": None,
            "evidence": "unknown",
            "note": "No verified supplier quotes are recorded, so savings can't be computed.",
        },
        "expansion": [c["process"] for c in complementary if not c["owned"]][:8],
        "evidence": ev,
        "demand": "No verified demand data: counts are of ideas and art in the factory, "
        "not of customers or orders.",
        "score": round(score, 1),
        "score_basis": "3 x ideas unlocked + ideas requiring it + artwork/4 + 2 x brands + "
        "processes + compatible materials/4 (a heuristic for ranking, not a forecast)",
    }


_ADAPT_ALIAS = {"screen_printing": "screen_print", "vinyl_cutting": "vinyl"}


def _speculative_margins(conn: psycopg.Connection, ideas: list[UUID]) -> dict[str, Any]:
    if not ideas:
        return {"value": None, "evidence": "unknown", "note": "no linked ideas with prices"}
    rows = conn.execute(
        """SELECT DISTINCT ON (idea_id) packet FROM idea_development
           WHERE idea_id = ANY(%s) ORDER BY idea_id, created_at DESC""",
        (ideas,),
    ).fetchall()
    margins = []
    for (pk,) in rows:
        try:
            price = float(min(pk.get("price_hypothesis_usd") or [0]))
            cost = sum(float(c["estimate_usd"]) for c in pk.get("unit_cost_estimate", []))
        except (TypeError, ValueError, KeyError):
            continue
        if price > 0:
            margins.append(round(price - cost, 2))
    if not margins:
        return {"value": None, "evidence": "unknown",
                "note": "no development packets with price and cost estimates yet"}  # fmt: skip
    margins.sort()
    return {
        "value": {"median_unit_margin_usd": margins[len(margins) // 2], "ideas": len(margins)},
        "evidence": "estimate",
        "note": "Speculation: model-drafted price hypotheses minus estimated unit costs; "
        "no sales data.",
    }


def _evidence_summary(specs: dict[str, Any]) -> dict[str, Any]:
    counts = dict.fromkeys(EVIDENCE, 0)
    for s in specs.values():
        counts[s.get("evidence", "unknown")] = counts.get(s.get("evidence", "unknown"), 0) + 1
    missing = [k for k, _ in seed.SPEC_FIELDS if k not in specs]
    return {"by_level": counts, "missing_fields": missing}


def rank_opportunities(
    conn: psycopg.Connection, business: UUID, reg: Registry
) -> list[dict[str, Any]]:
    """Every machine and every equipment type with models or links, ranked."""
    out = [
        opportunity(conn, business, reg, model_id=m.id)
        for m in reg.models.values()
        if m.status == "active"
    ]
    linked_types = {
        r[0]
        for r in conn.execute(
            """SELECT DISTINCT a.slug FROM equipment_link l JOIN creative_area a
                 ON a.id = l.type_area_id WHERE l.business_id = %s""",
            (business,),
        )
    }
    out += [opportunity(conn, business, reg, type_slug=t) for t in sorted(linked_types)]
    return sorted(out, key=lambda o: -o["score"])


# Helpers used by the API -----------------------------------------------------------------


def set_person(conn: psycopg.Connection, person: str) -> None:
    """Name the person in this transaction (the guards on My Equipment, verification and
    production check it). Only the command center calls this, after checking the operator."""
    conn.execute("SELECT set_config('app.person', %s, true)", (person,))


def normalize_spec(s: dict[str, Any], person: str | None) -> dict[str, Any]:
    ev = s.get("evidence", "unknown")
    if ev not in EVIDENCE:
        raise EquipmentError(f"evidence must be one of {', '.join(EVIDENCE)}")
    out = {"value": s.get("value"), "evidence": ev}
    for k in ("source", "note"):
        if s.get(k):
            out[k] = str(s[k])[:600]
    if ev == "sourced" and not out.get("source"):
        raise EquipmentError("a sourced specification needs its source URL")
    if ev == "verified":
        if not person:
            raise EquipmentError("only a person can verify a specification")
        out["verified_by"] = person
        out["verified_at"] = datetime.now(UTC).isoformat()
    return out


def update_specs(
    conn: psycopg.Connection,
    business: UUID,
    model_id: UUID,
    changes: dict[str, dict[str, Any]],
    *,
    by: str,
    person: str | None,
) -> None:
    with conn.transaction():
        if person:
            set_person(conn, person)
        _update_specs(conn, business, model_id, changes, by=by, person=person)


def _update_specs(
    conn: psycopg.Connection,
    business: UUID,
    model_id: UUID,
    changes: dict[str, dict[str, Any]],
    *,
    by: str,
    person: str | None,
) -> None:
    row = conn.execute(
        "SELECT specs FROM equipment_model WHERE id = %s AND business_id = %s FOR UPDATE",
        (model_id, business),
    ).fetchone()
    if row is None:
        raise EquipmentError("no such machine")
    specs = dict(row[0])
    for key, s in changes.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,60}", key):
            raise EquipmentError(f"bad specification name {key!r}")
        old = specs.get(key)
        if s is None:
            specs.pop(key, None)
            new = None
        else:
            new = normalize_spec(s, person)
            specs[key] = new
        conn.execute(
            """INSERT INTO equipment_spec_change (business_id, model_id, field, old_value,
                   new_value, changed_by) VALUES (%s, %s, %s, %s, %s, %s)""",
            (business, model_id, key, Jsonb(old), Jsonb(new), by),
        )
    conn.execute(
        "UPDATE equipment_model SET specs = %s, updated_by = %s, updated_at = now() WHERE id = %s",
        (Jsonb(specs), by, model_id),
    )


def type_area_id(conn: psycopg.Connection, business: UUID, slug: str) -> UUID:
    row = conn.execute(
        "SELECT id, kind FROM creative_area WHERE business_id = %s AND slug = %s",
        (business, slug),
    ).fetchone()
    if row is None or row[1] != "equipment_type":
        raise EquipmentError(f"{slug!r} is not an equipment type")
    return UUID(str(row[0]))


def register_model(
    conn: psycopg.Connection,
    business: UUID,
    *,
    type_slug: str,
    manufacturer: str,
    model: str,
    variant: str = "",
    summary: str = "",
    processes: list[str] | None = None,
    specs: dict[str, dict[str, Any]] | None = None,
    documentation: list[dict[str, str]] | None = None,
    status: str = "active",
    origin: str = "custom",
    by: str,
    person: str | None,
) -> UUID:
    tid = type_area_id(conn, business, type_slug)
    known = {
        r[0]
        for r in conn.execute(
            "SELECT slug FROM manufacturing_process WHERE business_id = %s", (business,)
        )
    }
    bad = [p for p in processes or [] if p not in known]
    if bad:
        raise EquipmentError(f"unknown processes: {', '.join(bad)}")
    clean = {k: normalize_spec(v, person) for k, v in (specs or {}).items()}
    dup = conn.execute(
        """SELECT id FROM equipment_model WHERE business_id = %s AND lower(manufacturer) = lower(%s)
             AND lower(model) = lower(%s) AND lower(variant) = lower(%s)""",
        (business, manufacturer.strip(), model.strip(), variant.strip()),
    ).fetchone()
    if dup:
        raise EquipmentError("that machine is already in the registry")
    with conn.transaction():
        if person:
            set_person(conn, person)
        row = conn.execute(
            """INSERT INTO equipment_model (business_id, type_area_id, manufacturer, model,
                   variant, summary, processes, specs, documentation, status, origin,
                   created_by, updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (business, tid, manufacturer.strip(), model.strip(), variant.strip(), summary[:600],
             processes or [], Jsonb(clean), Jsonb(documentation or []), status, origin, by, by),
        ).fetchone()  # fmt: skip
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))
