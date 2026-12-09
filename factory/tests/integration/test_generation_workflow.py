"""V-01 through durable dispatch: generation is reserved, validated, retried and stored once."""

from __future__ import annotations

import json
import uuid

import psycopg
import pytest

from tests.integration.helpers import ENV, make_budget, make_business, setup_env
from tests.integration.test_dispatch_recovery import run_worker
from tests.unit.test_generation_schema import GOOD, _item

pytestmark = pytest.mark.integration

BATCH = json.dumps(
    {
        "ideas": [
            GOOD,
            _item(
                title="Engraved slate memorial ornament",
                summary="Slate ornament with a name and dates.",
                occasions=["memorial"],
            ),
            _item(product_type="spaceship"),
        ]
    }
)


def _setup(db_url: str) -> dict[str, object]:
    with psycopg.connect(db_url, autocommit=True) as c:
        setup_env(c)
        budget = make_budget(c, "1.00")
        biz = make_business(c)
    return {
        "business_id": str(biz),
        "environment": ENV,
        "lane": "established",
        "count": 3,
        "business_profile": "Personalization and engraving shop.",
        "backend": "mock",
        "model": "mock-model",
        "category": "metered_api",
        "budget_ids": [budget],
        "estimate_usd": "0.05",
        "idempotency_key": uuid.uuid4().hex,
    }


def _rows(db_url: str, sql: str) -> list[tuple[object, ...]]:
    with psycopg.connect(db_url, autocommit=True) as c:
        return c.execute(sql).fetchall()


def _run(db_url: str, req: dict[str, object], fault: str = "-", **env: str):  # type: ignore[no-untyped-def]
    return run_worker(
        db_url,
        "start",
        f"wf-{uuid.uuid4().hex}",
        fault,
        req,
        WORKFLOW="raw_discovery",
        MOCK_BATCH=BATCH,
        **env,
    )


def test_batch_is_validated_and_stored(db_url: str) -> None:
    out = _run(db_url, _setup(db_url), MOCK_MODE="batch")
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["status"] == "stored"
    assert result["attempts"][0]["distinct"] == 2
    assert result["attempts"][0]["failures"] == 1
    assert _rows(db_url, "SELECT count(*) FROM idea") == [(2,)]
    # Every stored version points at its ledger operation and records the prompt version.
    assert _rows(
        db_url,
        "SELECT count(*) FROM idea_version v JOIN external_operation o "
        "ON o.id = v.operation_id WHERE o.state = 'succeeded' "
        "AND v.prompt_version = 'raw-discovery-v3'",
    ) == [(2,)]


def test_garbage_output_is_retried_with_a_new_operation(db_url: str) -> None:
    out = _run(db_url, _setup(db_url), MOCK_MODE="garbage_then_batch")
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["status"] == "stored"
    assert len(result["attempts"]) == 2
    assert _rows(db_url, "SELECT count(*) FROM external_operation") == [(2,)]
    assert _rows(db_url, "SELECT errors->0->>'type' FROM generation_failure WHERE attempt = 1") == [
        ("invalid_json",)
    ]


def test_persistent_garbage_stores_nothing(db_url: str) -> None:
    out = _run(db_url, _setup(db_url), MOCK_MODE="garbage")
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["status"] == "unusable_output"
    assert _rows(db_url, "SELECT count(*) FROM idea") == [(0,)]
    assert _rows(db_url, "SELECT count(*) FROM generation_failure") == [(2,)]


def test_usage_limit_defers_without_storing(db_url: str) -> None:
    out = _run(db_url, _setup(db_url), MOCK_MODE="defer")
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["status"] == "deferred"
    assert _rows(db_url, "SELECT count(*) FROM idea") == [(0,)]


def test_crash_after_settle_stores_ideas_once(db_url: str) -> None:
    req = _setup(db_url)
    wid = f"wf-{uuid.uuid4().hex}"
    first = run_worker(
        db_url,
        "start",
        wid,
        "after_settle",
        req,
        WORKFLOW="raw_discovery",
        MOCK_BATCH=BATCH,
        MOCK_MODE="batch",
    )
    assert first.returncode == 137
    second = run_worker(
        db_url,
        "recover",
        wid,
        "-",
        {},
        WORKFLOW="raw_discovery",
        MOCK_BATCH=BATCH,
        MOCK_MODE="batch",
    )
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout.strip().splitlines()[-1])["status"] == "stored"
    assert _rows(db_url, "SELECT count(*) FROM idea") == [(2,)]
    assert _rows(db_url, "SELECT count(*) FROM mock_provider_call") == [(1,)]
