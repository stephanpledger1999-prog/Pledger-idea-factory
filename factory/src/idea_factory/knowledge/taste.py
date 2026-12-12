"""Creative DNA (ADR 0030): what a person, a brand or a project likes and dislikes, aspect
by aspect, learned from feedback on real pieces.

Personal taste is not consumer demand: the text handed to the concept stage says so, and a
share of every batch is kept for exploration that ignores it.
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from uuid import UUID

import psycopg

ASPECTS: dict[str, str] = {
    "style": "Style",
    "subject": "Subject",
    "composition": "Composition",
    "typography": "Typography",
    "slogan": "Slogan",
    "palette": "Colour palette",
    "meaning": "Meaning",
    "emotional_impact": "Emotional impact",
    "product_suitability": "Fit for the product",
    "brand_potential": "Brand potential",
}
MIN_SIGNALS = 3  # below this a profile is too thin to steer anything
EXPLORE_SHARE = 1 / 3  # of the concepts written, kept free of taste


def _clip(s: Any, n: int = 120) -> str:
    return " ".join(str(s or "").split())[:n]


def aspect_value(aspect: str, art: dict[str, Any], concept: dict[str, Any] | None) -> str:
    """A short snapshot of one aspect of a piece."""
    b = art.get("brief") or {}
    c = concept or {}
    typo = b.get("typography") or {}
    if aspect == "style":
        return _clip(art.get("style") or b.get("style"))
    if aspect == "subject":
        return _clip(art.get("subject") or b.get("subject"))
    if aspect == "composition":
        return _clip(b.get("composition") or (c.get("fingerprint") or {}).get("composition"))
    if aspect == "typography":
        return _clip(typo.get("lettering") or (c.get("fingerprint") or {}).get("typography"))
    if aspect == "slogan":
        return _clip(typo.get("text") or (c.get("slogan") or {}).get("text"))
    if aspect == "palette":
        hexes = [str(p.get("hex")) for p in (art.get("palette") or [])[:5] if isinstance(p, dict)]
        return _clip(c.get("palette_direction") or b.get("palette_direction") or " ".join(hexes))
    if aspect == "meaning":
        return _clip(c.get("message") or b.get("message") or b.get("description"))
    if aspect == "emotional_impact":
        return _clip(
            c.get("emotional_objective") or b.get("emotional_objective") or art.get("mood")
        )
    if aspect == "product_suitability":
        return _clip(", ".join(str(a) for a in (art.get("product_applications") or [])[:4]))
    if aspect == "brand_potential":
        return _clip(c.get("core_idea") or art.get("title"))
    raise ValueError(f"unknown aspect {aspect}")


def record(
    conn: psycopg.Connection,
    business: UUID,
    artwork_id: UUID,
    *,
    actor: str,
    aspect: str,
    verdict: str,
    note: str = "",
    brand_id: UUID | None = None,
    project_id: UUID | None = None,
    tag: str | None = None,
    scope: str = "future",
    value: str | None = None,
    direction_id: UUID | None = None,
) -> str:
    """Store one like/dislike with a snapshot of the aspect. Returns the snapshot.

    A quick tag (Too cluttered, Would wear this, ...) is stored the same way, with the tag
    and its scope: 'future' steers the person's Creative DNA, 'project' only the project's,
    'design' only refinements of this one design."""
    row = conn.execute(
        """SELECT title, style, subject, mood, palette, brief, product_applications, brand_id
           FROM artwork WHERE id = %s""",
        (artwork_id,),
    ).fetchone()
    if row is None:
        raise LookupError("no such artwork")
    art = dict(
        zip(
            ("title", "style", "subject", "mood", "palette", "brief", "product_applications"),
            row[:7],
            strict=True,
        )
    )
    c = conn.execute(
        "SELECT concept FROM creative_concept WHERE artwork_id = %s LIMIT 1", (artwork_id,)
    ).fetchone()
    value = _clip(value) if value else aspect_value(aspect, art, c[0] if c else None)
    if not value and tag:
        # A quick tag is about the piece as a whole when the aspect left no snapshot.
        value = _clip(f"{art['title']} ({art['style'] or 'unknown style'})")
    value = value or "(none)"
    conn.execute(
        """INSERT INTO creative_feedback (business_id, artwork_id, actor, aspect, verdict, value,
                                          note, brand_id, project_id, tag, scope, direction_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (business, artwork_id, actor, aspect, verdict, value, note[:300],
         brand_id or row[7], project_id, tag, scope, direction_id),
    )  # fmt: skip
    return value


