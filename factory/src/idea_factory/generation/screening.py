"""Applying exclusion checks and categorization to a run's outputs, and linking the outputs
to the run and its project (lineage). Plain functions on a connection; the workflows wrap
them in durable steps (ADR 0020)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation import constraints as cs
from idea_factory.generation.runs import run_constraints
from idea_factory.knowledge import taxonomy as taxo


def keyword_screen(
    conn: psycopg.Connection, run_id: UUID, items: list[dict[str, Any]]
) -> dict[int, list[dict[str, str]]]:
    tax, eff = run_constraints(conn, run_id)
    return {it["ref"]: cs.keyword_hits(tax, eff, it["text"]) for it in items}


def eval_prompt(
    conn: psycopg.Connection, run_id: UUID, items: list[dict[str, Any]], categorize: bool
) -> str | None:
    """The semantic check prompt, or None when there is nothing to check or file."""
    tax, eff = run_constraints(conn, run_id)
    if not (eff.excluded or eff.keywords) and not categorize:
        return None
    return cs.build_eval_prompt(tax, eff, items, categorize=categorize)


def apply_verdicts(
    conn: psycopg.Connection,
    run_id: UUID,
    items: list[dict[str, Any]],
    keyword: dict[int, list[dict[str, str]]],
    structured: Any,
    *,
    action: str,
    discover_by: str = "categorization",
) -> dict[int, dict[str, Any]]:
    """Decide per item: blocked or not, its areas. Records every finding."""
    business_row = conn.execute(
        "SELECT business_id FROM generation_run WHERE id = %s", (run_id,)
    ).fetchone()
    assert business_row is not None  # noqa: S101
    business = business_row[0]
    tax, eff = run_constraints(conn, run_id)
    verdicts = cs.parse_verdicts(structured) if structured is not None else {}
    # New areas first: an area discovered now inherits its parent's exclusions at once.
    created = False
    for verdict in verdicts.values():
        for na in verdict.new_areas:
            if na.parent in tax.by_slug:
                taxo.add_area(
                    conn,
                    business,
                    name=na.name,
                    parent=na.parent,
                    kind="area",
                    origin="discovered",
                    by=discover_by,
                )
                created = True
    if created:
        tax, eff = run_constraints(conn, run_id)
    # Exclusions were active, so every item needs its own verdict.
    checked = bool(eff.excluded or eff.keywords)
    out: dict[int, dict[str, Any]] = {}
    for it in items:
        ref = it["ref"]
        findings: list[dict[str, Any]] = []
        v = verdicts.get(ref)
        for h in keyword.get(ref, []):
            rule = h.get("area") or h.get("keyword")
            # A strict rule blocks any mention. For a soft rule the model check decides
            # whether the mention is central; without its verdict it counts as central.
            central = (
                h["strength"] != "soft"
                or v is None
                or any(x.rule == rule and x.severity == "core" for x in v.violations)
            )
            findings.append(
                {
                    "stage": "keyword",
                    "rule": rule,
                    "strength": h["strength"],
                    "severity": "core" if central else "incidental",
                    "detail": f"mentions “{h['term']}”",
                }
            )
        areas: list[str] = []
        if v is None and checked:
            # Fail closed: an item the model check skipped was never cleared.
            findings.append(
                {
                    "stage": "semantic",
                    "rule": "unchecked",
                    "strength": "strict",
                    "severity": "core",
                    "detail": "the exclusion check returned no verdict for this item; held",
                }
            )
        if v is not None:
            lifted = {e["lifts"] for e in eff.exceptions if e["area"] in v.areas}
            for viol in v.violations:
                strength = cs.rule_strength(eff, viol.rule)
                if strength is None:
                    continue  # the model named a rule that is not active: ignore
                if viol.rule in lifted:
                    continue  # filed in a permitted child of the excluded area
                findings.append(
                    {
                        "stage": "semantic",
                        "rule": viol.rule,
                        "strength": strength,
                        "severity": viol.severity,
                        "detail": viol.reason,
                    }
                )
            areas = [a for a in v.areas if a in tax.by_slug]
            areas += [
                taxo.slugify(na.name) for na in v.new_areas if taxo.slugify(na.name) in tax.by_slug
            ]
        # An output filed into an excluded area breaks that exclusion too.
        for a in areas:
            s = eff.strength(a)
            if s and not any(f["rule"] == a for f in findings):
                findings.append(
                    {
                        "stage": "semantic",
                        "rule": a,
                        "strength": s,
                        "severity": "core",
                        "detail": f"filed under {a}",
                    }
                )
        blocked = any(cs.blocking(f["strength"], f["severity"]) for f in findings)
        for f in findings:
            cs.record_violation(
                conn,
                business=business,
                run_id=run_id,
                subject=it.get("title", "")[:300],
                rule={"rule": f["rule"], "strength": f["strength"]},
                stage=f["stage"],
                severity=f["severity"],
                detail=f["detail"],
                action=action if cs.blocking(f["strength"], f["severity"]) else "allowed",
                artwork_id=it.get("artwork_id"),
                idea_id=it.get("idea_id"),
            )
        out[ref] = {
            "blocked": blocked,
            "areas": list(dict.fromkeys(areas))[:6],
            "findings": findings,
        }
    return out


def link_output(
    conn: psycopg.Connection,
    run_id: UUID,
    *,
    kind: str,
    item_id: UUID,
    output_type: str,
    novelty: str,
    areas: list[str],
    blocked: bool,
    source_member_ids: list[str] | None = None,
    source_ids: list[str] | None = None,
    categorize: bool = True,
    extra_project: UUID | None = None,
) -> str:
    """Record lineage, categories and project membership of one output. Returns its state."""
    run = conn.execute(
        """SELECT business_id, project_id, config->>'project_assignment', current_slice
           FROM generation_run WHERE id = %s""",
        (run_id,),
    ).fetchone()
    assert run is not None  # noqa: S101
    business, project, assignment, slice_no = run
    col = {
        "artwork": "artwork_id",
        "idea": "idea_id",
        "brand": "brand_id",
        "universe": "universe_id",
        "asset": "asset_id",
    }[kind]
    intake = None
    if project is not None:
        row = conn.execute("SELECT intake FROM collection WHERE id = %s", (project,)).fetchone()
        intake = row[0] if row else None
    if assignment in ("auto", "review"):
        intake = assignment
    if assignment == "none":
        intake = None
    state = (
        "quarantined"
        if blocked
        else ("pending_review" if project is not None and intake == "review" else "accepted")
    )
    conn.execute(
        f"""INSERT INTO generation_output (run_id, business_id, output_type, {col}, novelty,
                source_member_ids, source_ids, area_slugs, state, slice_no)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",  # noqa: S608
        (
            run_id,
            business,
            output_type,
            item_id,
            novelty,
            Jsonb(source_member_ids or []),
            Jsonb(source_ids or []),
            Jsonb(areas),
            state,
            slice_no,
        ),
    )
    if blocked:
        cs.quarantine(
            conn,
            artwork_id=item_id if kind == "artwork" else None,
            idea_id=item_id if kind == "idea" else None,
            asset_id=item_id if kind == "asset" else None,
            brand_id=item_id if kind == "brand" else None,
        )
    if categorize and kind in ("artwork", "idea"):
        for slug in areas:
            conn.execute(
                f"""INSERT INTO area_assignment (area_id, business_id, {col}, assigned_by,
                        run_id)
                    SELECT id, business_id, %s, 'run categorization', %s FROM creative_area
                    WHERE business_id = %s AND slug = %s
                    ON CONFLICT DO NOTHING""",  # noqa: S608
                (item_id, run_id, business, slug),
            )
    if not blocked:
        from idea_factory.knowledge.projects import add_members

        if project is not None and intake is not None:
            add_members(
                conn,
                business,
                project,
                [(kind, item_id)],
                by=f"run {run_id}",
                state="member" if intake == "auto" else "pending",
                run_id=run_id,
            )
        if extra_project is not None and extra_project != project:
            # A collection this run made (auto intake) or a brand's workspace: its own intake
            # decides, unless the run's assignment setting overrides it.
            row = conn.execute(
                "SELECT intake FROM collection WHERE id = %s", (extra_project,)
            ).fetchone()
            extra_intake = row[0] if row else None
            if assignment in ("auto", "review"):
                extra_intake = assignment
            if assignment != "none" and extra_intake is not None:
                add_members(
                    conn,
                    business,
                    extra_project,
                    [(kind, item_id)],
                    by=f"run {run_id}",
                    state="member" if extra_intake == "auto" else "pending",
                    run_id=run_id,
                )
                if extra_intake == "review" and state == "accepted":
                    state = "pending_review"
                    conn.execute(
                        f"""UPDATE generation_output SET state = 'pending_review'
                            WHERE run_id = %s AND {col} = %s""",  # noqa: S608
                        (run_id, item_id),
                    )
    return state


