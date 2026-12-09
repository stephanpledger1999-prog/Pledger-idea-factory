"""V-04, V-05 mechanics: near-duplicates and relationship edges on ingest."""

from __future__ import annotations

from uuid import UUID

import psycopg
import pytest

from idea_factory.knowledge.embeddings import HashingEmbedder, Thresholds, link_idea
from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea, load_idea
from tests.integration.helpers import ENV, make_business

pytestmark = pytest.mark.integration
EMB = HashingEmbedder()


def _idea(conn: psycopg.Connection, biz: UUID, title: str, summary: str) -> UUID:
    return create_idea(
        conn,
        business_id=biz,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=IdeaContent(title=title, summary=summary, body={}),
        origin=Origin(created_by="test"),
    )


def test_duplicate_variant_and_unrelated(conn: psycopg.Connection) -> None:
    biz = make_business(conn)
    original = _idea(
        conn,
        biz,
        "Engraved walnut anniversary board",
        "Walnut cutting board engraved with names and wedding date.",
    )
    link_idea(conn, original, EMB)
    dup = _idea(
        conn,
        biz,
        "Engraved walnut anniversary board!",
        "Walnut cutting board, engraved with names and wedding date",
    )
    assert link_idea(conn, dup, EMB).duplicate_of == original
    assert load_idea(conn, dup).status == "duplicate"

    variant = _idea(
        conn,
        biz,
        "Engraved maple anniversary board",
        "Maple serving board engraved with names and wedding date.",
    )
    result = link_idea(conn, variant, EMB, Thresholds(duplicate=0.99, variant=0.6, similar=0.4))
    assert result.duplicate_of is None
    assert (original, "variant_of") in [(t, k) for t, k, _ in result.edges]

    unrelated = _idea(conn, biz, "Glow trail markers", "Reflective markers for scout hikes.")
    assert link_idea(conn, unrelated, EMB).edges == []


def test_models_and_businesses_are_never_mixed(conn: psycopg.Connection) -> None:
    biz, other = make_business(conn), make_business(conn, "other")
    a = _idea(conn, biz, "Engraved walnut board", "Walnut board with names.")
    link_idea(conn, a, EMB)
    b = _idea(conn, other, "Engraved walnut board", "Walnut board with names.")
    assert link_idea(conn, b, EMB).duplicate_of is None  # other business
    c = _idea(conn, biz, "Engraved walnut board", "Walnut board with names.")
    assert link_idea(conn, c, HashingEmbedder(256)).duplicate_of is None  # other model
