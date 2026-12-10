"""Persistent original universes and characters (ADR 0018).

A universe is a lasting creative property: its setting, tone, visual rules, palette and a
cast of characters with fixed visual identifiers. Each character gets a reference sheet
rendered once; later artwork in the universe sends the model the universe bible and the
sheets of the characters it shows, so they stay recognisable from piece to piece.

Everything here is original by construction: the prompt forbids existing franchises, and
the stored universe records that no trademark or copyright search has been done.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from dbos import DBOS
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.adapters.codex_cli.runner import image_prompt
from idea_factory.knowledge.assets import AssetLineage, StoredFile, asset_path, record_asset
from idea_factory.ops.dispatch import dispatch

CONCEPT_WORKFLOW = "universe_concept"
RENDER_WORKFLOW = "character_render"
PROMPT_VERSION = "universe-v1"
LICENSE_TERMS = (
    "Generated with OpenAI image generation through Codex on a ChatGPT plan; subject to "
    "OpenAI's terms at generation time. Original by intent; no trademark or copyright "
    "search has been done."
)

SYSTEM_PROMPT = (
    "You are the creative director of a studio that builds original worlds and casts that "
    "can carry artwork, apparel and stories for years. Everything you invent is original: "
    "never use or imitate existing franchises, characters, logos or named artists. Reply "
    "with JSON that matches the provided schema and nothing else."
)


class CharacterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=60)
    role: str = Field(min_length=3, max_length=120)
    appearance: str = Field(min_length=40, max_length=600)
    outfit: str = Field(min_length=10, max_length=400)
    signature_details: list[str] = Field(min_length=2, max_length=6)
    palette: list[str] = Field(min_length=2, max_length=5)
    personality: str = Field(min_length=10, max_length=300)
    story: str = Field(min_length=20, max_length=600)


class UniverseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=60)
    logline: str = Field(min_length=20, max_length=300)
    setting: str = Field(min_length=40, max_length=1200)
    tone: str = Field(min_length=3, max_length=120)
    visual_rules: list[str] = Field(min_length=3, max_length=8)
    palette: list[str] = Field(min_length=3, max_length=6)
    factions: list[str] = Field(default_factory=list, max_length=6)
    mythology: str = Field(default="", max_length=1200)
    art_directions: list[str] = Field(min_length=3, max_length=8)
    characters: list[CharacterSpec] = Field(min_length=2, max_length=5)


def universe_json_schema() -> dict[str, Any]:
    return UniverseSpec.model_json_schema()


def build_universe_prompt(direction: str, existing: list[str], characters: int) -> str:
    parts = [
        "Invent one original creative universe: a world with its own setting, tone, visual "
        "rules and palette, and a cast of "
        f"{characters} characters that can appear in many artworks.",
        "visual_rules are rules an illustrator follows to keep every piece recognisably "
        "from this universe (line, light, materials, architecture, colour use).",
        "Each character needs signature_details: fixed visual identifiers (a scar, an "
        "emblem, a weapon, a hairstyle, an accessory) that must appear every time.",
        "art_directions: kinds of artwork this universe invites (posters, character "
        "portraits, battle scenes, apparel graphics, maps, patterns ...).",
        "Palettes are hex colours like #1a1a1a.",
    ]
    if direction:
        parts.append(f"Direction: {direction}")
    if existing:
        parts.append("Existing universes, make something clearly different: " + ", ".join(existing))
    return "\n\n".join(parts)


def character_sheet_prompt(universe: dict[str, Any], c: dict[str, Any]) -> str:
    return image_prompt(
        f"Character reference sheet for {c['name']}, {c['role']}, from the original world "
        f"{universe['name']}. Front view, three-quarter view and a close-up of the face on one "
        f"plain light background, consistent proportions in every view. Appearance: "
        f"{c['appearance']} Outfit: {c['outfit']} Always visible: "
        f"{'; '.join(c['signature_details'])}. Palette: {', '.join(c['palette'])}. "
        f"World style: {'; '.join(universe['visual_rules'])}. No text, no signature, no "
        "watermark. Landscape orientation (3:2)."
    )


def universe_bible(conn: psycopg.Connection, universe_id: UUID) -> dict[str, Any]:
    """The universe and its cast, as later art prompts need them."""
    row = conn.execute(
        "SELECT name, logline, spec FROM universe WHERE id = %s", (universe_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"no universe {universe_id}")
    cast = [
        {"id": str(r[0]), "name": r[1], "spec": r[2], "reference_asset_id": r[3]}
        for r in conn.execute(
            """SELECT id, name, spec, reference_asset_id FROM character
               WHERE universe_id = %s ORDER BY created_at, name""",
            (universe_id,),
        )
    ]
    return {"name": row[0], "logline": row[1], "spec": row[2], "characters": cast}


def art_direction(bible: dict[str, Any]) -> str:
    """Extra direction for art briefs set in a universe."""
    spec = bible["spec"]
    cast = "\n".join(
        f"- {c['name']}: {c['spec'].get('role', '')}. Always: "
        f"{'; '.join(c['spec'].get('signature_details', []))}"
        for c in bible["characters"]
    )
    return (
        f"Every piece is set in the original universe {bible['name']}: {bible['logline']}\n"
        f"Setting: {spec.get('setting', '')}\nTone: {spec.get('tone', '')}\n"
        f"Visual rules: {'; '.join(spec.get('visual_rules', []))}\n"
        f"Palette: {', '.join(spec.get('palette', []))}\nCast:\n{cast}\n"
        "Use ip_basis 'original'. List the cast members a piece shows in `characters` "
        "(exact names; empty for scenes without them), and describe their signature details "
        "in render_prompt."
    )


def reference_images(
    conn: psycopg.Connection, root: Path, bible: dict[str, Any], names: list[str]
) -> tuple[list[str], list[UUID]]:
    """Sheet paths and character ids for the named cast members that have a sheet."""
    paths: list[str] = []
    ids: list[UUID] = []
    wanted = {n.strip().lower() for n in names}
    for c in bible["characters"]:
        if c["name"].lower() in wanted:
            ids.append(UUID(c["id"]))
            if c["reference_asset_id"]:
                p = asset_path(conn, root, c["reference_asset_id"])
                if p.exists():
                    paths.append(str(p))
    return paths, ids


@dataclass(frozen=True)
class UniverseRequest:
    business_id: str
    environment: str
    reasoning_backend: str
    reasoning_model: str
    image_backend: str
    category: str
    idempotency_key: str
    asset_root: str
    characters: int = 3
    direction: str = ""
    reasoning_effort: str | None = None
    existing: tuple[str, ...] = ()
    created_by: str = "universe"
    # Exclusion screening for runs (ADR 0020): visual (bool), eval_backend, eval_model.
    run_id: str | None = None
    screen: dict[str, Any] = field(default_factory=dict)


@DBOS.step()
def store_universe_step(
    req_fields: dict[str, Any], operation_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    req = UniverseRequest(**req_fields)
    try:
        spec = UniverseSpec.model_validate(result.get("structured_output"))
    except ValidationError as exc:
        return {"error": str(exc.errors(include_url=False))[:800]}
    business = UUID(req.business_id)
    data = spec.model_dump()
    cast = data.pop("characters")
    data |= {"operation_id": operation_id, "prompt_version": PROMPT_VERSION}
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        found = conn.execute(
            "SELECT id FROM universe WHERE business_id = %s AND spec->>'operation_id' = %s",
            (business, operation_id),
        ).fetchone()
        if found is None:
            with conn.transaction():
                name = spec.name
                if conn.execute(
                    "SELECT 1 FROM universe WHERE business_id = %s AND name = %s",
                    (business, name),
                ).fetchone():
                    name = f"{name} ({operation_id[:6]})"
                row = conn.execute(
                    """INSERT INTO universe (business_id, name, logline, spec, created_by)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (business, name, spec.logline, Jsonb(data), req.created_by),
                ).fetchone()
                assert row is not None  # noqa: S101
                seen: set[str] = set()
                for c in cast:
                    if c["name"].lower() in seen:
                        continue
                    seen.add(c["name"].lower())
                    conn.execute(
                        """INSERT INTO character (business_id, universe_id, name, spec,
                               created_by) VALUES (%s, %s, %s, %s, %s)""",
                        (business, row[0], c["name"], Jsonb(c), req.created_by),
                    )
            found = row
        ids = {
            r[1]: str(r[0])
            for r in conn.execute(
                "SELECT id, name FROM character WHERE universe_id = %s", (found[0],)
            )
        }
    return {
        "universe_id": str(found[0]),
        "universe": spec.model_dump(),
        "character_ids": ids,
    }


