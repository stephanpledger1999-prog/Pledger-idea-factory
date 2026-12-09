"""Start the command center: `uv run python -m idea_factory.api [--port 8765] [--open]`."""

from __future__ import annotations

import argparse
import json
import os
import threading
import webbrowser
from pathlib import Path

import psycopg
import uvicorn

from idea_factory.api.app import create_app
from idea_factory.db.migrations import apply_all
from idea_factory.ops.environment import assert_database_matches, assert_process_safe


def main() -> None:
    env = assert_process_safe()
    p = argparse.ArgumentParser(prog="idea-factory-app")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="open the app in the browser")
    p.add_argument("--openapi", metavar="FILE", help="write the API schema to FILE and exit")
    args = p.parse_args()
    if args.openapi:
        schema = create_app().openapi()
        Path(args.openapi).write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", "utf-8")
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
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    # Bound to this computer only; see app.py for the request checks.
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
