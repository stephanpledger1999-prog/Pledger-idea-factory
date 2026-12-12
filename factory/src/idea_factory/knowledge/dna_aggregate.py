"""Project and brand DNA (ADR 0035): the shared look of a body of work, from its analysed
artwork. Local, no model call. The report (signature traits, recurring textures,
differences, unexplored categories) is computed whenever it is shown; the profile a run
can be steered by is saved as a dna_profile of kind 'project' or 'brand'.

A signature identity is a profile the person marked as the brand's (or project's) look.
Rebuilding never overwrites a signature the person may have edited: the fresh aggregate
then goes into the non-signature working profile.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import dna
from idea_factory.knowledge import dna_store as ds


def members(
    conn: psycopg.Connection, business: UUID, *, project_id: UUID | None, brand_id: UUID | None
) -> list[UUID]:
    if project_id is not None:
        return ds.project_artwork_ids(conn, business, project_id)
    if brand_id is not None:
        return ds.brand_artwork_ids(conn, business, brand_id)
    raise ValueError("name a project or a brand")


def report(
    conn: psycopg.Connection,
    business: UUID,
    *,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
    artwork_ids: list[UUID] | None = None,
) -> dict[str, Any]:
    ids = (
        artwork_ids
        if artwork_ids is not None
        else members(conn, business, project_id=project_id, brand_id=brand_id)
    )
    analysed = ds.latest_profiles(conn, business, ids)
    agg = dna.aggregate([(aid, p) for aid, _, p in analysed])
    agg["members"] = len(ids)
    agg["not_analysed"] = len(ids) - len(analysed)
    agg["titles"] = {aid: title for aid, title, _ in analysed}
    return agg


def _name(conn: psycopg.Connection, project_id: UUID | None, brand_id: UUID | None) -> str:
    if project_id is not None:
        r = conn.execute("SELECT name FROM collection WHERE id = %s", (project_id,)).fetchone()
    else:
        r = conn.execute("SELECT name FROM brand WHERE id = %s", (brand_id,)).fetchone()
    return f"{r[0] if r else 'Untitled'} DNA"


def build(
    conn: psycopg.Connection,
    business: UUID,
    *,
    project_id: UUID | None,
    brand_id: UUID | None,
    by: str,
    signature: bool = False,
    artwork_ids: list[UUID] | None = None,
) -> dict[str, Any]:
    kind = "project" if project_id is not None else "brand"
    agg = report(conn, business, project_id=project_id, brand_id=brand_id, artwork_ids=artwork_ids)
    if not agg.get("pieces"):
        raise LookupError("no analysed artwork here yet: analyse its artwork's DNA first")
    profile = agg["profile"]
    profile["summary"] = (
        f"Shared DNA of {agg['pieces']} analysed piece(s): "
        + ", ".join(s["label"].lower() for s in agg.get("signature", [])[:6])
    )[:600]
    sources = [{"artwork_id": aid} for aid in agg["titles"]]
    existing = [
        p
        for p in ds.list_profiles(
            conn, business, kind=kind, project_id=project_id, brand_id=brand_id
        )
        if not p["signature"]
    ]
    if existing:
        pid = existing[0]["id"]
        ds.save_profile(conn, business, pid, profile=profile, by=by, note="rebuilt from artwork")
        conn.execute(
            "UPDATE dna_profile SET sources = %s WHERE id = %s",
            (Jsonb(sources), pid),
        )
    else:
        pid = ds.create_profile(
            conn,
            business,
            name=_name(conn, project_id, brand_id),
            kind=kind,
            profile=profile,
            by=by,
            project_id=project_id,
            brand_id=brand_id,
            sources=sources,
            note="built from artwork",
        )
    if signature:
        pid = make_signature(conn, business, pid, by=by)
    return {"profile_id": str(pid), "aggregate": agg}


def make_signature(conn: psycopg.Connection, business: UUID, profile_id: UUID, *, by: str) -> UUID:
    """Mark a project/brand profile as the signature identity (a copy, so later rebuilds
    of the working profile never change it)."""
    p = ds.get_profile(conn, business, profile_id)
    if p is None or p["kind"] not in ("project", "brand"):
        raise LookupError("only a project or brand DNA can be a signature identity")
    if p["signature"]:
        return UUID(str(p["id"]))
    return ds.create_profile(
        conn,
        business,
        name=str(p["name"]).removesuffix(" DNA") + " signature",
        description=p["description"] or "The signature artistic identity.",
        kind=p["kind"],
        profile=p["profile"],
        by=by,
        project_id=p["project_id"],
        brand_id=p["brand_id"],
        parent_id=UUID(str(p["id"])),
        sources=list(p["sources"] or []),
        signature=True,
        note="established as signature identity",
    )


def signature_for(
    conn: psycopg.Connection, business: UUID, *, project_id: UUID | None, brand_id: UUID | None
) -> dict[str, Any] | None:
    kind = "project" if project_id is not None else "brand"
    for p in ds.list_profiles(conn, business, kind=kind, project_id=project_id, brand_id=brand_id):
        if p["signature"]:
            return p
    return None
