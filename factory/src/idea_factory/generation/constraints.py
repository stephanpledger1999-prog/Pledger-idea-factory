"""Inclusion and exclusion constraints, enforced through the whole generation lifecycle (ADR 0020).

1. Resolution (before anything runs): rules from every scope (global, brand, mode, project,
   preset, run) are combined over the area hierarchy. Excluding an area excludes all of its
   descendants, including ones discovered later, because descendants are computed when a
   run starts. Exclusions beat inclusions; only an explicit exception at the same or a
   higher scope lifts an inherited exclusion, so nothing below global lifts a global one.
   Conflicts are reported, never silently dropped.
2. Prompt construction: active exclusions are written into every brief and idea prompt.
3. Checks after generation, in layers:
   - keyword: names, slugs and synonyms of excluded areas and excluded keywords;
   - semantic: the reasoning model judges every brief or idea against the exclusions
     (catching synonyms and themes under other names) and assigns creative areas;
   - visual: the image model looks at the finished image (where the run allows it).
   A strict exclusion found at any layer rejects the brief before rendering or quarantines
   the output; a soft one quarantines only when it is the core of the concept.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.knowledge.taxonomy import Area, Taxonomy
from idea_factory.ops.dispatch import dispatch

SCOPE_RANK = {"global": 5, "brand": 4, "mode": 3, "project": 2, "preset": 1, "run": 0}
EVAL_WORKFLOW = "output_evaluation"
VISUAL_CHECK_WORKFLOW = "visual_check"


@dataclass(frozen=True)
class Rule:
    scope: str
    effect: Literal["include", "exclude"]
    area: str | None = None  # slug
    keyword: str | None = None
    strength: Literal["strict", "soft"] = "strict"
    exception: bool = False
    weight: float = 1.0
    scope_ref: str = ""
    id: str | None = None

    def label(self) -> str:
        return self.area or f"“{self.keyword}”"


@dataclass
class Exclusion:
    strength: str
    scope: str
    via: str  # slug of the area the rule names (self or an ancestor)
    rule_id: str | None = None


@dataclass
class Effective:
    included: dict[str, dict[str, Any]] = field(default_factory=dict)  # slug -> weight, scope
    excluded: dict[str, list[Exclusion]] = field(default_factory=dict)  # slug -> sources
    keywords: list[dict[str, str]] = field(default_factory=list)  # excluded keywords
    include_keywords: list[str] = field(default_factory=list)
    exceptions: list[dict[str, str]] = field(default_factory=list)
    conflicts: list[dict[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Included equipment areas (ADR 0021): equipment restricts or focuses what is made, it
    # is not a creative area of its own, so it never gets a slice.
    equipment_included: dict[str, dict[str, Any]] = field(default_factory=dict)

    def strength(self, slug: str) -> str | None:
        sources = self.excluded.get(slug)
        if not sources:
            return None
        return "strict" if any(s.strength == "strict" for s in sources) else "soft"

    def excluded_roots(self) -> list[dict[str, str]]:
        """The rules as named (not every inherited descendant), for prompts and display."""
        seen: dict[str, dict[str, str]] = {}
        for sources in self.excluded.values():
            for s in sources:
                key = s.via
                cur = seen.get(key)
                if cur is None or (s.strength == "strict" and cur["strength"] == "soft"):
                    seen[key] = {"area": s.via, "strength": s.strength, "scope": s.scope}
        return sorted(seen.values(), key=lambda d: d["area"])

    def as_dict(self, tax: Taxonomy | None = None) -> dict[str, Any]:
        out = {
            "included": self.included,
            "excluded": {k: [vars(s) for s in v] for k, v in sorted(self.excluded.items())},
            "excluded_roots": self.excluded_roots(),
            "keywords": self.keywords,
            "include_keywords": self.include_keywords,
            "exceptions": self.exceptions,
            "conflicts": self.conflicts,
            "notes": self.notes,
            "equipment_included": self.equipment_included,
        }
        if tax is not None:
            out["names"] = {
                s: tax.by_slug[s].name for s in {*self.included, *self.excluded} if s in tax.by_slug
            }
        return out


def resolve(tax: Taxonomy, rules: list[Rule]) -> Effective:
    eff = Effective()
    # 1. exclusions, inherited by every descendant that exists now
    for r in rules:
        if r.effect != "exclude":
            continue
        if r.keyword:
            eff.keywords.append({"keyword": r.keyword, "strength": r.strength, "scope": r.scope})
            continue
        area = tax.get(r.area or "")
        if area is None:
            eff.conflicts.append(
                {"kind": "unknown_area", "message": f"excluded area {r.area!r} does not exist"}
            )
            continue
        for aid in [area.id, *tax.descendants(area.id)]:
            slug = tax.by_id[aid].slug
            eff.excluded.setdefault(slug, []).append(
                Exclusion(r.strength, r.scope, area.slug, r.id)
            )
    # 2. explicit exceptions lift inherited exclusions of the same or a lower scope
    for r in rules:
        if r.effect != "include" or not r.exception or not r.area:
            continue
        area = tax.get(r.area)
        if area is None:
            continue
        ancestors = {tax.by_id[a].slug for a in tax.ancestors(area.id)}
        for aid in [area.id, *tax.descendants(area.id)]:
            slug = tax.by_id[aid].slug
            kept: list[Exclusion] = []
            for s in eff.excluded.get(slug, []):
                liftable = s.via in ancestors and SCOPE_RANK[s.scope] <= SCOPE_RANK[r.scope]
                if liftable:
                    if aid == area.id:
                        eff.exceptions.append(
                            {"area": slug, "lifts": s.via, "scope": r.scope, "excluded_at": s.scope}
                        )
                    continue
                if s.via in ancestors and aid == area.id:
                    eff.conflicts.append(
                        {
                            "kind": "exception_blocked",
                            "area": slug,
                            "message": f"the {r.scope} exception for {area.name} cannot lift the "
                            f"{s.scope} exclusion of {tax.by_slug[s.via].name}; "
                            f"{s.scope} rules take precedence",
                        }
                    )
                kept.append(s)
            if kept:
                eff.excluded[slug] = kept
            else:
                eff.excluded.pop(slug, None)
    # 3. inclusions that survive the exclusions
    for r in rules:
        if r.effect != "include":
            continue
        if r.keyword:
            eff.include_keywords.append(r.keyword)
            continue
        area = tax.get(r.area or "")
        if area is None:
            eff.conflicts.append(
                {"kind": "unknown_area", "message": f"included area {r.area!r} does not exist"}
            )
            continue
        sources = eff.excluded.get(area.slug)
        if sources:
            src = max(sources, key=lambda s: SCOPE_RANK[s.scope])
            inherited = (
                "" if src.via == area.slug else (f" (inherited from {tax.by_slug[src.via].name})")
            )
            eff.conflicts.append(
                {
                    "kind": "included_but_excluded",
                    "area": area.slug,
                    "message": f"{area.name} is included at {r.scope} level but excluded at "
                    f"{src.scope} level{inherited}; the exclusion wins",
                }
            )
            continue
        prev = eff.included.get(area.slug)
        scopes = sorted({*(prev or {}).get("scopes", []), r.scope}, key=SCOPE_RANK.__getitem__)
        if prev is None or SCOPE_RANK[r.scope] >= SCOPE_RANK[prev["scope"]]:
            eff.included[area.slug] = {"weight": r.weight, "scope": r.scope}
        # Every scope that includes the area, not only the highest: equipment restrictions
        # are built per scope, and an area two scopes both include belongs to both.
        eff.included[area.slug]["scopes"] = scopes
        hidden = [
            tax.by_id[d].name for d in tax.descendants(area.id) if tax.by_id[d].slug in eff.excluded
        ]
        if hidden:
            eff.notes.append(
                f"{area.name} is included, except {', '.join(sorted(hidden))} (excluded)"
            )
    return eff


# Keyword layer --------------------------------------------------------------------------


def _pattern(term: str) -> re.Pattern[str]:
    words = [re.escape(w) for w in re.split(r"[\s_-]+", term.strip().lower()) if w]
    body = r"[\s_-]+".join(words)
    return re.compile(rf"(?<![a-z0-9]){body}(?:s|es)?(?![a-z0-9])", re.IGNORECASE)


def keyword_hits(tax: Taxonomy, eff: Effective, text: str) -> list[dict[str, str]]:
    """Excluded areas or keywords whose name, slug or synonym appears in `text`."""
    hits: list[dict[str, str]] = []
    # A permitted child (an exception) named in the text: its excluded ancestor's words are
    # expected there, so the ancestor match is left to the semantic check, which is told
    # about the exception.
    excepted = [tax.by_slug[e["area"]] for e in eff.exceptions if e["area"] in tax.by_slug]
    named = [
        a
        for a in excepted
        if any(len(t) >= 3 and _pattern(t).search(text) for t in tax.terms(a.id))
    ]
    for slug, sources in eff.excluded.items():
        area = tax.by_slug.get(slug)
        if area is None:
            continue
        if any(a.id in tax.descendants(area.id) for a in named):
            continue
        for term in tax.terms(area.id):
            if len(term) >= 3 and _pattern(term).search(text):
                hits.append(
                    {
                        "area": slug,
                        "term": term,
                        "strength": eff.strength(slug) or "strict",
                        "scope": max(sources, key=lambda s: SCOPE_RANK[s.scope]).scope,
                    }
                )
                break
    for k in eff.keywords:
        if _pattern(k["keyword"]).search(text):
            hits.append(
                {
                    "keyword": k["keyword"],
                    "term": k["keyword"],
                    "strength": k["strength"],
                    "scope": k["scope"],
                }
            )
    return hits


# Prompt construction --------------------------------------------------------------------


def exclusion_direction(tax: Taxonomy, eff: Effective) -> str:
    strict: list[str] = []
    soft: list[str] = []
    for root in eff.excluded_roots():
        area = tax.by_slug.get(root["area"])
        if area is None:
            continue
        syn = f" (including {', '.join(area.synonyms[:6])})" if area.synonyms else ""
        (strict if root["strength"] == "strict" else soft).append(f"{area.name}{syn}")
    for k in eff.keywords:
        (strict if k["strength"] == "strict" else soft).append(f"“{k['keyword']}”")
    parts = []
    if strict:
        parts.append(
            "STRICT EXCLUSIONS. Never create anything in these areas, under any name, "
            "synonym or related theme: " + "; ".join(strict) + "."
        )
    if soft:
        parts.append(
            "SOFT EXCLUSIONS. Avoid these unless they are a minor, incidental detail of an "
            "otherwise valuable concept: " + "; ".join(soft) + "."
        )
    return "\n".join(parts)


# Semantic layer (reasoning backend) -----------------------------------------------------


class Violation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str = Field(min_length=1, max_length=80)  # area slug or keyword as listed
    severity: Literal["core", "incidental"]
    reason: str = Field(min_length=3, max_length=300)


class NewArea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=60)
    parent: str = Field(min_length=2, max_length=80)


class ItemVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: int
    areas: list[str] = Field(default_factory=list, max_length=4)
    new_areas: list[NewArea] = Field(default_factory=list, max_length=2)
    violations: list[Violation] = Field(default_factory=list, max_length=6)


class Verdicts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ItemVerdict]


EVAL_SYSTEM = (
    "You check creative work against a studio's exclusion rules and file it into the "
    "studio's creative areas. Judge meaning, not words: a piece is in an area when a "
    "reasonable person would say so, whatever it is called. Reply with JSON that matches "
    "the schema and nothing else."
)


def eval_schema() -> dict[str, Any]:
    schema = Verdicts.model_json_schema()
    return schema


def build_eval_prompt(
    tax: Taxonomy, eff: Effective, items: list[dict[str, Any]], *, categorize: bool = True
) -> str:
    rules = []
    for root in eff.excluded_roots():
        area = tax.by_slug.get(root["area"])
        if area is None:
            continue
        rules.append(
            f"- {area.slug}: {area_meaning(area)} [{root['strength']}]"
            + (f" — also known as {', '.join(area.synonyms[:8])}" if area.synonyms else "")
        )
    for k in eff.keywords:
        rules.append(f"- {k['keyword']}: custom concept [{k['strength']}]")
    lines = [
        "EXCLUSION CHECK.",
        "Exclusion rules (rule id: meaning [strength]):",
        *(rules or ["- none"]),
        *exception_lines(tax, eff),
        *wanted_lines(tax, eff),
        "For each item, list every rule it breaks in violations, with the rule id exactly "
        "as above. severity 'core' when the excluded area is central to the item, "
        "'incidental' when it is a minor detail. Include themes that belong to an excluded "
        "area under another name (for example a 'dark fantasy' piece that is really horror).",
    ]
    if categorize:
        area_lines = [
            f"{a.slug} ({tax.path(a.id)})"
            for a in sorted(tax.by_id.values(), key=lambda a: tax.path(a.id))
            if a.parent_id is not None
            and a.status == "active"
            and a.kind not in ("equipment_category", "equipment_type")
        ]
        lines += [
            "Also file each item into 1 to 4 creative areas, using these area ids only:",
            ", ".join(area_lines),
            "When an item clearly belongs to an area that is missing, add it to new_areas "
            "with the id of the existing area it belongs under as parent (at most 2).",
        ]
    lines.append("Items:")
    for it in items:
        lines.append(f"ref {it['ref']}: {it['text'][:1500]}")
    lines.append('Return {"items": [...]} with one entry per ref.')
    return "\n".join(lines)


def parse_verdicts(data: Any) -> dict[int, ItemVerdict]:
    try:
        v = Verdicts.model_validate(data)
    except ValidationError:
        return {}
    return {i.ref: i for i in v.items}


@dataclass(frozen=True)
class EvalRequest:
    environment: str
    backend: str
    model: str
    category: str
    idempotency_key: str
    prompt: str
    effort: str | None = None


@DBOS.workflow()
def evaluate_outputs(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = EvalRequest(**req_fields)
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": EVAL_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {
                "prompt": req.prompt,
                "system_prompt": EVAL_SYSTEM,
                "json_schema": eval_schema(),
                "model": req.model,
                "effort": req.effort,
                "workflow": EVAL_WORKFLOW,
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


# Visual layer (image backend looks at the image) ----------------------------------------


FAN_ART_MEANING = (
    "art of characters, logos, scenes or worlds from an existing franchise owned by others; "
    "an original character or scene drawn in the same style is not fan art"
)


def area_meaning(area: Area) -> str:
    """What an excluded area means, in words a checker cannot read as 'the style itself'."""
    if area.slug.endswith("_fan_art") or area.slug == "fan_art":
        return f"{area.name}: {FAN_ART_MEANING}"
    return area.name


def wanted_lines(tax: Taxonomy, eff: Effective) -> list[str]:
    """Areas the work is asked to belong to: sharing their style is never a violation."""
    names = [
        f"{a.name} ({a.slug})"
        for slug in sorted(eff.included)
        if (a := tax.by_slug.get(slug)) is not None and slug not in eff.excluded
    ]
    if not names:
        return []
    return [
        f"- Wanted: {', '.join(names[:8])}. Work that belongs to a wanted area does not break "
        "an exclusion only because it shares its look or style; flag it only when it shows "
        "what the excluded area itself means."
    ]


def exception_lines(tax: Taxonomy, eff: Effective) -> list[str]:
    """Permitted children of excluded areas: work in them is not a violation."""
    out = []
    for e in eff.exceptions:
        area, parent = tax.by_slug.get(e["area"]), tax.by_slug.get(e["lifts"])
        if area is None or parent is None:
            continue
        out.append(
            f"- Exception: {area.name} ({area.slug}) is permitted even though {parent.name} "
            f"is excluded; work that belongs to {area.name} does not break {parent.slug}."
        )
    return out


def visual_check_prompt(tax: Taxonomy, eff: Effective) -> str:
    rules = []
    for root in eff.excluded_roots():
        area = tax.by_slug.get(root["area"])
        if area is not None:
            rules.append(
                f"{area.slug}: {area_meaning(area)}"
                + (f" ({', '.join(area.synonyms[:6])})" if area.synonyms else "")
            )
    for k in eff.keywords:
        rules.append(f"{k['keyword']}: {k['keyword']}")
    allowed = " ".join(
        line.lstrip("- ") for line in [*exception_lines(tax, eff), *wanted_lines(tax, eff)]
    )
    return (
        "VISUAL EXCLUSION CHECK. Look at the attached image only; do not create or edit any "
        "image, do not run commands. Excluded areas (id: meaning): "
        + "; ".join(rules)
        + ". "
        + (allowed + " " if allowed else "")
        + "Does the image visibly belong to any of them? Answer with one JSON object and "
        'nothing else: {"violations": [{"rule": "<id>", "severity": "core|incidental", '
        '"reason": "<what you see>"}], "description": "<one sentence of what the image '
        'shows>"}. Use an empty list when nothing is excluded.'
    )


def extract_json(text: str) -> Any:
    """The first JSON object in a model's text answer (it may add a sentence or a fence)."""
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


