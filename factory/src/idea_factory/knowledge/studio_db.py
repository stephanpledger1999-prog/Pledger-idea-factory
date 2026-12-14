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
        """SELECT id, business_id, title, brief, mode, source_artwork_id, lead_version_id, status,
                  brand_id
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
        "brand_id",
    )
    return dict(zip(keys, row, strict=True))


def active_refs(conn: psycopg.Connection, design_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT r.id, r.asset_id, r.artwork_id, r.role, r.strength, r.note,
                  coalesce(w.title, 'uploaded image'), w.ip_basis
           FROM studio_reference r LEFT JOIN artwork w ON w.id = r.artwork_id
           WHERE r.design_id = %s AND r.active
           ORDER BY CASE WHEN r.note LIKE 'chosen for this piece%%' THEN 0
                         WHEN r.note LIKE 'brand memory:%%' THEN 2 ELSE 1 END,
                    r.created_at, r.id""",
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


def ai_lock(conn: psycopg.Connection, design_id: UUID, artwork_id: UUID | None) -> str | None:
    """Why the AI may not work here: a person locked the design, or the artwork it would
    start from, against AI changes (Brand Studio approvals, ADR 0037), or the design's brand
    is held in Quarantine. None when free. Checked when a pass is prepared and again when it
    runs, so a pass queued before the hold stops too."""
    held = conn.execute(
        """SELECT b.name FROM studio_design d JOIN brand b ON b.id = d.brand_id
           WHERE d.id = %s AND b.lifecycle_stage = 'quarantined'""",
        (design_id,),
    ).fetchone()
    if held:
        return (
            f"the brand {held[0]!r} is held by an exclusion; release it from Quarantine "
            "before developing it further"
        )
    rows = conn.execute(
        """SELECT subject_kind FROM approval_state WHERE locked
             AND ((subject_kind = 'studio_design' AND subject_id = %s)
               OR (subject_kind = 'artwork' AND subject_id = %s))""",
        (design_id, artwork_id),
    ).fetchall()
    if not rows:
        return None
    what = "design" if any(r[0] == "studio_design" for r in rows) else "artwork"
    return f"this {what} is locked against AI changes: unlock it first"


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
    start_art = d["source_artwork_id"]
    if has_start:
        got = conn.execute(
            "SELECT artwork_id FROM studio_version WHERE id = %s AND design_id = %s",
            (base_version_id, design_id),
        ).fetchone()
        start_art = got[0] if got else start_art
    locked = ai_lock(conn, design_id, start_art)
    if locked:
        raise ValueError(locked)
    if d.get("brand_id"):  # brand memory follows the brand's current roles (ADR 0037)
        from idea_factory.knowledge import brand_studio as bs

        bs.sync_brand_refs(
            conn,
            d["business_id"],
            design_id,
            d["brand_id"],
            d["source_artwork_id"],
            "brand memory",
        )
    if action in ("refine", "variation") and not has_start:
        raise ValueError("choose the version to start from")
    if has_start:
        ok = conn.execute(
            "SELECT state FROM studio_version WHERE id = %s AND design_id = %s",
            (base_version_id, design_id),
        ).fetchone()
        if ok is None:
            raise ValueError("that version is not part of this design")
        if ok[0] != "accepted":
            raise ValueError("accept or discard the proposed edit before working from it")
    changes = (
        clean.get("restyle")
        or clean["change"]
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
    if d.get("brand_id"):
        # A brand design (ADR 0037): the brand's rules ride on every output, and its original
        # lettering is never drawn by the model (it is placed later as its own layer).
        from idea_factory.knowledge import brand_studio as bs

        block = bs.studio_block(
            conn, d["business_id"], d["brand_id"], set(clean.get("brand_unlock") or [])
        )
        prompts = [p + "\n" + block for p in prompts]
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
    conn: psycopg.Connection,
    business: UUID,
    design_id: UUID,
    prep: dict[str, Any],
    by: str,
    mask_asset_id: UUID | None = None,
) -> UUID:
    row = conn.execute(
        """INSERT INTO studio_pass (business_id, design_id, action, base_version_id, controls,
               refs, backend, model, capabilities, prompts, created_by, mask_asset_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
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
            mask_asset_id,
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
            "relation": {
                "refine": "revision",
                "area_edit": "revision",
                "variation": "variation",
            }.get(action, "derived"),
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
    if d.get("brand_id"):  # what a brand design makes belongs to that brand
        art["brand_id"] = str(d["brand_id"])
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
                  p.prompts, p.status, p.business_id, v.artwork_id, m.storage_path, v.state
           FROM studio_pass p LEFT JOIN studio_version v ON v.id = p.base_version_id
           LEFT JOIN asset m ON m.id = p.mask_asset_id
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
        mask_rel,
        base_state,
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
    mask_path = str(root / mask_rel) if mask_rel else None
    missing = [p for p in [*images, *([mask_path] if mask_path else [])] if not Path(p).exists()]
    if missing:
        raise LookupError(f"files missing from the asset store: {', '.join(missing)}")
    parent_art = start_art if start_art is not None else d["source_artwork_id"]
    return {
        "design": d,
        "business_id": business,
        "action": action,
        "status": status,
        "base_state": base_state,
        "base_version_id": str(base_version) if base_version else None,
        "base_artwork_id": start_art,
        "controls": controls,
        "refs": refs,
        "backend": backend,
        "prompts": prompts,
        "input_images": images,
        "mask_path": mask_path,
        "art": inherited(conn, d, parent_art, refs, controls, action),
    }


# ---- edit part of an artwork (ADR 0026) -------------------------------------------------------


def version_master(conn: psycopg.Connection, root: Path, design_id: UUID, version_id: UUID) -> Path:
    row = conn.execute(
        """SELECT v.artwork_id, v.state, w.status FROM studio_version v
           JOIN artwork w ON w.id = v.artwork_id WHERE v.id = %s AND v.design_id = %s""",
        (version_id, design_id),
    ).fetchone()
    if row is None:
        raise ValueError("that version is not part of this design")
    if row[1] != "accepted":
        raise ValueError("accept or discard the proposed edit first; edit an accepted version")
    if row[2] == "quarantined":
        raise ValueError("that version is held by an exclusion")
    return _master(conn, root, row[0])


def prepare_area_edit(
    conn: psycopg.Connection,
    root: Path,
    design_id: UUID,
    version_id: UUID,
    mask_file: Path,
    change: str,
    keep: str = "",
    avoid: str = "",
    backend: str = "codex_cli",
    restyle: str = "",
    restyle_label: str = "",
) -> dict[str, Any]:
    """Everything an area edit will send, without sending it."""
    from PIL import Image

    from idea_factory.knowledge import studio_area as sa

    d = design(conn, design_id)
    if d["status"] != "active":
        raise ValueError("this design is archived")
    master = version_master(conn, root, design_id, version_id)
    with Image.open(master) as im:
        size = im.size
    mask = sa.load_mask(mask_file, size)
    share = sa.check_selection(mask)
    clean = {
        "change": change.strip()[: sa.MAX_TEXT],
        "keep": keep.strip()[: sa.MAX_TEXT],
        "avoid": avoid.strip()[: sa.MAX_TEXT],
    }
    if restyle.strip():
        clean["restyle"] = restyle.strip()[: st.MAX_RESTYLE]
        clean["restyle_label"] = restyle_label.strip()[:200]
    prompt = sa.compile_area_instruction(
        clean["change"], clean["keep"], clean["avoid"], restyle=clean.get("restyle", "")
    )
    if d.get("brand_id"):
        # A brand design (ADR 0037): the same brand rules as every other pass, including
        # never redrawing the original lettering, and a person's AI lock is respected.
        from idea_factory.knowledge import brand_studio as bs

        art = conn.execute(
            "SELECT artwork_id FROM studio_version WHERE id = %s", (version_id,)
        ).fetchone()
        locked = ai_lock(conn, design_id, art[0] if art else None)
        if locked:
            raise ValueError(locked)
        prompt += "\n" + bs.studio_block(conn, d["business_id"], d["brand_id"])
    b = st.CAPABILITIES[backend]
    box = sa.bbox(mask)
    return {
        "action": "area_edit",
        "base_version_id": str(version_id),
        "controls": clean,
        "refs": [],
        "prompts": [prompt],
        "backend": backend,
        "backend_label": b.label,
        "model": b.model,
        "capabilities": st.capabilities(backend, area=True),
        "count": 1,
        "selection": {
            "share": round(share, 4),
            "bbox": list(box) if box else None,
            "width": size[0],
            "height": size[1],
        },
    }


def decide_version(
    conn: psycopg.Connection, design_id: UUID, version_id: UUID, decision: str, by: str
) -> str:
    """Accept or discard a proposed area edit, or undo an accepted one (back to proposed).
    Returns the new state. A discarded edit's artwork is marked rejected, never deleted."""
    row = conn.execute(
        """SELECT v.state, v.action, v.artwork_id, v.parent_version_id, d.lead_version_id
           FROM studio_version v JOIN studio_design d ON d.id = v.design_id
           WHERE v.id = %s AND v.design_id = %s FOR UPDATE OF v""",
        (version_id, design_id),
    ).fetchone()
    if row is None:
        raise LookupError("that version is not part of this design")
    state, action, art_id, parent, lead = row
    if action != "area_edit":
        raise ValueError("only area edits are accepted or discarded")
    moves = {
        ("accept", "proposed"): "accepted",
        ("discard", "proposed"): "discarded",
        ("undo", "accepted"): "proposed",
        ("undo", "discarded"): "proposed",
    }
    new = moves.get((decision, state))
    if new is None:
        raise ValueError(f"this edit is {state}; it can't be {decision}ed")
    conn.execute(
        """UPDATE studio_version SET state = %s, decided_by = %s, decided_at = now()
           WHERE id = %s""",
        (new, by, version_id),
    )
    if new == "discarded":
        conn.execute(
            "UPDATE artwork SET status = 'rejected' WHERE id = %s AND status = 'draft'",
            (art_id,),
        )
    elif state == "discarded":
        conn.execute(
            "UPDATE artwork SET status = 'draft' WHERE id = %s AND status = 'rejected'",
            (art_id,),
        )
    if new != "accepted" and lead == version_id:
        # The nearest accepted ancestor becomes the lead (an ancestor edit may itself have
        # been undone or discarded); none left clears the lead.
        anc = conn.execute(
            """WITH RECURSIVE up(id, depth) AS (
                   SELECT %s::uuid, 1
                   UNION ALL
                   SELECT v.parent_version_id, up.depth + 1
                   FROM studio_version v JOIN up ON v.id = up.id
                   WHERE v.parent_version_id IS NOT NULL AND up.depth < 500)
               SELECT v.id FROM up JOIN studio_version v ON v.id = up.id
               WHERE v.state = 'accepted' ORDER BY up.depth LIMIT 1""",
            (parent,),
        ).fetchone()
        conn.execute(
            "UPDATE studio_design SET lead_version_id = %s WHERE id = %s",
            (anc[0] if anc else None, design_id),
        )
    conn.execute("UPDATE studio_design SET updated_at = now() WHERE id = %s", (design_id,))
    return str(new)
