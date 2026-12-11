"""The concept stage and the after-render quality loop, inside `art_generation` (ADR 0030).

Every model call goes through durable dispatch (controls, usage gates and routes apply);
local work (planning, selection, storage, measured checks) runs as DBOS steps so a
restarted workflow repeats nothing it already did.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

import psycopg
from dbos import DBOS

from idea_factory.generation.creative import concepts as cc
from idea_factory.generation.creative import director as dr
from idea_factory.generation.creative import intents
from idea_factory.generation.creative import legacy as old_prompts
from idea_factory.generation.creative import modes as qm
from idea_factory.generation.creative import niches as nm
from idea_factory.generation.creative import strategies as cs
from idea_factory.generation.creative import templates as tp
from idea_factory.ops.dispatch import dispatch

if TYPE_CHECKING:
    from idea_factory.generation.art import ArtRequest

CONCEPT_WORKFLOW = "creative_concepts"
CRITIQUE_WORKFLOW = "creative_critique"
DIRECTION_WORKFLOW = "creative_direction"
REVIEW_WORKFLOW = "visual_quality"
ENGINE_VERSION = "creative-engine-v1"


def _db() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)


# Planning ---------------------------------------------------------------------------------


@DBOS.step()
def plan_step(req_fields: dict[str, Any], mode_name: str) -> dict[str, Any]:
    """Strategy and angle for every concept, the niche, and what the library already has."""
    from idea_factory.generation.art import ART_MODES, ArtRequest
    from idea_factory.knowledge import creative_store as store
    from idea_factory.knowledge.diversity import library_fingerprints

    req = ArtRequest(**req_fields)
    quality = qm.get(mode_name)
    business = UUID(req.business_id)
    count = quality.concept_count(req.count + (1 if req.run_id else 0))
    with _db() as conn:
        found = nm.detect(req.areas, req.mode, req.extra_direction, req.output_type)
        maps = [m for m in (store.niche_map(conn, business, k) for k in found) if m]
        angles: list[str] = []
        niche_key = found[0] if found else ""
        write_map = False
        if maps:
            used = store.angle_usage(conn, business, niche_key)
            all_angles = [a for m in maps for a in m.angles]
            angles = nm.pick_angles(all_angles, used, count, offset=len(used))
        elif req.areas or req.extra_direction.strip():
            # An uncurated niche: the model writes its map in the concept call (stored).
            niche_key = nm.niche_key(
                "_".join(req.areas)
                or f"{req.mode} {' '.join(nm.affirmative(req.extra_direction).split()[:6])}"
            )
            stored = store.niche_map(conn, business, niche_key)
            if stored:
                angles = nm.pick_angles(
                    list(stored.angles), store.angle_usage(conn, business, niche_key), count
                )
            else:
                write_map = True
        extra = store.active_strategies(conn, business)
        usage = store.strategy_usage(conn, business)
        library = library_fingerprints(conn, business, limit=40)
        taste_note, explore = _taste(conn, business, req.taste_of, count)
    preferred: list[str] = []
    low = req.extra_direction.lower()
    if any(w in low for w in ("slogan", "typography", "lettering", "text", "quote", "word")):
        preferred.append("typography_slogan")
    if req.output_type == "collections" or req.mode == "collection":
        preferred.append("collection")
    if req.mode == "pattern_texture":
        preferred.append("pattern_texture")
    if quality.brand_locked:
        preferred.append("signature_symbol")
    # Least-used strategies lead, so the library does not collapse onto a favourite.
    pool = sorted([*cs.BUILTIN, *extra], key=lambda s: (usage.get(s.name, 0), s.name))
    # Preferred first, then the usage-ranked pool, so an unused extra can lead too.
    ordered: list[cs.CreativeStrategy] = []
    for name in preferred:
        found_s = cs.BY_NAME.get(name) or next((x for x in pool if x.name == name), None)
        if found_s is not None and found_s not in ordered:
            ordered.append(found_s)
    ordered += [s for s in pool if s not in ordered]
    picked = [ordered[i % len(ordered)] for i in range(count)]
    assignments = []
    for i, s in enumerate(picked):
        a = {"strategy": s.name, "angle": angles[i] if i < len(angles) else ""}
        if s not in cs.BUILTIN:
            a["method"] = f"{s.label}: {s.method}"
        assignments.append(a)
    summary = [
        f"{x['title']} — {x['fingerprint'].get('concept', '')}; composition: "
        f"{x['fingerprint'].get('composition', '')}"
        for x in library[:25]
    ]
    return {
        "count": count,
        "assignments": assignments,
        "niche": niche_key,
        "niche_labels": [m.label + (f" (avoid: {m.avoid})" if m.avoid else "") for m in maps],
        "write_niche_map": write_map,
        "library_summary": summary,
        "library": [x["fingerprint"] for x in library],
        "mode_direction": ART_MODES.get(req.mode, ""),
        "taste": taste_note,
        "explore_from": explore,
    }


def _taste(
    conn: Any, business: UUID, taste_of: dict[str, str], count: int
) -> tuple[str, int | None]:
    """The Creative DNA note for the concept call and the first concept kept free of it."""
    from idea_factory.knowledge import taste

    if not taste_of:
        return "", None
    explore = taste.explore_from(count)
    profiles: list[tuple[str, dict[str, Any]]] = []
    if taste_of.get("actor"):
        who = taste_of["actor"]
        profiles.append((f"{who}'s taste", taste.profile(conn, business, actor=who)))
    if taste_of.get("brand_id"):
        b = UUID(taste_of["brand_id"])
        profiles.append(("The brand's direction", taste.profile(conn, business, brand_id=b)))
    if taste_of.get("project_id"):
        pr = UUID(taste_of["project_id"])
        profiles.append(("The project's direction", taste.profile(conn, business, project_id=pr)))
    note = taste.taste_text(profiles, explore, count)
    return (note, explore) if note else ("", None)


# Selection --------------------------------------------------------------------------------


@DBOS.step()
def select_step(
    req_fields: dict[str, Any],
    mode_name: str,
    plan: dict[str, Any],
    batch: dict[str, Any],
    critique: Any,
    batch_key: str,
) -> dict[str, Any]:
    from idea_factory.generation.art import ArtRequest
    from idea_factory.knowledge import creative_store as store
    from idea_factory.knowledge.diversity import comparer_for

    req = ArtRequest(**req_fields)
    quality = qm.get(mode_name)
    concepts = batch["concepts"]
    reviews = cc.parse_critique(critique, {c["ref"] for c in concepts})
    business = UUID(req.business_id)
    collection = req.output_type == "collections" or quality.brand_locked
    with _db() as conn:
        cmp = comparer_for(conn, req.environment)
        chosen = cc.select(
            concepts,
            reviews,
            req.count + (1 if req.run_id else 0),
            similarity=cmp.repeats,
            library=[] if quality.brand_locked else plan["library"],
            collection=collection,
            explore_from=plan.get("explore_from"),
            reserve_within=req.count,
        )
        scores = {
            c["ref"]: cc.quality(reviews.get(c["ref"]), bool((c.get("slogan") or {}).get("text")))
            for c in concepts
        }
        ids = store.save_concepts(
            conn,
            business,
            run_id=UUID(req.run_id) if req.run_id else None,
            batch_key=batch_key,
            output_type=req.output_type,
            intent=intents.intent_of(req.output_type),
            quality_mode=quality.name,
            niche=plan["niche"],
            concepts=concepts,
            reviews=reviews,
            scores=scores,
            selected={c["ref"]: c["selection"] for c in chosen},
            version=cc.CONCEPT_VERSION,
        )
        if plan["write_niche_map"] and batch.get("niche_map"):
            store.save_niche(
                conn,
                business,
                plan["niche"],
                plan["niche"].replace("_", " "),
                batch["niche_map"],
                "model",
            )
        if batch.get("proposed_strategies"):
            store.propose_strategies(conn, business, batch["proposed_strategies"], CONCEPT_WORKFLOW)
    for c in chosen:
        c["concept_id"] = ids[c["ref"]]
        t = tp.choose(
            req.mode,
            req.output_type,
            typography_led=c["typography_role"] in ("headline", "primary"),
        )
        c["template"] = t.key
    return {"selected": chosen, "reviews": {str(k): v for k, v in reviews.items()}}


# Art direction ----------------------------------------------------------------------------


def _template(key: str) -> tp.Template:
    tid = key.split("@", 1)[0]
    return tp.TEMPLATES.get(tid, tp.TEMPLATES["standalone_art"])


def directed_schema(n: int) -> dict[str, Any]:
    from idea_factory.generation.art import INTERNAL_FIELDS, ArtBrief

    item = ArtBrief.model_json_schema()
    defs = item.pop("$defs", {})
    for k in INTERNAL_FIELDS:
        if k != "concept_ref":
            item["properties"].pop(k, None)
    req = set(item.get("required", []))
    req |= {
        "concept_ref", "strategy", "audience", "message", "emotional_objective",
        "visual_hierarchy", "medium", "background", "typography",
    }  # fmt: skip
    item["required"] = sorted(r for r in req if r in item["properties"])
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["briefs"],
        "properties": {"briefs": {"type": "array", "minItems": 1, "maxItems": n, "items": item}},
        "$defs": defs,
    }


def _at_least(text: str, n: int, more: str) -> str:
    """`text`, or `text` plus `more` when it is shorter than the brief allows."""
    text = text.strip()
    return text if len(text) >= n else f"{text} {more}".strip()


def fallback_brief(c: dict[str, Any], aspect: str) -> dict[str, Any]:
    """A brief written locally from a concept when art direction failed for it."""
    slogan = (c.get("slogan") or {}).get("text", "") if c["typography_role"] != "none" else ""
    palette = [
        p.strip()[:40] for p in c["palette_direction"].replace(" and ", ",").split(",") if p.strip()
    ][:6]
    while len(palette) < 2:
        palette.append(["black", "white"][len(palette)])
    render = (
        f"{c['visual_idea']} Style: {c['style_direction']}. Medium: {c['medium']}. "
        f"Palette: {c['palette_direction']}."
    )
    if slogan:
        render += f' Lettering reads "{slogan}".'
    return {
        "title": c["title"],
        "description": _at_least(f"{c['core_idea']} {c['message']}", 30, c["visual_idea"])[:800],
        "style": c["style_direction"][:80],
        "subject": _at_least(c["fingerprint"]["subject"], 3, c["title"])[:120],
        "mood": c["emotional_objective"][:80],
        "palette": palette,
        "composition": c["visual_idea"][:400],
        "categories": [c["strategy"].replace("_", " ")[:40]],
        "techniques": [],
        "ip_basis": c["ip_basis"],
        "ip_references": c.get("ip_references", []),
        "product_applications": c["applications"][:8],
        "aspect": aspect if aspect in ("square", "portrait", "landscape") else "portrait",
        "render_prompt": render[:2000],
        "audience": c["audience"][:200],
        "message": c["message"][:240],
        "emotional_objective": c["emotional_objective"][:160],
        "medium": c["medium"][:120],
        "strategy": c["strategy"],
        "typography": {"text": slogan, "lettering": "", "placement": "", "integration": ""},
    }


@DBOS.step()
def directed_step(
    req_fields: dict[str, Any], selected: list[dict[str, Any]], structured: Any
) -> dict[str, Any]:
    from pydantic import ValidationError

    from idea_factory.generation.art import ArtBrief, ArtRequest, parse_briefs

    req = ArtRequest(**req_fields)
    by_ref: dict[int, dict[str, Any]] = {}
    rejected: list[dict[str, Any]] = []
    items = structured.get("briefs") if isinstance(structured, dict) else None
    refs = {c["ref"] for c in selected}
    for i, raw in enumerate(items or []):
        try:
            parsed = ArtBrief.model_validate(raw)
        except ValidationError as exc:
            rejected.append({"item": i, "error": str(exc.errors(include_url=False))[:400]})
            continue
        ref = parsed.concept_ref if parsed.concept_ref in refs else None
        if ref is None and i < len(selected) and selected[i]["ref"] not in by_ref:
            ref = selected[i]["ref"]
        if ref is None or ref in by_ref:
            rejected.append({"item": i, "error": "brief names no selected concept"})
            continue
        by_ref[ref] = parsed.model_dump()
    briefs: list[dict[str, Any]] = []
    aspect = (req.run_ctx or {}).get("aspect", "auto")
    for c in selected:
        b = by_ref.get(c["ref"])
        source = "direction"
        if b is None:
            try:
                b = ArtBrief.model_validate(fallback_brief(c, aspect)).model_dump()
            except ValidationError as exc:
                # One unusable concept never aborts the batch.
                rejected.append(
                    {"concept_ref": c["ref"], "error": str(exc.errors(include_url=False))[:400]}
                )
                continue
            source = "concept_fallback"
        slogan = (c.get("slogan") or {}).get("text", "") if c["typography_role"] != "none" else ""
        typ = dict(b.get("typography") or {})
        # The concept's words are the words: the director may not drop or reword them.
        typ["text"] = slogan
        if c["ip_basis"] != "original" and b["ip_basis"] == "original":
            b["ip_basis"], b["ip_references"] = c["ip_basis"], c.get("ip_references", [])
        final = {
            **b,
            "concept_ref": c["ref"],
            "concept_id": c["concept_id"],
            "strategy": c["strategy"],
            "template": c["template"],
            "typography": typ,
            "fingerprint": c["fingerprint"],
            "prompt_version": f"{ENGINE_VERSION}/{cc.DIRECTION_VERSION}/{c['template']}",
            "brief_source": source,
        }
        # The same rights rules as one-call briefs: original-only modes stay original, fan
        # art is declared as fan art.
        _ok, bad = parse_briefs({"briefs": [final]}, req.mode, bool(req.universe_id))
        if bad:
            rejected.append({"concept_ref": c["ref"], "error": bad[0]["error"]})
            continue
        briefs.append(final)
    return {"briefs": briefs, "rejected": rejected}


# The stage --------------------------------------------------------------------------------


def _call(
    req: ArtRequest, workflow: str, key: str, prompt: str, system: str, schema: dict[str, Any]
) -> dict[str, Any]:
    return dispatch(
        {
            "environment": req.environment,
            "backend": req.reasoning_backend,
            "category": req.category,
            "workflow": workflow,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/{key}",
            "payload": {
                "prompt": prompt,
                "system_prompt": system,
                "json_schema": schema,
                "model": req.reasoning_model,
                "effort": req.reasoning_effort,
                "workflow": workflow,
            },
        }
    )


def _brief_text(req: ArtRequest, plan: dict[str, Any]) -> str:
    """The original request in a few lines, for calls after the first concept call."""
    from idea_factory.generation.runs import OUTPUT_LABELS

    lines = [f"Output: {OUTPUT_LABELS.get(req.output_type, 'Artwork')}"]
    if plan.get("mode_direction"):
        lines.append(f"Mode: {plan['mode_direction']}")
    if req.extra_direction.strip():
        lines.append(f"Direction: {req.extra_direction.strip()}")
    if req.mode in ("original_anime", "character_design") or req.universe_id:
        lines.append(
            "Rights: original work only; no existing characters, franchises or styles "
            "tied to a property."
        )
    elif req.mode == "fan_art":
        lines.append("Rights: fan art, declared as fan art (exploration only, never cleared).")
    if plan.get("niche_labels"):
        lines.append("Niche: " + "; ".join(plan["niche_labels"]))
    return "\n".join(lines)


def concept_stage(req: ArtRequest, req_fields: dict[str, Any], mode_name: str) -> dict[str, Any]:
    """Concepts -> (alternatives) -> critique -> selection -> art direction.

    Returns {"status", "briefs", "rejected", "calls", "concepts"}; status "ok" or why it
    stopped (a deferred or stopped call stops the run like any other call)."""
    from idea_factory.generation.runs import OUTPUT_LABELS

    quality = qm.get(mode_name)
    plan = plan_step(req_fields, mode_name)
    out: dict[str, Any] = {"status": "ok", "briefs": [], "rejected": [], "calls": 0}
    prompt = cc.concept_prompt(
        output_label=OUTPUT_LABELS.get(req.output_type, "Artwork"),
        mode_direction=plan["mode_direction"],
        direction=req.extra_direction,
        count=plan["count"],
        assignments=plan["assignments"],
        niche_labels=plan["niche_labels"],
        write_niche_map=plan["write_niche_map"],
        library_summary=[] if quality.brand_locked else plan["library_summary"],
        taste=plan["taste"],
        brand_locked=quality.brand_locked,
        original_only=req.mode in ("original_anime", "character_design") or bool(req.universe_id),
        fan_art=req.mode == "fan_art",
    )
    first = _call(req, CONCEPT_WORKFLOW, "concepts", prompt, cc.CONCEPT_SYSTEM, cc.concept_schema())
    out["calls"] += 1
    if first.get("status") != "succeeded":
        out["status"] = f"concepts_{first.get('status')}"
        return out
    batch, errors = cc.parse_concepts(first["result"].get("structured_output"))
    out["rejected"] += [{"stage": "concepts", "error": e} for e in errors]
    if batch is None:
        out["status"] = "concepts_unusable"
        return out
    concepts = [c.model_dump() for c in batch.concepts]
    if quality.alternatives and len(concepts) >= 2:
        k = max(2, len(concepts) // 2)
        names = [s.name for s in cs.assign(k, offset=len(concepts) + 3)]
        alt = _call(
            req,
            CONCEPT_WORKFLOW,
            "alternatives",
            cc.alternatives_prompt(concepts, k, len(concepts), names, _brief_text(req, plan)),
            cc.CONCEPT_SYSTEM,
            cc.concept_schema(),
        )
        out["calls"] += 1
        if alt.get("status") == "succeeded":
            more, _ = cc.parse_concepts(
                alt["result"].get("structured_output"), start_ref=len(concepts)
            )
            if more is not None:
                concepts += [c.model_dump() for c in more.concepts]
        elif alt.get("status") != "failed":
            out["status"] = f"concepts_{alt.get('status')}"
            return out
    crit = _call(
        req,
        CRITIQUE_WORKFLOW,
        "critique",
        cc.critique_prompt(
            concepts,
            req.extra_direction or plan["mode_direction"],
            [] if quality.brand_locked else plan["library_summary"],
            req.output_type == "collections" or quality.brand_locked,
        ),
        cc.CRITIC_SYSTEM,
        cc.critique_schema(),
    )
    out["calls"] += 1
    if crit.get("status") not in ("succeeded", "failed"):
        out["status"] = f"critique_{crit.get('status')}"
        return out
    structured = (
        crit["result"].get("structured_output") if crit.get("status") == "succeeded" else None
    )
    batch_dump = {
        "concepts": concepts,
        "niche_map": batch.niche_map,
        "proposed_strategies": [p.model_dump() for p in batch.proposed_strategies],
    }
    sel = select_step(
        req_fields, mode_name, plan, batch_dump, structured, f"{req.idempotency_key}/concepts"
    )
    selected = sel["selected"]
    reviews = {int(k): v for k, v in sel["reviews"].items()}
    out["concepts"] = {
        "written": len(concepts),
        "selected": [
            {"title": c["title"], "strategy": c["strategy"], "angle": c.get("angle", ""),
             "quality": c["selection"]["quality"]}
            for c in selected
        ],
        "niche": plan["niche"],
    }  # fmt: skip
    templates = {c["ref"]: _template(c["template"]) for c in selected}
    aspect = (req.run_ctx or {}).get("aspect", "auto")
    direction = _call(
        req,
        DIRECTION_WORKFLOW,
        "direction",
        cc.direction_prompt(
            selected,
            reviews,
            templates,
            mode_label=quality.label,
            brief=req.extra_direction or plan["mode_direction"],
            aspect=aspect,
        ),
        cc.DIRECTOR_SYSTEM,
        directed_schema(len(selected)),
    )
    out["calls"] += 1
    if direction.get("status") not in ("succeeded", "failed"):
        out["status"] = f"direction_{direction.get('status')}"
        return out
    parsed = directed_step(
        req_fields,
        selected,
        direction["result"].get("structured_output")
        if direction.get("status") == "succeeded"
        else None,
    )
    out["briefs"] = parsed["briefs"]
    out["rejected"] += parsed["rejected"]
    return out


# After rendering ---------------------------------------------------------------------------


@DBOS.step()
def link_concept_step(concept_id: str, art_id: str) -> None:
    from idea_factory.knowledge import creative_store as store

    with _db() as conn:
        store.link_concept(conn, concept_id, art_id)


@DBOS.step()
def refine_allowed_step(business_id: str, environment: str, mode: str, reserve: int = 0) -> bool:
    """Whether the mode's caps leave room for one more artwork after `reserve` originals
    of this batch that are still to be rendered."""
    from idea_factory.knowledge import modes

    want = 1 + reserve
    with _db() as conn:
        return modes.allowance(conn, environment, mode, UUID(business_id), want).allowed >= want


@DBOS.step()
def technical_step(
    business_id: str, art_id: str, asset_root: str, applications: list[str]
) -> dict[str, Any]:
    from idea_factory.knowledge import creative_store as store
    from idea_factory.knowledge import technical

    with _db() as conn:
        row = conn.execute(
            "SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id "
            "WHERE w.id = %s",
            (UUID(art_id),),
        ).fetchone()
        if row is None:
            return {"ready": False, "issues": ["no master file"]}
        result = technical.check(
            Path(asset_root) / row[0], applications, technical.processes_for(applications)
        )
        store.save_evaluation(
            conn, UUID(business_id), UUID(art_id), "technical", result,
            None, "technical-v1",
        )  # fmt: skip
    return {"ready": result["ready"], "issues": result["issues"]}


@DBOS.step()
def review_inputs_step(art_id: str, asset_root: str, brand_id: str | None) -> dict[str, Any]:
    with _db() as conn:
        row = conn.execute(
            "SELECT a.storage_path, w.brief FROM artwork w "
            "JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s",
            (UUID(art_id),),
        ).fetchone()
        brand = ""
        if brand_id:
            b = conn.execute(
                "SELECT b.name, c.concept FROM brand b LEFT JOIN LATERAL (SELECT concept FROM "
                "brand_concept WHERE brand_id = b.id ORDER BY version DESC LIMIT 1) c ON true "
                "WHERE b.id = %s",
                (UUID(brand_id),),
            ).fetchone()
            if b and b[1]:
                c = b[1]
                brand = (
                    f"{b[0]}: {c.get('positioning', '')} Typography: {c.get('typography', '')}. "
                    f"Visual direction: {c.get('visual_direction', '')}."
                )
    if row is None:
        return {"skip": True}
    brief = row[1] or {}
    return {
        "skip": False,
        "path": str(Path(asset_root) / row[0]),
        "brief": brief,
        # None = unknown (a brief from before structured typography), not "no text".
        "expected_text": _expected_text(brief),
        "brand": brand,
    }


def _expected_text(brief: dict[str, Any]) -> str | None:
    """The words a piece should carry: "" = none, None = unknown. Briefs from before
    structured typography (and the benchmark's legacy arm) never recorded their words, so
    a missing or null field there is unknown, not "no text"."""
    typ = brief.get("typography")
    if isinstance(typ, dict):
        return str(typ.get("text") or "")
    legacy = str(brief.get("prompt_version") or "").startswith(old_prompts.LEGACY_VERSION)
    if "typography" not in brief or legacy:
        return None
    return ""


@DBOS.step()
def save_review_step(
    business_id: str, art_id: str, review: dict[str, Any], operation_id: str | None
) -> None:
    from idea_factory.knowledge import creative_store as store

    with _db() as conn:
        store.save_evaluation(
            conn, UUID(business_id), UUID(art_id), "visual_quality", review,
            review["overall"], dr.DIRECTOR_VERSION, UUID(operation_id) if operation_id else None,
        )  # fmt: skip


def review(req: ArtRequest, art_id: str, key: str) -> dict[str, Any]:
    """Run the vision review of one artwork and store it. Returns the review (or status)."""
    from idea_factory.generation.constraints import extract_json

    vin = review_inputs_step(art_id, req.asset_root, req.brand_id)
    if vin["skip"]:
        return {"status": "skipped"}
    out = dispatch(
        {
            "environment": req.environment,
            "backend": req.image_backend,
            "category": req.category,
            "workflow": REVIEW_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/{key}",
            "payload": {
                "prompt": dr.prompt(
                    vin["brief"], expected_text=vin["expected_text"], brand=vin["brand"]
                ),
                "input_images": [vin["path"]],
                "workflow": REVIEW_WORKFLOW,
                "analyze": True,
            },
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "detail": out.get("reason") or out.get("error")}
    parsed = dr.parse(extract_json(str(out["result"].get("text") or "")))
    if parsed is None:
        return {"status": "unreadable"}
    save_review_step(req.business_id, art_id, parsed, out.get("operation_id"))
    return {
        "status": "succeeded",
        "review": parsed,
        "path": vin["path"],
        "expected_text": vin["expected_text"],
    }


@DBOS.workflow()
def quality_review(req_fields: dict[str, Any]) -> dict[str, Any]:
    """Review one existing artwork on request: measured checks, then the vision review."""
    from idea_factory.generation.art import ArtRequest

    req = ArtRequest(**req_fields)
    art_id = str(req.run_ctx["artwork_id"])
    tech = technical_step(
        req.business_id, art_id, req.asset_root, req.run_ctx.get("applications", [])
    )
    rv = review(req, art_id, "review")
    out: dict[str, Any] = {"technical": tech, "status": rv.get("status")}
    if rv.get("status") == "succeeded":
        out["overall"] = rv["review"]["overall"]
        out["summary"] = rv["review"]["summary"]
    return out
