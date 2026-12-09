"""Emergent themes with a full change log (V-03).

Themes are created automatically from the names generation suggests, matched to existing
themes by name or alias. Every create, rename, merge, retire and undo is a `theme_change`
row holding the theme's full state after the change, and memberships keep their start and
end times, so the taxonomy at any past moment can be rebuilt (`taxonomy_at`).

An idea with no open theme membership is "unsorted"; it stays visible and is picked up by
later theme discovery instead of being forced into a poor fit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

_SPACE = re.compile(r"\s+")


class ThemeError(ValueError):
    pass


def normalize_name(name: str) -> str:
    cleaned = _SPACE.sub(" ", name).strip()
    if not cleaned:
        raise ThemeError("theme name is empty")
    return cleaned[:60]


def _state(conn: psycopg.Connection, theme_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        "SELECT name, description, status, merged_into FROM theme WHERE id = %s", (theme_id,)
    ).fetchone()
    if row is None:
        raise ThemeError(f"no theme {theme_id}")
    return {
        "name": row[0],
        "description": row[1],
        "status": row[2],
        "merged_into": None if row[3] is None else str(row[3]),
    }


def _log(
    conn: psycopg.Connection,
    business_id: UUID,
    theme_id: UUID,
    kind: str,
    before: dict[str, Any] | None,
    after: dict[str, Any],
    *,
    actor: str,
    reason: str,
    undoes: int | None = None,
) -> int:
    row = conn.execute(
        """INSERT INTO theme_change (business_id, theme_id, kind, before, after, undoes, actor,
               reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            business_id,
            theme_id,
            kind,
            None if before is None else Jsonb(before),
            Jsonb(after),
            undoes,
            actor,
            reason,
        ),
    ).fetchone()
    assert row is not None  # noqa: S101 - INSERT ... RETURNING
    return int(row[0])


_STOP = frozenset({"and", "the", "for", "of", "a", "an", "to", "with", "&"})


def _name_vector(name: str) -> dict[str, float]:
    """Bag of word stems and character trigrams for comparing short theme names."""
    words = [w.rstrip("s") for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _STOP]
    joined = " ".join(words)
    feats: dict[str, float] = {}
    for w in words:
        feats[f"w:{w}"] = feats.get(f"w:{w}", 0.0) + 2.0
    for i in range(max(0, len(joined) - 2)):
        g = f"c:{joined[i : i + 3]}"
        feats[g] = feats.get(g, 0.0) + 1.0
    return feats


def name_similarity(a: str, b: str) -> float:
    va, vb = _name_vector(a), _name_vector(b)
    dot = sum(v * vb.get(k, 0.0) for k, v in va.items())
    na = sum(v * v for v in va.values()) ** 0.5
    nb = sum(v * v for v in vb.values()) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def closest_theme(
    conn: psycopg.Connection, business_id: UUID, name: str, threshold: float
) -> tuple[UUID, float] | None:
    """Most similar active theme by name or alias, if at or above `threshold`."""
    best: tuple[UUID, float] | None = None
    for theme_id, label in conn.execute(
        """SELECT t.id, t.name FROM theme t WHERE t.business_id = %s AND t.status = 'active'
           UNION ALL
           SELECT t.id, a.alias FROM theme t JOIN theme_alias a ON a.theme_id = t.id
           WHERE t.business_id = %s AND t.status = 'active'""",
        (business_id, business_id),
    ).fetchall():
        sim = name_similarity(name, label)
        if sim >= threshold and (best is None or sim > best[1]):
            best = (theme_id, sim)
    return best


def active_theme_names(conn: psycopg.Connection, business_id: UUID, limit: int = 40) -> list[str]:
    """Largest active themes first; shown to the generator so it reuses them."""
    return [
        r[0]
        for r in conn.execute(
            """SELECT t.name FROM theme t
               LEFT JOIN theme_membership m ON m.theme_id = t.id AND m.removed_at IS NULL
               WHERE t.business_id = %s AND t.status = 'active'
               GROUP BY t.id, t.name ORDER BY count(m.idea_id) DESC, t.name LIMIT %s""",
            (business_id, limit),
        ).fetchall()
    ]


