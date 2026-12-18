"""What a person does on a concept board before anything is drawn (ADR 0039).

- explore: several fundamentally different interpretations of one concept (other lenses,
  subjects and moments; never restyles).
- combine: one or two new concepts that join the strongest elements of two to four.
- refine: the person's own words ("less literal", "sexier and more feminine", "darker
  without changing the composition"). One call interprets the creative intent, lists
  what changes and what is preserved, separates a revision for this concept from lasting
  preferences, and rewrites the concept with only the requested change.

Every new concept is judged by the same blind critique and checks as the board's own
candidates and placed on the board with where it came from. Lasting preferences are saved
in their scope (brand, project, direction, audience or everything) and steer later work.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

import psycopg
from dbos import DBOS
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import concepts as cc
from idea_factory.generation.creative import interpretation as ip
from idea_factory.generation.creative import strategies as cs

BOARD_VERSION = "board-v1"
EXPLORE_COUNT = 4
Action = Literal["explore", "combine", "refine"]

REFINE_SYSTEM = (
    "You are the creative director of an independent design studio, revising a concept "
    "with the person who commissioned it. You read feedback for its creative intent, not "
    "its literal words, change only what was asked and keep everything else exactly as it "
    "was. Reply with JSON that matches the provided schema and nothing else."
)


class Lasting(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=3, max_length=300)
    scope: Literal["brand", "project", "audience", "everything"]


class Reading(BaseModel):
    """How the feedback was understood."""

    model_config = ConfigDict(extra="forbid")

    intent: str = Field(min_length=5, max_length=400)
    changes: list[str] = Field(min_length=1, max_length=8)
    preserve: list[str] = Field(default_factory=list, max_length=10)
    lasting: list[Lasting] = Field(default_factory=list, max_length=3)
    revision_only: str = Field(default="", max_length=300)


def refine_schema() -> dict[str, Any]:
    """The reading and the concept in one schema; every definition at the root, where
    `#/$defs/...` references resolve."""
    concept = cc.concept_schema()
    reading = Reading.model_json_schema()
    defs = {**concept.get("$defs", {}), **reading.pop("$defs", {})}
    return {
        "type": "object",
        "properties": {
            "reading": reading,
            "concepts": concept["properties"]["concepts"],
        },
        "required": ["reading", "concepts"],
        "$defs": defs,
    }


def _clean(c: dict[str, Any]) -> dict[str, Any]:
    """A stored concept as the model should see it."""
    drop = {
        "selection", "concept_id", "low_effort", "generic_slogan", "surface_variant_of",
        "obvious_prop", "revision", "redeveloped", "template", "board", "artwork_id",
    }  # fmt: skip
    return {k: v for k, v in c.items() if k not in drop}


def context(req: Any, board: dict[str, Any], conn: psycopg.Connection) -> tuple[str, str, str, Any]:
    """The board's brief, its study, the development rules and the art direction."""
    from idea_factory.generation.creative import engine

    ad = adm.for_request(req.art_direction, req.mode, req.output_type)
    ambition = adm.ambition_of(ad)
    interp = engine._interpretation_context(conn, req)
    development = (
        amb.concept_rules(ambition, req.output_type, ad.placement)
        + "\n\n"
        + ip.concept_text(interp.get("profile_text", ""))
    )
    study = board.get("study") or {}
    lines = []
    if study.get("intent"):
        lines.append(f"What the person wants: {study['intent']}")
    if study.get("experiences"):
        lines.append("Human experiences in play: " + "; ".join(study["experiences"]))
    if interp.get("preferences"):
        lines.append(interp["preferences"])
    brief = f"Output: {req.output_type}\nDirection: {req.extra_direction.strip()[:2000]}"
    return brief, "\n".join(lines), development, ad


def explore_prompt(
    concept: dict[str, Any], *, count: int, lenses: list[str], brief: str, study: str,
    development: str, settings: str,
) -> str:  # fmt: skip
    lines = [
        f"ref {i}: strategy {s.name} — {cs.describe(s)} Lens: {ip.describe(lens)}."
        for i, (s, lens) in enumerate(zip(cs.assign(count, offset=7), lenses, strict=True))
    ]
    return "\n\n".join(
        p
        for p in (
            "CREATIVE CONCEPTS (EXPLORE FURTHER). The person liked this concept and wants to "
            "explore it further before anything is drawn:\n"
            + json.dumps(_clean(concept), ensure_ascii=False),
            "The brief:\n" + brief,
            study,
            settings,
            development,
            f"Write exactly {count} concepts (ref 0..{count - 1}) that explore the same "
            "human experience and emotional core in fundamentally different ways: each "
            "with the lens named on its line, a different subject or moment and a "
            "different composition. Not restyles: changing accessories, colours or the "
            "background does not count. Keep what the person evidently liked (name it in "
            "originality).\n" + "\n".join(lines),
            'Return {"niche_map": [], "concepts": [...], "proposed_strategies": []}.',
        )
        if p
    )