def profile(
    conn: psycopg.Connection,
    business: UUID,
    *,
    actor: str | None = None,
    brand_id: UUID | None = None,
    project_id: UUID | None = None,
    direction_id: UUID | None = None,
    limit: int = 400,
) -> dict[str, Any]:
    """Aspect -> liked and disliked values (most frequent first), from explicit feedback and,
    for a person, their star ratings (4-5 = liked style and subject, 1-2 = disliked)."""
    where: list[str] = ["business_id = %s"]
    params: list[object] = [business]
    # Feedback meant for one design never steers profiles; project-only feedback steers
    # only that project's.
    if direction_id:
        # Feedback given for one saved creative direction steers only that direction.
        where.append("scope = 'direction' AND direction_id = %s")
        params.append(direction_id)
    elif project_id:
        where.append("(scope = 'future' OR (scope = 'project' AND project_id = %s))")
        params.append(project_id)
    else:
        where.append("scope = 'future'")
    if actor:
        where.append("actor = %s")
        params.append(actor)
    if brand_id:
        where.append("brand_id = %s")
        params.append(brand_id)
    if project_id:
        # Tagged with the project, or about a piece that belongs to it (a member of the
        # project, or made by one of its runs): the buttons on an artwork page know no
        # project, so membership decides.
        where.append(
            """(project_id = %s OR artwork_id IN (
                   SELECT m.artwork_id FROM collection_member m
                    WHERE m.collection_id = %s AND m.artwork_id IS NOT NULL
                   UNION
                   SELECT o.artwork_id FROM generation_output o
                     JOIN generation_run r ON r.id = o.run_id
                    WHERE r.project_id = %s AND o.artwork_id IS NOT NULL))"""
        )
        params += [project_id, project_id, project_id]
    rows = conn.execute(
        f"""SELECT aspect, verdict, value, note FROM creative_feedback
            WHERE {" AND ".join(where)} ORDER BY created_at DESC LIMIT %s""",  # noqa: S608
        (*params, limit),
    ).fetchall()
    signals: list[tuple[str, str, str]] = [(r[0], r[1], r[2]) for r in rows if r[2] != "(none)"]
    notes = [str(r[3]) for r in rows if r[3]][:6]
    if actor and not brand_id and not project_id and not direction_id:
        for rating, style, subject in conn.execute(
            """SELECT f.rating, w.style, w.subject FROM artwork_feedback f
               JOIN artwork w ON w.id = f.artwork_id
               WHERE f.business_id = %s AND f.actor = %s AND f.rating IS NOT NULL
               ORDER BY f.created_at DESC LIMIT 200""",
            (business, actor),
        ):
            if rating in (3, None):
                continue
            verdict = "like" if rating >= 4 else "dislike"
            signals += [("style", verdict, _clip(style)), ("subject", verdict, _clip(subject))]
    out: dict[str, Any] = {"signals": len(signals), "aspects": {}, "notes": notes}
    for aspect in ASPECTS:
        likes = Counter(v for a, vd, v in signals if a == aspect and vd == "like" and v)
        dislikes = Counter(v for a, vd, v in signals if a == aspect and vd == "dislike" and v)
        if likes or dislikes:
            out["aspects"][aspect] = {
                "like": [[v, n] for v, n in likes.most_common(5)],
                "dislike": [[v, n] for v, n in dislikes.most_common(5)],
            }
    return out


def taste_text(profiles: list[tuple[str, dict[str, Any]]], explore_from: int, count: int) -> str:
    """The concept-stage note. Empty when no profile has enough signals."""
    blocks = []
    for who, p in profiles:
        if p["signals"] < MIN_SIGNALS:
            continue
        lines = []
        for aspect, v in p["aspects"].items():
            likes = "; ".join(x[0] for x in v["like"][:3])
            dislikes = "; ".join(x[0] for x in v["dislike"][:3])
            part = ASPECTS[aspect] + ":"
            if likes:
                part += f" likes {likes}."
            if dislikes:
                part += f" dislikes {dislikes}."
            lines.append(part)
        if p.get("notes"):
            lines.append("Their own words: " + " | ".join(p["notes"][:3]))
        if lines:
            blocks.append(f"{who}:\n- " + "\n- ".join(lines))
    if not blocks:
        return ""
    explore = (
        f" Concepts ref {explore_from} to {count - 1} are exploration: ignore these "
        "preferences on purpose and try directions they have not seen."
        if explore_from < count
        else ""
    )
    return (
        "Creative DNA (personal taste learned from feedback; it is not evidence of what "
        "customers will buy, so never let it replace a strong idea). Learn from the reasons, "
        "do not copy the liked pieces." + explore + "\n" + "\n".join(blocks)
    )


def explore_from(count: int) -> int:
    """First concept ref kept free of taste: about a third of the batch, at least one."""
    return count - max(1, round(count * EXPLORE_SHARE))