def find_theme(conn: psycopg.Connection, business_id: UUID, name: str) -> UUID | None:
    """Active theme whose name or alias matches (case-insensitive); follows merges."""
    key = normalize_name(name).lower()
    row = conn.execute(
        """SELECT t.id, t.status, t.merged_into FROM theme t
           LEFT JOIN theme_alias a ON a.theme_id = t.id
           WHERE t.business_id = %s AND (lower(t.name) = %s OR lower(a.alias) = %s)
           ORDER BY (t.status = 'active') DESC, t.created_at LIMIT 1""",
        (business_id, key, key),
    ).fetchone()
    if row is None:
        return None
    theme_id, status, merged_into = row
    seen: set[UUID] = set()
    while status == "merged" and merged_into is not None and merged_into not in seen:
        seen.add(theme_id)
        theme_id = merged_into
        nxt = conn.execute(
            "SELECT status, merged_into FROM theme WHERE id = %s", (theme_id,)
        ).fetchone()
        if nxt is None:
            return None
        status, merged_into = nxt
    return theme_id if status == "active" else None


def create_theme(
    conn: psycopg.Connection,
    business_id: UUID,
    name: str,
    *,
    actor: str,
    reason: str,
    description: str = "",
) -> UUID:
    with conn.transaction():
        row = conn.execute(
            """INSERT INTO theme (business_id, name, description) VALUES (%s, %s, %s)
               RETURNING id""",
            (business_id, normalize_name(name), description),
        ).fetchone()
        assert row is not None  # noqa: S101
        theme_id: UUID = row[0]
        _log(
            conn,
            business_id,
            theme_id,
            "create",
            None,
            _state(conn, theme_id),
            actor=actor,
            reason=reason,
        )
    return theme_id


def assign_themes(
    conn: psycopg.Connection,
    idea_id: UUID,
    names: Sequence[str],
    *,
    actor: str,
    score: float | None = None,
    match_threshold: float = 0.7,
) -> list[UUID]:
    """Attach an idea to themes: exact name or alias first, then the most similar existing
    theme name at or above `match_threshold`, and only then a new theme."""
    row = conn.execute("SELECT business_id FROM idea WHERE id = %s", (idea_id,)).fetchone()
    if row is None:
        raise ThemeError(f"no idea {idea_id}")
    business_id: UUID = row[0]
    assigned: list[UUID] = []
    for raw in names:
        try:
            name = normalize_name(raw)
        except ThemeError:
            continue
        with conn.transaction():
            # Serialize theme creation per business and name, so two workers suggesting
            # the same new theme at once create it once.
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"theme:{business_id}:{name.lower()}",),
            )
            theme_id = find_theme(conn, business_id, name)
            if theme_id is None:
                near = closest_theme(conn, business_id, name, match_threshold)
                if near is not None:
                    theme_id = near[0]
                    conn.execute(
                        """INSERT INTO theme_alias (theme_id, alias) VALUES (%s, %s)
                           ON CONFLICT DO NOTHING""",
                        (theme_id, name),
                    )
            if theme_id is None:
                theme_id = create_theme(
                    conn, business_id, name, actor=actor, reason=f"suggested for idea {idea_id}"
                )
            conn.execute(
                """INSERT INTO theme_membership (idea_id, theme_id, business_id, score,
                       assigned_by)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (idea_id, theme_id) WHERE removed_at IS NULL DO NOTHING""",
                (idea_id, theme_id, business_id, score, actor),
            )
        if theme_id not in assigned:
            assigned.append(theme_id)
    return assigned


def rename_theme(
    conn: psycopg.Connection, theme_id: UUID, new_name: str, *, actor: str, reason: str
) -> int:
    with conn.transaction():
        before = _state_for_update(conn, theme_id)
        if before["status"] != "active":
            raise ThemeError("only an active theme can be renamed")
        conn.execute(
            "UPDATE theme SET name = %s WHERE id = %s", (normalize_name(new_name), theme_id)
        )
        conn.execute(
            "INSERT INTO theme_alias (theme_id, alias) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (theme_id, before["name"]),
        )
        return _log(
            conn,
            _business(conn, theme_id),
            theme_id,
            "rename",
            before,
            _state(conn, theme_id),
            actor=actor,
            reason=reason,
        )