def combine_prompt(
    concepts: list[dict[str, Any]], *, note: str, brief: str, study: str, development: str,
    settings: str,
) -> str:  # fmt: skip
    listed = "\n".join(
        f"{chr(65 + i)}: " + json.dumps(_clean(c), ensure_ascii=False)
        for i, c in enumerate(concepts)
    )
    count = 2 if len(concepts) > 2 else 1
    return "\n\n".join(
        p
        for p in (
            "CREATIVE CONCEPTS (COMBINE). The person wants these concepts combined into "
            f"{'two new concepts' if count == 2 else 'one new concept'}:\n" + listed,
            f"The person's note: {note}" if note else "",
            "The brief:\n" + brief,
            study,
            settings,
            development,
            f"Write exactly {count} concept{'s' if count == 2 else ''} (ref 0..{count - 1}). "
            "Take the strongest element of each (its subject, its moment, its material, "
            "its meaning or its composition) and build one coherent image, not a collage: "
            "one hero subject, one moment. Say in originality which element came from "
            "which concept (A, B, ...).",
            'Return {"niche_map": [], "concepts": [...], "proposed_strategies": []}.',
        )
        if p
    )


def refine_prompt(
    concept: dict[str, Any], *, feedback: str, brief: str, study: str, development: str,
    settings: str, has_brand: bool,
) -> str:  # fmt: skip
    return "\n\n".join(
        p
        for p in (
            "CONCEPT REFINEMENT. The person gave this feedback on a concept before it is "
            f"drawn:\n“{feedback}”",
            "The concept:\n" + json.dumps(_clean(concept), ensure_ascii=False),
            "The brief:\n" + brief,
            study,
            settings,
            "1. reading.intent: the creative intent behind the words, in your own terms (for "
            "example 'less literal' means the culture should be read from a ritual, a body "
            "or a moment instead of equipment or a caption; 'more emotionally damaged' "
            "means the history shows in the body, the material and the gaze; 'darker "
            "without changing the composition' changes light, palette and mood only).\n"
            "2. reading.changes: exactly what will change. reading.preserve: everything "
            "unrelated to the request that must stay as it is (subject, pose, composition, "
            "words, palette... whichever were not asked about).\n"
            "3. reading.lasting: only when the feedback states a taste that should apply "
            "to future work too (most feedback does: 'less fantasy', 'make it something "
            "women relate to'), write it as a general preference with its scope: "
            + ("brand (this brand's work), " if has_brand else "")
            + "project, audience (anyone designing for this audience) or everything. "
            "Leave it empty when the request only fits this one concept, and say so in "
            "reading.revision_only.\n"
            "4. concepts: exactly one concept (ref 0): the same concept with only the "
            "requested changes made, every field complete. Keep its title unless the "
            "change makes it wrong.",
            development,
            'Return {"reading": {...}, "concepts": [...]}.',
        )
        if p
    )


def parse_reading(data: Any) -> dict[str, Any] | None:
    raw = data.get("reading") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return None
    raw = dict(raw)
    raw["lasting"] = [
        x
        for x in (raw.get("lasting") or [])
        if isinstance(x, dict) and x.get("scope") in ("brand", "project", "audience", "everything")
    ][:3]
    try:
        return Reading.model_validate(raw).model_dump()
    except ValidationError:
        return None


# The workflow ------------------------------------------------------------------------------


def _db() -> psycopg.Connection:
    import os

    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)