@DBOS.step()
def record_sheet_step(
    req_fields: dict[str, Any],
    character_id: str,
    name: str,
    prompt: str,
    operation_id: str,
    result: dict[str, Any],
) -> str | None:
    req = UniverseRequest(**req_fields)
    images = result.get("images") or []
    if not images:
        return None
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        asset_id = record_asset(
            conn,
            StoredFile(**images[-1]),
            AssetLineage(
                business_id=UUID(req.business_id),
                kind="character_sheet",
                brief=f"reference sheet: {name}",
                prompt=prompt,
                prompt_version=PROMPT_VERSION,
                provider=req.image_backend,
                license_terms=LICENSE_TERMS,
                created_by=RENDER_WORKFLOW,
                model=result.get("model"),
                operation_id=UUID(operation_id),
                provider_ref=result.get("thread_id"),
            ),
        )
        conn.execute(
            "UPDATE character SET reference_asset_id = %s WHERE id = %s",
            (asset_id, UUID(character_id)),
        )
    return str(asset_id)


def universe_text(universe: dict[str, Any]) -> str:
    return " ".join(
        [
            universe["name"],
            universe["logline"],
            universe["setting"],
            universe["tone"],
            "Visual rules: " + "; ".join(universe["visual_rules"]),
            "Factions: " + "; ".join(universe.get("factions", [])),
            universe.get("mythology", ""),
            "Art: " + "; ".join(universe["art_directions"]),
        ]
    )