def merge_themes(
    conn: psycopg.Connection, source: UUID, target: UUID, *, actor: str, reason: str
) -> int:
    """Move every open membership of `source` to `target`; `source` keeps its history."""
    if source == target:
        raise ThemeError("cannot merge a theme into itself")
    with conn.transaction():
        first, second = sorted([source, target])
        _state_for_update(conn, first)
        _state_for_update(conn, second)
        before = _state(conn, source)
        if before["status"] != "active" or _state(conn, target)["status"] != "active":
            raise ThemeError("both themes must be active to merge")
        business_id = _business(conn, source)
        if _business(conn, target) != business_id:
            raise ThemeError("themes belong to different businesses")
        moved = [
            r[0]
            for r in conn.execute(
                """UPDATE theme_membership SET removed_at = now()
                   WHERE theme_id = %s AND removed_at IS NULL RETURNING idea_id""",
                (source,),
            ).fetchall()
        ]
        for idea_id in moved:
            conn.execute(
                """INSERT INTO theme_membership (idea_id, theme_id, business_id, assigned_by)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (idea_id, theme_id) WHERE removed_at IS NULL DO NOTHING""",
                (idea_id, target, business_id, f"merge:{actor}"),
            )
        conn.execute(
            "UPDATE theme SET status = 'merged', merged_into = %s WHERE id = %s",
            (target, source),
        )
        conn.execute(
            "INSERT INTO theme_alias (theme_id, alias) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (target, before["name"]),
        )
        after = _state(conn, source) | {"moved_ideas": [str(i) for i in moved]}
        return _log(conn, business_id, source, "merge", before, after, actor=actor, reason=reason)


def undo_change(conn: psycopg.Connection, change_id: int, *, actor: str, reason: str) -> int:
    """Undo a rename or merge. The undo is itself a logged change."""
    with conn.transaction():
        row = conn.execute(
            """SELECT theme_id, kind, before, after FROM theme_change WHERE id = %s""",
            (change_id,),
        ).fetchone()
        if row is None:
            raise ThemeError(f"no theme change {change_id}")
        theme_id, kind, before, after = row
        if conn.execute("SELECT 1 FROM theme_change WHERE undoes = %s", (change_id,)).fetchone():
            raise ThemeError(f"change {change_id} was already undone")
        current = _state_for_update(conn, theme_id)
        business_id = _business(conn, theme_id)
        if kind == "rename":
            if current["name"] != after["name"]:
                raise ThemeError("the theme changed again since; undo the later change first")
            conn.execute("UPDATE theme SET name = %s WHERE id = %s", (before["name"], theme_id))
        elif kind == "merge":
            target = UUID(after["merged_into"])
            if current["status"] != "merged":
                raise ThemeError("the theme is no longer merged")
            conn.execute(
                "UPDATE theme SET status = 'active', merged_into = NULL WHERE id = %s",
                (theme_id,),
            )
            for idea in after.get("moved_ideas", []):
                conn.execute(
                    """UPDATE theme_membership SET removed_at = now()
                       WHERE idea_id = %s AND theme_id = %s AND removed_at IS NULL
                         AND assigned_by LIKE 'merge:%%'""",
                    (UUID(idea), target),
                )
                conn.execute(
                    """INSERT INTO theme_membership (idea_id, theme_id, business_id,
                           assigned_by) VALUES (%s, %s, %s, %s)
                       ON CONFLICT (idea_id, theme_id) WHERE removed_at IS NULL DO NOTHING""",
                    (UUID(idea), theme_id, business_id, f"undo:{actor}"),
                )
            conn.execute(
                "DELETE FROM theme_alias WHERE theme_id = %s AND alias = %s",
                (target, before["name"]),
            )
        else:
            raise ThemeError(f"undo is supported for rename and merge, not {kind}")
        return _log(
            conn,
            business_id,
            theme_id,
            "undo",
            current,
            _state(conn, theme_id),
            actor=actor,
            reason=reason,
            undoes=change_id,
        )