def apply_visual(
    conn: psycopg.Connection,
    run_id: UUID,
    artwork_id: UUID,
    title: str,
    violations: list[dict[str, Any]],
) -> bool:
    """Record what the image check found; quarantine on a blocking finding."""
    _tax, eff = run_constraints(conn, run_id)
    row = conn.execute("SELECT business_id FROM generation_run WHERE id = %s", (run_id,)).fetchone()
    assert row is not None  # noqa: S101
    blocked = False
    for v in violations:
        rule = str(v.get("rule", ""))
        strength = cs.rule_strength(eff, rule)
        if strength is None:
            continue
        severity = "incidental" if v.get("severity") == "incidental" else "core"
        stop = cs.blocking(strength, severity)
        blocked = blocked or stop
        cs.record_violation(
            conn,
            business=row[0],
            run_id=run_id,
            subject=title,
            rule={"rule": rule, "strength": strength},
            stage="visual",
            severity=severity,
            detail=str(v.get("reason", ""))[:500],
            action="quarantined" if stop else "allowed",
            artwork_id=artwork_id,
        )
    if blocked:
        cs.quarantine(conn, artwork_id=artwork_id)
        conn.execute(
            "UPDATE generation_output SET state = 'quarantined' WHERE run_id = %s "
            "AND artwork_id = %s",
            (run_id, artwork_id),
        )
        conn.execute(
            "UPDATE collection_member SET state = 'declined' WHERE artwork_id = %s "
            "AND source_run_id = %s",
            (artwork_id, run_id),
        )
    return blocked


