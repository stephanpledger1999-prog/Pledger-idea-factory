"""Idea relationship graph endpoint, on a real database."""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.integration.test_api import _ids, client, setup_db  # noqa: F401 - fixtures

pytestmark = pytest.mark.integration


def _structure(conn: psycopg.Connection, idea: str, biz: UUID, signature: str) -> None:
    conn.execute(
        """INSERT INTO idea_structure (idea_id, business_id, archetype, personalization,
               object_count, audience_specificity, value_driver, novelty_axis, signature,
               labelled_by, prompt_version)
           VALUES (%s, %s, 'keepsake', 'name', 'one', 'segment', 'memory', 'material', %s,
                   't', 'v1')""",
        (idea, biz, signature),
    )


@pytest.fixture
def linked(client: TestClient, setup_db: UUID, db_url: str) -> dict[str, str]:  # noqa: F811
    ids = _ids(client)
    a, b, c = sorted(ids.values())
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            """INSERT INTO idea_edge (source_id, target_id, business_id, kind, score, created_by)
               VALUES (%s, %s, %s, 'similar_to', 0.81, 't')""",
            (a, b, setup_db),
        )
        _structure(conn, a, setup_db, "keepsake|name|one")
        _structure(conn, c, setup_db, "keepsake|name|one")
    return {"a": a, "b": b, "c": c}


def test_graph_lists_ideas_and_links(client: TestClient, linked: dict[str, str]) -> None:  # noqa: F811
    g = client.get("/api/graph").json()
    assert g["ideas_total"] == 3
    assert g["links_total"] == 1
    assert {n["id"] for n in g["nodes"]} == set(linked.values())
    # The best-connected ideas come first.
    assert g["nodes"][0]["id"] in {linked["a"], linked["b"]}
    assert [(e["source"], e["target"], e["kind"]) for e in g["edges"]] == [
        (linked["a"], linked["b"], "similar_to")
    ]
    degree = {n["id"]: n["degree"] for n in g["nodes"]}
    assert degree == {linked["a"]: 1, linked["b"]: 1, linked["c"]: 0}
    assert all(n["theme"] for n in g["nodes"])


def test_graph_structure_links(client: TestClient, linked: dict[str, str]) -> None:  # noqa: F811
    g = client.get("/api/graph", params={"structure": "true"}).json()
    same = [e for e in g["edges"] if e["kind"] == "same_structure"]
    assert len(same) == 1
    assert {same[0]["source"], same[0]["target"]} == {linked["a"], linked["c"]}


def test_graph_focus_and_filters(client: TestClient, linked: dict[str, str]) -> None:  # noqa: F811
    g = client.get("/api/graph", params={"focus": linked["b"]}).json()
    assert g["focus"] == linked["b"]
    assert [n["id"] for n in g["nodes"]] == [linked["b"], linked["a"]]
    # With structure links on, ideas sharing a structure stay in the neighbourhood.
    g = client.get("/api/graph", params={"focus": linked["c"], "structure": "true"}).json()
    assert {n["id"] for n in g["nodes"]} == set(linked.values())
    assert (
        client.get("/api/graph", params={"focus": linked["c"]}).json()["nodes"][0]["id"]
        == linked["c"]
    )
    assert len(client.get("/api/graph", params={"focus": linked["c"]}).json()["nodes"]) == 1
    assert client.get("/api/graph", params={"focus": str(uuid4())}).status_code == 404
    assert client.get("/api/graph", params={"layer": "production"}).json()["nodes"] == []
    assert client.get("/api/graph", params={"layer": "bogus"}).status_code == 422
    assert client.get("/api/graph", params={"limit": 5000}).status_code == 422
