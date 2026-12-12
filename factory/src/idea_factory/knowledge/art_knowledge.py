"""The artistic knowledge base (ADR 0032).

Entries are principles with their reasons (why it works, how to use it, when breaking it
works, how it fails, what it looks like in an image), linked to each other and to their
sources. The reasoning stages read them as material to think with; they are never pasted
into image prompts as style keywords.

Rules:
- Seed entries are written once per business and updated by a newer seed only while
  nobody has edited them (`updated_by = 'seed'`).
- People create, edit, review and retire entries. A model may only propose an entry
  (status 'proposed'); it is used after a person accepts it.
- Every entry shows its provenance: cited and reviewed, cited but not checked by a
  person, or uncited studio knowledge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

KINDS = (
    "principle", "composition", "color", "typography", "illustration", "drawing",
    "symbolism", "storytelling", "movement", "discipline", "aesthetic", "production",
    "pitfall",
)  # fmt: skip
KIND_LABELS = {
    "principle": "Design principles",
    "composition": "Composition",
    "color": "Colour",
    "typography": "Typography and lettering",
    "illustration": "Illustration techniques",
    "drawing": "Drawing, anatomy and light",
    "symbolism": "Symbols and metaphor",
    "storytelling": "Storytelling and humour",
    "movement": "Art and design movements",
    "discipline": "Design disciplines",
    "aesthetic": "Contemporary and subcultural aesthetics",
    "production": "Production-aware art",
    "pitfall": "Pitfalls and clichés",
}
LINK_KINDS = (
    "influenced_by", "reacts_against", "pairs_with", "contrasts_with", "part_of", "uses",
    "evokes", "risks", "alternative_to", "related",
)  # fmt: skip
LINK_LABELS = {
    "influenced_by": "influenced by",
    "reacts_against": "reacts against",
    "pairs_with": "pairs with",
    "contrasts_with": "contrasts with",
    "part_of": "part of",
    "uses": "uses",
    "evokes": "evokes",
    "risks": "risks",
    "alternative_to": "alternative to",
    "related": "related to",
}
# Fundamentals every study should be able to reach, whatever the brief says.
CORE_KINDS = frozenset({"principle", "composition", "color", "typography", "pitfall"})
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,60}$")
PROVENANCE = {
    "reviewed": "Reviewed by {who}",
    "cited": "Curated by Claude from cited literature, not checked by a person",
    "uncited": "Claude's own studio knowledge or observation; no source yet",
    "person": "Added by {who}",
    "proposed": "Proposed by the model; not used until a person accepts it",
}


@dataclass(frozen=True)
class Entry:
    key: str
    kind: str
    name: str
    summary: str
    why_it_works: str = ""
    how_to_use: str = ""
    when_to_break: str = ""
    failure_modes: str = ""
    visual_signals: tuple[str, ...] = ()
    vocabulary: tuple[str, ...] = ()
    suits: tuple[str, ...] = ()
    status: str = "active"
    origin: str = "seed"
    cited: bool = False
    reviewed_by: str | None = None
    created_by: str = "seed"
    _text: str = field(default="", compare=False, repr=False)

    def provenance(self) -> str:
        if self.status == "proposed":
            return PROVENANCE["proposed"]
        if self.reviewed_by:
            return PROVENANCE["reviewed"].format(who=self.reviewed_by)
        if self.origin == "person":
            return PROVENANCE["person"].format(who=self.created_by)
        return PROVENANCE["cited"] if self.cited else PROVENANCE["uncited"]


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not s or not s[0].isalpha():
        s = "k_" + s
    return s[:60]


# Seeding ----------------------------------------------------------------------------------


def ensure_seed(conn: psycopg.Connection, business: UUID) -> int:
    """Write the starting knowledge once per business and seed revision. Returns how many
    entries were written or updated (0 when already current)."""
    from idea_factory.knowledge import art_seed as seed

    # Entries a person edited or reviewed are theirs now; only untouched ones follow the seed.
    row = conn.execute(
        """SELECT count(*), COALESCE(min(seed_version) FILTER (
                   WHERE updated_by = 'seed' AND reviewed_by IS NULL), %s)
           FROM art_knowledge WHERE business_id = %s AND origin = 'seed'""",
        (seed.SEED_VERSION, business),
    ).fetchone()
    have, oldest = (int(row[0]), int(row[1])) if row else (0, 0)
    if have >= len(seed.NODES) and oldest >= seed.SEED_VERSION:
        return 0
    with conn.transaction():
        for key, s in seed.SOURCES.items():
            conn.execute(
                """INSERT INTO art_source (business_id, key, title, author, year, publisher,
                       kind, url, url_checked_on, origin, created_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'seed', 'seed')
                   ON CONFLICT (business_id, key) DO UPDATE SET
                     title = EXCLUDED.title, author = EXCLUDED.author, year = EXCLUDED.year,
                     publisher = EXCLUDED.publisher, kind = EXCLUDED.kind, url = EXCLUDED.url,
                     url_checked_on = EXCLUDED.url_checked_on
                   WHERE art_source.origin = 'seed'""",
                (business, key, s["title"], s.get("author", ""), s.get("year"),
                 s.get("publisher", ""), s["kind"], s.get("url"), s.get("url_checked_on")),
            )  # fmt: skip
        written: set[str] = set()
        for nd in seed.NODES:
            got = conn.execute(
                """INSERT INTO art_knowledge (business_id, key, kind, name, summary,
                       why_it_works, how_to_use, when_to_break, failure_modes,
                       visual_signals, vocabulary, suits, status, origin, seed_version,
                       created_by, updated_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', 'seed',
                           %s, 'seed', 'seed')
                   ON CONFLICT (business_id, key) DO UPDATE SET
                     kind = EXCLUDED.kind, name = EXCLUDED.name, summary = EXCLUDED.summary,
                     why_it_works = EXCLUDED.why_it_works, how_to_use = EXCLUDED.how_to_use,
                     when_to_break = EXCLUDED.when_to_break,
                     failure_modes = EXCLUDED.failure_modes,
                     visual_signals = EXCLUDED.visual_signals,
                     vocabulary = EXCLUDED.vocabulary, suits = EXCLUDED.suits,
                     seed_version = EXCLUDED.seed_version, updated_at = now()
                   WHERE art_knowledge.origin = 'seed' AND art_knowledge.updated_by = 'seed'
                     AND art_knowledge.reviewed_by IS NULL
                     AND COALESCE(art_knowledge.seed_version, 0) < EXCLUDED.seed_version
                   RETURNING key""",
                (business, nd["key"], nd["kind"], nd["name"], nd["summary"],
                 nd["why_it_works"], nd["how_to_use"], nd["when_to_break"],
                 nd["failure_modes"], nd["visual_signals"], nd["vocabulary"], nd["suits"],
                 seed.SEED_VERSION),
            ).fetchone()  # fmt: skip
            if got:
                written.add(nd["key"])
        for nd in seed.NODES:
            if nd["key"] not in written:
                continue
            for source, locator in nd["cites"]:
                conn.execute(
                    """INSERT INTO art_knowledge_citation (business_id, knowledge_key,
                           source_key, locator) VALUES (%s, %s, %s, %s)
                       ON CONFLICT DO NOTHING""",
                    (business, nd["key"], source, locator),
                )
            for kind, to, note in nd["links"]:
                conn.execute(
                    """INSERT INTO art_knowledge_link (business_id, from_key, to_key, kind,
                           note, origin) VALUES (%s, %s, %s, %s, %s, 'seed')
                       ON CONFLICT DO NOTHING""",
                    (business, nd["key"], to, kind, note),
                )
    return len(written)


# Reading ----------------------------------------------------------------------------------


def load(
    conn: psycopg.Connection, business: UUID, statuses: tuple[str, ...] = ("active",)
) -> list[Entry]:
    rows = conn.execute(
        """SELECT k.key, k.kind, k.name, k.summary, k.why_it_works, k.how_to_use,
                  k.when_to_break, k.failure_modes, k.visual_signals, k.vocabulary, k.suits,
                  k.status, k.origin, k.reviewed_by, k.created_by,
                  EXISTS (SELECT 1 FROM art_knowledge_citation c
                          WHERE c.business_id = k.business_id AND c.knowledge_key = k.key)
           FROM art_knowledge k
           WHERE k.business_id = %s AND k.status = ANY(%s)
           ORDER BY k.kind, k.key""",
        (business, list(statuses)),
    ).fetchall()
    out = []
    for r in rows:
        text = " ".join(
            [r[2], r[3], " ".join(r[9] or []), " ".join(r[10] or [])]
        ).lower()  # fmt: skip
        out.append(
            Entry(
                key=r[0], kind=r[1], name=r[2], summary=r[3], why_it_works=r[4],
                how_to_use=r[5], when_to_break=r[6], failure_modes=r[7],
                visual_signals=tuple(r[8] or []), vocabulary=tuple(r[9] or []),
                suits=tuple(r[10] or []), status=r[11], origin=r[12], reviewed_by=r[13],
                created_by=r[14], cited=bool(r[15]), _text=text,
            )
        )  # fmt: skip
    return out


_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "you", "are", "was",
    "were", "but", "not", "all", "any", "can", "our", "their", "them", "they", "its", "it's",
    "about", "what", "when", "where", "which", "who", "how", "why", "make", "made", "more",
    "most", "some", "very", "just", "like", "also", "only", "than", "then", "there", "here",
    "each", "every", "one", "two", "three", "new", "art", "artwork", "design", "designs",
    "piece", "pieces",
})  # fmt: skip


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", text.lower())
    out = set()
    for w in words:
        w = w.strip("'")
        if len(w) < 3 or w in _STOP:
            continue
        out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def relevance(entry: Entry, text: str, tokens: set[str] | None = None) -> float:
    """How strongly a request's words point at an entry (vocabulary and suits phrases
    count most, then the name, then the summary)."""
    low = text.lower()
    toks = tokens if tokens is not None else _tokens(text)
    score = 0.0
    for phrase in (*entry.vocabulary, *entry.suits):
        p = phrase.lower().strip()
        if len(p) >= 3 and re.search(rf"\b{re.escape(p)}", low):
            score += 3.0
    name_t = _tokens(entry.name)
    score += 2.0 * len(toks & name_t)
    score += 0.5 * len(toks & (_tokens(entry.summary) - name_t))
    return score


def rank(
    entries: list[Entry],
    text: str,
    *,
    pinned: tuple[str, ...] | list[str] = (),
    avoided: tuple[str, ...] | list[str] = (),
    limit: int = 100,
    per_kind: int = 2,
) -> list[Entry]:
    """The entries a study should see: pinned ones first, then the most relevant, with
    the fundamentals favoured and at least `per_kind` of every kind so no area of
    knowledge disappears just because the brief did not name it."""
    avoid = set(avoided)
    pool = [e for e in entries if e.key not in avoid]
    pin = [e for e in pool if e.key in set(pinned)]
    toks = _tokens(text)
    scored = sorted(
        ((relevance(e, text, toks) + (1.5 if e.kind in CORE_KINDS else 0.0), e) for e in pool
         if e not in pin),
        key=lambda x: (-x[0], x[1].kind, x[1].key),
    )  # fmt: skip
    chosen: list[Entry] = list(pin)
    seen = {e.key for e in chosen}
    for kind in KINDS:
        for _s, e in [x for x in scored if x[1].kind == kind][:per_kind]:
            if e.key not in seen:
                chosen.append(e)
                seen.add(e.key)
    for _s, e in scored:
        if len(chosen) >= max(limit, len(pin)):
            break
        if e.key not in seen:
            chosen.append(e)
            seen.add(e.key)
    order = {k: i for i, k in enumerate(KINDS)}
    return sorted(chosen, key=lambda e: (e.key not in set(pinned), order.get(e.kind, 99), e.key))


def catalog(entries: list[Entry]) -> str:
    """One line per entry, grouped by kind, for a study prompt."""
    lines: list[str] = []
    kind = ""
    for e in entries:
        if e.kind != kind:
            kind = e.kind
            lines.append(f"[{KIND_LABELS.get(kind, kind)}]")
        first = e.summary.split(". ")[0].rstrip(".")
        lines.append(f"- {e.key}: {e.name}. {first[:180]}.")
    return "\n".join(lines)


def digest(entries: dict[str, Entry], keys: list[str], *, limit: int = 10) -> str:
    """The full reasoning of a few entries, for concept, direction and critique prompts."""
    parts = []
    for k in list(dict.fromkeys(keys))[:limit]:
        e = entries.get(k)
        if e is None:
            continue
        lines = [f"{e.name} ({e.key}): {e.summary}"]
        if e.why_it_works:
            lines.append(f"  Why it works: {e.why_it_works}")
        if e.how_to_use:
            lines.append(f"  How to use: {e.how_to_use}")
        if e.when_to_break:
            lines.append(f"  When breaking it works: {e.when_to_break}")
        if e.failure_modes:
            lines.append(f"  How it fails: {e.failure_modes}")
        parts.append("\n".join(lines))
    return "\n".join(parts)


def signals(entries: dict[str, Entry], keys: list[str], *, limit: int = 12) -> str:
    """What a critic can look for in the image for each entry."""
    lines = []
    for k in list(dict.fromkeys(keys))[:limit]:
        e = entries.get(k)
        if e is None:
            continue
        look = "; ".join(e.visual_signals) or e.summary
        fail = f" Fails when: {e.failure_modes}" if e.failure_modes else ""
        lines.append(f"- {e.key} ({e.name}): look for {look}.{fail}")
    return "\n".join(lines)


def valid_keys(keys: Any, known: set[str], limit: int) -> list[str]:
    """Known entry keys from a model's list, in order, without repeats."""
    out: list[str] = []
    for k in keys if isinstance(keys, list) else []:
        k = str(k).strip()
        if k in known and k not in out:
            out.append(k)
        if len(out) >= limit:
            break
    return out


