"""Subprocess used by the DBOS tests (G-05, G-06, G-09, G-11, V-01).

Usage: dbos_worker.py start|recover <workflow_id> <fault_point|-> <request_json>
Prints the workflow result as JSON. A fault point ends the process with exit code 137.
"""

import json
import os
import sys
from decimal import Decimal
from typing import Any

import psycopg
from dbos import DBOS, DBOSConfig, SetWorkflowID

from idea_factory.generation import workflow as generation
from idea_factory.ops import dispatch

mode, workflow_id, fault, request_json = sys.argv[1:5]
url = os.environ["DATABASE_URL"]

with psycopg.connect(url, autocommit=True) as c:
    c.execute(
        "CREATE TABLE IF NOT EXISTS mock_provider_call (id bigserial PRIMARY KEY, payload jsonb)"
    )


def mock_provider(payload: dict[str, Any]) -> tuple[dict[str, Any], Decimal]:
    if os.environ.get("MOCK_MODE") == "defer":
        raise dispatch.ProviderDeferred("usage limit reached", "2026-12-09T18:00:00Z")
    with psycopg.connect(url, autocommit=True) as c:
        row = c.execute(
            "INSERT INTO mock_provider_call (payload) VALUES (%s) RETURNING id",
            (json.dumps(payload),),
        ).fetchone()
    call = row[0] if row else None
    mode = os.environ.get("MOCK_MODE", "")
    if mode == "batch" or (mode == "garbage_then_batch" and call != 1):
        batch = json.loads(os.environ["MOCK_BATCH"])
        return {"text": "", "structured_output": batch, "model": "mock-model"}, Decimal("0.01")
    if mode in ("garbage", "garbage_then_batch"):
        return {"text": "Sorry, here are ideas: 1. Mug", "model": "mock-model"}, Decimal("0.01")
    return {"text": "ok", "call": call}, Decimal("0.01")


dispatch.register_provider("mock", mock_provider)
if fault != "-":
    dispatch.set_fault_hook(fault, lambda: os._exit(137))

config: DBOSConfig = {
    "name": "idea-factory",
    "application_version": "dispatch-spike-1",
    "system_database_url": url.replace("postgresql://", "postgresql+psycopg://", 1),
    "log_level": "WARNING",
}
DBOS(config=config)
dispatch.setup_dispatch(url)
DBOS.launch()  # recovers pending workflows of this executor

if mode == "start":
    with SetWorkflowID(workflow_id):
        target = (
            generation.raw_discovery
            if os.environ.get("WORKFLOW") == "raw_discovery"
            else dispatch.dispatch
        )
        handle = DBOS.start_workflow(target, json.loads(request_json))
else:
    handle = DBOS.retrieve_workflow(workflow_id)
print(json.dumps(handle.get_result()))
DBOS.destroy()