def _screen_universe(
    req: UniverseRequest, universe: dict[str, Any], cast: list[dict[str, Any]]
) -> dict[str, Any]:
    from idea_factory.generation.art import brief_keyword_step, brief_verdict_step
    from idea_factory.generation.constraints import evaluate_outputs

    assert req.run_id is not None  # noqa: S101
    items = [{"ref": 0, "title": universe["name"], "text": universe_text(universe)}] + [
        {
            "ref": n + 1,
            "title": c["name"],
            "text": f"{c['name']}, {c['role']}. {c['appearance']} {c['outfit']} {c['story']}",
        }
        for n, c in enumerate(cast)
    ]
    screen = brief_keyword_step(req.run_id, items)
    structured = None
    calls = 0
    if screen["prompt"]:
        calls = 1
        ev = evaluate_outputs(
            {
                "environment": req.environment,
                "backend": req.screen.get("eval_backend", req.reasoning_backend),
                "model": req.screen.get("eval_model", req.reasoning_model),
                "effort": None,
                "category": req.category,
                "idempotency_key": f"{req.idempotency_key}/screen",
                "prompt": screen["prompt"],
            }
        )
        if ev.get("status") != "succeeded":
            return {"status": f"evaluation_{ev.get('status')}", "calls": calls}
        structured = ev.get("structured")
    verdicts = brief_verdict_step(req.run_id, items, screen["hits"], structured)
    whole = verdicts.get("0", {})
    if whole.get("blocked"):
        return {"status": "excluded", "findings": whole.get("findings", []), "calls": calls}
    skip = [n for n in range(len(cast)) if verdicts.get(str(n + 1), {}).get("blocked")]
    return {"status": "ok", "skip": skip, "calls": calls}


def _sheet_blocked(
    req: UniverseRequest, character_id: str, name: str, asset_id: str, n: int
) -> bool:
    from idea_factory.generation.constraints import visual_check

    assert req.run_id is not None  # noqa: S101
    vin = sheet_check_inputs_step(req.run_id, asset_id, req.asset_root)
    if vin["skip"]:
        return False
    check = visual_check(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "idempotency_key": f"{req.idempotency_key}/look{n}",
            "prompt": vin["prompt"],
            "image_path": vin["path"],
        }
    )
    return bool(apply_sheet_check_step(req.run_id, character_id, name, check))


@DBOS.step()
def sheet_check_inputs_step(run_id: str, asset_id: str, asset_root: str) -> dict[str, Any]:
    from idea_factory.generation import constraints as cs
    from idea_factory.generation.runs import run_constraints

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        tax, eff = run_constraints(conn, UUID(run_id))
        row = conn.execute(
            "SELECT storage_path FROM asset WHERE id = %s", (UUID(asset_id),)
        ).fetchone()
    if not (eff.excluded or eff.keywords) or row is None:
        return {"skip": True}
    return {
        "skip": False,
        "prompt": cs.visual_check_prompt(tax, eff),
        "path": str(Path(asset_root) / row[0]),
    }


