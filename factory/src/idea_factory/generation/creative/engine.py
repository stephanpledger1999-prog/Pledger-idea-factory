"""The concept stage and the after-render quality loop, inside `art_generation` (ADR 0030),
with the artistic-intelligence pipeline v2 (ADR 0032): a creative study (understanding
and research against the knowledge base) before concepts, concepts built on knowledge, a
specialist critique panel, art direction with a purpose for every decision, and an
observation-based critique of the actual image that triggers targeted fixes.

Every model call goes through durable dispatch (controls, usage gates and routes apply);
local work (planning, selection, storage, measured checks) runs as DBOS steps so a
restarted workflow repeats nothing it already did.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
from dbos import DBOS

from idea_factory.generation.creative import ambition as amb
from idea_factory.generation.creative import art_direction as adm
from idea_factory.generation.creative import concepts as cc
from idea_factory.generation.creative import critic as cr
from idea_factory.generation.creative import director as dr
from idea_factory.generation.creative import intents
from idea_factory.generation.creative import interpretation as ip
from idea_factory.generation.creative import legacy as old_prompts
from idea_factory.generation.creative import modes as qm
from idea_factory.generation.creative import niches as nm
from idea_factory.generation.creative import psychology as psy
from idea_factory.generation.creative import rubric as rb
from idea_factory.generation.creative import strategies as cs
from idea_factory.generation.creative import study as st
from idea_factory.generation.creative import templates as tp
from idea_factory.knowledge import art_knowledge as ak
from idea_factory.ops.dispatch import dispatch

if TYPE_CHECKING:
    from idea_factory.generation.art import ArtRequest

CONCEPT_WORKFLOW = "creative_concepts"
CRITIQUE_WORKFLOW = "creative_critique"
DIRECTION_WORKFLOW = "creative_direction"
REVIEW_WORKFLOW = "visual_quality"
ENGINE_VERSION = "creative-engine-v1"
ENGINE_VERSION_V2 = "creative-engine-v2"
# The creative overhaul (ADR 0038) runs inside pipeline v2.
ENGINE_VERSION_V2_OVERHAUL = "creative-engine-v2.1"
STUDY_WORKFLOW = st.STUDY_WORKFLOW
# Familiar AI-image habits every v2 critique looks for, whatever the brief.
ALWAYS_CHECK = (
    "ai_generic_epic", "ai_plastic_render", "ai_detail_clutter", "ai_default_centering",
    "ai_anatomy_errors", "ai_text_errors",
)  # fmt: skip


def _db() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)


# Planning ---------------------------------------------------------------------------------


def spares(req: ArtRequest) -> int:
    """Concepts selected beyond the pieces asked for. v1: one for a run (an excluded brief
    is replaced). v2 since ADR 0038: about one for every two pieces, so the art director
    can have a rejected image replaced by the next strongest concept."""
    if req.engine == "v2":
        return max(1, -(-req.count // 2))
    return 1 if req.run_id else 0


def board_mode(req: ArtRequest) -> bool:
    """A concept board run (ADR 0039): write and judge the candidates, show the strongest,
    draw nothing until the person chooses."""
    return req.engine == "v2" and bool((req.run_ctx or {}).get("board"))


def chosen_ids(req: ArtRequest) -> list[str]:
    """Concepts the person chose on a board, to be drawn without writing new ones."""
    return [str(x) for x in (req.run_ctx or {}).get("chosen_concepts") or []]


BOARD_CANDIDATES = 12  # Deep exploration's twelve genuinely different directions


def _interpretation_context(conn: Any, req: ArtRequest) -> dict[str, Any]:
    """The audience psychology, a brand's own creative world, and the lasting preferences
    that apply to this work (ADR 0039). A brand's profile is read only for that brand."""
    from idea_factory.knowledge import interpretation_store as ist

    business = UUID(req.business_id)
    taste_of = req.taste_of or {}
    brand_raw = taste_of.get("brand_id") or req.brand_id
    brand = UUID(brand_raw) if brand_raw else None
    audience = psy.detect(req.extra_direction, " ".join(req.areas), req.mode)
    own = ist.brand_profile(conn, business, brand)
    profile = psy.merged(own, audience)
    prefs = ist.preferences(
        conn,
        business,
        brand_id=brand,
        project_id=UUID(taste_of["project_id"]) if taste_of.get("project_id") else None,
        direction_id=UUID(taste_of["direction_id"]) if taste_of.get("direction_id") else None,
        audience=audience,
    )
    return {
        "audience": audience or "",
        "brand_profile": own is not None,
        "profile_name": profile.name if profile else "",
        "psychology": psy.study_text(profile, brand=own is not None),
        "profile_text": psy.profile_text(profile, brand=own is not None) if profile else "",
        "lens_weights": dict(profile.lens_weights) if profile else {},
        "preferences": ist.preferences_text(prefs),
        "preference_count": len(prefs),
    }


@DBOS.step()
def plan_step(req_fields: dict[str, Any], mode_name: str) -> dict[str, Any]:
    """Strategy and angle for every concept, the niche, and what the library already has."""
    from idea_factory.generation.art import ART_MODES, ArtRequest
    from idea_factory.knowledge import creative_store as store
    from idea_factory.knowledge.diversity import library_fingerprints

    req = ArtRequest(**req_fields)
    quality = qm.get(mode_name)
    business = UUID(req.business_id)
    pieces = req.count + spares(req)
    # Pipeline v2 writes 8 to 12 competing candidates per piece (ADR 0038); v1 is the
    # benchmark baseline and keeps its own count.
    count = (
        quality.candidate_count(pieces)
        if req.engine == "v2" and quality.concept_stage
        else quality.concept_count(pieces)
    )
    if board_mode(req):
        count = BOARD_CANDIDATES
    interp: dict[str, Any] = {}
    with _db() as conn:
        if req.engine == "v2":
            interp = _interpretation_context(conn, req)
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
        feedback = _feedback(conn, business, req.taste_of) if req.engine == "v2" else ""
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
    # Pipeline v2: one interpretation method per concept (ADR 0033), rotating through the
    # methods the Interpretation setting allows.
    interps = (
        adm.assign(count, adm.for_request(req.art_direction, req.mode, req.output_type))
        if req.engine == "v2"
        else []
    )
    # Creative interpretation (ADR 0039): one lens per candidate, so the batch covers
    # fundamentally different ways of communicating; a brand's favoured lenses come up
    # more often. The rotation starts somewhere different for every batch.
    lenses = (
        ip.assign_lenses(
            count,
            offset=sum(req.idempotency_key.encode()) % len(ip.LENSES),
            weights=interp.get("lens_weights"),
        )
        if req.engine == "v2"
        else []
    )
    assignments = []
    for i, s in enumerate(picked):
        a = {"strategy": s.name, "angle": angles[i] if i < len(angles) else ""}
        if s not in cs.BUILTIN:
            a["method"] = f"{s.label}: {s.method}"
        if interps:
            a["interpretation"] = interps[i]
        if lenses:
            a["lens"] = lenses[i]
        assignments.append(a)
    summary = [
        f"{x['title']} — {x['fingerprint'].get('concept', '')}; subject: "
        f"{x['fingerprint'].get('subject', '')}; composition: "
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
        "taste": "\n\n".join(x for x in (taste_note, interp.get("preferences", "")) if x),
        "explore_from": explore,
        "feedback": feedback,
        "interpretation": {k: v for k, v in interp.items() if k != "preferences"},
    }