@DBOS.step()
def prepare_step(fields: dict[str, Any]) -> dict[str, Any]:
    """Everything the calls need, read once (the board, its concepts, the prompts)."""
    from idea_factory.knowledge import interpretation_store as ist

    business = UUID(fields["business_id"])
    board_id = UUID(fields["board_id"])
    with _db() as conn:
        board = ist.board(conn, business, board_id)
        if board is None:
            return {"error": "no such board"}
        req = _request(board, fields)
        ids = [UUID(x) for x in fields["concept_ids"]]
        found = ist.concepts_by_id(conn, business, ids)
        if len(found) != len(ids) or any(c.get("board_id") != str(board_id) for c in found):
            return {"error": "a concept is not on this board"}
        brief, study, development, ad = context(req, board, conn)
    settings = adm.settings_text(ad)
    concepts = [
        {
            k: v
            for k, v in c.items()
            if k not in ("stored_review", "stored_score", "board_id", "artwork_id")
        }
        for c in found
    ]
    action = fields["action"]
    expect = 1
    if action == "explore":
        lenses = [x for x in ip.LENSES if x != concepts[0].get("lens")][
            : fields.get("count") or EXPLORE_COUNT
        ]
        prompt = explore_prompt(
            concepts[0], count=len(lenses), lenses=lenses, brief=brief, study=study,
            development=development, settings=settings,
        )  # fmt: skip
        expect = len(lenses)
    elif action == "combine":
        prompt = combine_prompt(
            concepts, note=fields.get("note") or "", brief=brief, study=study,
            development=development, settings=settings,
        )  # fmt: skip
        expect = 2 if len(concepts) > 2 else 1
    else:
        prompt = refine_prompt(
            concepts[0], feedback=fields["note"], brief=brief, study=study,
            development=development, settings=settings, has_brand=bool(board.get("brand_id")),
        )  # fmt: skip
    return {
        "prompt": prompt,
        "expect": expect,
        "brief": brief,
        "study": study,
        "settings": settings,
        "concepts": concepts,
        "request": asdict(req),
        "brand_id": str(board["brand_id"]) if board.get("brand_id") else None,
        "project_id": str(board["project_id"]) if board.get("project_id") else None,
        "direction_id": str(board["direction_id"]) if board.get("direction_id") else None,
        "audience": (board.get("study") or {}).get("audience") or None,
        "minimal_ok": amb.minimal_allowed(adm.ambition_of(ad), req.output_type, ad.placement),
        "props_wanted": ad.controls.gym_imagery == "prominent",
    }


def _request(board: dict[str, Any], fields: dict[str, Any]) -> Any:
    from idea_factory.generation.art import ArtRequest

    raw = dict(board["request"])
    ctx = {k: v for k, v in (raw.get("run_ctx") or {}).items() if k not in ("board",)}
    raw.update(
        run_ctx=ctx,
        idempotency_key=fields["idempotency_key"],
        reasoning_backend=fields["backend"],
        reasoning_model=fields["model"],
        reasoning_effort=fields.get("effort"),
    )
    known = set(ArtRequest.__dataclass_fields__)
    return ArtRequest(**{k: v for k, v in raw.items() if k in known})


@DBOS.step()
def store_step(
    fields: dict[str, Any],
    prep: dict[str, Any],
    concepts: list[dict[str, Any]],
    critique: Any,
    reading: dict[str, Any] | None,
) -> dict[str, Any]:
    """Judge-scores, save and place the new concepts; save lasting preferences."""
    from idea_factory.generation.creative import intents
    from idea_factory.knowledge import creative_store as store
    from idea_factory.knowledge import interpretation_store as ist

    business = UUID(fields["business_id"])
    board_id = UUID(fields["board_id"])
    req = prep["request"]
    reviews = cc.parse_critique(critique, {c["ref"] for c in concepts})
    penalties = {
        ref: found["penalty"]
        for ref, found in ip.checks(
            # The concepts they came from compete too (a restyle of its own source is a
            # surface variant); their refs are kept apart from the new ones.
            # A refinement keeps its parent's subject and composition on purpose, so it is
            # only compared with the board's own candidates, not with its parent.
            [
                *(
                    {**c, "ref": -1 - i}
                    for i, c in enumerate(prep["concepts"])
                    if fields["action"] != "refine"
                ),
                *concepts,
            ],
            props_wanted=prep["props_wanted"],
        ).items()
        if ref in {c["ref"] for c in concepts}
    }
    scores = {
        c["ref"]: round(
            cc.quality(
                reviews.get(c["ref"]),
                bool((c.get("slogan") or {}).get("text")),
                str(c.get("interpretation") or ""),
            )
            - penalties.get(c["ref"], 0.0),
            3,
        )
        for c in concepts
    }
    origin = {
        "kind": fields["action"],
        "from": fields["concept_ids"],
        "by": fields["by"],
        **({"note": fields["note"]} if fields.get("note") else {}),
        **({"reading": reading} if reading else {}),
    }
    with _db() as conn:
        ids = store.save_concepts(
            conn,
            business,
            run_id=None,
            batch_key=f"board-{board_id}/{fields['idempotency_key']}",
            output_type=req["output_type"],
            intent=intents.intent_of(req["output_type"]),
            quality_mode=req.get("quality_mode") or "deep_exploration",
            niche="",
            concepts=concepts,
            reviews=reviews,
            scores=scores,
            selected={},
            version=cc.CONCEPT_VERSION_V5,
        )
        ranked = [ids[c["ref"]] for c in sorted(concepts, key=lambda c: -scores[c["ref"]])]
        ist.place(conn, board_id, ranked, origin=origin, shown=99)
        saved: list[dict[str, str]] = []
        if fields["action"] == "refine":
            # The refined concept takes the original's place; the original waits under More.
            # A chosen original passes its choice to the refinement, so a draw uses it.
            was = conn.execute(
                """UPDATE creative_concept c SET board_state = 'more'
                   FROM creative_concept o
                   WHERE c.id = o.id AND c.id = %s AND c.board_id = %s
                     AND c.artwork_id IS NULL AND c.board_state IN ('shown', 'chosen')
                   RETURNING o.board_state""",
                (UUID(fields["concept_ids"][0]), board_id),
            ).fetchone()
            if was and was[0] == "chosen":
                conn.execute(
                    "UPDATE creative_concept SET board_state = 'chosen' WHERE id = %s",
                    (UUID(ids[concepts[0]["ref"]]),),
                )
            for item in (reading or {}).get("lasting") or []:
                scope, where = _scope(item["scope"], prep)
                pid = ist.add_preference(
                    conn,
                    business,
                    scope=scope,
                    statement=item["statement"],
                    actor=fields["by"],
                    source_text=fields.get("note") or "",
                    concept_id=UUID(ids[concepts[0]["ref"]]),
                    **where,
                )
                if pid:
                    saved.append({"id": pid, "scope": scope, "statement": item["statement"]})
    return {"concepts": list(ids.values()), "scores": scores, "preferences": saved}