@DBOS.step()
def apply_sheet_check_step(
    run_id: str, character_id: str, name: str, check: dict[str, Any]
) -> bool:
    """A sheet that shows an excluded area (or could not be checked) is unlinked from its
    character: the file stays in the asset store, it just stops being the reference."""
    from idea_factory.generation import constraints as cs
    from idea_factory.generation.art import _strict_rules
    from idea_factory.generation.runs import run_constraints

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        _, eff = run_constraints(conn, UUID(run_id))
        business = conn.execute(
            "SELECT business_id FROM generation_run WHERE id = %s", (UUID(run_id),)
        ).fetchone()
        assert business is not None  # noqa: S101
        if check.get("status") != "succeeded":
            found = [
                {"rule": r, "severity": "core", "reason": "image check could not run; held"}
                for r in _strict_rules(conn, UUID(run_id))
            ][:1]
        else:
            found = list(check.get("violations") or [])
        blocked = False
        for v in found:
            rule = str(v.get("rule", ""))
            strength = cs.rule_strength(eff, rule)
            if strength is None:
                continue
            severity = "incidental" if v.get("severity") == "incidental" else "core"
            stop = cs.blocking(strength, severity)
            blocked = blocked or stop
            cs.record_violation(
                conn,
                business=business[0],
                run_id=UUID(run_id),
                subject=f"character sheet: {name}",
                rule={"rule": rule, "strength": strength},
                stage="visual",
                severity=severity,
                detail=str(v.get("reason", ""))[:500],
                action="quarantined" if stop else "allowed",
            )
        if blocked:
            conn.execute(
                "UPDATE character SET reference_asset_id = NULL WHERE id = %s",
                (UUID(character_id),),
            )
    return blocked


@DBOS.workflow()
def universe_creation(req_fields: dict[str, Any]) -> dict[str, Any]:
    req = UniverseRequest(**req_fields)
    summary: dict[str, Any] = {
        "status": "not_started",
        "sheets": [],
        "not_rendered": [],
        "calls": 1,
    }
    outcome = dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": req.category,
            "workflow": CONCEPT_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/concept",
            "payload": {
                "prompt": build_universe_prompt(req.direction, list(req.existing), req.characters),
                "system_prompt": SYSTEM_PROMPT,
                "json_schema": universe_json_schema(),
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": CONCEPT_WORKFLOW,
            },
        }
    )
    if outcome.get("status") != "succeeded":
        summary["status"] = f"concept_{outcome.get('status')}"
        return summary
    stored = store_universe_step(asdict(req), outcome["operation_id"], outcome["result"])
    if "error" in stored:
        summary.update(status="concept_invalid", error=stored["error"])
        return summary
    universe = stored["universe"]
    summary.update(universe_id=stored["universe_id"], name=universe["name"])
    cast: list[dict[str, Any]] = []
    for c in universe["characters"]:  # the model may repeat a name; the first one counts
        if all(c["name"].lower() != k["name"].lower() for k in cast):
            cast.append(c)
    if req.run_id:
        # The run's exclusions apply to the world and to each character before any sheet is
        # drawn (keyword + model check, as for artwork briefs); fails closed.
        check = _screen_universe(req, universe, cast)
        summary["calls"] += check["calls"]
        if check["status"] != "ok":
            summary["status"] = check["status"]
            summary["excluded"] = check.get("findings", [])
            return summary
        if check["skip"]:
            summary["excluded_characters"] = [cast[i]["name"] for i in check["skip"]]
            cast = [c for i, c in enumerate(cast) if i not in check["skip"]]
    for n, c in enumerate(cast):
        prompt = character_sheet_prompt(universe, c)
        out = dispatch(
            {
                "environment": req.environment,
                "backend": req.image_backend,
                "category": req.category,
                "workflow": RENDER_WORKFLOW,
                "estimate_usd": "0",
                "budget_ids": [],
                "idempotency_key": f"{req.idempotency_key}/sheet{n}",
                "payload": {"prompt": prompt, "workflow": RENDER_WORKFLOW},
                "max_attempts": 1,
            }
        )
        summary["calls"] += 1
        if out.get("status") == "succeeded":
            character_id = stored["character_ids"][c["name"]]
            sheet = record_sheet_step(
                asdict(req),
                character_id,
                c["name"],
                prompt,
                out["operation_id"],
                out["result"],
            )
            if sheet and req.run_id and req.screen.get("visual"):
                summary["calls"] += 1
                if _sheet_blocked(req, character_id, c["name"], sheet, n):
                    summary.setdefault("held_sheets", []).append(c["name"])
                    continue
            if sheet:
                summary["sheets"].append({"character": c["name"], "asset_id": sheet})
            continue
        summary["not_rendered"].append({"character": c["name"], "status": out.get("status")})
        if out.get("status") != "failed":
            summary["status"] = f"render_{out.get('status')}"
            return summary
    if not summary["sheets"]:
        summary["status"] = "no_images"  # no character has a reference sheet
    elif summary["not_rendered"]:
        summary["status"] = "partial"
    else:
        summary["status"] = "done"
    return summary