def _feedback(conn: Any, business: UUID, taste_of: dict[str, str]) -> str:
    """What the person's quick feedback says to change (ADR 0033), for every concept."""
    from idea_factory.knowledge import taste

    if not taste_of:
        return ""
    return taste.feedback_text(
        taste.feedback_guidance(
            conn,
            business,
            actor=taste_of.get("actor"),
            direction_id=UUID(taste_of["direction_id"]) if taste_of.get("direction_id") else None,
            project_id=UUID(taste_of["project_id"]) if taste_of.get("project_id") else None,
        )
    )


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
    if taste_of.get("direction_id"):
        di = UUID(taste_of["direction_id"])
        profiles.append(
            ("Feedback on this creative direction", taste.profile(conn, business, direction_id=di))
        )
    note = taste.taste_text(profiles, explore, count)
    return (note, explore) if note else ("", None)


_EXPLORE = re.compile(r" Concepts ref \d+ to \d+ are exploration: [^.]*\.")


def chunk_taste(note: str, explore: int | None, start: int, n: int) -> str:
    """The taste note for one call writing concepts start..start+n-1 (refs 0..n-1 in that
    call): the batch's exploration range translated into the call's own refs."""
    if not note or explore is None:
        return note
    line = ""
    if explore < start + n:
        lo, hi = max(explore, start) - start, n - 1
        line = (
            f" Concepts ref {lo} to {hi} are exploration: ignore these preferences on "
            "purpose and try directions they have not seen."
        )
    return _EXPLORE.sub(line, note, count=1)


# Knowledge and study (pipeline v2) -----------------------------------------------------------


