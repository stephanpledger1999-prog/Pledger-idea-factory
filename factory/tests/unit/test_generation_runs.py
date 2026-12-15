"""Run configuration helpers that need no database (ADR 0020)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from idea_factory.generation.run_engine import _estimate, brand_calls
from idea_factory.generation.runs import GenerationConfig, Slice, action_config


def test_autonomy_keeps_its_authorized_output_types() -> None:
    base = {"project_id": "00000000-0000-0000-0000-000000000001", "output_types": ["ideas"]}
    assert action_config("complementary", base, keep_outputs=True).output_types == ["ideas"]
    # A contextual action on its own decides what it makes.
    assert action_config("complementary", base).output_types == ["artwork"]


def test_call_estimates_count_every_batch_and_item() -> None:
    cfg = GenerationConfig(quality_mode="quick")
    # Eight artworks are two batches of four: briefs + check for each, then eight renders.
    assert _estimate(Slice("artwork", 8), cfg, False, "art") == 2 * 2 + 8
    assert _estimate(Slice("artwork", 8), cfg, True, "art") == 2 * 2 + 16
    # Balanced (the default), per batch of four: the creative study (2), concepts,
    # critique and art direction (3), the check (1), the second chunk of competing
    # candidates for four pieces and two spares (2), and the redevelopment round and
    # revision (3), counted although they run only for weak concepts (ADR 0038). Per
    # piece: a render and a review, and at most one redo (recompose or a spare).
    balanced = GenerationConfig()
    assert _estimate(Slice("artwork", 8), balanced, False, "art") == 2 * 13 + 8 * (2 + 2)
    # Straight to images costs what quick does.
    direct = GenerationConfig(direct_image=True)
    assert _estimate(Slice("artwork", 8), direct, False, "art") == 2 * 2 + 8
    assert _estimate(Slice("brand_identities", 2), cfg, True, "brand") == 2 * brand_calls(True)
    assert _estimate(Slice("universes", 3), cfg, False, "universe") == 15


class _Rows:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return self.rows

    def fetchone(self) -> None:
        return None

    def __iter__(self) -> Iterator[tuple[object, ...]]:
        return iter(self.rows)


class _Conn:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows

    def execute(self, *_args: object) -> _Rows:
        return _Rows(self.rows)


def test_restarts_resume_each_slice_from_what_that_slice_made() -> None:
    """Two artwork slices; only the second made its pieces before the run stopped.
    The restart makes the first slice's pieces, not the second's again."""
    from types import SimpleNamespace
    from uuid import uuid4

    from idea_factory.generation.run_engine import _remaining

    slices = [Slice("artwork", 2, ["nature"], no=0), Slice("artwork", 2, ["abstract"], no=1)]
    rt = SimpleNamespace(conn=_Conn([(1, "artwork", 2)]))
    st = SimpleNamespace(
        run_id=uuid4(), summary={}, brand_id=None, workspace_id=None, collection_id=None
    )
    left = _remaining(rt, st, slices)  # type: ignore[arg-type]
    assert [(s.areas, s.count, s.no) for s in left] == [(["nature"], 2, 0)]
    assert st.summary["resumed"] == {"artwork": 2}
    # Outputs from before slices were recorded still count by output type.
    rt = SimpleNamespace(conn=_Conn([(None, "artwork", 3)]))
    left = _remaining(rt, st, slices)  # type: ignore[arg-type]
    assert [(s.areas, s.count) for s in left] == [(["abstract"], 1)]


def test_failed_renders_count_against_the_call_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """A batch whose renders all fail still spent its calls: 2 + one per render attempt."""
    from pathlib import Path
    from types import SimpleNamespace
    from uuid import uuid4

    import idea_factory.generation.run_engine as eng
    import idea_factory.knowledge.artwork as kart

    def fake_start(_wf: object, req: dict[str, object], _id: str) -> dict[str, object]:
        n = int(req["count"])  # type: ignore[call-overload]
        return {
            "status": "no_artwork",
            "artworks": [],
            "not_rendered": [{"title": f"t{i}", "status": "failed"} for i in range(n)],
        }

    monkeypatch.setattr(eng, "_start", fake_start)
    monkeypatch.setattr(kart, "overused_styles", lambda *_a: [])
    target = SimpleNamespace(backend="b", model="m", effort="low")
    rt = SimpleNamespace(
        image=target, reasoning=target, conn=_Conn([]), business=uuid4(), env="development",
        asset_root=Path("."), key_prefix="", calls_used=0,
    )  # fmt: skip
    cfg = GenerationConfig.model_validate({"max_external_calls": 50})
    st = SimpleNamespace(
        cfg=cfg, run_id=uuid4(), brand_id=None, collection_id=None, workspace_id=None,
        origin="manual", requested_by="Stephan", project_id=None,
    )  # fmt: skip
    refs = {
        "source_member_ids": [], "source_ids": [], "image_refs": [], "inherited_ip": None,
        "parent_artwork_id": None, "universe_id": None,
    }  # fmt: skip
    eng.run_art(rt, st, Slice("artwork", 4), "", "nature", refs, False)  # type: ignore[arg-type]
    assert rt.calls_used == 2 + 4


def test_autonomous_regeneration_stays_within_the_projects_weekly_allowance() -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from idea_factory.generation.run_engine import _project_week_room

    class One:
        def __init__(self, row: tuple[int, int]) -> None:
            self.row = row

        def execute(self, *_a: object) -> SimpleNamespace:
            return SimpleNamespace(fetchone=lambda: self.row)

    st = SimpleNamespace(origin="autonomous", project_id=uuid4())
    assert _project_week_room(SimpleNamespace(conn=One((6, 6))), st) == 0  # type: ignore[arg-type]
    assert _project_week_room(SimpleNamespace(conn=One((6, 4))), st) == 2  # type: ignore[arg-type]
    st.origin = "manual"
    assert _project_week_room(SimpleNamespace(conn=One((6, 6))), st) is None  # type: ignore[arg-type]


def test_a_keyword_excluded_strictly_anywhere_stays_strict() -> None:
    from types import SimpleNamespace

    from idea_factory.generation.constraints import rule_strength

    eff = SimpleNamespace(
        strength=lambda _r: None,
        keywords=[
            {"keyword": "bird", "strength": "soft"},
            {"keyword": "Bird", "strength": "strict"},
        ],
    )
    assert rule_strength(eff, "bird") == "strict"  # type: ignore[arg-type]
    eff.keywords = eff.keywords[:1]
    assert rule_strength(eff, "bird") == "soft"  # type: ignore[arg-type]
