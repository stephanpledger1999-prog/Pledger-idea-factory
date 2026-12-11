"""Start the command center: `uv run python -m idea_factory.api [--port 8766] [--open]`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser

import psycopg
import uvicorn

from idea_factory.api.app import LOCAL_HOSTS, allowed_hosts, create_app
from idea_factory.api.supervisor import start_supervisor
from idea_factory.db.migrations import apply_all
from idea_factory.ops.environment import assert_database_matches, assert_process_safe


def main() -> None:
    env = assert_process_safe()
    p = argparse.ArgumentParser(prog="idea-factory-app")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--open", action="store_true", help="open the app in the browser")
    p.add_argument("--openapi", action="store_true", help="print the API schema and exit")
    args = p.parse_args()
    if args.openapi:
        sys.stdout.write(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n")
        return
    database = os.environ.get("DATABASE_URL")
    if not database:
        raise SystemExit("DATABASE_URL is not set")
    with psycopg.connect(database, autocommit=True) as conn:
        assert_database_matches(conn, env)
        applied = apply_all(conn)
    if applied:
        print("Applied database migrations: " + ", ".join(applied))
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Idea Factory command center ({env}) at {url}  (Ctrl+C to stop)")
    extra = sorted(allowed_hosts() - LOCAL_HOSTS)
    if extra:
        print("Also answering for: " + ", ".join(f"https://{h}/" for h in extra))
    # Settles abandoned runs and starts due schedules (see api/supervisor.py).
    start_supervisor(database)
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    # Bound to this computer only; see app.py for the request checks.
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
