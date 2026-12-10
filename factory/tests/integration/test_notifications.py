"""Notifications and new-content tracking (ADR 0022, migration 0015), against a real
database. One test per acceptance criterion where possible (N-01 … N-14)."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from idea_factory.api import notifications as nf
from idea_factory.api.app import create_app
from idea_factory.api.jobs import _notify_job_end
from idea_factory.api.models import Job
from tests.integration.test_api import H, client, setup_db  # noqa: F401 - fixtures
from tests.integration.test_api_artwork import _artwork

pytestmark = pytest.mark.integration


def summary(c: TestClient, who: str) -> dict[str, Any]:
    r = c.get("/api/notifications/summary", params={"operator": who})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def notes(c: TestClient, who: str, **params: Any) -> list[dict[str, Any]]:
    r = c.get("/api/notifications", params={"operator": who, **params})
    assert r.status_code == 200, r.text
    return r.json()["items"]  # type: ignore[no-any-return]


def seen(c: TestClient, who: str, items: list[tuple[str, Any]], read: bool = True) -> None:
    body = {"actor": who, "items": [{"type": t, "id": str(i)} for t, i in items], "read": read}
    r = c.post("/api/notifications/seen", json=body, headers=H)
    assert r.status_code == 200, r.text


@pytest.fixture
def conn(db_url: str, setup_db: UUID) -> Iterator[psycopg.Connection]:  # noqa: F811
    with psycopg.connect(db_url, autocommit=True) as c:
        yield c


def _brand(conn: psycopg.Connection, biz: UUID, name: str) -> UUID:
    row = conn.execute(
        "INSERT INTO brand (workspace_id, business_id, name, lifecycle_stage) "
        "SELECT workspace_id, id, %s, 'concept' FROM business WHERE id = %s RETURNING id",
        (name, biz),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def _project(c: TestClient, name: str, who: str = "Stephan") -> str:
    r = c.post("/api/projects", json={"actor": who, "name": name, "kind": "project"}, headers=H)
    assert r.status_code == 200, r.text
    return str(r.json()["id"])


def _add_member(conn: psycopg.Connection, biz: UUID, project: str, artwork: UUID) -> None:
    conn.execute(
        """INSERT INTO collection_member (collection_id, business_id, artwork_id, added_by)
           VALUES (%s, %s, %s, 'factory')""",
        (project, biz, artwork),
    )


# N-02 (and N-11): the three ideas made by setup are new for both people, in one group.
def test_ideas_update_the_idea_library_counter(client: TestClient) -> None:  # noqa: F811
    for who in ("Stephan", "Dani"):
        s = summary(client, who)
        assert s["counters"]["ideas"] == 3
    ideas = [n for n in notes(client, "Stephan") if n["kind"] == "idea_generated"]
    assert len(ideas) == 1
    assert ideas[0]["count"] == 3
    assert ideas[0]["title"] == "3 new ideas"
    page = client.get("/api/ideas", params={"viewer": "Stephan"}).json()
    assert all(i["is_new"] for i in page["items"])


# N-01: storing artwork updates the Artwork Library counter.
def test_artwork_updates_the_artwork_counter(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    assert summary(client, "Stephan")["counters"].get("artwork", 0) == 0
    _artwork(conn, setup_db, "Fox at dusk")
    _artwork(conn, setup_db, "Owl at dawn")
    s = summary(client, "Stephan")
    assert s["counters"]["artwork"] == 2
    art = [n for n in notes(client, "Dani") if n["kind"] == "artwork_generated"]
    assert art[0]["count"] == 2


# N-03: a new brand updates the Brand Incubator counter.
def test_brand_updates_the_brand_counter(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    brand = _brand(conn, setup_db, "PR or Die Trying")
    s = summary(client, "Dani")
    assert s["counters"]["brands"] == 1
    assert s["brands"][str(brand)] == 1
    art = _artwork(conn, setup_db, "Bar path")
    conn.execute(
        "SELECT notify_content(%s, 'artwork_generated', 'artwork', %s, 'x', 'brand-art', NULL, %s)",
        (setup_db, art, brand),
    )
    assert summary(client, "Dani")["brands"][str(brand)] == 2


# N-04: content added to a project updates that project's counter; the person who made
# the project by hand doesn't get it as "new", the other person does.
def test_project_content_updates_the_project_counter(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    pid = _project(client, "Gym drops")
    st, dani = summary(client, "Stephan"), summary(client, "Dani")
    assert st["counters"].get("projects", 0) == 0
    assert dani["counters"]["projects"] == 1
    for i in range(10):
        art = _artwork(conn, setup_db, f"Design {i}")
        _add_member(conn, setup_db, pid, art)
    st = summary(client, "Stephan")
    assert st["projects"][pid] == 10
    group = [n for n in notes(client, "Stephan") if n["kind"] == "project_content"]
    assert group[0]["title"] == "10 new items in Gym drops"
    assert group[0]["link"] == f"/projects?id={pid}"


# N-05: notifications reach an open window without a refresh (Server-Sent Events).
def test_stream_pushes_new_counts(
    client: TestClient,  # noqa: F811
    db_url: str,
    setup_db: UUID,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(nf, "STREAM_SECONDS", 4)
    monkeypatch.setattr(nf, "WAIT_SECONDS", 1.0)

    def later() -> None:
        time.sleep(1.5)
        with psycopg.connect(db_url, autocommit=True) as c2:
            _artwork(c2, setup_db, "Arrives live")

    t = threading.Thread(target=later)
    t.start()
    counts = []
    with client.stream("GET", "/api/notifications/stream", params={"operator": "Dani"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                import json

                counts.append(json.loads(line[6:])["counters"].get("artwork", 0))
    t.join()
    assert counts[0] == 0
    assert counts[-1] == 1


# N-06: a notification links to its content; a batch opens exactly its items.
def test_notification_links_open_the_content(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    art = _artwork(conn, setup_db, "Single piece")
    single = next(n for n in notes(client, "Stephan") if n["kind"] == "artwork_generated")
    assert single["link"] == f"/artwork?id={art}"
    group = next(n for n in notes(client, "Stephan") if n["kind"] == "idea_generated")
    assert group["link"] == f"/ideas?notification={group['id']}"
    batch = client.get(
        f"/api/notifications/{group['id']}/items", params={"operator": "Stephan"}
    ).json()
    assert len(batch["items"]) == 3
    page = client.get("/api/ideas", params={"notification": group["id"]}).json()
    assert {i["id"] for i in page["items"]} == {str(i["id"]) for i in batch["items"]}


# N-07 and N-09: opening an item clears it for that person only.
def test_viewing_clears_unread_for_that_person_only(client: TestClient) -> None:  # noqa: F811
    ideas = client.get("/api/ideas").json()["items"]
    seen(client, "Stephan", [("idea", ideas[0]["id"])])
    assert summary(client, "Stephan")["counters"]["ideas"] == 2
    assert summary(client, "Dani")["counters"]["ideas"] == 3
    page = client.get("/api/ideas", params={"viewer": "Stephan"}).json()
    flags = {i["id"]: i["is_new"] for i in page["items"]}
    assert flags[ideas[0]["id"]] is False
    viewed = client.get("/api/ideas", params={"viewer": "Stephan", "show": "viewed"}).json()
    assert [i["id"] for i in viewed["items"]] == [ideas[0]["id"]]
    new = client.get("/api/ideas", params={"viewer": "Stephan", "show": "new"}).json()
    assert len(new["items"]) == 2
    # Reading the group notification leaves its items' own state alone.
    group = next(n for n in notes(client, "Stephan") if n["kind"] == "idea_generated")
    r = client.post(
        "/api/notifications/read", json={"actor": "Stephan", "ids": [group["id"]]}, headers=H
    )
    assert r.status_code == 200
    assert summary(client, "Stephan")["counters"]["ideas"] == 2


# N-08: bulk read and unread.
def test_bulk_mark_read_and_unread(client: TestClient) -> None:  # noqa: F811
    ids = [i["id"] for i in client.get("/api/ideas").json()["items"]]
    seen(client, "Dani", [("idea", i) for i in ids])
    assert summary(client, "Dani")["counters"].get("ideas", 0) == 0
    seen(client, "Dani", [("idea", i) for i in ids[:2]], read=False)
    assert summary(client, "Dani")["counters"]["ideas"] == 2
    r = client.post(
        "/api/notifications/section-read", json={"actor": "Dani", "section": "ideas"}, headers=H
    )
    assert r.status_code == 200
    assert r.json()["counters"].get("ideas", 0) == 0
    r = client.post("/api/notifications/read", json={"actor": "Dani", "all": True}, headers=H)
    assert r.json()["unread"] == 0


# N-10: state lives in the database, so a restarted app shows the same.
def test_state_survives_an_app_restart(client: TestClient, tmp_path: Path) -> None:  # noqa: F811
    ids = [i["id"] for i in client.get("/api/ideas").json()["items"]]
    seen(client, "Stephan", [("idea", ids[0])])
    before = summary(client, "Stephan")
    with TestClient(create_app(ui_dir=tmp_path / "x"), base_url="http://127.0.0.1") as again:
        after = summary(again, "Stephan")
    assert after["counters"] == before["counters"]
    assert after["unread_notifications"] == before["unread_notifications"]


# N-11: a big batch in one job is one notification; items keep their own state.
def test_large_batch_is_grouped(
    client: TestClient,  # noqa: F811
    db_url: str,
    setup_db: UUID,  # noqa: F811
) -> None:
    with psycopg.connect(db_url, autocommit=True, options="-c app.job_id=abc123") as c2:
        for i in range(100):
            _artwork(c2, setup_db, f"Batch {i}")
    group = [n for n in notes(client, "Stephan") if n["kind"] == "artwork_generated"]
    assert len(group) == 1
    assert group[0]["count"] == 100
    assert group[0]["title"] == "100 new artworks"
    page = client.get("/api/artwork", params={"notification": group[0]["id"], "limit": 200}).json()
    assert page["total"] == 100
    seen(client, "Stephan", [("artwork", page["items"][0]["id"])])
    assert summary(client, "Stephan")["counters"]["artwork"] == 99


# N-12: a retried or recovered write adds no second notification.
def test_retries_do_not_duplicate(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    art = _artwork(conn, setup_db, "Once")
    for _ in range(3):  # a workflow step replayed after a crash records the same thing
        conn.execute(
            "SELECT notify_content(%s, 'artwork_generated', 'artwork', %s, 'Once')",
            (setup_db, art),
        )
    pid = _project(client, "Retry project")
    _add_member(conn, setup_db, pid, art)
    conn.execute("DELETE FROM collection_member WHERE collection_id = %s", (pid,))
    _add_member(conn, setup_db, pid, art)
    group = [n for n in notes(client, "Dani") if n["kind"] == "artwork_generated"]
    assert group[0]["count"] == 1
    members = [n for n in notes(client, "Dani") if n["kind"] == "project_content"]
    assert members[0]["count"] == 1
    n = conn.execute("SELECT count(*) FROM content_event WHERE entity_id = %s", (art,)).fetchone()
    assert n is not None
    assert n[0] == 3  # artwork + two membership rows (re-add after removal is new)


# N-13: muting a project or category hides its updates for that person only.
def test_mute_respects_preferences(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    pid = _project(client, "Muted project", who="Dani")
    r = client.put(
        "/api/notifications/follows",
        json={"actor": "Stephan", "target_type": "project", "target_id": pid, "mode": "mute"},
        headers=H,
    )
    assert r.status_code == 200
    assert r.json()[0]["name"] == "Muted project"
    art = _artwork(conn, setup_db, "Quiet piece")
    _add_member(conn, setup_db, pid, art)
    assert pid not in summary(client, "Stephan")["projects"]
    assert not [n for n in notes(client, "Stephan") if n["kind"] == "project_content"]
    assert summary(client, "Dani")["projects"][pid] == 1
    # Mute a category: its ideas stop counting.
    themes = client.get("/api/themes").json()
    theme = next(t for t in themes["themes"] if t["ideas"] > 0)
    client.put(
        "/api/notifications/follows",
        json={"actor": "Stephan", "target_type": "theme", "target_id": theme["id"], "mode": "mute"},
        headers=H,
    )
    assert summary(client, "Stephan")["counters"]["ideas"] == 3 - theme["ideas"]
    # Turning a category of notification off hides it; critical alerts still show.
    prefs = client.get("/api/notifications/preferences", params={"operator": "Stephan"}).json()
    prefs["categories"]["creative"] = False
    r = client.put(
        "/api/notifications/preferences", json={"actor": "Stephan", "prefs": prefs}, headers=H
    )
    assert r.status_code == 200
    assert not [n for n in notes(client, "Stephan") if n["category"] == "creative"]
    assert [n for n in notes(client, "Dani") if n["category"] == "creative"]


# Codex review: following a category marks its notifications as followed; an idea a
# person marked unread stops counting once its category is muted.
def test_category_follow_and_mute_cover_unread_items(client: TestClient) -> None:  # noqa: F811
    themes = client.get("/api/themes").json()
    theme = next(t for t in themes["themes"] if t["ideas"] > 0)
    put = {"actor": "Stephan", "target_type": "theme", "target_id": theme["id"]}
    client.put("/api/notifications/follows", json=put | {"mode": "follow"}, headers=H)
    followed = notes(client, "Stephan", show="following")
    assert any(n["kind"] == "idea_generated" for n in followed)
    page = client.get("/api/ideas", params={"theme": theme["id"]}).json()
    idea = page["items"][0]["id"]
    seen(client, "Stephan", [("idea", idea)])
    body = {"actor": "Stephan", "items": [{"type": "idea", "id": idea}], "read": False}
    body["section"] = "ideas"
    client.post("/api/notifications/seen", json=body, headers=H)
    before = summary(client, "Stephan")["counters"]["ideas"]
    client.put("/api/notifications/follows", json=put | {"mode": "mute"}, headers=H)
    assert summary(client, "Stephan")["counters"]["ideas"] == before - theme["ideas"]
    unread = client.get(
        "/api/notifications/unread", params={"operator": "Stephan", "section": "ideas"}
    ).json()
    assert idea not in {i["id"] for i in unread["items"]}


# Codex review: "Load older" follows the list's order even when an old group grows.
def test_paging_follows_update_order(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    for i in range(4):
        conn.execute(
            "SELECT notify_operation(%s, %s, 'job_done', %s, '', %s)",
            ("development", setup_db, f"Job {i}", f"page-test-{i}"),
        )
    # A new idea joins the setup's idea group, which moves above the newer jobs.
    conn.execute(
        "SELECT notify_content(%s, 'idea_generated', 'idea', %s, 'Late idea')",
        (setup_db, uuid.uuid4()),
    )
    full = [n["id"] for n in notes(client, "Dani", limit=200)]
    paged: list[int] = []
    cursor: int | None = None
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor is not None:
            params["before"] = cursor
        page = notes(client, "Dani", **params)
        if not page:
            break
        paged += [n["id"] for n in page]
        cursor = page[-1]["id"]
    assert paged == full


# Codex review: searching inside a batch or with a show filter keeps the filter.
def test_idea_search_keeps_batch_and_show_filters(client: TestClient) -> None:  # noqa: F811
    group = next(n for n in notes(client, "Stephan") if n["kind"] == "idea_generated")
    everything = client.get("/api/ideas", params={"q": "sign"}).json()["items"]
    one = everything[0]["id"]
    seen(client, "Stephan", [("idea", one)])
    found = client.get(
        "/api/ideas", params={"q": "sign", "viewer": "Stephan", "show": "viewed"}
    ).json()["items"]
    assert [i["id"] for i in found] == [one]
    batch = client.get("/api/ideas", params={"q": "sign", "notification": group["id"]}).json()
    assert batch["items"]
    assert {i["id"] for i in batch["items"]} <= {i["id"] for i in everything}
    none = client.get("/api/ideas", params={"q": "sign", "notification": 999999}).json()
    assert none["items"] == []


# Codex review: a new revision of an item already in a group makes the group unread again
# without counting the item twice.
def test_new_revision_refreshes_its_group(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    item = uuid.uuid4()
    for v in (1, 2):
        conn.execute(
            "SELECT notify_content(%s, 'idea_developed', 'idea', %s, %s, %s)",
            (setup_db, item, f"Developed v{v}", f"dev:{item}:{v}"),
        )
    group = next(n for n in notes(client, "Dani") if n["kind"] == "idea_developed")
    assert group["count"] == 1
    client.post("/api/notifications/read", json={"actor": "Dani", "ids": [group["id"]]}, headers=H)
    conn.execute(
        "SELECT notify_content(%s, 'idea_developed', 'idea', %s, 'Developed v3', %s)",
        (setup_db, item, f"dev:{item}:3"),
    )
    again = next(n for n in notes(client, "Dani") if n["kind"] == "idea_developed")
    assert again["id"] == group["id"]
    assert again["count"] == 1
    assert not again["read"]
    assert again["description"] == "Developed v3"


# Codex review: retention removes only notifications everyone has read.
def test_retention_keeps_unread_notifications(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    for name in ("Old read", "Old unread"):
        conn.execute(
            "SELECT notify_operation(%s, %s, 'job_done', %s, '', %s)",
            ("development", setup_db, name, name),
        )
    ids = {
        n["description"] or n["title"]: n["id"]
        for n in notes(client, "Stephan", limit=200)
        if n["kind"] == "job_done"
    }
    read_id = next(v for k, v in ids.items() if "Old read" in k)
    for who in ("Stephan", "Dani"):
        client.post("/api/notifications/read", json={"actor": who, "ids": [read_id]}, headers=H)
    conn.execute(
        "UPDATE notification SET updated_at = now() - interval '400 days' WHERE kind = 'job_done'"
    )
    conn.execute(
        "UPDATE notification_read SET read_at = now() - interval '399 days'"
        " WHERE notification_id = %s",
        (read_id,),
    )
    conn.execute("SELECT notification_prune(%s, %s)", (365, ["Stephan", "Dani"]))
    left = [n for n in notes(client, "Dani", limit=200) if n["kind"] == "job_done"]
    assert len(left) == 1
    assert left[0]["id"] != read_id
    assert not left[0]["read"]


# Codex review: characters in a batch link to their own universe.
def test_character_batch_links_to_universe(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    world = uuid.uuid4()
    for name in ("Ava", "Bo"):
        conn.execute(
            "SELECT notify_content(%s, 'character_created', 'character', %s, %s,"
            " NULL, NULL, NULL, %s)",
            (setup_db, uuid.uuid4(), name, world),
        )
    group = next(n for n in notes(client, "Dani") if n["kind"] == "character_created")
    assert group["link"] == f"/universes?id={world}"
    batch = client.get(
        f"/api/notifications/{group['id']}/items", params={"operator": "Dani"}
    ).json()
    assert {i["link"] for i in batch["items"]} == {f"/universes?id={world}"}


# Codex review: a group keeps every scope apart, its detail follows the latest event, and
# "all new here" in the Artwork Library covers colour versions; topics open their niche.
def test_group_scope_detail_sections_and_topic_links(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    brand = _brand(conn, setup_db, "Shared brand")
    worlds = [uuid.uuid4(), uuid.uuid4()]
    for w in worlds:
        conn.execute(
            "SELECT notify_content(%s, 'artwork_generated', 'artwork', %s, 'Piece',"
            " NULL, NULL, %s, %s)",
            (setup_db, uuid.uuid4(), brand, w),
        )
    groups = [n for n in notes(client, "Dani") if n["kind"] == "artwork_generated"]
    assert len(groups) == 2
    for detail in ("first error", "second error"):
        conn.execute(
            "SELECT notification_add('development', %s, 'ai_call_failed', NULL, NULL, 'Call',"
            " %s, NULL, NULL, NULL, NULL, NULL, NULL, NULL)",
            (setup_db, detail),
        )
    failed = next(n for n in notes(client, "Dani") if n["kind"] == "ai_call_failed")
    assert "second error" in failed["description"]
    assert "first error" not in failed["description"]
    conn.execute(
        "SELECT notify_content(%s, 'artwork_version', 'artwork', %s, 'Colourway')",
        (setup_db, uuid.uuid4()),
    )
    assert summary(client, "Dani")["counters"]["artwork_versions"] == 1
    r = client.post(
        "/api/notifications/section-read",
        json={"actor": "Dani", "section": "artwork"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["counters"].get("artwork_versions", 0) == 0
    conn.execute(
        """INSERT INTO art_topic (business_id, name, niche, category, spec, ip_basis, resonance)
           VALUES (%s, 'Kettlebell skull', 'strongman', 'motif', '{}', 'original', 3)""",
        (setup_db,),
    )
    topic = next(n for n in notes(client, "Dani") if n["kind"] == "topic_discovered")
    assert topic["link"] == "/topics?niche=strongman"


# N-14: operational errors and subscription limits stand apart from creative updates.
def test_operational_alerts_are_distinct(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
) -> None:
    conn.execute(
        """INSERT INTO usage_gate_event (environment, backend, state, until, reason)
           VALUES ('development', 'claude_cli', 'suspended_until', now() + interval '1 hour',
                   'five-hour limit reached')"""
    )
    conn.execute(
        """INSERT INTO usage_gate_event (environment, backend, state, reason)
           VALUES ('development', 'claude_cli', 'open', 'window reset')"""
    )
    r = client.post(
        "/api/control", json={"actor": "Dani", "action": "pause", "reason": "lunch"}, headers=H
    )
    assert r.status_code == 200
    _notify_job_end(
        Job(
            id=uuid.uuid4().hex[:12],
            kind="make_art",
            count=2,
            actor="Dani",
            state="failed",
            started_at=datetime.now(UTC),
            finished_at=None,
            exit_code=1,
            log_tail=["boom"],
        )
    )
    st = notes(client, "Stephan")
    by_kind = {n["kind"]: n for n in st}
    assert by_kind["usage_limit"]["category"] == "subscription"
    assert by_kind["usage_limit"]["priority"] == "critical"
    assert by_kind["usage_restored"]["priority"] == "normal"
    assert by_kind["job_failed"]["category"] == "error"
    assert by_kind["job_failed"]["link"] == "/execution"
    assert by_kind["idea_generated"]["category"] == "creative"
    # Dani paused it herself, so it isn't news to her; Stephan sees it.
    assert by_kind["factory_paused"]["priority"] == "high"
    assert "factory_paused" not in {n["kind"] for n in notes(client, "Dani")}
    s = summary(client, "Stephan")
    alerts = {a["kind"] for a in s["alerts"]}
    assert {"usage_limit", "job_failed", "factory_paused"} <= alerts
    assert "idea_generated" not in alerts
    assert s["counters"]["execution"] >= 3
    ops = notes(client, "Stephan", show="operational")
    assert {n["category"] for n in ops} <= {"error", "subscription", "operations", "budget"}


def test_budget_warning_once(client: TestClient, conn: psycopg.Connection) -> None:  # noqa: F811
    row = conn.execute(
        """INSERT INTO budget (environment, scope_kind, scope_key, limit_usd)
           VALUES ('development', 'global_month', 't', 10) RETURNING id"""
    ).fetchone()
    assert row is not None
    for spent in (5, 8.5, 9, 10.5):
        conn.execute("UPDATE budget SET settled_usd = %s WHERE id = %s", (spent, row[0]))
    kinds = [n["kind"] for n in notes(client, "Stephan") if n["category"] == "budget"]
    assert sorted(kinds) == ["budget_reached", "budget_warning"]


def test_unknown_viewer_is_refused(client: TestClient) -> None:  # noqa: F811
    assert (
        client.get("/api/notifications/summary", params={"operator": "Mallory"}).status_code == 422
    )
    body = {"actor": "Mallory", "items": [{"type": "idea", "id": str(uuid.uuid4())}]}
    assert client.post("/api/notifications/seen", json=body, headers=H).status_code == 403


# Codex round 6: review alerts keep the idea's brand scope; digests count business-scoped
# run outcomes; a project re-add after removal is a new membership event.
def test_review_brand_scope_and_business_run_digest(
    client: TestClient,  # noqa: F811
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    from idea_factory.knowledge.ideas import IdeaContent, Lane, Origin, create_idea
    from tests.integration.helpers import ENV

    brand = _brand(conn, setup_db, "Review brand")
    idea = create_idea(
        conn,
        business_id=setup_db,
        environment=ENV,
        lane=Lane.ESTABLISHED,
        content=IdeaContent(title="Brand review idea", summary="s", body={}),
        origin=Origin(created_by="test"),
    )
    conn.execute("UPDATE idea SET brand_id = %s WHERE id = %s", (brand, idea))
    conn.execute(
        """INSERT INTO idea_layer_event (idea_id, business_id, from_layer, to_layer, reason, actor)
           VALUES (%s, %s, 'developed', 'human_review', 'test', 'factory')""",
        (idea, setup_db),
    )
    row = conn.execute(
        "SELECT brand_id FROM content_event WHERE kind = 'review_waiting' AND entity_id = %s",
        (idea,),
    ).fetchone()
    assert row is not None
    assert row[0] == brand

    run = conn.execute(
        """INSERT INTO generation_run (business_id, action, config, requested_by)
           VALUES (%s, 'develop_brand', '{}', 'Stephan') RETURNING id""",
        (setup_db,),
    ).fetchone()
    assert run is not None
    conn.execute(
        "UPDATE generation_run SET status = 'done', finished_at = now() WHERE id = %s", (run[0],)
    )
    d = client.get("/api/notifications/digest", params={"operator": "Dani"}).json()
    kinds = {line["kind"]: line["count"] for line in d["lines"]}
    assert kinds.get("run_done", 0) >= 1
    assert kinds.get("review_waiting", 0) >= 1


# Codex round 7: titles and notification items never cross a business boundary.
def test_entity_titles_respect_business_isolation(
    db_url: str,
    conn: psycopg.Connection,
    setup_db: UUID,  # noqa: F811
) -> None:
    art = _artwork(conn, setup_db, "Private fox")
    conn.execute(
        "SELECT notify_content(%s, 'artwork_generated', 'artwork', %s, 'Private fox')",
        (setup_db, art),
    )
    with psycopg.connect(db_url) as c:
        c.execute("SET ROLE factory_app")
        c.execute("SELECT set_config('app.business_id', %s, true)", (str(uuid.uuid4()),))
        row = c.execute("SELECT notify_entity_title('artwork', %s)", (art,)).fetchone()
        assert row is not None
        assert row[0] is None
        items = c.execute(
            "SELECT count(*) FROM notification_item WHERE entity_id = %s", (art,)
        ).fetchone()
        assert items is not None
        assert items[0] == 0
        c.rollback()
        c.execute("SET ROLE factory_app")
        c.execute("SELECT set_config('app.business_id', %s, true)", (str(setup_db),))
        row = c.execute("SELECT notify_entity_title('artwork', %s)", (art,)).fetchone()
        assert row is not None
        assert row[0] == "Private fox"
