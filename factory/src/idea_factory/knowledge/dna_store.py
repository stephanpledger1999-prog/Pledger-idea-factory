"""Artwork DNA storage (ADR 0035): observed analyses, editable profiles with revisions,
DNA generation requests and their results, search, project/brand DNA and preferences.

The observed analysis of an image is append-only (artwork_dna). A person's adjustment is a
dna_profile of kind 'artwork' that starts as a copy of it; "restore original" copies the
observed analysis back in as a new revision, so nothing is lost.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from idea_factory.generation.creative import dna

PROFILE_COLS = (
    "id, name, description, kind, artwork_id, project_id, brand_id, person, source_dna_id, "
    "parent_id, sources, profile, conflicts, signature, revision, status, created_by, "
    "created_at, updated_by, updated_at"
)
_PROFILE_KEYS = [c.strip() for c in PROFILE_COLS.split(",")]
DNA_COLS = (
    "id, artwork_id, asset_id, profile, measured, brief_text, requested, backend, model, "
    "prompt_version, created_by, created_at"
)
_DNA_KEYS = [c.strip() for c in DNA_COLS.split(",")]


def _row(keys: list[str], r: tuple[Any, ...] | None) -> dict[str, Any] | None:
    return dict(zip(keys, r, strict=True)) if r is not None else None


# --- observed ------------------------------------------------------------------------------


def insert_dna(
    conn: psycopg.Connection,
    business: UUID,
    *,
    artwork_id: UUID | None,
    asset_id: UUID | None,
    profile: dict[str, Any],
    measured: dict[str, Any],
    brief_text: str,
    backend: str,
    model: str | None,
    by: str,
    operation_id: UUID | None = None,
    requested: bool = False,
) -> UUID:
    row = conn.execute(
        """INSERT INTO artwork_dna (business_id, artwork_id, asset_id, profile, measured,
                                    brief_text, requested, backend, model, prompt_version,
                                    operation_id, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            artwork_id,
            asset_id,
            Jsonb(profile),
            Jsonb(measured),
            brief_text[:4000],
            requested,
            backend,
            model,
            dna.DNA_VERSION,
            operation_id,
            by,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("insert returned nothing")
    return UUID(str(row[0]))


def latest_dna(conn: psycopg.Connection, business: UUID, artwork_id: UUID) -> dict[str, Any] | None:
    return _row(
        _DNA_KEYS,
        conn.execute(
            f"""SELECT {DNA_COLS} FROM artwork_dna WHERE business_id = %s AND artwork_id = %s
                ORDER BY created_at DESC LIMIT 1""",  # noqa: S608 - constant columns, values are parameters
            (business, artwork_id),
        ).fetchone(),
    )


def get_dna(conn: psycopg.Connection, business: UUID, dna_id: UUID) -> dict[str, Any] | None:
    return _row(
        _DNA_KEYS,
        conn.execute(
            f"SELECT {DNA_COLS} FROM artwork_dna WHERE business_id = %s AND id = %s",  # noqa: S608 - constant columns, values are parameters
            (business, dna_id),
        ).fetchone(),
    )


def dna_history(conn: psycopg.Connection, business: UUID, artwork_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id, backend, model, requested, created_by, created_at FROM artwork_dna
           WHERE business_id = %s AND artwork_id = %s ORDER BY created_at DESC LIMIT 20""",
        (business, artwork_id),
    ).fetchall()
    keys = ["id", "backend", "model", "requested", "created_by", "created_at"]
    return [dict(zip(keys, r, strict=True)) for r in rows]


# --- profiles ------------------------------------------------------------------------------


def get_profile(
    conn: psycopg.Connection, business: UUID, profile_id: UUID
) -> dict[str, Any] | None:
    return _row(
        _PROFILE_KEYS,
        conn.execute(
            f"SELECT {PROFILE_COLS} FROM dna_profile WHERE business_id = %s AND id = %s",  # noqa: S608 - constant columns, values are parameters
            (business, profile_id),
        ).fetchone(),
    )


def artwork_profile(
    conn: psycopg.Connection, business: UUID, artwork_id: UUID
) -> dict[str, Any] | None:
    """The person-adjusted DNA of one artwork (the newest active one), if any."""
    return _row(
        _PROFILE_KEYS,
        conn.execute(
            f"""SELECT {PROFILE_COLS} FROM dna_profile
                WHERE business_id = %s AND artwork_id = %s AND kind = 'artwork'
                  AND status = 'active' ORDER BY updated_at DESC LIMIT 1""",  # noqa: S608 - constant columns, values are parameters
            (business, artwork_id),
        ).fetchone(),
    )


def list_profiles(
    conn: psycopg.Connection,
    business: UUID,
    *,
    kind: str | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    where = ["business_id = %s"]
    params: list[Any] = [business]
    if kind:
        where.append("kind = %s")
        params.append(kind)
    if project_id:
        where.append("project_id = %s")
        params.append(project_id)
    if brand_id:
        where.append("brand_id = %s")
        params.append(brand_id)
    if not include_archived:
        where.append("status = 'active'")
    rows = conn.execute(
        f"SELECT {PROFILE_COLS} FROM dna_profile WHERE {' AND '.join(where)} "  # noqa: S608 - constant columns, values are parameters
        "ORDER BY updated_at DESC LIMIT 300",
        params,
    ).fetchall()
    return [dict(zip(_PROFILE_KEYS, r, strict=True)) for r in rows]


def create_profile(
    conn: psycopg.Connection,
    business: UUID,
    *,
    name: str,
    kind: str,
    profile: dict[str, Any],
    by: str,
    description: str = "",
    artwork_id: UUID | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
    person: str | None = None,
    source_dna_id: UUID | None = None,
    parent_id: UUID | None = None,
    sources: list[dict[str, Any]] | None = None,
    conflicts: list[dict[str, Any]] | None = None,
    signature: bool = False,
    note: str = "created",
) -> UUID:
    clean = dna.clean_profile(profile)
    if signature:
        # One signature identity per brand/project: the old one stays, unmarked.
        col = "brand_id" if kind == "brand" else "project_id"
        conn.execute(
            f"""UPDATE dna_profile SET signature = false, updated_by = %s, updated_at = now()
                WHERE business_id = %s AND {col} = %s AND signature AND kind = %s""",  # noqa: S608 - constant columns, values are parameters
            (by, business, brand_id if kind == "brand" else project_id, kind),
        )
    row = conn.execute(
        """INSERT INTO dna_profile (business_id, name, description, kind, artwork_id,
                                    project_id, brand_id, person, source_dna_id, parent_id,
                                    sources, profile, conflicts, signature, created_by,
                                    updated_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           RETURNING id""",
        (
            business,
            name.strip()[:80] or "Untitled DNA",
            description[:600],
            kind,
            artwork_id,
            project_id,
            brand_id,
            person,
            source_dna_id,
            parent_id,
            Jsonb(sources or []),
            Jsonb(clean),
            Jsonb(conflicts or []),
            signature,
            by,
            by,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("insert returned nothing")
    pid = UUID(str(row[0]))
    _revision(conn, business, pid, 1, name, clean, note, by)
    return pid


def _revision(
    conn: psycopg.Connection,
    business: UUID,
    pid: UUID,
    rev: int,
    name: str,
    profile: dict[str, Any],
    note: str,
    by: str,
) -> None:
    conn.execute(
        """INSERT INTO dna_profile_revision (business_id, profile_id, revision, name, profile,
                                             note, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (business, pid, rev, name[:80], Jsonb(profile), note[:300], by),
    )


def save_profile(
    conn: psycopg.Connection,
    business: UUID,
    profile_id: UUID,
    *,
    profile: dict[str, Any],
    by: str,
    name: str | None = None,
    description: str | None = None,
    note: str = "edited",
    expected_revision: int | None = None,
) -> int:
    """A new revision. With expected_revision, a save based on an older revision is
    refused (someone else saved in between) rather than silently overwriting it."""
    cur = conn.execute(
        "SELECT revision, name FROM dna_profile WHERE business_id = %s AND id = %s FOR UPDATE",
        (business, profile_id),
    ).fetchone()
    if cur is None:
        raise LookupError("no such DNA profile")
    if expected_revision is not None and int(cur[0]) != expected_revision:
        raise ValueError(
            f"this DNA was changed since you opened it (revision {cur[0]}); reload it first"
        )
    rev = int(cur[0]) + 1
    clean = dna.clean_profile(profile)
    new_name = (name or cur[1]).strip()[:80] or str(cur[1])
    conn.execute(
        """UPDATE dna_profile SET profile = %s, revision = %s, name = %s,
               description = coalesce(%s, description), updated_by = %s, updated_at = now()
           WHERE id = %s""",
        (Jsonb(clean), rev, new_name, description, by, profile_id),
    )
    _revision(conn, business, profile_id, rev, new_name, clean, note, by)
    return rev


def revisions(conn: psycopg.Connection, business: UUID, profile_id: UUID) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT revision, name, note, created_by, created_at FROM dna_profile_revision
           WHERE business_id = %s AND profile_id = %s ORDER BY revision DESC LIMIT 100""",
        (business, profile_id),
    ).fetchall()
    keys = ["revision", "name", "note", "created_by", "created_at"]
    return [dict(zip(keys, r, strict=True)) for r in rows]


def revision_profile(
    conn: psycopg.Connection, business: UUID, profile_id: UUID, revision: int
) -> dict[str, Any] | None:
    r = conn.execute(
        """SELECT profile FROM dna_profile_revision
           WHERE business_id = %s AND profile_id = %s AND revision = %s""",
        (business, profile_id, revision),
    ).fetchone()
    return dict(r[0]) if r else None


def set_status(
    conn: psycopg.Connection, business: UUID, profile_id: UUID, status: str, by: str
) -> None:
    conn.execute(
        """UPDATE dna_profile SET status = %s, signature = signature AND %s = 'active',
               updated_by = %s, updated_at = now() WHERE business_id = %s AND id = %s""",
        (status, status, by, business, profile_id),
    )


def effective(conn: psycopg.Connection, business: UUID, artwork_id: UUID) -> dict[str, Any]:
    """What an artwork's DNA is right now: the person's adjustment if any, else the latest
    observed analysis. {"profile", "source": "edited"|"observed"|None, ids}."""
    edited = artwork_profile(conn, business, artwork_id)
    if edited is not None:
        return {
            "profile": edited["profile"],
            "source": "edited",
            "profile_id": edited["id"],
            "dna_id": edited["source_dna_id"],
            "name": edited["name"],
        }
    obs = latest_dna(conn, business, artwork_id)
    if obs is not None:
        return {
            "profile": obs["profile"],
            "source": "observed",
            "profile_id": None,
            "dna_id": obs["id"],
            "name": None,
        }
    return {"profile": None, "source": None, "profile_id": None, "dna_id": None, "name": None}


# --- search, aggregates, preferences -------------------------------------------------------


def latest_profiles(
    conn: psycopg.Connection, business: UUID, artwork_ids: list[UUID] | None = None
) -> list[tuple[str, str, dict[str, Any]]]:
    """(artwork id, title, effective profile) for every analysed artwork (or the given
    ones), a person's adjustment preferred over the observed analysis. Quarantined and
    rejected artwork is left out."""
    params: list[Any] = [business, business]
    only = ""
    if artwork_ids is not None:
        if not artwork_ids:
            return []
        only = "AND w.id = ANY(%s)"
        params.append(artwork_ids)
    rows = conn.execute(
        f"""SELECT w.id, w.title,
                   coalesce(
                     (SELECT p.profile FROM dna_profile p WHERE p.artwork_id = w.id
                        AND p.kind = 'artwork' AND p.status = 'active'
                        ORDER BY p.updated_at DESC LIMIT 1),
                     d.profile)
            FROM artwork w
            JOIN LATERAL (SELECT profile FROM artwork_dna a WHERE a.artwork_id = w.id
                          ORDER BY a.created_at DESC LIMIT 1) d ON true
            WHERE w.business_id = %s AND w.status NOT IN ('quarantined', 'rejected')
              AND EXISTS (SELECT 1 FROM artwork_dna x WHERE x.artwork_id = w.id
                          AND x.business_id = %s) {only}
            ORDER BY w.created_at DESC LIMIT 2000""",  # noqa: S608 - constant columns, values are parameters
        params,
    ).fetchall()
    return [(str(r[0]), str(r[1]), dict(r[2])) for r in rows]


def search(
    conn: psycopg.Connection, business: UUID, query: list[dict[str, Any]], limit: int = 60
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for aid, title, p in latest_profiles(conn, business):
        ok, score = dna.matches(p, query)
        if ok:
            hits.append({"artwork_id": aid, "title": title, "score": score, "top": top_traits(p)})
    hits.sort(key=lambda h: -h["score"])
    hits = hits[:limit]
    pics = images(conn, business, [h["artwork_id"] for h in hits])
    for h in hits:
        h["image"] = pics.get(h["artwork_id"])
    return hits


def images(conn: psycopg.Connection, business: UUID, artwork_ids: list[str]) -> dict[str, str]:
    """Thumbnail (or master) asset id per artwork, for pickers and results."""
    if not artwork_ids:
        return {}
    rows = conn.execute(
        """SELECT id, coalesce(thumbnail_asset_id, master_asset_id) FROM artwork
           WHERE business_id = %s AND id = ANY(%s::uuid[])""",
        (business, artwork_ids),
    ).fetchall()
    return {str(r[0]): str(r[1]) for r in rows if r[1]}


def analysed(
    conn: psycopg.Connection, business: UUID, text: str = "", limit: int = 60
) -> list[dict[str, Any]]:
    """Analysed artwork for pickers (newest first), optionally filtered by a word in the
    title or any trait."""
    word = text.lower().strip()
    out: list[dict[str, Any]] = []
    for aid, title, p in latest_profiles(conn, business):
        top = top_traits(p)
        if word and word not in title.lower() and not any(word in t.lower() for t in top):
            ok, _ = dna.matches(p, [{"text": word}])
            if not ok:
                continue
        out.append({"artwork_id": aid, "title": title, "top": top})
        if len(out) >= limit:
            break
    pics = images(conn, business, [o["artwork_id"] for o in out])
    for o in out:
        o["image"] = pics.get(o["artwork_id"])
    return out


def top_traits(p: dict[str, Any], n: int = 4) -> list[str]:
    out: list[tuple[float, str]] = []
    for cat in ("influences", "textures", "illustration", "typography"):
        for i in (p.get("distributions") or {}).get(cat, [])[:2]:
            out.append((float(i["share"]), str(i["label"])))
    out.sort(key=lambda t: -t[0])
    return [label for _, label in out[:n]]


def project_artwork_ids(conn: psycopg.Connection, business: UUID, project_id: UUID) -> list[UUID]:
    rows = conn.execute(
        """SELECT artwork_id FROM collection_member
           WHERE business_id = %s AND collection_id = %s AND artwork_id IS NOT NULL
             AND state = 'member'""",
        (business, project_id),
    ).fetchall()
    return [UUID(str(r[0])) for r in rows]


def brand_artwork_ids(conn: psycopg.Connection, business: UUID, brand_id: UUID) -> list[UUID]:
    rows = conn.execute(
        """SELECT id FROM artwork WHERE business_id = %s AND brand_id = %s
           AND status NOT IN ('quarantined', 'rejected')""",
        (business, brand_id),
    ).fetchall()
    return [UUID(str(r[0])) for r in rows]


def liked_artwork_ids(
    conn: psycopg.Connection,
    business: UUID,
    *,
    person: str | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
) -> list[UUID]:
    """Favorites, ratings of 4-5 and liked/favorite/would-wear quick feedback; for a person
    only their own signals; for a project or brand the signals given there (and favorite
    members)."""
    params: list[Any] = [business]
    who = ""
    if person:
        who = "AND actor = %s"
        params.append(person)
    scope = ""
    if project_id:
        scope = "AND project_id = %s"
        params.append(project_id)
    elif brand_id:
        scope = "AND brand_id = %s"
        params.append(brand_id)
    fb = conn.execute(
        f"""SELECT DISTINCT artwork_id FROM creative_feedback
            WHERE business_id = %s {who} {scope}
              AND (tag IN ('favorite', 'would_wear') OR (verdict = 'like' AND tag IS NULL))""",  # noqa: S608 - constant columns, values are parameters
        params,
    ).fetchall()
    ids = {UUID(str(r[0])) for r in fb}
    rp: list[Any] = [business]
    rw = ""
    if person:
        rw = "AND actor = %s"
        rp.append(person)
    ids |= {
        UUID(str(r[0]))
        for r in conn.execute(
            f"""SELECT DISTINCT artwork_id FROM artwork_feedback
                WHERE business_id = %s {rw} AND rating >= 4""",  # noqa: S608 - constant columns, values are parameters
            rp,
        ).fetchall()
    }
    fav_where = "w.business_id = %s AND w.status = 'favorite'"
    fp: list[Any] = [business]
    if project_id:
        fav_where += (
            " AND EXISTS (SELECT 1 FROM collection_member m WHERE m.artwork_id = w.id "
            "AND m.collection_id = %s AND m.state = 'member')"
        )
        fp.append(project_id)
    elif brand_id:
        fav_where += " AND w.brand_id = %s"
        fp.append(brand_id)
    if not person or project_id or brand_id:
        ids |= {
            UUID(str(r[0]))
            for r in conn.execute(f"SELECT w.id FROM artwork w WHERE {fav_where}", fp).fetchall()  # noqa: S608 - constant columns, values are parameters
        }
    if project_id:
        members = set(project_artwork_ids(conn, business, project_id))
        ids &= members
    if brand_id:
        ids &= set(brand_artwork_ids(conn, business, brand_id))
    return sorted(ids, key=str)


def preference_report(
    conn: psycopg.Connection,
    business: UUID,
    *,
    person: str | None = None,
    project_id: UUID | None = None,
    brand_id: UUID | None = None,
) -> dict[str, Any]:
    """What the liked work has in common compared with everything analysed. Adjusted DNA
    profiles and saved DNA styles by the person count as liked too."""
    liked_ids = liked_artwork_ids(
        conn, business, person=person, project_id=project_id, brand_id=brand_id
    )
    sample = latest_profiles(conn, business, liked_ids)
    liked = [p for _, _, p in sample]
    if person and not project_id and not brand_id:
        # An adjusted artwork already in the sample (liked and edited) counts once.
        seen = {aid for aid, _, _ in sample}
        for prof, aid in conn.execute(
            """SELECT profile, artwork_id FROM dna_profile WHERE business_id = %s
               AND created_by = %s AND kind IN ('artwork', 'blend') AND status = 'active'""",
            (business, person),
        ).fetchall():
            if aid is not None and str(aid) in seen:
                continue
            if aid is not None:
                seen.add(str(aid))
            liked.append(dict(prof))
    everything = [p for _, _, p in latest_profiles(conn, business)]
    prefs = dna.preferences(liked, everything)
    return {
        "liked_pieces": len(liked),
        "analysed_pieces": len(everything),
        "preferences": prefs,
        "evidence": (
            "thin: fewer than 5 liked, analysed pieces"
            if len(liked) < 5
            else "moderate"
            if len(liked) < 15
            else "good"
        ),
        "note": "Preferences describe what was liked; they are offered as an option and never "
        "applied to new runs automatically. A third of every batch stays exploratory.",
    }


# --- generation ----------------------------------------------------------------------------


def record_generation(
    conn: psycopg.Connection,
    business: UUID,
    *,
    requested: dict[str, Any],
    keep: list[str],
    change: list[str],
    fidelity: str,
    guidance: str,
    subject: str,
    by: str,
    profile_id: UUID | None = None,
    source_artwork_id: UUID | None = None,
    source_dna_id: UUID | None = None,
    style_preset_id: UUID | None = None,
    analyze_results: bool = True,
) -> UUID:
    row = conn.execute(
        """INSERT INTO dna_generation (business_id, profile_id, source_artwork_id, source_dna_id,
                                       style_preset_id, requested, keep, change, fidelity,
                                       guidance, subject, analyze_results, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            profile_id,
            source_artwork_id,
            source_dna_id,
            style_preset_id,
            Jsonb(dna.clean_profile(requested)),
            Jsonb(keep),
            Jsonb(change),
            fidelity,
            guidance,
            subject[:1500],
            analyze_results,
            by,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("insert returned nothing")
    return UUID(str(row[0]))


def generation_for_run(
    conn: psycopg.Connection, business: UUID, run_id: UUID
) -> dict[str, Any] | None:
    r = conn.execute(
        """SELECT id, requested, keep, change, fidelity, analyze_results, source_artwork_id
           FROM dna_generation WHERE business_id = %s AND run_id = %s""",
        (business, run_id),
    ).fetchone()
    if r is None:
        return None
    keys = ["id", "requested", "keep", "change", "fidelity", "analyze_results", "source_artwork_id"]
    return dict(zip(keys, r, strict=True))


def run_artworks(conn: psycopg.Connection, business: UUID, run_id: UUID) -> list[UUID]:
    rows = conn.execute(
        """SELECT DISTINCT o.artwork_id FROM generation_output o
           JOIN artwork w ON w.id = o.artwork_id
           WHERE o.business_id = %s AND o.run_id = %s AND o.artwork_id IS NOT NULL
             AND w.status <> 'quarantined'""",
        (business, run_id),
    ).fetchall()
    return [UUID(str(r[0])) for r in rows]


def record_result(
    conn: psycopg.Connection,
    business: UUID,
    generation_id: UUID,
    artwork_id: UUID,
    *,
    observed_dna_id: UUID | None,
    comparison: dict[str, Any] | None,
) -> None:
    conn.execute(
        """INSERT INTO dna_result (business_id, generation_id, artwork_id, observed_dna_id,
                                   comparison, compared_at)
           VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN now() END)
           ON CONFLICT (generation_id, artwork_id) DO UPDATE
             SET observed_dna_id = coalesce(EXCLUDED.observed_dna_id, dna_result.observed_dna_id),
                 comparison = coalesce(EXCLUDED.comparison, dna_result.comparison),
                 compared_at = coalesce(EXCLUDED.compared_at, dna_result.compared_at)""",
        (
            business,
            generation_id,
            artwork_id,
            observed_dna_id,
            Jsonb(comparison) if comparison is not None else None,
            comparison is not None,
        ),
    )


def lineage(conn: psycopg.Connection, business: UUID, artwork_id: UUID) -> dict[str, Any]:
    """Where this artwork's style came from (as a DNA result) and what was made from it."""
    made_from = conn.execute(
        """SELECT g.id, g.source_artwork_id, s.title, g.keep, g.change, g.fidelity, g.run_id,
                  r.comparison, g.created_at, g.profile_id, p.name,
                  coalesce(p.sources, '[]'::jsonb)
           FROM dna_generation g
           LEFT JOIN dna_result r ON r.generation_id = g.id AND r.artwork_id = %s
           LEFT JOIN artwork s ON s.id = g.source_artwork_id
           LEFT JOIN dna_profile p ON p.id = g.profile_id
           WHERE g.business_id = %s
             AND (r.artwork_id IS NOT NULL OR EXISTS (
                   SELECT 1 FROM generation_output o
                   WHERE o.run_id = g.run_id AND o.artwork_id = %s))
           ORDER BY g.created_at DESC""",
        (artwork_id, business, artwork_id),
    ).fetchall()
    keys = [
        "generation_id",
        "source_artwork_id",
        "source_title",
        "keep",
        "change",
        "fidelity",
        "run_id",
        "comparison",
        "created_at",
        "profile_id",
        "profile_name",
        "blended_from",
    ]
    used_for = conn.execute(
        """SELECT g.id, g.run_id, g.fidelity, g.created_at,
                  coalesce(jsonb_agg(DISTINCT jsonb_build_object('artwork_id', w.id,
                                                                  'title', w.title))
                           FILTER (WHERE w.id IS NOT NULL), '[]')
           FROM dna_generation g
           LEFT JOIN generation_output o ON o.run_id = g.run_id AND o.artwork_id IS NOT NULL
           LEFT JOIN artwork w ON w.id = o.artwork_id
           WHERE g.business_id = %s
             AND (g.source_artwork_id = %s OR EXISTS (
                   -- through a saved profile of this artwork, or a blend that used it
                   SELECT 1 FROM dna_profile p
                   WHERE p.id = g.profile_id
                     AND (p.artwork_id = %s
                          OR p.sources @> jsonb_build_array(
                               jsonb_build_object('artwork_id', %s::text)))))
           GROUP BY g.id ORDER BY g.created_at DESC LIMIT 20""",
        (business, artwork_id, artwork_id, str(artwork_id)),
    ).fetchall()
    return {
        "made_from": [
            {
                **dict(zip(keys, r, strict=True)),
                "blended_from": [
                    {"name": str(x.get("name") or ""), "artwork_id": x.get("artwork_id") or None}
                    for x in (r[11] or [])
                    if isinstance(x, dict)
                ],
            }
            for r in made_from
        ],
        "used_for": [
            {
                "generation_id": r[0],
                "run_id": r[1],
                "fidelity": r[2],
                "created_at": r[3],
                "artworks": list(r[4]),
            }
            for r in used_for
        ],
    }