def _scope(asked: str, prep: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The scope the reading asked for, or the nearest one this board has."""
    order = {
        "brand": ["brand", "project", "audience", "everything"],
        "project": ["project", "brand", "audience", "everything"],
        "audience": ["audience", "brand", "everything"],
        "everything": ["everything"],
    }[asked]
    for s in order:
        if s == "brand" and prep.get("brand_id"):
            return s, {"brand_id": UUID(prep["brand_id"])}
        if s == "project" and prep.get("project_id"):
            return s, {"project_id": UUID(prep["project_id"])}
        if s == "audience" and prep.get("audience"):
            return s, {"audience": prep["audience"]}
        if s == "everything":
            return s, {}
    return "everything", {}


@DBOS.workflow()
def board_action(fields: dict[str, Any]) -> dict[str, Any]:
    """explore / combine / refine on a board: write, judge, place (ADR 0039)."""
    from idea_factory.generation.art import ArtRequest
    from idea_factory.generation.creative import engine

    prep = prepare_step(fields)
    if prep.get("error"):
        return {"status": "refused", "error": prep["error"], "calls": 0}
    req = ArtRequest(**prep["request"])
    refine = fields["action"] == "refine"
    call = engine._call(
        req,
        engine.CONCEPT_WORKFLOW,
        f"board-{fields['action']}",
        prep["prompt"],
        REFINE_SYSTEM if refine else cc.CONCEPT_SYSTEM,
        refine_schema() if refine else cc.concept_schema(),
    )
    calls = 1
    if call.get("status") != "succeeded":
        return {"status": f"concepts_{call.get('status')}", "calls": calls}
    data = call["result"].get("structured_output")
    reading = parse_reading(data) if refine else None
    batch, _errors = cc.parse_concepts(data)
    if batch is None or (refine and reading is None):
        return {"status": "concepts_unusable", "calls": calls}
    concepts = [c.model_dump() for c in batch.concepts][: prep["expect"]]
    if refine:
        old = prep["concepts"][0]
        concepts[0]["lens"] = concepts[0].get("lens") or old.get("lens", "")
        concepts[0]["interpretation"] = concepts[0].get("interpretation") or old.get(
            "interpretation", ""
        )
    crit = engine._call(
        req,
        engine.CRITIQUE_WORKFLOW,
        f"board-{fields['action']}-critique",
        cc.critique_prompt(
            concepts,
            prep["brief"],
            [],
            False,
            study=prep["study"],
            panel=True,
            art_direction=prep["settings"],
            visible_only=True,
            minimal_ok=prep["minimal_ok"],
        ),
        cc.CRITIC_SYSTEM,
        cc.critique_schema(),
    )
    calls += 1
    if crit.get("status") not in ("succeeded", "failed"):
        return {"status": f"critique_{crit.get('status')}", "calls": calls}
    structured = (
        crit["result"].get("structured_output") if crit.get("status") == "succeeded" else None
    )
    out = store_step(fields, prep, concepts, structured, reading)
    return {"status": "done", "calls": calls, "reading": reading, **out}