@DBOS.step()
def knowledge_step(req_fields: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """The knowledge catalogue a study sees: pinned entries, the most relevant ones, and
    a few of every kind; plus every key the later stages may cite."""
    from idea_factory.generation.art import ArtRequest

    req = ArtRequest(**req_fields)
    business = UUID(req.business_id)
    with _db() as conn:
        ak.ensure_seed(conn, business)
        entries = ak.load(conn, business)
    keys = {e.key for e in entries}
    pin = [k for k in (req.art_knowledge or {}).get("pin", []) if k in keys]
    avoid = [k for k in (req.art_knowledge or {}).get("avoid", []) if k in keys and k not in pin]
    text = " ".join(
        [req.extra_direction, req.mode.replace("_", " "), req.output_type, " ".join(req.areas),
         plan.get("niche", "").replace("_", " "), " ".join(plan.get("niche_labels") or []),
         plan.get("mode_direction", "")]
    )  # fmt: skip
    ranked = ak.rank(entries, text, pinned=pin, avoided=avoid)
    return {
        "catalog": ak.catalog(ranked),
        "known": sorted(keys - set(avoid)),
        "pinned": pin,
        "avoided": avoid,
    }


@DBOS.step()
def knowledge_text_step(business_id: str, keys: list[str], kind: str = "digest") -> str:
    """The reasoning ("digest") or what to look for in an image ("signals") of a few
    entries, read fresh so people's edits apply."""
    if not keys:
        return ""
    with _db() as conn:
        entries = {e.key: e for e in ak.load(conn, UUID(business_id))}
    return ak.digest(entries, keys) if kind == "digest" else ak.signals(entries, keys)


@DBOS.step()
def study_step(
    req_fields: dict[str, Any],
    structured: Any,
    known: list[str],
    pinned: list[str],
    batch_key: str,
) -> dict[str, Any] | None:
    """Validate and store the creative study; record the knowledge it chose; keep any
    entry the model proposed as a proposal for a person."""
    from idea_factory.generation.art import ArtRequest

    req = ArtRequest(**req_fields)
    parsed = st.parse(structured, set(known), pinned)
    if parsed is None:
        return None
    business = UUID(req.business_id)
    run_id = UUID(req.run_id) if req.run_id else None
    with _db() as conn:
        ak.save_study(
            conn, business, run_id=run_id, batch_key=batch_key,
            understanding=parsed["understanding"],
            research={k: parsed[k] for k in ("influences", "directions", "pitfalls",
                                              "proposed_knowledge")},
            version=st.STUDY_VERSION,
        )  # fmt: skip
        ak.record_uses(
            conn,
            business,
            [{"key": i["key"], "stage": "study", "batch_key": batch_key, "run_id": run_id,
              "note": i["why"]} for i in parsed["influences"]],
        )  # fmt: skip
        parsed["proposed_keys"] = ak.propose(
            conn, business, parsed["proposed_knowledge"], STUDY_WORKFLOW
        )
    return parsed


def _clean_concept_knowledge(c: dict[str, Any], known: set[str]) -> None:
    c["influences"] = ak.valid_keys(c.get("influences") or [], known, 5)
    c["rule_breaks"] = [r for r in c.get("rule_breaks") or [] if r.get("key") in known][:2]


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
    known = set(plan.get("known") or [])
    if known:
        for c in concepts:
            _clean_concept_knowledge(c, known)
    reviews = cc.parse_critique(critique, {c["ref"] for c in concepts})
    business = UUID(req.business_id)
    collection = req.output_type == "collections" or quality.brand_locked
    # The low-effort guard's penalties and the candidates that failed the art director's
    # gate (ADR 0038); empty for v1.
    guard = {int(k): float(v) for k, v in (batch.get("guard") or {}).items()}
    failing = {
        c["ref"]
        for c in concepts
        if not cc.passes(reviews.get(c["ref"]), c["ref"] in set(batch.get("low_effort") or []))
    } if batch.get("guard") is not None else set()  # fmt: skip
    with _db() as conn:
        cmp = comparer_for(conn, req.environment)
        chosen = cc.select(
            concepts,
            reviews,
            BOARD_SHOWN if board_mode(req) else req.count + spares(req),
            similarity=cmp.repeats,
            library=[] if quality.brand_locked else plan["library"],
            collection=collection,
            explore_from=plan.get("explore_from"),
            reserve_within=req.count,
            penalties=guard,
            failing=failing,
        )
        scores = {
            c["ref"]: round(
                cc.quality(
                    reviews.get(c["ref"]),
                    bool((c.get("slogan") or {}).get("text")),
                    str(c.get("interpretation") or ""),
                )
                - guard.get(c["ref"], 0.0),
                3,
            )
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
            version=(
                cc.CONCEPT_VERSION_V5
                if batch.get("guard") is not None
                else cc.CONCEPT_VERSION_V4
                if known
                else cc.CONCEPT_VERSION
            ),
        )
        if known:
            uses = []
            for c in concepts:
                uses += [
                    {
                        "key": k,
                        "stage": "concept",
                        "batch_key": batch_key,
                        "concept_id": ids[c["ref"]],
                        "run_id": UUID(req.run_id) if req.run_id else None,
                    }
                    for k in c["influences"]
                ]
                uses += [
                    {
                        "key": r["key"],
                        "stage": "concept",
                        "batch_key": batch_key,
                        "concept_id": ids[c["ref"]],
                        "note": f"broken on purpose: {r['why']}",
                        "run_id": UUID(req.run_id) if req.run_id else None,
                    }
                    for r in c["rule_breaks"]
                ]
            ak.record_uses(conn, business, uses)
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
    # The whole batch in the order a board shows it (ADR 0039): the selection first, then
    # the candidates that passed by score, then the rest.
    picked = [c["ref"] for c in chosen]
    rest = sorted(
        (c for c in concepts if c["ref"] not in picked),
        key=lambda c: (c["ref"] in failing, -scores.get(c["ref"], 0.0), c["ref"]),
    )
    ranked_ids = [ids[r] for r in picked] + [ids[c["ref"]] for c in rest]
    for c in chosen:
        c["concept_id"] = ids[c["ref"]]
        t = tp.choose(
            req.mode,
            req.output_type,
            typography_led=c["typography_role"] in ("headline", "primary"),
        )
        c["template"] = t.key
    return {
        "selected": chosen,
        "reviews": {str(k): v for k, v in reviews.items()},
        "ranked_ids": ranked_ids,
    }


BOARD_SHOWN = 6


def _interpretation_checks(
    concepts: list[dict[str, Any]],
    guard: dict[int, dict[str, Any]],
    ad: Any,
    only: set[int] | None = None,
) -> None:
    """Surface variants and obvious props (ADR 0039) lower a candidate's score; they add
    to the low-effort guard's penalty without making the candidate unselectable."""
    wanted = getattr(getattr(ad, "controls", None), "gym_imagery", None) == "prominent"
    for ref, found in ip.checks(concepts, props_wanted=wanted).items():
        if only is not None and ref not in only:
            continue
        g = guard.setdefault(ref, {"flag": False, "penalty": 0.0, "why": ""})
        g["penalty"] = float(g.get("penalty", 0.0)) + float(found["penalty"])


@DBOS.step()
def board_step(
    req_fields: dict[str, Any],
    ranked_ids: list[str],
    study: dict[str, Any],
    plan: dict[str, Any],
) -> str:
    """Create the run's concept board and place the batch on it (ADR 0039)."""
    from idea_factory.generation.art import ArtRequest
    from idea_factory.knowledge import interpretation_store as ist

    req = ArtRequest(**req_fields)
    business = UUID(req.business_id)
    with _db() as conn:
        run = UUID(req.run_id) if req.run_id else None
        existing = ist.board_for_run(conn, run) if run else None
        if existing is not None:
            return str(existing)
        row = (
            conn.execute(
                "SELECT config, requested_by, project_id FROM generation_run WHERE id = %s",
                (run,),
            ).fetchone()
            if run
            else None
        )
        config = dict(row[0]) if row else {}
        taste_of = req.taste_of or {}
        brand = taste_of.get("brand_id") or req.brand_id or config.get("brand_id")
        interp = plan.get("interpretation") or {}
        title = (req.extra_direction.strip().splitlines() or ["Concepts"])[0][:120]
        board = ist.create_board(
            conn,
            business,
            run_id=run,
            brand_id=UUID(brand) if brand else None,
            project_id=row[2] if row and row[2] else None,
            direction_id=UUID(config["direction_id"]) if config.get("direction_id") else None,
            title=title,
            request={k: v for k, v in req_fields.items() if k != "idempotency_key"},
            config=config,
            study={
                **study,
                "audience": interp.get("audience", ""),
                "profile": interp.get("profile_name", ""),
                "brand_profile": interp.get("brand_profile", False),
                "preferences": interp.get("preference_count", 0),
            },
            by=row[1] if row else "factory",
        )
        ist.place(conn, board, ranked_ids, origin={"kind": "run"})
    return str(board)


@DBOS.step()
def chosen_step(req_fields: dict[str, Any]) -> dict[str, Any]:
    """The concepts a person chose on a board, ready for art direction (ADR 0039)."""
    from idea_factory.generation.art import ArtRequest
    from idea_factory.knowledge import interpretation_store as ist

    req = ArtRequest(**req_fields)
    ids = [UUID(x) for x in chosen_ids(req)]
    with _db() as conn:
        # A concept another draw already linked to its artwork is not drawn twice.
        found = [
            c for c in ist.concepts_by_id(conn, UUID(req.business_id), ids)
            if not c.pop("artwork_id", None)
        ]  # fmt: skip
    selected: list[dict[str, Any]] = []
    reviews: dict[str, Any] = {}
    for i, c in enumerate(found):
        review = c.pop("stored_review", None)
        score = c.pop("stored_score", None)
        c.pop("board_id", None)
        c["ref"] = i
        c["selection"] = {"quality": score or 0.0, "chosen_by_person": True}
        c["template"] = tp.choose(
            req.mode,
            req.output_type,
            typography_led=c.get("typography_role") in ("headline", "primary"),
        ).key
        if review:
            reviews[str(i)] = {**review, "ref": i}
        selected.append(c)
    return {"selected": selected, "reviews": reviews}


def _subject_fails(
    c: dict[str, Any], review: dict[str, Any] | None, guard: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Why a selected candidate needs a new subject (ADR 0038): the art director asked
    for one, the low-effort guard caught an ordinary object, or the image would not pass
    the visual desirability test."""
    out: list[dict[str, Any]] = []
    if guard and guard.get("flag"):
        out.append({"criterion": "subject_strength", "verdict": "fail", "note": guard["why"]})
    if review and review.get("verdict") == "replace_subject":
        out.append({
            "criterion": "subject_strength", "verdict": "fail",
            "note": review.get("improvement") or "replace the subject; keep the emotion",
        })  # fmt: skip
    des = amb.desirability_score((review or {}).get("desirability"))
    if des is not None and des < amb.DESIRABILITY_PASS:
        out.append({
            "criterion": "desirability", "verdict": "fail",
            "note": f"visual desirability {round(des * 100)}% "
            f"(pass {round(amb.DESIRABILITY_PASS * 100)}%)",
        })  # fmt: skip
    return out


@DBOS.step()
def revise_step(
    req_fields: dict[str, Any],
    selected: list[dict[str, Any]],
    fails: dict[str, list[dict[str, Any]]],
    structured: Any,
    known: list[str],
) -> list[dict[str, Any]]:
    """Put the rewritten concepts in place of the ones the art director sent back, and keep
    the rewrite (with what failed and the original) on the stored concept (ADR 0033). A
    concept the rewrite did not return stays as it was."""
    from idea_factory.generation.art import ArtRequest
    from idea_factory.knowledge import creative_store as store

    req = ArtRequest(**req_fields)
    revised = cc.parse_revisions(structured, {int(k) for k in fails})
    if not revised:
        return selected
    ks = set(known)
    out: list[dict[str, Any]] = []
    with _db() as conn:
        for c in selected:
            new = revised.get(c["ref"])
            if new is None:
                out.append(c)
                continue
            if ks:
                _clean_concept_knowledge(new, ks)
            new["interpretation"] = new.get("interpretation") or c.get("interpretation", "")
            new["revision"] = {
                "failed": [f["criterion"] for f in fails[str(c["ref"])]],
                "notes": [f.get("note", "") for f in fails[str(c["ref"])]][:4],
                "from_title": c["title"],
                "from_idea": c["core_idea"],
                "version": (
                    cc.REVISION_VERSION_V3 if new.get("hero_subject") else cc.REVISION_VERSION
                ),
            }
            t = tp.choose(
                req.mode,
                req.output_type,
                typography_led=new["typography_role"] in ("headline", "primary"),
            )
            merged = {
                **new,
                "ref": c["ref"],
                "concept_id": c["concept_id"],
                "selection": c["selection"],
                "template": t.key,
            }
            store.revise_concept(
                conn,
                UUID(c["concept_id"]),
                {k: v for k, v in merged.items() if k not in ("selection", "concept_id")},
            )
            out.append(merged)
    return out


# Art direction ----------------------------------------------------------------------------


def _template(key: str) -> tp.Template:
    tid = key.split("@", 1)[0]
    return tp.TEMPLATES.get(tid, tp.TEMPLATES["standalone_art"])


def directed_schema(n: int, *, decisions: bool = False) -> dict[str, Any]:
    from idea_factory.generation.art import INTERNAL_FIELDS, ArtBrief

    item = ArtBrief.model_json_schema()
    defs = item.pop("$defs", {})
    for k in INTERNAL_FIELDS:
        if k != "concept_ref":
            item["properties"].pop(k, None)
    if not decisions:
        item["properties"].pop("decisions", None)
    req = set(item.get("required", []))
    req |= {
        "concept_ref", "strategy", "audience", "message", "emotional_objective",
        "visual_hierarchy", "medium", "background", "typography",
    }  # fmt: skip
    if decisions:
        req.add("decisions")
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
    req_fields: dict[str, Any],
    selected: list[dict[str, Any]],
    structured: Any,
    known: list[str] | None = None,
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
        if known is not None:
            ks = set(known)
            final["engine"] = "v2"
            final["prompt_version"] = (
                f"{ENGINE_VERSION_V2_OVERHAUL}/{cc.DIRECTION_VERSION_V3}/{c['template']}"
            )
            # The settings it was made with, the concept's interpretation, and (when the
            # person set any) the fixed art-direction rule of the render (ADR 0033).
            ad = adm.for_request(req.art_direction, req.mode, req.output_type)
            final["art_direction"] = ad.model_dump(mode="json")
            final["interpretation"] = c.get("interpretation", "")
            final["look"] = (
                adm.render_rules(ad, str(c.get("interpretation") or ""))
                if req.art_direction
                else amb.render_words(adm.ambition_of(ad), adm.dials_of(ad))
            )
            final["decisions"] = [
                {**d, "knowledge": ak.valid_keys(d.get("knowledge") or [], ks, 3)}
                for d in (b.get("decisions") or [])
            ] or None
        # The same rights rules as one-call briefs: original-only modes stay original, fan
        # art is declared as fan art.
        _ok, bad = parse_briefs({"briefs": [final]}, req.mode, bool(req.universe_id))
        if bad:
            rejected.append({"concept_ref": c["ref"], "error": bad[0]["error"]})
            continue
        briefs.append(final)
    if known is not None:
        batch_key = f"{req.idempotency_key}/concepts"
        uses = [
            {"key": k, "stage": "direction", "batch_key": batch_key,
             "concept_id": UUID(b["concept_id"]), "note": d["purpose"],
             "run_id": UUID(req.run_id) if req.run_id else None}
            for b in briefs for d in (b.get("decisions") or []) for k in d["knowledge"]
        ]  # fmt: skip
        if uses:
            with _db() as conn:
                ak.record_uses(conn, UUID(req.business_id), uses)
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


def _draw_chosen(
    req: ArtRequest, req_fields: dict[str, Any], quality: qm.QualityMode
) -> dict[str, Any]:
    """Art direction for concepts the person chose on a board: no new concepts are written
    and nothing they chose is rewritten (ADR 0039)."""
    out: dict[str, Any] = {"status": "ok", "briefs": [], "rejected": [], "calls": 0}
    got = chosen_step(req_fields)
    selected = got["selected"]
    if not selected:
        out["status"] = "concepts_unusable"
        return out
    reviews = {int(k): v for k, v in got["reviews"].items()}
    settings = adm.settings_text(adm.for_request(req.art_direction, req.mode, req.output_type))
    templates = {c["ref"]: _template(c["template"]) for c in selected}
    out["concepts"] = {
        "written": 0,
        "chosen": [c["title"] for c in selected],
        "selected": [
            {"title": c["title"], "strategy": c.get("strategy", ""), "angle": c.get("angle", ""),
             "quality": c["selection"]["quality"], "lens": c.get("lens", ""),
             "interpretation": c.get("interpretation", ""), "chosen_by_person": True}
            for c in selected
        ],
    }  # fmt: skip
    direction = _call(
        req,
        DIRECTION_WORKFLOW,
        "direction",
        cc.direction_prompt(
            selected,
            reviews,
            templates,
            mode_label=quality.label,
            brief=req.extra_direction,
            aspect=(req.run_ctx or {}).get("aspect", "auto"),
            decisions=True,
            art_direction=settings,
        ),
        cc.DIRECTOR_SYSTEM,
        directed_schema(len(selected), decisions=True),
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
        [],
    )
    out["briefs"] = parsed["briefs"]
    out["rejected"] += parsed["rejected"]
    return out


def concept_stage(req: ArtRequest, req_fields: dict[str, Any], mode_name: str) -> dict[str, Any]:
    """(Study ->) concepts -> (alternatives) -> critique -> selection -> art direction.

    Pipeline v2 (req.engine == "v2") starts with the creative study and builds every later
    stage on it and on the knowledge base. Returns {"status", "briefs", "rejected", "calls",
    "concepts"}; status "ok" or why it stopped (a deferred or stopped call stops the run
    like any other call)."""
    from idea_factory.generation.runs import OUTPUT_LABELS

    v2 = req.engine == "v2"
    quality = qm.get(mode_name)
    if chosen_ids(req):
        return _draw_chosen(req, req_fields, quality)
    plan = plan_step(req_fields, mode_name)
    out: dict[str, Any] = {"status": "ok", "briefs": [], "rejected": [], "calls": 0}
    batch_key = f"{req.idempotency_key}/concepts"
    study: dict[str, Any] | None = None
    study_text = ""
    known: list[str] | None = None
    # The person's art direction settings (ADR 0033), read by every stage of v2.
    settings = (
        adm.settings_text(
            adm.for_request(req.art_direction, req.mode, req.output_type),
            feedback=plan.get("feedback", ""),
        )
        if v2
        else ""
    )
    if v2:
        kn = knowledge_step(req_fields, plan)
        known = kn["known"]
        plan = {**plan, "known": known}
        brief = _brief_text(req, plan)
        call = _call(
            req,
            STUDY_WORKFLOW,
            "study",
            st.prompt(
                brief=brief,
                catalog=kn["catalog"],
                pinned=kn["pinned"],
                avoided=kn["avoided"],
                taste=plan["taste"],
                count=plan["count"],
                art_direction=settings,
                psychology=(plan.get("interpretation") or {}).get("psychology", ""),
            ),
            st.STUDY_SYSTEM,
            st.schema(),
        )
        out["calls"] += 1
        if call.get("status") not in ("succeeded", "failed"):
            out["status"] = f"study_{call.get('status')}"
            return out
        if call.get("status") == "succeeded":
            study = study_step(
                req_fields, call["result"].get("structured_output"), known, kn["pinned"],
                batch_key,
            )  # fmt: skip
        if study is None:
            # The concepts still get the knowledge catalogue; the run says it went without.
            out["rejected"].append({"stage": "study", "error": "no usable study"})
        else:
            study_text = st.as_text(study)
            out["study"] = {
                "intent": study["understanding"]["intent"],
                "influences": [i["key"] for i in study["influences"]],
                "directions": [d["name"] for d in study["directions"]],
                "proposed_knowledge": study.get("proposed_keys", []),
                "experiences": [e["name"] for e in study.get("experiences") or []],
            }
    knowledge = knowledge_text_step(req.business_id, st.used_keys(study), "digest") if study else ""
    # The creative overhaul (ADR 0038, pipeline v2): the ambition, the development process
    # and standards every concept call carries, and the low-effort exemption for marks.
    ad = adm.for_request(req.art_direction, req.mode, req.output_type) if v2 else None
    ambition = adm.ambition_of(ad) if ad is not None else ""
    minimal_ok = (
        amb.minimal_allowed(ambition, req.output_type, ad.placement) if ad is not None else True
    )
    development = amb.concept_rules(ambition, req.output_type, ad.placement) if ad else ""
    if ad is not None:
        # Creative interpretation (ADR 0039): human experience first, the lens, the
        # subject study, subtlety, genuinely different candidates, and the board fields.
        development += "\n\n" + ip.concept_text(
            (plan.get("interpretation") or {}).get("profile_text", "")
        )
    prompt_args: dict[str, Any] = {
        "output_label": OUTPUT_LABELS.get(req.output_type, "Artwork"),
        "mode_direction": plan["mode_direction"],
        "direction": req.extra_direction,
        "niche_labels": plan["niche_labels"],
        "library_summary": [] if quality.brand_locked else plan["library_summary"],
        "taste": plan["taste"],
        "brand_locked": quality.brand_locked,
        "original_only": req.mode in ("original_anime", "character_design")
        or bool(req.universe_id),
        "fan_art": req.mode == "fan_art",
        "study": study_text,
        "study_directions": st.direction_lines(study) if study else None,
        "knowledge": knowledge or (kn["catalog"] if v2 else ""),
        "art_direction": settings,
        "development": development,
    }
    # The candidates: one call for v1; for v2, CANDIDATE_CHUNK at a time, each call told
    # what the earlier ones wrote so the candidates compete instead of repeating.
    chunk = qm.CANDIDATE_CHUNK if v2 else plan["count"]
    concepts: list[dict[str, Any]] = []
    niche_map: list[str] = []
    proposed: list[dict[str, Any]] = []
    for start in range(0, plan["count"], chunk):
        part = plan["assignments"][start : start + chunk]
        prompt = cc.concept_prompt(
            count=len(part),
            assignments=part,
            write_niche_map=plan["write_niche_map"] and start == 0,
            written=[
                f"{c['title']}: {c.get('hero_subject') or c['fingerprint']['subject']}"
                for c in concepts
            ],
            **{
                **prompt_args,
                "taste": chunk_taste(plan["taste"], plan.get("explore_from"), start, len(part)),
            },
        )
        key = "concepts" if start == 0 else f"concepts-{start}"
        call = _call(req, CONCEPT_WORKFLOW, key, prompt, cc.CONCEPT_SYSTEM, cc.concept_schema())
        out["calls"] += 1
        if call.get("status") != "succeeded":
            if start and call.get("status") == "failed" and concepts:
                out["rejected"].append({"stage": "concepts", "error": f"{key} call failed"})
                continue
            out["status"] = f"concepts_{call.get('status')}"
            return out
        batch, errors = cc.parse_concepts(
            call["result"].get("structured_output"), start_ref=len(concepts)
        )
        out["rejected"] += [{"stage": "concepts", "error": e} for e in errors]
        if batch is None:
            if concepts:
                continue
            out["status"] = "concepts_unusable"
            return out
        got = [c.model_dump() for c in batch.concepts]
        if v2:
            # A concept that does not name its interpretation keeps the one it was assigned.
            for i, c in enumerate(got):
                if not c.get("interpretation") and i < len(part):
                    c["interpretation"] = part[i].get("interpretation", "")
        concepts += got
        niche_map = niche_map or batch.niche_map
        proposed += [p.model_dump() for p in batch.proposed_strategies]
    if quality.alternatives and len(concepts) >= 2:
        k = max(2, min(12, len(concepts) // 2))
        names = [s.name for s in cs.assign(k, offset=len(concepts) + 3)]
        brief_alt = (
            _brief_text(req, plan)
            + (f"\n{study_text}" if study_text else "")
            + (f"\n{settings}" if settings else "")
            + (f"\n{development}" if development else "")
        )
        alt = _call(
            req,
            CONCEPT_WORKFLOW,
            "alternatives",
            cc.alternatives_prompt(concepts, k, len(concepts), names, brief_alt),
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
    critique_brief = req.extra_direction or plan["mode_direction"]
    collection = req.output_type == "collections" or quality.brand_locked
    library_summary = [] if quality.brand_locked else plan["library_summary"]

    def critique(items: list[dict[str, Any]], key: str) -> tuple[str, Any]:
        """One critique call; v2 judges only what would be seen (ADR 0038)."""
        crit = _call(
            req,
            CRITIQUE_WORKFLOW,
            key,
            cc.critique_prompt(
                items,
                critique_brief,
                library_summary,
                collection,
                study=study_text,
                panel=v2,
                art_direction=settings,
                visible_only=v2,
                minimal_ok=minimal_ok,
            ),
            cc.CRITIC_SYSTEM,
            cc.critique_schema(),
        )
        out["calls"] += 1
        return crit.get("status", ""), (
            crit["result"].get("structured_output") if crit.get("status") == "succeeded" else None
        )

    reviews_raw: list[Any] = []
    for start in range(0, len(concepts), chunk):
        status, structured = critique(
            concepts[start : start + chunk], "critique" if start == 0 else f"critique-{start}"
        )
        if status not in ("succeeded", "failed"):
            out["status"] = f"critique_{status}"
            return out
        if isinstance(structured, dict):
            reviews_raw += list(structured.get("reviews") or [])
    # The low-effort guard (ADR 0038): an ordinary object as the whole idea.
    guard: dict[int, dict[str, Any]] = {}
    if v2 and ad is not None:
        for c in concepts:
            g = amb.low_effort(
                c, ambition=ambition, output_type=req.output_type, placement=ad.placement
            )
            if g["flag"]:
                guard[c["ref"]] = g
                c["low_effort"] = {"objects": g["objects"], "why": g["why"]}
            generic = amb.generic_slogan(str((c.get("slogan") or {}).get("text") or ""))
            if generic:
                # A generic motivational line costs a point, it does not make the idea
                # low effort on its own.
                c["generic_slogan"] = generic
                if c["ref"] not in guard:
                    guard[c["ref"]] = {"flag": False, "penalty": 1.0, "why": ""}
    if v2 and ad is not None:
        _interpretation_checks(concepts, guard, ad)
    reviews_now = cc.parse_critique({"reviews": reviews_raw}, {c["ref"] for c in concepts})

    def flagged(ref: int) -> bool:
        return bool(guard.get(ref, {}).get("flag"))

    passing = [c for c in concepts if cc.passes(reviews_now.get(c["ref"]), flagged(c["ref"]))]
    need = req.count + spares(req)
    if v2 and len(passing) < need:
        # Too few candidates survived the art director: write fresh ones from scratch with
        # what made the rejected ones weak, and judge them the same way (one round).
        failed = [(c, reviews_now.get(c["ref"])) for c in concepts if c not in passing]
        fresh_n = min(qm.CANDIDATE_CHUNK, max(4, 2 * (need - len(passing))))
        offset = len(concepts)
        assign = [
            {"strategy": s.name, **({"interpretation": m} if m else {}), "lens": lens}
            for s, m, lens in zip(
                cs.assign(fresh_n, offset=offset),
                adm.assign(fresh_n, ad, offset) if ad is not None else [""] * fresh_n,
                ip.assign_lenses(fresh_n, offset=offset + 3),
                strict=True,
            )
        ]
        red = _call(
            req,
            CONCEPT_WORKFLOW,
            "redevelop",
            cc.redevelop_prompt(
                failed,
                count=fresh_n,
                start_ref=offset,
                brief=_brief_text(req, plan) + (f"\n{study_text}" if study_text else ""),
                art_direction=settings,
                development=development,
                assignments=assign,
                taste=plan["taste"],
            ),
            cc.CONCEPT_SYSTEM,
            cc.concept_schema(),
        )
        out["calls"] += 1
        if red.get("status") not in ("succeeded", "failed"):
            out["status"] = f"redevelop_{red.get('status')}"
            return out
        fresh: list[dict[str, Any]] = []
        if red.get("status") == "succeeded":
            more, _ = cc.parse_concepts(red["result"].get("structured_output"), start_ref=offset)
            if more is not None:
                fresh = [c.model_dump() for c in more.concepts]
        for i, c in enumerate(fresh):
            c["redeveloped"] = True
            if not c.get("interpretation") and i < len(assign):
                c["interpretation"] = assign[i].get("interpretation", "")
            g = amb.low_effort(
                c, ambition=ambition, output_type=req.output_type, placement=ad.placement
            ) if ad is not None else {"flag": False}  # fmt: skip
            if g["flag"]:
                guard[c["ref"]] = g
                c["low_effort"] = {"objects": g["objects"], "why": g["why"]}
        if fresh and ad is not None:
            _interpretation_checks([*concepts, *fresh], guard, ad, only={c["ref"] for c in fresh})
        if fresh:
            status, structured = critique(fresh, "critique-redevelop")
            if status not in ("succeeded", "failed"):
                out["status"] = f"critique_{status}"
                return out
            if isinstance(structured, dict):
                reviews_raw += list(structured.get("reviews") or [])
            concepts += fresh
        out["redeveloped"] = len(fresh)
    structured = {"reviews": reviews_raw} if reviews_raw else None
    batch_dump = {
        "concepts": concepts,
        "niche_map": niche_map,
        "proposed_strategies": proposed,
        "guard": {str(k): v["penalty"] for k, v in guard.items()},
        "low_effort": [k for k, v in guard.items() if v.get("flag")],
    }
    sel = select_step(req_fields, mode_name, plan, batch_dump, structured, batch_key)
    selected = sel["selected"]
    reviews = {int(k): v for k, v in sel["reviews"].items()}
    if board_mode(req):
        # The person chooses (ADR 0039): the strongest six go on the board with the
        # critic's notes; nothing is rewritten or drawn until they decide.
        board = board_step(req_fields, sel["ranked_ids"], out.get("study") or {}, plan)
        out["status"] = "board"
        out["board_id"] = board
        out["concepts"] = {
            "written": len(concepts),
            "board_id": board,
            "shown": [c["title"] for c in selected],
            "niche": plan["niche"],
        }
        return out
    if v2:
        # The art director's review sent some concepts back: rewrite them before any image
        # is made (ADR 0033). Only the pieces that will be rendered are worth a call of
        # their own; a spare joins a call that is made anyway, so a spare that replaces a
        # failed render is not drawn as it stood. Since ADR 0038 a candidate whose subject
        # is weak (replace_subject, the low-effort guard, a failed desirability test) is
        # rewritten with a new subject, never polished.
        def sent_back(cs_: list[dict[str, Any]]) -> list[Any]:
            todo = []
            for c in cs_:
                r = reviews.get(c["ref"])
                fails = adm.needs_revision(r, str(c.get("interpretation") or ""))
                extra = _subject_fails(c, r, guard.get(c["ref"]))
                fails = fails + [f for f in extra if f["criterion"] not in
                                 {x.get("criterion") for x in fails}]  # fmt: skip
                if fails:
                    todo.append((c, r, fails))
            return todo

        todo = sent_back(selected[: req.count])
        spare_todo = sent_back(selected[req.count :])
        # A spare whose subject failed is never drawn as it stood: it is rewritten here,
        # or dropped below when no rewrite comes back (ADR 0038).
        weak_spares = {
            c["ref"] for c, r, _f in spare_todo if _subject_fails(c, r, guard.get(c["ref"]))
        }
        if todo or weak_spares:
            todo += spare_todo
            rev = _call(
                req,
                cc.REVISION_WORKFLOW,
                "revision",
                cc.revision_prompt(
                    todo,
                    brief=_brief_text(req, plan) + (f"\n{study_text}" if study_text else ""),
                    art_direction=settings,
                    taste=plan["taste"],
                    development=development,
                ),
                cc.CONCEPT_SYSTEM,
                cc.concept_schema(),
            )
            out["calls"] += 1
            if rev.get("status") not in ("succeeded", "failed"):
                out["status"] = f"revision_{rev.get('status')}"
                return out
            if rev.get("status") == "succeeded":
                selected = revise_step(
                    req_fields,
                    selected,
                    {str(c["ref"]): fails for c, _r, fails in todo},
                    rev["result"].get("structured_output"),
                    known or [],
                )
            else:
                out["rejected"].append({"stage": "revision", "error": "revision call failed"})
        if weak_spares:
            selected = [
                c
                for i, c in enumerate(selected)
                if i < req.count or c["ref"] not in weak_spares or c.get("revision")
            ]
    out["concepts"] = {
        "written": len(concepts),
        "selected": [
            {"title": c["title"], "strategy": c["strategy"], "angle": c.get("angle", ""),
             "quality": c["selection"]["quality"],
             **({"direction": c.get("direction", ""), "influences": c.get("influences", []),
                 "interpretation": c.get("interpretation", ""),
                 "revised": bool(c.get("revision"))}
                if v2 else {})}
            for c in selected
        ],
        "niche": plan["niche"],
    }  # fmt: skip
    templates = {c["ref"]: _template(c["template"]) for c in selected}
    aspect = (req.run_ctx or {}).get("aspect", "auto")
    per_concept: dict[int, str] = {}
    if v2:
        for c in selected:
            per_concept[c["ref"]] = knowledge_text_step(
                req.business_id, [*c.get("influences", []),
                                  *[r["key"] for r in c.get("rule_breaks", [])]], "digest"
            )  # fmt: skip
    direction = _call(
        req,
        DIRECTION_WORKFLOW,
        "direction",
        cc.direction_prompt(
            selected,
            reviews,
            templates,
            mode_label=quality.label,
            brief=(req.extra_direction or plan["mode_direction"])
            + (f"\n\n{study_text}" if study_text else ""),
            aspect=aspect,
            knowledge=per_concept or None,
            decisions=v2,
            art_direction=settings,
        ),
        cc.DIRECTOR_SYSTEM,
        directed_schema(len(selected), decisions=v2),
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
        known,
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
        # Knowledge the concept and its art direction used now belongs to the artwork.
        ak.link_artwork(conn, UUID(concept_id), UUID(art_id))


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


def _brand_text(conn: psycopg.Connection, brand_id: str | None) -> str:
    if not brand_id:
        return ""
    b = conn.execute(
        "SELECT b.name, c.concept FROM brand b LEFT JOIN LATERAL (SELECT concept FROM "
        "brand_concept WHERE brand_id = b.id ORDER BY version DESC LIMIT 1) c ON true "
        "WHERE b.id = %s",
        (UUID(brand_id),),
    ).fetchone()
    if not (b and b[1]):
        return ""
    c = b[1]
    return (
        f"{b[0]}: {c.get('positioning', '')} Typography: {c.get('typography', '')}. "
        f"Visual direction: {c.get('visual_direction', '')}."
    )


def _critique_context(
    conn: psycopg.Connection, business: UUID, art_id: UUID, brief: dict[str, Any]
) -> dict[str, Any]:
    """What a v2 critique checks the image against: what the person wanted (the study),
    and what to look for from the knowledge the piece was built on, the pitfalls its study
    named and the familiar AI-image habits."""
    ak.ensure_seed(conn, business)
    entries = {e.key: e for e in ak.load(conn, business)}
    ctx = ak.artwork_context(conn, art_id)
    concept, study = ctx["concept"], ctx["study"]
    piece: list[str] = list(concept.get("influences") or [])
    piece += [str(r.get("key", "")) for r in concept.get("rule_breaks") or []]
    for d in brief.get("decisions") or []:
        piece += d.get("knowledge") or []
    if study:
        piece += [p["key"] for p in study.get("pitfalls") or []]
    piece = [k for k in dict.fromkeys(piece) if k in entries][:12]
    keys = [k for k in dict.fromkeys([*piece, *ALWAYS_CHECK]) if k in entries]
    # The settings it was made with (ADR 0033): the critique says whether the image
    # follows them. Briefs from before the settings have none.
    settings = brief.get("art_direction")
    direction = (
        adm.critique_text(adm.parse(settings), str(brief.get("interpretation") or ""))
        if isinstance(settings, dict)
        else ""
    )
    # ADR 0038: score against the 100-point rubric, blind to the explanation.
    from idea_factory.generation.creative.settings import rubric_target

    ad = adm.parse(settings) if isinstance(settings, dict) else adm.ArtDirection()
    ambition = adm.ambition_of(ad)
    scoring = {
        "target": rb.target_for(ambition, rubric_target(conn)),
        "minimal_ok": amb.minimal_allowed(ambition, "", ad.placement),
        "ambition": ambition,
    }
    return {
        "scoring": scoring,
        "direction": direction,
        "study": st.as_text(study) if study else "",
        "knowledge": ak.signals(entries, keys, limit=len(keys)),
        "known": sorted(entries),
        "concept_id": ctx["concept_id"],
        "batch_key": ctx["batch_key"],
    }


@DBOS.step()
def brief_engine_step(art_id: str) -> str:
    """Which pipeline made an artwork's brief: v2 briefs say so, older ones are v1."""
    with _db() as conn:
        row = conn.execute(
            "SELECT brief->>'engine' FROM artwork WHERE id = %s", (UUID(art_id),)
        ).fetchone()
    return "v2" if row and row[0] == "v2" else "v1"


@DBOS.step()
def review_inputs_step(
    art_id: str, asset_root: str, brand_id: str | None, engine: str = "v1"
) -> dict[str, Any]:
    with _db() as conn:
        row = conn.execute(
            "SELECT a.storage_path, w.brief, w.business_id FROM artwork w "
            "JOIN asset a ON a.id = w.master_asset_id WHERE w.id = %s",
            (UUID(art_id),),
        ).fetchone()
        if row is None:
            return {"skip": True}
        brief = row[1] or {}
        brand = _brand_text(conn, brand_id)
        extra = (
            _critique_context(conn, UUID(str(row[2])), UUID(art_id), brief)
            if engine == "v2"
            else {}
        )
    return {
        "skip": False,
        "path": str(Path(asset_root) / row[0]),
        "brief": brief,
        # None = unknown (a brief from before structured typography), not "no text".
        "expected_text": _expected_text(brief),
        "brand": brand,
        **extra,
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
    business_id: str,
    art_id: str,
    review: dict[str, Any],
    operation_id: str | None,
    evaluator: str = dr.DIRECTOR_VERSION,
    uses: list[dict[str, Any]] | None = None,
) -> None:
    from idea_factory.knowledge import creative_store as store

    with _db() as conn:
        store.save_evaluation(
            conn, UUID(business_id), UUID(art_id), "visual_quality", review,
            review.get("overall"), evaluator, UUID(operation_id) if operation_id else None,
        )  # fmt: skip
        if uses:
            ak.record_uses(conn, UUID(business_id), uses)


def critic_of(req: ArtRequest) -> tuple[str, str | None]:
    """Who looks at finished art (v2): the configured critic, else the image backend. A
    model name is returned only for the Claude CLI (structured output, chosen model)."""
    from idea_factory.generation.creative.settings import CLAUDE_CRITIC

    backend = req.critic_backend or req.image_backend
    if backend != CLAUDE_CRITIC:
        return backend, None
    return backend, req.critic_model or req.reasoning_model


def review(
    req: ArtRequest, art_id: str, key: str, check: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Run the vision review of one artwork and store it. Returns the review (or status).

    v1: the ADR 0030 director (scores and an overall). v2: the observation-based critique
    (findings in words, no overall number), by the configured critic; `check` is the fix a
    revision was made for, so the critique also says whether it worked."""
    from idea_factory.generation.constraints import extract_json

    v2 = req.engine == "v2"
    vin = review_inputs_step(art_id, req.asset_root, req.brand_id, "v2" if v2 else "v1")
    if vin["skip"]:
        return {"status": "skipped"}
    backend, model = critic_of(req) if v2 else (req.image_backend, None)
    payload: dict[str, Any] = {"input_images": [vin["path"]], "workflow": REVIEW_WORKFLOW}
    if v2:
        payload["prompt"] = cr.prompt(
            vin["brief"],
            expected_text=vin["expected_text"],
            brand=vin["brand"],
            study=vin.get("study", ""),
            knowledge=vin.get("knowledge", ""),
            check=check,
            direction=vin.get("direction", ""),
            scoring=vin.get("scoring"),
        )
    else:
        payload["prompt"] = dr.prompt(
            vin["brief"], expected_text=vin["expected_text"], brand=vin["brand"]
        )
    if model is not None:
        # The Claude CLI: structured output against the critique's own schema.
        payload.update(
            {"model": model, "effort": req.reasoning_effort,
             "json_schema": cr.Critique.model_json_schema()}
        )  # fmt: skip
    else:
        payload["analyze"] = True
    out = dispatch(
        {
            "environment": req.environment,
            "backend": backend,
            "category": req.category,
            "workflow": REVIEW_WORKFLOW,
            "estimate_usd": "0",
            "budget_ids": [],
            "idempotency_key": f"{req.idempotency_key}/{key}",
            "payload": payload,
            "max_attempts": 1,
        }
    )
    if out.get("status") != "succeeded":
        return {"status": out.get("status"), "detail": out.get("reason") or out.get("error")}
    result = out["result"]
    data = result.get("structured_output")
    if data is None:
        data = extract_json(str(result.get("text") or ""))
    if v2:
        parsed = cr.parse(data, set(vin.get("known") or []))
        if parsed is None:
            return {"status": "unreadable"}
        parsed["critic"] = backend
        sc = vin.get("scoring")
        if sc is not None:
            # The verdict that stands: the critic's, made stricter by the score and the
            # low-effort guard (ADR 0038).
            decided = rb.decide(
                parsed.get("verdict"),
                parsed.get("score"),
                target=sc["target"],
                mundane=bool(parsed.get("mundane_subject")),
                minimal_allowed=sc["minimal_ok"],
            )
            parsed["art_director"] = {
                **decided,
                "critic_verdict": parsed.get("verdict"),
                "score": parsed.get("score"),
                "target": sc["target"],
                "ambition": sc["ambition"],
                "action": rb.action(decided["verdict"]),
                "version": rb.RUBRIC_VERSION,
            }
        uses = [
            {"key": k, "stage": "critique", "artwork_id": art_id,
             "batch_key": vin.get("batch_key") or "", "concept_id": vin.get("concept_id"),
             "run_id": req.run_id,
             "note": next((f["observation"] for f in parsed["findings"]
                           if k in f["knowledge"]), "")}
            for k in cr.knowledge_keys(parsed)
        ]  # fmt: skip
        save_review_step(
            req.business_id, art_id, parsed, out.get("operation_id"),
            f"{parsed['version']}@{backend}", uses,
        )  # fmt: skip
    else:
        parsed = dr.parse(data)
        if parsed is None:
            return {"status": "unreadable"}
        save_review_step(req.business_id, art_id, parsed, out.get("operation_id"))
    return {
        "status": "succeeded",
        "review": parsed,
        "path": vin["path"],
        "expected_text": vin["expected_text"],
    }


# Targeted refinement (v2) ------------------------------------------------------------------

REGION_PAD = 0.04  # a region fix gets a little room around the critic's box


@DBOS.step()
def region_inputs_step(art_path: str, box: dict[str, float], asset_root: str) -> dict[str, Any]:
    return region_inputs(art_path, box, asset_root)


def region_inputs(art_path: str, box: dict[str, float], asset_root: str) -> dict[str, Any]:
    """A rectangular selection from the critic's box (padded), stored as a mask file, and
    the artwork with that area highlighted, the same inputs a Studio area edit uses."""
    from PIL import Image

    from idea_factory.knowledge import studio_area as sa

    tmp = Path(asset_root) / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    with Image.open(art_path) as im:
        w, h = im.size
    x0 = max(0, int((box["x0"] - REGION_PAD) * w))
    y0 = max(0, int((box["y0"] - REGION_PAD) * h))
    x1 = min(w, round((box["x1"] + REGION_PAD) * w))
    y1 = min(h, round((box["y1"] + REGION_PAD) * h))
    mask = Image.new("L", (w, h), 0)
    mask.paste(255, (x0, y0, x1, y1))
    try:
        share = sa.check_selection(mask)
    except ValueError as exc:
        return {"ok": False, "reason": str(exc)}
    mask_path = tmp / f"critic-mask-{uuid4().hex}.png"
    mask.save(mask_path)
    shown = sa.highlight(Path(art_path), mask, tmp)
    return {
        "ok": True,
        "mask_path": str(mask_path),
        "highlight_path": str(shown),
        "share": round(share, 4),
        "pixels": [x0, y0, x1, y1],
    }


@DBOS.step()
def region_composite_step(
    original: str, result: dict[str, Any], mask_path: str, asset_root: str
) -> dict[str, Any] | None:
    return region_composite(original, result, mask_path, asset_root)


def region_composite(
    original: str, result: dict[str, Any], mask_path: str, asset_root: str
) -> dict[str, Any] | None:
    """Put the model's pixels inside the selection onto the original and store the file;
    everything outside the selection is the original, checked pixel for pixel."""
    from PIL import Image

    from idea_factory.knowledge import studio_area as sa
    from idea_factory.knowledge.assets import StoredFile, store_file

    images = result.get("images") or []
    if not images:
        return None
    root = Path(asset_root)
    raw = StoredFile(**images[-1])
    with Image.open(original) as im:
        size = im.size
    mask = sa.load_mask(Path(mask_path), size)
    path, checks = sa.composite(Path(original), root / raw.relpath, mask, root / "_tmp",
                                knock_out_bg=False)  # fmt: skip
    stored = store_file(root, path)
    path.unlink(missing_ok=True)
    checks["raw_sha256"] = raw.sha256
    return {**result, "images": [stored.as_dict()], "region_checks": checks}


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
    out: dict[str, Any] = {"technical": tech, "status": rv.get("status"), "engine": req.engine}
    if rv.get("status") == "succeeded":
        out["overall"] = rv["review"].get("overall")
        out["summary"] = rv["review"]["summary"]
        if req.engine == "v2":
            out["counts"] = rv["review"]["counts"]
            out["critic"] = rv["review"].get("critic")
            out["score"] = rv["review"].get("score")
            out["art_director"] = rv["review"].get("art_director")
    return out
