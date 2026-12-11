"""Tighten-only policy (ADR 0023): a rule whose id the run already knows still counts as
new when its content became an exclusion or got stricter (upserts keep the id)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from idea_factory.generation import runs
from idea_factory.generation.constraints import Rule


def _live(monkeypatch: pytest.MonkeyPatch, recorded: list[Rule], now: list[Rule]) -> list[Rule]:
    monkeypatch.setattr(runs, "stored_rules", lambda *a, **k: now)
    monkeypatch.setattr(runs, "scope_ids", lambda *a, **k: (None, None))
    conn: Any = None
    return runs.live_exclusions(conn, uuid4(), recorded, {"output_types": ["ideas"]})


def test_inclusion_turned_exclusion_with_the_same_id_is_applied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inc = Rule(scope="global", effect="include", area="horror", id="r1")
    exc = Rule(scope="global", effect="exclude", area="horror", id="r1")
    assert _live(monkeypatch, [inc], [exc]) == [exc]


def test_soft_exclusion_made_strict_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    soft = Rule(scope="global", effect="exclude", keyword="skull", strength="soft", id="r2")
    strict = Rule(scope="global", effect="exclude", keyword="Skull", strength="strict", id="r2")
    assert _live(monkeypatch, [soft], [strict]) == [strict]


def test_already_recorded_exclusion_is_not_added_again(monkeypatch: pytest.MonkeyPatch) -> None:
    exc = Rule(scope="global", effect="exclude", keyword="skull", id="r3")
    assert _live(monkeypatch, [exc], [exc]) == []


def test_art_modes_of_included_areas_are_queried(monkeypatch: pytest.MonkeyPatch) -> None:
    """A focused artwork run also runs in the art modes of its included areas, so a later
    exclusion on such a mode is looked up (Codex finding on PR 17)."""
    seen: dict[str, Any] = {}

    def stored(*a: Any, **k: Any) -> list[Rule]:
        seen.update(k)
        return []

    monkeypatch.setattr(runs, "stored_rules", stored)
    monkeypatch.setattr(runs, "scope_ids", lambda *a, **k: (None, None))
    monkeypatch.setattr(runs.taxo, "load", lambda *a, **k: None)
    monkeypatch.setattr(runs, "resolve", lambda *a, **k: None)
    monkeypatch.setattr(runs, "slice_modes", lambda *a, **k: ["fine_art"])
    conn: Any = None
    runs.live_exclusions(conn, uuid4(), [], {"output_types": ["artwork"]})
    assert "fine_art" in seen["mode_names"]
