"""Database side of the Creative Studio (ADR 0025): designs, references, passes and the
inputs a pass sends to the image backend. Used by the app (to record and preview a pass)
and by the command line (to run it), so both see the same instruction."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.knowledge import studio as st

MAX_REFS = 4
IP_RANK = {"original": 0, "public_domain": 1, "reference_inspired": 2, "licensed": 2, "fan_art": 3}


def design(conn: psycopg.Connection, design_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        """SELECT id, business_id, title, brief, mode, source_artwork_id, lead_version_id, status
           FROM studio_design WHERE id = %s""",
        (design_id,),
    ).fetchone()
    if row is None:
        raise LookupError("no such design")
    keys = (
        "id",
        "business_id",
        "title",
        "brief",
        "mode",
        "source_artwork_id",
        "lead_version_id",
        "status",
    )
    return dict(zip(keys, row, strict=True))


def active_refs(conn: psycopg.Connection, design_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT r.id, r.asset_id, r.artwork_id, r.role, r.strength, r.note,
                  coalesce(w.title, 'uploaded image'), w.ip_basis
           FROM studio_reference r LEFT JOIN artwork w ON w.id = r.artwork_id
           WHERE r.design_id = %s AND r.active ORDER BY r.created_at""",
        (design_id,),
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "asset_id": str(r[1]),
            "artwork_id": str(r[2]) if r[2] else None,
            "role": r[3],
            "strength": int(r[4]),
            "note": r[5],
            "label": r[6],
            "ip_basis": r[7],
        }
        for r in rows
    ]


def add_source_version(
    conn: psycopg.Connection, business: UUID, design_id: UUID, artwork_id: UUID, by: str
) -> UUID:
    """Version 1 of a design started from existing art: the art itself, never changed."""
    from idea_factory.generation.studio import record_version_row

    vid = record_version_row(
        conn,
        business=business,
        design=design_id,
        artwork=artwork_id,
        parent=None,
        pass_id=None,
        action="source",
        label="source",
        checks={},
        created_by=by,
    )
    conn.execute(
        "UPDATE studio_design SET lead_version_id = coalesce(lead_version_id, %s) WHERE id = %s",
        (vid, design_id),
    )
    return vid


def prepare_pass(
    conn: psycopg.Connection,
    design_id: UUID,
    action: str,
    base_version_id: UUID | None,
    controls: dict[str, Any],
    count: int,
    backend: str = "codex_cli",
) -> dict[str, Any]:
    """Everything a pass will send, without sending it: the instruction per output, the
    references with their roles, and which controls the backend takes directly."""
    if action not in st.ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    d = design(conn, design_id)
    if d["status"] != "active":
        raise ValueError("this design is archived")
    clean = st.clean_controls(controls)
    has_start = base_version_id is not None
    if action in ("refine", "variation") and not has_start:
        raise ValueError("choose the version to start from")
    if has_start:
        ok = conn.execute(
            "SELECT 1 FROM studio_version WHERE id = %s AND design_id = %s",
            (base_version_id, design_id),
        ).fetchone()
        if ok is None:
            raise ValueError("that version is not part of this design")
    changes = (
        clean["change"]
        or any(clean[k] for k in st.TEXT_FIELDS)
        or clean["palette_hex"]
        or clean["aspect"] != "keep"
        or clean["background"] != "keep"
    )
    if action == "refine" and not changes:
        raise ValueError("say what to change (Change, or one of the creative controls)")
    if action == "generate" and not (d["brief"].strip() or clean["subject"] or has_start):
        raise ValueError("a brief or a subject is needed to generate from a brief")
    count = max(1, min(4, count if action == "variation" else 1))
    refs = active_refs(conn, design_id)[:MAX_REFS]
    inputs = [st.RefInput(r["role"], r["strength"], r["label"], r["note"]) for r in refs]
    prompts = [
        st.compile_instruction(
            action,
            clean,
            inputs,
            brief=d["brief"] if action == "generate" else "",
            has_start=has_start,
            variation=(i + 1) if action == "variation" else None,
            of=count,
        )
        for i in range(count)
    ]
    b = st.CAPABILITIES[backend]
    return {
        "action": action,
        "base_version_id": str(base_version_id) if base_version_id else None,
        "controls": clean,
        "refs": refs,
        "prompts": prompts,
        "backend": backend,
        "backend_label": b.label,
        "model": b.model,
        "capabilities": st.capabilities(backend),
        "count": count,
    }