# Quick feedback as direction for the next batch (ADR 0033) ---------------------------------

# tag -> what the next concepts should do about it
TAG_GUIDANCE: dict[str, str] = {
    "too_literal": "interpret further from the words and the niche's obvious props; use "
    "symbol, metaphor, myth or mood",
    "too_cartoony": "no cartoon shapes, mascot energy or generic cel shading; draw with "
    "mature illustration craft",
    "too_childish": "adult proportions and a serious tone; nothing cute",
    "too_generic": "find the specific, unexpected idea instead of the familiar one",
    "too_cluttered": "fewer elements, one focal point, more negative space",
    "too_simple": "richer craft: layered depth, more detail in the linework",
    "too_much_gym": "keep training references to one subtle detail, or none",
    "needs_symbolism": "build on symbols, metaphor and myth rather than scenes",
    "more_mature": "more restraint, gravity and adult subject matter",
    "more_artistic": "a stronger point of view and printmaking or painterly craft; less "
    "commercial clip art",
    "wrong_style": "stay with the direction's chosen styles",
}
POSITIVE = ("more_like_this", "favorite", "would_wear")


def feedback_guidance(
    conn: psycopg.Connection,
    business: UUID,
    *,
    actor: str | None = None,
    direction_id: UUID | None = None,
    project_id: UUID | None = None,
    limit: int = 300,
) -> list[dict[str, Any]]:
    """Quick tags that steer the next batch: the person's own for all future work, those
    given for this creative direction, and those given in this project. Design-only tags
    never steer a batch. Most frequent first; liked pieces are named as examples."""
    ors: list[str] = []
    params: list[object] = [business]
    if actor:
        ors.append("(f.scope = 'future' AND f.actor = %s)")
        params.append(actor)
    if direction_id:
        ors.append("(f.scope = 'direction' AND f.direction_id = %s)")
        params.append(direction_id)
    if project_id:
        ors.append("(f.scope = 'project' AND f.project_id = %s)")
        params.append(project_id)
    if not ors:
        return []
    rows = conn.execute(
        f"""SELECT f.tag, f.scope, w.title, coalesce(w.style, ''), f.artwork_id
            FROM creative_feedback f JOIN artwork w ON w.id = f.artwork_id
            WHERE f.business_id = %s AND f.tag IS NOT NULL AND ({" OR ".join(ors)})
            ORDER BY f.created_at DESC LIMIT %s""",  # noqa: S608 - fixed clauses
        (*params, limit),
    ).fetchall()
    seen: set[tuple[str, str]] = set()
    counts: Counter[str] = Counter()
    scopes: dict[str, set[str]] = {}
    examples: list[dict[str, str]] = []
    for tag, scope, title, style, art in rows:
        # One vote per piece and tag (a tag may be stored for several aspects).
        if (tag, str(art)) in seen:
            continue
        seen.add((tag, str(art)))
        if tag in POSITIVE:
            if len(examples) < 4 and str(art) not in {e["id"] for e in examples}:
                examples.append({"id": str(art), "title": _clip(title, 80),
                                 "style": _clip(style, 80), "tag": tag})  # fmt: skip
            continue
        counts[tag] += 1
        scopes.setdefault(tag, set()).add(scope)
    from idea_factory.knowledge.directions import TAGS

    out: list[dict[str, Any]] = [
        {"tag": t, "label": TAGS[t][0], "count": n, "scopes": sorted(scopes[t]),
         "guidance": TAG_GUIDANCE[t]}
        for t, n in counts.most_common()
        if t in TAG_GUIDANCE
    ]  # fmt: skip
    for e in examples:
        out.append(
            {"tag": e["tag"], "label": TAGS[e["tag"]][0], "count": 1, "scopes": [],
             "guidance": f"liked: “{e['title']}”" + (f" ({e['style']})" if e["style"] else ""),
             "artwork_id": e["id"]}
        )  # fmt: skip
    return out


def feedback_text(items: list[dict[str, Any]]) -> str:
    """The block the reasoning stages read; empty without feedback."""
    fixes = [i for i in items if i["tag"] not in POSITIVE]
    liked = [i for i in items if i["tag"] in POSITIVE]
    if not (fixes or liked):
        return ""
    lines = ["Learned from the person's quick feedback (apply it to every concept):"]
    for i in fixes:
        lines.append(f"- {i['label']} ({i['count']}x): {i['guidance']}.")
    if liked:
        lines.append(
            "- Pieces they want more like (learn why they work, do not copy them): "
            + "; ".join(i["guidance"].removeprefix("liked: ") for i in liked)
            + "."
        )
    return "\n".join(lines)