@dataclass(frozen=True)
class VisualCheckRequest:
    environment: str
    backend: str
    category: str
    idempotency_key: str
    prompt: str
    image_path: str


@DBOS.workflow()
def visual_check(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = VisualCheckRequest(**req_fields)
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.backend,
            "category": req.category,
            "workflow": VISUAL_CHECK_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": req.idempotency_key,
            "payload": {
                "prompt": req.prompt,
                "input_images": [req.image_path],
                "workflow": VISUAL_CHECK_WORKFLOW,
                "analyze": True,
            },
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "detail": out.get("reason") or out.get("error")}
    data = extract_json(str(out["result"].get("text") or ""))
    if not isinstance(data, dict) or not isinstance(data.get("violations"), list):
        return {"status": "unreadable", "detail": str(out["result"].get("text"))[:300]}
    return {
        "status": "succeeded",
        "violations": data["violations"],
        "description": str(data.get("description", ""))[:300],
    }


# Recording ------------------------------------------------------------------------------


def blocking(strength: str, severity: str) -> bool:
    """Whether a finding stops the output: strict always, soft only when it is the core."""
    return strength == "strict" or severity == "core"


def rule_strength(eff: Effective, rule: str) -> str | None:
    s = eff.strength(rule)
    if s is not None:
        return s
    # The same keyword may be excluded in several scopes: any strict one makes it strict.
    found = [k["strength"] for k in eff.keywords if k["keyword"].lower() == rule.lower()]
    if not found:
        return None
    return "strict" if "strict" in found else found[0]


