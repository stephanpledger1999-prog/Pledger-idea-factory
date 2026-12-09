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
