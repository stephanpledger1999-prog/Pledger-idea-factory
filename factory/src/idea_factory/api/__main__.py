"""Start the command center: `uv run python -m idea_factory.api [--port 8765] [--open]`."""

from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from idea_factory.api.app import create_app
from idea_factory.ops.environment import assert_process_safe


def main() -> None:
    env = assert_process_safe()
    p = argparse.ArgumentParser(prog="idea-factory-app")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="open the app in the browser")
    args = p.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Idea Factory command center ({env}) at {url}  (Ctrl+C to stop)")
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    # Bound to this computer only; see app.py for the request checks.
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
