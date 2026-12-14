"""Creative Projects: persistent groups of existing work, with references and a profile (ADR 0020).

A project is a `collection` row (kind project, album, board or collection). Its members
point at existing artwork, ideas, images, brands, characters, universes and product
versions, or hold a written creative direction; nothing is copied, so one file can sit in
any number of projects. Each member can be a reference of a given role and strength.
Members may be pending (a review queue for generated outputs) before they join.

Creative profiles (also called concept profiles) are versioned and append-only. They can
describe a project, a single artwork, a single idea or a brand.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

MEMBER_KINDS = ("artwork", "idea", "asset", "brand", "character", "universe", "adaptation")
COLUMN = {
    "artwork": "artwork_id", "idea": "idea_id", "asset": "asset_id", "brand": "brand_id",
    "character": "character_id", "universe": "universe_id", "adaptation": "adaptation_id",
}  # fmt: skip
ROLES = (
    "primary",
    "style",
    "subject",
    "character",
    "composition",
    "color",
    "typography",
    "supporting",
    "excluded",
)
ROLE_ORDER = {r: i for i, r in enumerate(ROLES)}
UPLOAD_PROVIDER = "person_upload"


class ProjectError(ValueError):
    pass


def create_project(
    conn: psycopg.Connection,
    business: UUID,
    *,
    name: str,
    by: str,
    kind: str = "project",
    description: str = "",
    folder: str | None = None,
    intake: str = "review",
    brand_id: UUID | None = None,
    universe_id: UUID | None = None,
    parent_id: UUID | None = None,
) -> UUID:
    clean = " ".join(name.split())
    if not 2 <= len(clean) <= 120:
        raise ProjectError("a project needs a name of 2 to 120 characters")
    row = conn.execute(
        """INSERT INTO collection (business_id, brand_id, universe_id, name, concept, kind,
               description, folder, intake, parent_collection_id, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business,
            brand_id,
            universe_id,
            clean,
            description or clean,
            kind,
            description,
            folder,
            intake,
            parent_id,
            by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def _exists(conn: psycopg.Connection, kind: str, item: UUID) -> bool:
    table = {"adaptation": "product_adaptation"}.get(kind, kind)
    return (
        conn.execute(
            f"SELECT 1 FROM {table} WHERE id = %s",  # noqa: S608 - fixed names
            (item,),
        ).fetchone()
        is not None
    )


def add_members(
    conn: psycopg.Connection,
    business: UUID,
    project: UUID,
    items: list[tuple[str, UUID]],
    *,
    by: str,
    state: str = "member",
    role: str = "supporting",
    strength: float = 0.5,
    run_id: UUID | None = None,
) -> dict[str, int]:
    """Add existing items. An item already in the project is left as it is (a pending one
    becomes a member when added by a person). The underlying files are never copied."""
    added = skipped = 0
    pos_row = conn.execute(
        "SELECT coalesce(max(position), -1) FROM collection_member WHERE collection_id = %s",
        (project,),
    ).fetchone()
    pos = int(pos_row[0]) if pos_row else -1
    for kind, item in items:
        if kind not in COLUMN:
            raise ProjectError(f"cannot add a {kind!r} to a project")
        if not _exists(conn, kind, item):
            raise ProjectError(f"no {kind} {item}")
        col = COLUMN[kind]
        found = conn.execute(
            f"SELECT id, state FROM collection_member WHERE collection_id = %s AND {col} = %s",  # noqa: S608
            (project, item),
        ).fetchone()
        if found is not None:
            if found[1] != "member" and state == "member":
                conn.execute(
                    "UPDATE collection_member SET state = 'member', added_by = %s WHERE id = %s",
                    (by, found[0]),
                )
                added += 1
            else:
                skipped += 1
            continue
        pos += 1
        conn.execute(
            f"""INSERT INTO collection_member (collection_id, business_id, {col}, position,
                    reference_role, reference_strength, state, source_run_id, added_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",  # noqa: S608
            (project, business, item, pos, role, strength, state, run_id, by),
        )
        added += 1
    if added:
        conn.execute("UPDATE collection SET updated_at = now() WHERE id = %s", (project,))
        conn.execute(
            """UPDATE collection c SET cover_artwork_id = m.artwork_id FROM collection_member m
               WHERE c.id = %s AND c.cover_artwork_id IS NULL AND m.collection_id = c.id
                 AND m.artwork_id IS NOT NULL AND m.state = 'member'""",
            (project,),
        )
    return {"added": added, "skipped": skipped}


def add_note(
    conn: psycopg.Connection,
    business: UUID,
    project: UUID,
    text: str,
    *,
    by: str,
    role: str = "primary",
) -> UUID:
    row = conn.execute(
        """INSERT INTO collection_member (collection_id, business_id, note, reference_role,
               reference_strength, added_by, position)
           VALUES (%s, %s, %s, %s, 0.8, %s,
                   (SELECT coalesce(max(position), -1) + 1 FROM collection_member
                    WHERE collection_id = %s)) RETURNING id""",
        (project, business, text.strip(), role, by, project),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


@dataclass
class Reference:
    member_id: UUID
    kind: str
    item_id: UUID | None
    title: str
    text: str
    role: str
    strength: float
    image: str | None = None  # path relative to the asset root
    ip_basis: str | None = None
    ip_references: list[dict[str, Any]] = field(default_factory=list)
    rating: float | None = None


def references(
    conn: psycopg.Connection, project: UUID, member_ids: list[UUID] | None = None
) -> list[Reference]:
    """Members usable as references (state member, role not excluded), richest first."""
    rows = conn.execute(
        """SELECT m.id, m.artwork_id, m.idea_id, m.asset_id, m.brand_id, m.character_id,
                  m.universe_id, m.adaptation_id, m.note, m.reference_role,
                  m.reference_strength,
                  w.title, concat_ws(' | ', w.description, 'style: ' || w.style,
                                     'subject: ' || w.subject, 'mood: ' || w.mood,
                                     'prompt: ' || left(w.prompt, 600)),
                  wa.storage_path, w.ip_basis, w.ip_references,
                  (SELECT avg(f.rating) FROM artwork_feedback f WHERE f.artwork_id = w.id),
                  v.title, concat_ws(' | ', v.summary, v.body->>'description'),
                  a.brief, a.storage_path,
                  b.name, (SELECT bc.concept->>'positioning' FROM brand_concept bc
                           WHERE bc.brand_id = b.id ORDER BY version DESC LIMIT 1),
                  ch.name, ch.spec::text, ca.storage_path,
                  u.name, u.logline,
                  pa.product_kind, pa.placement, paa.storage_path, a.provider,
                  pw.ip_basis, pw.ip_references, pw.title, pw.id
           FROM collection_member m
           LEFT JOIN artwork w ON w.id = m.artwork_id
           LEFT JOIN asset wa ON wa.id = w.master_asset_id
           LEFT JOIN idea i ON i.id = m.idea_id
           LEFT JOIN idea_version v ON v.idea_id = i.id AND v.version = i.current_version
           LEFT JOIN asset a ON a.id = m.asset_id
           LEFT JOIN brand b ON b.id = m.brand_id
           LEFT JOIN character ch ON ch.id = m.character_id
           LEFT JOIN asset ca ON ca.id = ch.reference_asset_id
           LEFT JOIN universe u ON u.id = m.universe_id
           LEFT JOIN product_adaptation pa ON pa.id = m.adaptation_id
           LEFT JOIN asset paa ON paa.id = pa.asset_id
           LEFT JOIN artwork pw ON pw.id = pa.artwork_id
           WHERE m.collection_id = %s AND m.state = 'member'
             AND m.reference_role <> 'excluded'
             AND (%s::uuid[] IS NULL OR m.id = ANY(%s::uuid[]))
           ORDER BY m.position""",
        (project, member_ids or None, member_ids or None),
    ).fetchall()
    out: list[Reference] = []
    for r in rows:
        role, strength = r[9], float(r[10])
        if r[1]:
            out.append(
                Reference(
                    r[0],
                    "artwork",
                    r[1],
                    r[11],
                    r[12],
                    role,
                    strength,
                    r[13],
                    r[14],
                    list(r[15] or []),
                    float(r[16]) if r[16] is not None else None,
                )
            )
        elif r[2]:
            out.append(Reference(r[0], "idea", r[2], r[17] or "idea", r[18] or "", role, strength))
        elif r[3]:
            uploaded = r[31] == UPLOAD_PROVIDER
            out.append(
                Reference(
                    r[0],
                    "asset",
                    r[3],
                    "uploaded reference" if uploaded else "image",
                    r[19] or "",
                    role,
                    strength,
                    r[20],
                    # Someone else's image may be behind an upload: whatever is derived from it
                    # needs a rights review, never automatic clearance.
                    "reference_inspired" if uploaded else None,
                    [
                        {
                            "work": r[19] or "uploaded reference image",
                            "owner": "unknown",
                            "elements": "uploaded by a person as a reference",
                        }
                    ]
                    if uploaded
                    else [],
                )
            )
        elif r[4]:
            out.append(Reference(r[0], "brand", r[4], r[21], r[22] or "", role, strength))
        elif r[5]:
            out.append(
                Reference(
                    r[0], "character", r[5], r[23], (r[24] or "")[:800], role, strength, r[25]
                )
            )
        elif r[6]:
            out.append(Reference(r[0], "universe", r[6], r[26], r[27] or "", role, strength))
        elif r[7]:
            # An adaptation carries the IP of the artwork it was made from.
            out.append(
                Reference(
                    r[0],
                    "adaptation",
                    r[7],
                    f"{r[34] or 'artwork'} on {r[28]} {r[29]}",
                    "",
                    role,
                    strength,
                    r[30],
                    r[32],
                    list(r[33] or []),
                )
            )
        elif r[8]:
            out.append(Reference(r[0], "note", None, "creative direction", r[8], role, strength))
    out.sort(key=lambda x: (ROLE_ORDER.get(x.role, 9), -x.strength))
    return out


def image_references(refs: list[Reference], root: Path, limit: int = 4) -> list[Reference]:
    """References with an image file that exists, strongest roles first."""
    return [r for r in refs if r.image and (root / r.image).exists()][:limit]


IP_ORDER = {"fan_art": 4, "licensed": 3, "reference_inspired": 2, "public_domain": 1, "original": 0}


def inherited_ip(refs: list[Reference]) -> dict[str, Any] | None:
    """The IP basis derivative work inherits from its references. Fan art stays fan art;
    nothing derived is ever cleared for commercial use by the factory."""
    worst = max(
        (r for r in refs if r.ip_basis),
        key=lambda r: IP_ORDER[r.ip_basis or "original"],
        default=None,
    )
    if worst is None or worst.ip_basis in (None, "original", "public_domain"):
        return None
    refs_out: list[dict[str, Any]] = []
    for r in refs:
        refs_out.extend(r.ip_references)
    if not refs_out:
        refs_out = [{"work": worst.title, "owner": "unknown", "elements": "derived from"}]
    basis = "fan_art" if worst.ip_basis == "fan_art" else "reference_inspired"
    return {
        "basis": basis,
        "references": refs_out[:5],
        "commercial_status": "exploration_only" if basis == "fan_art" else "needs_rights_review",
    }


# Profiles ---------------------------------------------------------------------------------


def subject_key(kind: str, item: UUID) -> str:
    return f"{kind}:{item}"


def latest_profile(conn: psycopg.Connection, key: str) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT version, profile, source, visual, created_by, created_at, member_ids
           FROM creative_profile WHERE subject_key = %s ORDER BY version DESC LIMIT 1""",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return {
        "version": row[0],
        "profile": row[1],
        "source": row[2],
        "visual": row[3],
        "created_by": row[4],
        "created_at": row[5].isoformat(),
        "member_ids": row[6],
    }


def save_profile(
    conn: psycopg.Connection,
    business: UUID,
    kind: str,
    item: UUID,
    profile: dict[str, Any],
    *,
    source: str,
    by: str,
    visual: bool = False,
    member_ids: list[str] | None = None,
    operation_ids: list[str] | None = None,
) -> int:
    key = subject_key(kind, item)
    col = {
        "project": "collection_id",
        "artwork": "artwork_id",
        "idea": "idea_id",
        "brand": "brand_id",
    }[kind]
    row = conn.execute(
        f"""INSERT INTO creative_profile (business_id, {col}, subject_key, version, profile,
                source, visual, member_ids, operation_ids, created_by)
            VALUES (%s, %s, %s, (SELECT coalesce(max(version), 0) + 1 FROM creative_profile
                                 WHERE subject_key = %s), %s, %s, %s, %s, %s, %s)
            RETURNING version""",  # noqa: S608
        (
            business,
            item,
            key,
            key,
            Jsonb(profile),
            source,
            visual,
            Jsonb(member_ids or []),
            Jsonb(operation_ids or []),
            by,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101
    return int(row[0])


def local_profile(refs: list[Reference], palettes: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """What can be said without a model: measured colors and recurring words."""
    shares: dict[str, float] = {}
    for pal in palettes:
        for p in pal:
            shares[p["hex"]] = shares.get(p["hex"], 0.0) + float(p.get("share", 0))
    words: Counter[str] = Counter()
    for r in refs:
        for w in (r.title + " " + r.text).lower().replace("|", " ").split():
            w = w.strip(".,:;!?()\"'")
            if len(w) > 4:
                words[w] += 1
    return {
        "measured_palette": sorted(shares, key=lambda h: -shares[h])[:8],
        "recurring_words": [w for w, n in words.most_common(20) if n > 1],
        "member_count": len(refs),
        "image_count": sum(1 for r in refs if r.image),
    }


# Autonomous proposals (local, no model calls) ----------------------------------------------


def _artwork_tags(conn: psycopg.Connection, business: UUID) -> dict[UUID, set[str]]:
    rows = conn.execute(
        """SELECT t.artwork_id, t.kind || ':' || t.value FROM artwork_tag t
           JOIN artwork w ON w.id = t.artwork_id
           WHERE t.business_id = %s AND t.kind IN ('category', 'theme', 'subject', 'style')
             AND w.status NOT IN ('archived', 'rejected', 'quarantined')
             AND w.relation_to_parent IS DISTINCT FROM 'colorway'
           UNION ALL
           SELECT s.artwork_id, 'area:' || a.slug FROM area_assignment s
           JOIN creative_area a ON a.id = s.area_id
           JOIN artwork w ON w.id = s.artwork_id
           WHERE s.business_id = %s
             AND w.status NOT IN ('archived', 'rejected', 'quarantined')
             AND w.relation_to_parent IS DISTINCT FROM 'colorway'""",
        (business, business),
    ).fetchall()
    out: dict[UUID, set[str]] = {}
    for art, tag in rows:
        out.setdefault(art, set()).add(tag)
    return out


def propose(conn: psycopg.Connection, business: UUID, *, min_group: int = 3) -> dict[str, int]:
    """Propose new projects from artwork sharing tags, additions to existing projects, and
    related projects. Proposals wait for a person; nothing is moved on its own."""
    tags = _artwork_tags(conn, business)
    in_projects = {
        r[0]
        for r in conn.execute(
            """SELECT m.artwork_id FROM collection_member m JOIN collection c
               ON c.id = m.collection_id WHERE c.business_id = %s AND m.artwork_id IS NOT NULL
               AND c.status = 'active'""",
            (business,),
        )
    }
    made = Counter[str]()
    # 1. new projects: the most shared tags among artwork not yet in any project
    by_tag: dict[str, set[UUID]] = {}
    for art, ts in tags.items():
        if art in in_projects:
            continue
        for t in ts:
            if not t.startswith("subject:"):
                by_tag.setdefault(t, set()).add(art)
    for tag, arts in sorted(by_tag.items(), key=lambda kv: -len(kv[1]))[:8]:
        if len(arts) < min_group:
            continue
        label = tag.split(":", 1)[1]
        members = [{"kind": "artwork", "id": str(a)} for a in sorted(arts, key=str)[:24]]
        made["new_project"] += _proposal(
            conn,
            business,
            "new_project",
            f"{label.title()} collection",
            f"{len(arts)} pieces share '{label}' and are in no project yet.",
            members,
            f"new:{tag}:{len(arts)}",
        )
    # 2. additions and 3. relations, for active projects
    projects = conn.execute(
        """SELECT c.id, c.name, array_agg(m.artwork_id) FILTER (WHERE m.artwork_id IS NOT NULL)
           FROM collection c LEFT JOIN collection_member m ON m.collection_id = c.id
                AND m.state = 'member'
           WHERE c.business_id = %s AND c.status = 'active' AND c.kind <> 'collection'
           GROUP BY c.id, c.name""",
        (business,),
    ).fetchall()
    profile_tags: dict[UUID, Counter[str]] = {}
    for pid, name, arts in projects:
        counter: Counter[str] = Counter()
        for a in arts or []:
            counter.update(tags.get(a, set()))
        profile_tags[pid] = counter
        top = {t for t, n in counter.most_common(6) if n >= 2}
        if not top:
            continue
        members_set = set(arts or [])
        cands = [a for a, ts in tags.items() if a not in members_set and len(ts & top) >= 2]
        if cands:
            members = [{"kind": "artwork", "id": str(a)} for a in sorted(cands, key=str)[:12]]
            made["add_to_project"] += _proposal(
                conn,
                business,
                "add_to_project",
                f"Add {len(cands)} pieces to {name}",
                "They share at least two of the project's recurring tags: "
                + ", ".join(sorted(t.split(":", 1)[1] for t in top))
                + ".",
                members,
                f"add:{pid}:{len(cands)}",
                collection_id=pid,
            )
    for (a, an, _), (b, bn, _) in combinations(projects, 2):
        ta, tb = set(profile_tags[a]), set(profile_tags[b])
        if not ta or not tb:
            continue
        j = len(ta & tb) / len(ta | tb)
        if j >= 0.3:
            made["related_projects"] += _proposal(
                conn,
                business,
                "related_projects",
                f"{an} and {bn} are related",
                f"They share {len(ta & tb)} tags (overlap {j:.0%}).",
                [],
                f"rel:{min(str(a), str(b))}:{max(str(a), str(b))}",
                collection_id=a,
                related=b,
            )
    return dict(made)


def _proposal(
    conn: psycopg.Connection,
    business: UUID,
    kind: str,
    title: str,
    rationale: str,
    members: list[dict[str, str]],
    signature: str,
    *,
    collection_id: UUID | None = None,
    related: UUID | None = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO project_proposal (business_id, kind, collection_id,
               related_collection_id, title, rationale, members, signature)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        (
            business,
            kind,
            collection_id,
            related,
            title[:200],
            rationale[:600],
            Jsonb(members),
            signature,
        ),
    )
    return cur.rowcount


def suggest_exclusions(conn: psycopg.Connection, business: UUID, *, min_negative: int = 3) -> int:
    """Suggest excluding areas whose artwork keeps getting low ratings (1-2) and never a
    good one (4-5). A suggestion is never applied on its own: a person decides."""
    rows = conn.execute(
        """SELECT s.area_id, count(*) FILTER (WHERE f.rating <= 2),
                  count(*) FILTER (WHERE f.rating >= 4)
           FROM area_assignment s JOIN artwork_feedback f ON f.artwork_id = s.artwork_id
           WHERE s.business_id = %s GROUP BY s.area_id""",
        (business,),
    ).fetchall()
    excluded = {
        r[0]
        for r in conn.execute(
            "SELECT area_id FROM area_rule WHERE business_id = %s AND scope = 'global' "
            "AND effect = 'exclude' AND area_id IS NOT NULL",
            (business,),
        )
    }
    n = 0
    for area, neg, pos in rows:
        if neg >= min_negative and pos == 0 and area not in excluded:
            cur = conn.execute(
                """INSERT INTO exclusion_suggestion (business_id, area_id, reason, evidence)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (
                    business,
                    area,
                    f"{neg} low ratings and no good ones",
                    Jsonb({"low_ratings": neg, "good_ratings": pos}),
                ),
            )
            n += cur.rowcount
    return n