# Writing from the pipeline ------------------------------------------------------------------


def save_study(
    conn: psycopg.Connection,
    business: UUID,
    *,
    run_id: UUID | None,
    batch_key: str,
    understanding: dict[str, Any],
    research: dict[str, Any],
    version: str,
) -> UUID:
    row = conn.execute(
        """INSERT INTO creative_study (business_id, run_id, batch_key, understanding,
               research, version)
           VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (batch_key) DO UPDATE SET batch_key = EXCLUDED.batch_key
           RETURNING id""",
        (business, run_id, batch_key, Jsonb(understanding), Jsonb(research), version),
    ).fetchone()
    assert row is not None  # noqa: S101
    return UUID(str(row[0]))


def _uuid(v: Any) -> UUID | None:
    return v if isinstance(v, UUID) or v is None else UUID(str(v))


def record_uses(conn: psycopg.Connection, business: UUID, uses: list[dict[str, Any]]) -> int:
    """Store which entries a stage used. Unknown keys are skipped; repeats add nothing."""
    made = 0
    for u in uses:
        got = conn.execute(
            """INSERT INTO art_knowledge_use (business_id, knowledge_key, stage, batch_key,
                   run_id, concept_id, artwork_id, note)
               SELECT %s::uuid, %s::text, %s::text, %s::text, %s::uuid, %s::uuid, %s::uuid,
                      %s::text
               WHERE EXISTS (SELECT 1 FROM art_knowledge WHERE business_id = %s AND key = %s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (business, u["key"], u["stage"], u.get("batch_key", ""),
             _uuid(u.get("run_id")), _uuid(u.get("concept_id")), _uuid(u.get("artwork_id")),
             str(u.get("note", ""))[:300], business, u["key"]),
        ).fetchone()  # fmt: skip
        made += 1 if got else 0
    return made


def artwork_context(conn: psycopg.Connection, artwork_id: UUID) -> dict[str, Any]:
    """The concept and creative study an artwork came from. A revision has no concept of
    its own, so its parents are followed (a few levels) to the original."""
    current: UUID | None = artwork_id
    for _ in range(6):
        if current is None:
            break
        row = conn.execute(
            """SELECT w.parent_artwork_id, w.brief->>'concept_id',
                      (SELECT c.id FROM creative_concept c WHERE c.artwork_id = w.id
                       ORDER BY c.created_at LIMIT 1)
               FROM artwork w WHERE w.id = %s""",
            (current,),
        ).fetchone()
        if row is None:
            break
        concept_id = row[1] or (str(row[2]) if row[2] else None)
        if concept_id:
            c = conn.execute(
                "SELECT id, batch_key, concept FROM creative_concept WHERE id = %s",
                (UUID(concept_id),),
            ).fetchone()
            if c is None:
                break
            s = conn.execute(
                "SELECT understanding, research FROM creative_study WHERE batch_key = %s",
                (c[1],),
            ).fetchone()
            return {
                "concept_id": str(c[0]),
                "batch_key": c[1],
                "concept": c[2] or {},
                "study": {"understanding": s[0], **(s[1] or {})} if s else None,
            }
        current = row[0]
    return {"concept_id": None, "batch_key": None, "concept": {}, "study": None}


def link_artwork(conn: psycopg.Connection, concept_id: UUID, artwork_id: UUID) -> None:
    """Uses recorded for a concept belong to the artwork it became."""
    conn.execute(
        """UPDATE art_knowledge_use SET artwork_id = %s
           WHERE concept_id = %s AND artwork_id IS NULL""",
        (artwork_id, concept_id),
    )


def propose(
    conn: psycopg.Connection, business: UUID, items: list[dict[str, Any]], by: str
) -> list[str]:
    """Entries a model suggested: stored as 'proposed' for a person to accept or retire."""
    keys: list[str] = []
    for it in items[:3]:
        if it.get("kind") not in KINDS:
            continue
        key = slug(str(it.get("name", "")))
        if not KEY_RE.match(key):
            continue
        got = conn.execute(
            """INSERT INTO art_knowledge (business_id, key, kind, name, summary, why_it_works,
                   status, origin, created_by, updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, 'proposed', 'model', %s, %s)
               ON CONFLICT DO NOTHING RETURNING key""",
            (business, key, it["kind"], str(it["name"])[:120], str(it.get("summary", ""))[:600],
             str(it.get("why_it_works", ""))[:800], by, by),
        ).fetchone()  # fmt: skip
        if got:
            keys.append(key)
    return keys


# People's editing -----------------------------------------------------------------------------

EDITABLE = (
    "kind", "name", "summary", "why_it_works", "how_to_use", "when_to_break",
    "failure_modes", "visual_signals", "vocabulary", "suits",
)  # fmt: skip


def entry_row(conn: psycopg.Connection, business: UUID, key: str) -> dict[str, Any] | None:
    r = conn.execute(
        """SELECT key, kind, name, summary, why_it_works, how_to_use, when_to_break,
                  failure_modes, visual_signals, vocabulary, suits, status, origin,
                  reviewed_by, reviewed_at, created_by, updated_by, created_at, updated_at
           FROM art_knowledge WHERE business_id = %s AND key = %s""",
        (business, key),
    ).fetchone()
    if r is None:
        return None
    cols = (
        "key", "kind", "name", "summary", "why_it_works", "how_to_use", "when_to_break",
        "failure_modes", "visual_signals", "vocabulary", "suits", "status", "origin",
        "reviewed_by", "reviewed_at", "created_by", "updated_by", "created_at", "updated_at",
    )  # fmt: skip
    out = dict(zip(cols, r, strict=True))
    for k in ("reviewed_at", "created_at", "updated_at"):
        out[k] = out[k].isoformat() if out[k] else None
    return out


def detail(conn: psycopg.Connection, business: UUID, key: str) -> dict[str, Any] | None:
    row = entry_row(conn, business, key)
    if row is None:
        return None
    cites = conn.execute(
        """SELECT s.key, s.title, s.author, s.year, s.publisher, s.kind, s.url,
                  s.url_checked_on, c.locator
           FROM art_knowledge_citation c
           JOIN art_source s ON s.business_id = c.business_id AND s.key = c.source_key
           WHERE c.business_id = %s AND c.knowledge_key = %s ORDER BY s.year NULLS LAST""",
        (business, key),
    ).fetchall()
    links = conn.execute(
        """SELECT l.from_key, l.to_key, l.kind, l.note, k.name, k.kind, k.status
           FROM art_knowledge_link l
           JOIN art_knowledge k ON k.business_id = l.business_id
                AND k.key = CASE WHEN l.from_key = %s THEN l.to_key ELSE l.from_key END
           WHERE l.business_id = %s AND (l.from_key = %s OR l.to_key = %s)
           ORDER BY l.kind, k.name""",
        (key, business, key, key),
    ).fetchall()
    uses = conn.execute(
        """SELECT stage, count(*), count(DISTINCT artwork_id) FROM art_knowledge_use
           WHERE business_id = %s AND knowledge_key = %s GROUP BY stage""",
        (business, key),
    ).fetchall()
    kept = conn.execute(
        """SELECT count(DISTINCT u.artwork_id) FROM art_knowledge_use u
           JOIN artwork w ON w.id = u.artwork_id
           WHERE u.business_id = %s AND u.knowledge_key = %s
             AND w.status IN ('shortlisted', 'favorite')""",
        (business, key),
    ).fetchone()
    e = Entry(
        key=row["key"], kind=row["kind"], name=row["name"], summary=row["summary"],
        status=row["status"], origin=row["origin"], cited=bool(cites),
        reviewed_by=row["reviewed_by"], created_by=row["created_by"],
    )  # fmt: skip
    return {
        **row,
        "kind_label": KIND_LABELS.get(row["kind"], row["kind"]),
        "provenance": e.provenance(),
        "sources": [
            {"key": c[0], "title": c[1], "author": c[2], "year": c[3], "publisher": c[4],
             "kind": c[5], "url": c[6], "url_checked_on": c[7].isoformat() if c[7] else None,
             "locator": c[8]}
            for c in cites
        ],
        "links": [
            {"direction": "out" if lk[0] == key else "in",
             "key": lk[1] if lk[0] == key else lk[0], "kind": lk[2],
             "label": LINK_LABELS.get(lk[2], lk[2]), "note": lk[3], "name": lk[4],
             "entry_kind": lk[5], "status": lk[6]}
            for lk in links
        ],
        "uses": {u[0]: {"times": int(u[1]), "artworks": int(u[2])} for u in uses},
        "kept_artworks": int(kept[0]) if kept else 0,
    }  # fmt: skip


def listing(
    conn: psycopg.Connection,
    business: UUID,
    *,
    kind: str | None = None,
    status: str | None = None,
    q: str = "",
) -> list[dict[str, Any]]:
    where = ["k.business_id = %s"]
    params: list[Any] = [business]
    if kind:
        where.append("k.kind = %s")
        params.append(kind)
    if status:
        where.append("k.status = %s")
        params.append(status)
    else:
        where.append("k.status <> 'retired'")
    if q.strip():
        where.append(
            "(k.name ILIKE %s OR k.summary ILIKE %s OR array_to_string(k.vocabulary, ' ') "
            "ILIKE %s OR k.key ILIKE %s)"
        )
        like = f"%{q.strip()}%"
        params += [like, like, like, like]
    rows = conn.execute(
        f"""SELECT k.key, k.kind, k.name, k.summary, k.status, k.origin, k.reviewed_by,
                   k.created_by,
                   (SELECT count(*) FROM art_knowledge_citation c
                     WHERE c.business_id = k.business_id AND c.knowledge_key = k.key),
                   (SELECT count(*) FROM art_knowledge_use u
                     WHERE u.business_id = k.business_id AND u.knowledge_key = k.key)
            FROM art_knowledge k WHERE {" AND ".join(where)}
            ORDER BY array_position(%s::text[], k.kind), k.name""",  # noqa: S608
        (*params, list(KINDS)),
    ).fetchall()
    out = []
    for r in rows:
        e = Entry(
            key=r[0], kind=r[1], name=r[2], summary=r[3], status=r[4], origin=r[5],
            reviewed_by=r[6], created_by=r[7], cited=bool(r[8]),
        )  # fmt: skip
        out.append(
            {"key": r[0], "kind": r[1], "kind_label": KIND_LABELS.get(r[1], r[1]),
             "name": r[2], "summary": r[3], "status": r[4], "origin": r[5],
             "reviewed": bool(r[6]), "sources": int(r[8]), "uses": int(r[9]),
             "provenance": e.provenance()}
        )  # fmt: skip
    return out


def _clean_list(v: Any, n: int = 12, size: int = 120) -> list[str]:
    return [str(x).strip()[:size] for x in (v or []) if str(x).strip()][:n]


def save(
    conn: psycopg.Connection,
    business: UUID,
    data: dict[str, Any],
    by: str,
    *,
    key: str | None = None,
) -> str:
    """Create (no key) or edit an entry as a person. Editing a seed entry keeps it from
    being overwritten by a later seed; editing a proposal does not accept it."""
    fields = {k: data[k] for k in EDITABLE if k in data and data[k] is not None}
    if "kind" in fields and fields["kind"] not in KINDS:
        raise ValueError(f"unknown kind {fields['kind']!r}")
    for k in ("visual_signals", "vocabulary", "suits"):
        if k in fields:
            fields[k] = _clean_list(fields[k])
    if key is None:
        name = str(fields.get("name", "")).strip()
        if len(name) < 3 or len(str(fields.get("summary", "")).strip()) < 10:
            raise ValueError("an entry needs a name and a summary")
        new_key = slug(str(data.get("key") or name))
        if not KEY_RE.match(new_key):
            raise ValueError("choose a name that starts with a letter")
        got = conn.execute(
            """INSERT INTO art_knowledge (business_id, key, kind, name, summary, why_it_works,
                   how_to_use, when_to_break, failure_modes, visual_signals, vocabulary,
                   suits, status, origin, created_by, updated_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', 'person',
                       %s, %s)
               ON CONFLICT DO NOTHING RETURNING key""",
            (business, new_key, fields.get("kind", "principle"), name,
             fields.get("summary", ""), fields.get("why_it_works", ""),
             fields.get("how_to_use", ""), fields.get("when_to_break", ""),
             fields.get("failure_modes", ""), fields.get("visual_signals", []),
             fields.get("vocabulary", []), fields.get("suits", []), by, by),
        ).fetchone()  # fmt: skip
        if got is None:
            raise ValueError(f"an entry called {new_key!r} already exists")
        return new_key
    if entry_row(conn, business, key) is None:
        raise LookupError("no such entry")
    if fields:
        sets = ", ".join(f"{k} = %s" for k in fields)
        conn.execute(
            f"""UPDATE art_knowledge SET {sets}, updated_by = %s, updated_at = now()
                WHERE business_id = %s AND key = %s""",  # noqa: S608
            (*fields.values(), by, business, key),
        )
    return key


def set_status(conn: psycopg.Connection, business: UUID, key: str, status: str, by: str) -> None:
    """Accept a proposal ('active'), retire an entry, or bring one back."""
    if status not in ("active", "retired"):
        raise ValueError("status is active or retired")
    got = conn.execute(
        """UPDATE art_knowledge SET status = %s, updated_by = %s, updated_at = now()
           WHERE business_id = %s AND key = %s RETURNING key""",
        (status, by, business, key),
    ).fetchone()
    if got is None:
        raise LookupError("no such entry")


def mark_reviewed(conn: psycopg.Connection, business: UUID, key: str, by: str) -> None:
    got = conn.execute(
        """UPDATE art_knowledge SET reviewed_by = %s, reviewed_at = now()
           WHERE business_id = %s AND key = %s AND status <> 'proposed' RETURNING key""",
        (by, business, key),
    ).fetchone()
    if got is None:
        raise LookupError("no such entry (or it is still a proposal: accept it first)")


def add_link(
    conn: psycopg.Connection, business: UUID, from_key: str, to_key: str, kind: str,
    note: str = "",
) -> None:  # fmt: skip
    if kind not in LINK_KINDS:
        raise ValueError(f"unknown relation {kind!r}")
    if from_key == to_key:
        raise ValueError("an entry cannot relate to itself")
    for k in (from_key, to_key):
        if entry_row(conn, business, k) is None:
            raise LookupError(f"no entry {k!r}")
    conn.execute(
        """INSERT INTO art_knowledge_link (business_id, from_key, to_key, kind, note, origin)
           VALUES (%s, %s, %s, %s, %s, 'person')
           ON CONFLICT (business_id, from_key, to_key, kind) DO UPDATE SET note = EXCLUDED.note""",
        (business, from_key, to_key, kind, note[:300]),
    )


def remove_link(
    conn: psycopg.Connection, business: UUID, from_key: str, to_key: str, kind: str
) -> None:
    conn.execute(
        """DELETE FROM art_knowledge_link
           WHERE business_id = %s AND from_key = %s AND to_key = %s AND kind = %s""",
        (business, from_key, to_key, kind),
    )


def _same_name(a: str, b: str) -> bool:
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def _source_key(
    conn: psycopg.Connection, business: UUID, name: str, title: str, author: str
) -> str:
    """The key of the source with this title and author: its existing key, or the first
    free one from the slug of `name` (then `_2`, `_3` and so on)."""
    base = slug(name)[:56]
    if base == "k_":  # nothing sluggable (e.g. a title in another script)
        base = "k_source"
    for n in range(1, 1000):
        candidate = base if n == 1 else f"{base}_{n}"
        row = conn.execute(
            "SELECT title, author FROM art_source WHERE business_id = %s AND key = %s",
            (business, candidate),
        ).fetchone()
        if row is None or (_same_name(row[0], title) and _same_name(row[1] or "", author)):
            return candidate
    raise ValueError("too many sources with this name")


def add_source(
    conn: psycopg.Connection,
    business: UUID,
    key: str,
    data: dict[str, Any],
    by: str,
) -> str:
    """Cite a source for an entry. The source is the existing one with the same title and
    author, or a new one created from `data` (with a key of its own: two different sources
    whose names slug alike never share a key, so one citation never stands for the other)."""
    if entry_row(conn, business, key) is None:
        raise LookupError("no such entry")
    title = str(data.get("title", "")).strip()[:300]
    if not title:
        raise ValueError("a source needs a title")
    author = str(data.get("author", "")).strip()[:200]
    kind = data.get("kind") or "book"
    if kind not in ("book", "article", "museum", "reference", "person", "observation"):
        raise ValueError("unknown source kind")
    url = str(data.get("url") or "").strip() or None
    if url and not url.startswith(("https://", "http://")):
        raise ValueError("a link must start with https://")
    skey = _source_key(conn, business, str(data.get("key") or f"{author} {title}"), title, author)
    conn.execute(
        """INSERT INTO art_source (business_id, key, title, author, year, publisher, kind, url,
               origin, created_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'person', %s) ON CONFLICT DO NOTHING""",
        (business, skey, title, author, data.get("year"),
         str(data.get("publisher", ""))[:200], kind, url, by),
    )  # fmt: skip
    conn.execute(
        """INSERT INTO art_knowledge_citation (business_id, knowledge_key, source_key, locator)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (business_id, knowledge_key, source_key)
           DO UPDATE SET locator = EXCLUDED.locator""",
        (business, key, skey, str(data.get("locator", ""))[:200]),
    )
    return skey
