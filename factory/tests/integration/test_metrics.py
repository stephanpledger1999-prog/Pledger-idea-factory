"""V-09 mechanics: the slice report counts generated and distinct ideas correctly."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from idea_factory.generation.workflow import DiscoveryRequest, handle_result
from idea_factory.knowledge.metrics import compute, render_markdown
from idea_factory.ops.ledger import arm, reserve
from tests.integration.helpers import ENV, make_budget, make_business, setup_env, spec
from tests.unit.test_generation_schema import GOOD, _item

pytestmark = pytest.mark.integration


def test_report_counts(conn: psycopg.Connection) -> None:
    setup_env(conn)
    biz = make_business(conn)
    budget = make_budget(conn, "1.00")
    req = DiscoveryRequest(
        business_id=str(biz),
        environment=ENV,
        lane="experimental",
        count=5,
        business_profile="x",
        backend="mock",
        model="m",
        category="metered_api",
        budget_ids=[budget],
        estimate_usd="0",
        idempotency_key="k",
    )
    memorial = _item(
        title="Slate memorial ornament",
        summary="Slate ornament with names, dates.",
        description="A slate ornament engraved with a name and dates for "
        "families remembering someone at the holidays.",
        occasions=["memorial"],
        suggested_themes=["Memorial gifts"],
    )
    batches = [
        [GOOD, memorial, _item(product_type="spaceship")],
        [_item(title="Engraved anniversary cutting board")],  # exact repeat of GOOD
    ]
    for batch in batches:
        s = spec([budget], "0.01")
        op = reserve(conn, s).operation_id
        arm(conn, op)
        handle_result(conn, req, str(op), {"structured_output": {"ideas": batch}, "model": "m"}, 1)

    now = datetime.now(UTC)
    m = compute(
        conn,
        biz,
        now - timedelta(hours=1),
        now + timedelta(minutes=1),
        embedding_model="hashing-v1-512",
    )
    assert m.generated == 3
    assert m.exact_duplicates == 1
    assert m.distinct == 2
    assert m.generation_failures == 1
    assert m.unsorted == 0
    assert m.themes_active == 2
    assert m.mean_pairwise_distance is not None
    report = render_markdown(m)
    assert "| Generated ideas | 3 |" in report
    assert "| Distinct ideas | 2 |" in report


def test_structural_repeats_are_not_genuinely_distinct(conn: psycopg.Connection) -> None:
    """Different wording, same shape: the 6th and later ideas are structural repeats."""
    from idea_factory.knowledge.structure import StructureLabel, stats, store_labels

    setup_env(conn)
    biz = make_business(conn)
    budget = make_budget(conn, "1.00")
    req = DiscoveryRequest(
        business_id=str(biz),
        environment=ENV,
        lane="adjacent",
        count=8,
        business_profile="x",
        backend="mock",
        model="m",
        category="metered_api",
        budget_ids=[budget],
        estimate_usd="0",
        idempotency_key="k2",
        strategy="gift_product",
    )
    groups = ["nurses", "pilots", "beekeepers", "luthiers", "falconers", "divers", "potters"]
    batch = [
        _item(
            title=f"Retired {g} honor tag set",
            summary=f"A tag, box and card set honoring retired {g}.",
            description=f"Engraved brass tag, walnut box and printed card for retired {g}, "
            f"each personalized with a name and years of service among {g}.",
            suggested_themes=["Retirement honors"],
        )
        for g in groups
    ]
    op = reserve(conn, spec([budget], "0.01")).operation_id
    arm(conn, op)
    handle_result(conn, req, str(op), {"structured_output": {"ideas": batch}, "model": "m"}, 1)
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM idea WHERE business_id = %s AND status = 'active' ORDER BY created_at",
            (biz,),
        )
    ]
    assert len(ids) == 7
    label = {
        "archetype": "matched_set_or_bundle",
        "personalization": "name_or_text",
        "object_count": "three_plus",
        "audience_specificity": "niche",
        "value_driver": "sentimental",
        "novelty_axis": "new_audience",
    }
    labels = [StructureLabel.model_validate({**label, "ref": n}) for n in range(7)]
    stored = store_labels(
        conn,
        biz,
        labels,
        {n: (i, "gift_set") for n, i in enumerate(ids)},
        labelled_by="m",
        operation_id=None,
    )
    assert stored == 7
    st = stats(conn, biz)
    assert st.repeats == set(ids[5:])
    assert st.top_share == 1.0

    now = datetime.now(UTC)
    m = compute(conn, biz, now - timedelta(hours=1), now + timedelta(minutes=1))
    assert m.structural_repeats == 2
    assert m.genuinely_distinct == m.distinct - 2
    assert m.by_strategy["gift_product"]["generated"] == 7
    report = render_markdown(m)
    assert "Genuinely distinct" in report