def asset_check_inputs(
    conn: psycopg.Connection, run_id: UUID, asset_id: UUID, asset_root: str
) -> dict[str, Any]:
    """What the image check of a stored asset needs, or skip when no exclusion is active."""
    from pathlib import Path

    tax, eff = run_constraints(conn, run_id)
    row = conn.execute("SELECT storage_path FROM asset WHERE id = %s", (asset_id,)).fetchone()
    if not (eff.excluded or eff.keywords) or row is None:
        return {"skip": True}
    return {
        "skip": False,
        "prompt": cs.visual_check_prompt(tax, eff),
        "path": str(Path(asset_root) / row[0]),
    }


def apply_asset_check(
    conn: psycopg.Connection,
    run_id: UUID,
    subject: str,
    check: dict[str, Any],
    asset_id: UUID | None = None,
) -> bool:
    """Record what the image check of an asset (character sheet, mockup) found. Returns
    whether it must be held. A check that could not run holds it when a strict rule is
    active: it is never passed unchecked."""
    _, eff = run_constraints(conn, run_id)
    business = conn.execute(
        "SELECT business_id FROM generation_run WHERE id = %s", (run_id,)
    ).fetchone()
    assert business is not None  # noqa: S101
    if check.get("status") != "succeeded":
        strict = [r["area"] for r in eff.excluded_roots() if r["strength"] == "strict"] + [
            k["keyword"] for k in eff.keywords if k["strength"] == "strict"
        ]
        found = [
            {"rule": r, "severity": "core", "reason": "image check could not run; held"}
            for r in strict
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
            run_id=run_id,
            subject=subject[:300],
            rule={"rule": rule, "strength": strength},
            stage="visual",
            severity=severity,
            detail=str(v.get("reason", ""))[:500],
            action="quarantined" if stop else "allowed",
            asset_id=asset_id,
        )
    if blocked and asset_id is not None:
        cs.quarantine(conn, asset_id=asset_id)
    return blocked