def record_violation(
    conn: psycopg.Connection,
    *,
    business: UUID,
    run_id: UUID | None,
    subject: str,
    rule: dict[str, Any],
    stage: str,
    severity: str,
    detail: str,
    action: str,
    artwork_id: UUID | None = None,
    idea_id: UUID | None = None,
    asset_id: UUID | None = None,
) -> None:
    conn.execute(
        """INSERT INTO exclusion_violation (business_id, run_id, artwork_id, idea_id, asset_id,
               subject, rule, stage, severity, detail, action)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            business,
            run_id,
            artwork_id,
            idea_id,
            asset_id,
            subject[:300],
            Jsonb(rule),
            stage,
            severity,
            detail[:600],
            action,
        ),
    )


def quarantine(
    conn: psycopg.Connection,
    *,
    artwork_id: UUID | None = None,
    idea_id: UUID | None = None,
    asset_id: UUID | None = None,
    brand_id: UUID | None = None,
) -> None:
    """Keep the output, out of the library, until a person releases it. Nothing is deleted."""
    if brand_id is not None:
        # Out of the Brand Incubator and its development actions until released.
        conn.execute("UPDATE brand SET lifecycle_stage = 'quarantined' WHERE id = %s", (brand_id,))
    if asset_id is not None:
        conn.execute("UPDATE asset SET status = 'quarantined' WHERE id = %s", (asset_id,))
    if artwork_id is not None:
        conn.execute("UPDATE artwork SET status = 'quarantined' WHERE id = %s", (artwork_id,))
    if idea_id is not None:
        conn.execute(
            "UPDATE idea SET status = 'quarantined' WHERE id = %s AND status = 'active'",
            (idea_id,),
        )


def database_url() -> str:
    return os.environ["DATABASE_URL"]