@dataclass(frozen=True)
class ThemeAt:
    id: UUID
    name: str
    status: str
    ideas: frozenset[UUID]


def taxonomy_at(conn: psycopg.Connection, business_id: UUID, at: datetime) -> list[ThemeAt]:
    """Themes and their members as they were at `at`, rebuilt from the change log."""
    states = conn.execute(
        """SELECT DISTINCT ON (theme_id) theme_id, after
           FROM theme_change WHERE business_id = %s AND created_at <= %s
           ORDER BY theme_id, created_at DESC, id DESC""",
        (business_id, at),
    ).fetchall()
    members: dict[UUID, set[UUID]] = {}
    for theme_id, idea_id in conn.execute(
        """SELECT theme_id, idea_id FROM theme_membership
           WHERE business_id = %s AND assigned_at <= %s
             AND (removed_at IS NULL OR removed_at > %s)""",
        (business_id, at, at),
    ).fetchall():
        members.setdefault(theme_id, set()).add(idea_id)
    return sorted(
        (
            ThemeAt(tid, after["name"], after["status"], frozenset(members.get(tid, set())))
            for tid, after in states
        ),
        key=lambda t: t.name.lower(),
    )


def unsorted_ideas(conn: psycopg.Connection, business_id: UUID) -> list[UUID]:
    return [
        r[0]
        for r in conn.execute(
            """SELECT i.id FROM idea i
               WHERE i.business_id = %s AND i.status = 'active'
                 AND NOT EXISTS (SELECT 1 FROM theme_membership m
                                 WHERE m.idea_id = i.id AND m.removed_at IS NULL)
               ORDER BY i.created_at""",
            (business_id,),
        ).fetchall()
    ]


def _business(conn: psycopg.Connection, theme_id: UUID) -> UUID:
    row = conn.execute("SELECT business_id FROM theme WHERE id = %s", (theme_id,)).fetchone()
    if row is None:
        raise ThemeError(f"no theme {theme_id}")
    return row[0]  # type: ignore[no-any-return]


def _state_for_update(conn: psycopg.Connection, theme_id: UUID) -> dict[str, Any]:
    conn.execute("SELECT 1 FROM theme WHERE id = %s FOR UPDATE", (theme_id,))
    return _state(conn, theme_id)


def consolidate_themes(
    conn: psycopg.Connection, business_id: UUID, *, threshold: float = 0.7, actor: str
) -> list[int]:
    """Merge each theme into the most similar larger theme whose name scores at or above
    `threshold`. Every merge is logged and can be undone with `undo_change`."""
    changes: list[int] = []
    rows = conn.execute(
        """SELECT t.id, t.name, count(m.idea_id) FROM theme t
           LEFT JOIN theme_membership m ON m.theme_id = t.id AND m.removed_at IS NULL
           WHERE t.business_id = %s AND t.status = 'active'
           GROUP BY t.id, t.name ORDER BY count(m.idea_id), t.created_at""",
        (business_id,),
    ).fetchall()
    size = {r[0]: int(r[2]) for r in rows}
    names = {r[0]: r[1] for r in rows}
    for theme_id, name, _ in rows:
        if theme_id not in names:
            continue
        best: tuple[UUID, float] | None = None
        for other, other_name in names.items():
            if other == theme_id or size[other] < size[theme_id]:
                continue
            sim = name_similarity(name, other_name)
            if sim >= threshold and (best is None or sim > best[1]):
                best = (other, sim)
        if best is None:
            continue
        changes.append(
            merge_themes(
                conn,
                theme_id,
                best[0],
                actor=actor,
                reason=f"name similarity {best[1]:.2f} to {names[best[0]]!r}",
            )
        )
        size[best[0]] += size.pop(theme_id)
        names.pop(theme_id)
    return changes
