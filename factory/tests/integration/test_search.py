"""V-06: hybrid search behaviour and a 10,000-idea latency check."""

from __future__ import annotations

import io
import itertools
import random
import statistics
import time
import uuid
from uuid import UUID

import psycopg
import pytest

from idea_factory.knowledge.embeddings import HashingEmbedder, link_idea, to_pgvector
from idea_factory.knowledge.ideas import IdeaContent, Lane, Layer, Origin, create_idea, move_layer
from idea_factory.knowledge.search import SearchFilters, ensure_vector_index, search
from idea_factory.knowledge.themes import assign_themes
from tests.integration.helpers import ENV, make_business

pytestmark = pytest.mark.integration
EMB = HashingEmbedder()


def _idea(conn: psycopg.Connection, biz: UUID, title: str, summary: str) -> UUID:
    i = create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=IdeaContent(title=title, summary=summary, body={}),
        origin=Origin(created_by="test"),
    )
    link_idea(conn, i, EMB)
    return i


def test_hybrid_ranking_and_filters(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    board = _idea(
        conn, biz, "Engraved walnut anniversary board", "Cutting board with names and wedding date."
    )
    plaque = _idea(
        conn,
        biz,
        "Church donor recognition plaque",
        "Engraved plaque listing donors for a building campaign.",
    )
    _idea(conn, biz, "Glow trail markers", "Reflective markers for scout hikes.")
    hits = search(conn, biz, "anniversary cutting board", EMB)
    assert hits[0].idea_id == board
    assert hits[0].keyword_rank == 1
    assert hits[0].semantic_rank == 1

    move_layer(conn, plaque, Layer.QUALIFIED, reason="test", actor="t")
    only_q = search(conn, biz, "engraved", EMB, filters=SearchFilters(layers=["qualified"]))
    assert [h.idea_id for h in only_q] == [plaque]
    (theme,) = assign_themes(conn, board, ["Anniversary keepsakes"], actor="t")
    by_theme = search(conn, biz, "engraved", EMB, filters=SearchFilters(theme_id=theme))
    assert [h.idea_id for h in by_theme] == [board]


def test_duplicates_hidden_and_other_business_invisible(conn: psycopg.Connection) -> None:
    biz, other = make_business(conn), make_business(conn, "other")
    _idea(conn, biz, "Engraved walnut board", "Walnut board with names.")
    dup = _idea(conn, biz, "Engraved walnut board.", "Walnut board, with names")
    _idea(conn, other, "Engraved walnut board", "Walnut board with names.")
    hits = search(conn, biz, "walnut board", EMB)
    assert len(hits) == 1
    assert dup not in [h.idea_id for h in hits]
    assert (
        len(search(conn, biz, "walnut board", EMB, filters=SearchFilters(include_duplicates=True)))
        == 2
    )


ADJ = [
    "engraved",
    "personalized",
    "laser-cut",
    "printed",
    "embroidered",
    "etched",
    "custom",
    "monogrammed",
    "hand-lettered",
    "illustrated",
]
MAT = [
    "walnut",
    "maple",
    "slate",
    "acrylic",
    "leather",
    "glass",
    "steel",
    "canvas",
    "cork",
    "bamboo",
]
OBJ = [
    "board",
    "plaque",
    "tumbler",
    "ornament",
    "coaster",
    "sign",
    "journal",
    "keychain",
    "tote",
    "frame",
]
OCC = [
    "anniversary",
    "wedding",
    "memorial",
    "birthday",
    "graduation",
    "baptism",
    "retirement",
    "housewarming",
    "christmas",
    "teacher appreciation",
]


@pytest.mark.load
def test_ten_thousand_ideas_p95_under_one_second(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    combos = list(itertools.product(ADJ, MAT, OBJ, OCC))  # 10,000
    rng = random.Random(7)  # noqa: S311 - reproducible sample, not security
    ids = [uuid.uuid4() for _ in combos]
    titles = [f"{a.capitalize()} {m} {o} for {c}" for a, m, o, c in combos]
    vecs = EMB.embed([f"{t}\n{t} gift idea." for t in titles])

    def copy(table: str, cols: str, rows: list[tuple[object, ...]]) -> None:
        buf = io.StringIO("".join("\t".join(map(str, r)) + "\n" for r in rows))
        with conn.cursor().copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
            cp.write(buf.read())

    with conn.transaction():
        copy(
            "idea",
            "id, business_id, environment, lane, current_version",
            [(i, biz, ENV, "established", 1) for i in ids],
        )
        copy(
            "idea_version",
            "idea_id, business_id, version, title, summary, body, content_hash, created_by",
            [
                (i, biz, 1, t, f"{t} gift idea.", "{}", uuid.uuid4().hex, "load")
                for i, t in zip(ids, titles, strict=True)
            ],
        )
        copy(
            "embedding",
            "idea_id, business_id, version, model, dims, vec",
            [
                (i, biz, 1, EMB.name, EMB.dims, to_pgvector(v))
                for i, v in zip(ids, vecs, strict=True)
            ],
        )
    ensure_vector_index(conn, EMB.name, EMB.dims)
    conn.execute("ANALYZE")

    samples = rng.sample(range(len(combos)), 30)
    timings, found = [], 0
    for n in samples:
        _, m, o, c = combos[n]
        query = f"{m} {o} {c}"  # partial wording of the target
        start = time.perf_counter()
        hits = search(conn, biz, query, EMB, k=10)
        timings.append(time.perf_counter() - start)
        targets = {ids[j] for j, x in enumerate(combos) if x[1:] == (m, o, c)}
        found += bool(targets & {h.idea_id for h in hits})
    p95 = statistics.quantiles(timings, n=20)[-1]
    print(f"V-06 load: p95 {p95 * 1000:.0f} ms, found {found}/{len(samples)}")
    assert p95 < 1.0, f"p95 {p95:.3f}s"
    assert found / len(samples) >= 0.8


def test_keyword_search_matches_any_word(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    frame = _idea(conn, biz, "Anniversary star map frame", "Night sky print for a couple.")
    hits = search(conn, biz, "anniversary gift", None)
    assert [h.idea_id for h in hits] == [frame]
    assert hits[0].keyword_rank == 1