def record_pass(
    conn: psycopg.Connection, business: UUID, design_id: UUID, prep: dict[str, Any], by: str
) -> UUID:
    row = conn.execute(
        """INSERT INTO studio_pass (business_id, design_id, action, base_version_id, controls,
               refs, backend, model, capabilities, prompts, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            design_id,
            prep["action"],
            prep["base_version_id"],
            Jsonb(prep["controls"]),
            Jsonb(prep["refs"]),
            prep["backend"],
            prep["model"],
            Jsonb(prep["capabilities"]),
            Jsonb(prep["prompts"]),
            by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def _master(conn: psycopg.Connection, root: Path, artwork_id: Any) -> Path:
    row = conn.execute(
        """SELECT a.storage_path FROM artwork w JOIN asset a ON a.id = w.master_asset_id
           WHERE w.id = %s""",
        (artwork_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"no artwork {artwork_id}")
    return root / str(row[0])


def inherited(
    conn: psycopg.Connection,
    d: dict[str, Any],
    base_art: Any,
    refs: list[dict[str, Any]],
    controls: dict[str, Any],
    action: str,
) -> dict[str, Any]:
    """How a new version is recorded: what it inherits from the art it starts from, and
    the rights its references add. Nothing here ever clears art for sale."""
    art: dict[str, Any]
    if base_art is not None:
        r = conn.execute(
            """SELECT description, mode, style, subject, mood, ip_basis, ip_references,
                      product_applications, universe_id, brand_id, commercial_status
               FROM artwork WHERE id = %s""",
            (base_art,),
        ).fetchone()
        assert r is not None  # noqa: S101
        art = {
            "description": r[0],
            "mode": r[1],
            "style": r[2],
            "subject": r[3],
            "mood": r[4],
            "ip_basis": r[5],
            "ip_references": list(r[6] or []),
            "product_applications": list(r[7] or []),
            "universe_id": str(r[8]) if r[8] else None,
            "brand_id": str(r[9]) if r[9] else None,
            # A clearance never carries over; a block does.
            "commercial_status": None if r[10] == "cleared" else r[10],
            "parent_artwork_id": str(base_art),
            "relation": {"refine": "revision", "variation": "variation"}.get(action, "derived"),
        }
    else:
        subject = controls.get("subject") or d["brief"][:200] or d["title"]
        art = {
            "description": d["brief"] or subject,
            "mode": d["mode"],
            "style": controls.get("texture") or "studio",
            "subject": subject,
            "mood": None,
            "ip_basis": "original",
            "ip_references": [],
            "product_applications": [],
            "commercial_status": None,
        }
    art["title"] = d["title"]
    for ref in refs:
        if ref.get("artwork_id"):
            row = conn.execute(
                "SELECT ip_basis, ip_references, commercial_status FROM artwork WHERE id = %s",
                (ref["artwork_id"],),
            ).fetchone()
            if row is None:
                continue
            basis = (
                "fan_art"
                if row[0] == "fan_art"
                else (
                    "reference_inspired" if row[0] in ("licensed", "reference_inspired") else None
                )
            )
            art["ip_references"] += [x for x in (row[1] or []) if x not in art["ip_references"]]
            if row[2] == "blocked":
                art["commercial_status"] = "blocked"
        else:
            basis = "reference_inspired"
            art["ip_references"].append(
                {
                    "work": f"uploaded reference image ({ref['role']})",
                    "owner": "unknown",
                    "elements": f"{ref['role']} at {ref['strength']}%",
                }
            )
            if art["commercial_status"] != "blocked":
                art["commercial_status"] = "needs_rights_review"
        if basis and IP_RANK[basis] > IP_RANK.get(art["ip_basis"], 0):
            art["ip_basis"] = basis
    # Resolve the status after combining every source: fan art stays exploration only
    # (ADR 0018) whatever a parent or an uploaded reference said, unless something is blocked.
    if art["ip_basis"] == "fan_art" and art["commercial_status"] != "blocked":
        art["commercial_status"] = "exploration_only"
    return art


def pass_inputs(conn: psycopg.Connection, root: Path, pass_id: UUID) -> dict[str, Any]:
    """What the command line needs to run a recorded pass."""
    row = conn.execute(
        """SELECT p.design_id, p.action, p.base_version_id, p.controls, p.refs, p.backend,
                  p.prompts, p.status, p.business_id, v.artwork_id
           FROM studio_pass p LEFT JOIN studio_version v ON v.id = p.base_version_id
           WHERE p.id = %s""",
        (pass_id,),
    ).fetchone()
    if row is None:
        raise LookupError("no such pass")
    (
        design_id,
        action,
        base_version,
        controls,
        refs,
        backend,
        prompts,
        status,
        business,
        base_art,
    ) = row
    d = design(conn, design_id)
    start_art = base_art if base_art is not None else None
    images: list[str] = []
    if start_art is not None:
        images.append(str(_master(conn, root, start_art)))
    for r in refs:
        a = conn.execute(
            "SELECT storage_path FROM asset WHERE id = %s", (r["asset_id"],)
        ).fetchone()
        if a is None:
            raise LookupError(f"reference image {r['asset_id']} is missing")
        images.append(str(root / a[0]))
    missing = [p for p in images if not Path(p).exists()]
    if missing:
        raise LookupError(f"files missing from the asset store: {', '.join(missing)}")
    parent_art = start_art if start_art is not None else d["source_artwork_id"]
    return {
        "design": d,
        "business_id": business,
        "action": action,
        "status": status,
        "base_version_id": str(base_version) if base_version else None,
        "base_artwork_id": start_art,
        "controls": controls,
        "refs": refs,
        "backend": backend,
        "prompts": prompts,
        "input_images": images,
        "art": inherited(conn, d, parent_art, refs, controls, action),
    }
