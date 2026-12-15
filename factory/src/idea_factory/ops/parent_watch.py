"""A job worker that outlives the app stops itself (ADR 0037 follow-up).

The command center starts each job as a separate worker process. When the app is closed
(its window shut, the process killed, the PC restarting the app), nothing used to stop that
worker: it kept calling Claude Code or Codex on the person's plan limits, saved its result,
and exited without the app ever recording the end. Now the app passes its own pid and start
time to the worker, and the worker checks every few seconds that this exact process still
exists. When it is gone, the worker stops the provider processes it started and exits; the
next app start settles the interrupted run (``settle_orphaned_runs``) as before.

The start time guards against pid reuse: a new, unrelated process with the same pid is not
mistaken for the app.
"""

from __future__ import annotations

import contextlib
import os
import threading
from collections.abc import Callable, Mapping

import psutil

PID_ENV = "FACTORY_PARENT_PID"
CREATED_ENV = "FACTORY_PARENT_CREATED"
POLL_ENV = "FACTORY_PARENT_POLL_S"
EXIT_CODE = 75  # EX_TEMPFAIL: stopped because the app is gone, not because the job failed


def parent_env() -> dict[str, str]:
    """What the app adds to a worker's environment so the worker can watch it."""
    me = psutil.Process()
    return {PID_ENV: str(me.pid), CREATED_ENV: repr(me.create_time())}


def parent_alive(pid: int, created: float) -> bool:
    """Is the process with this pid still the one that started us?"""
    try:
        p = psutil.Process(pid)
        return abs(p.create_time() - created) < 1.0 and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def stop_own_children(grace_s: float = 5.0) -> None:
    """Stop every process this worker started (provider CLIs), politely, then for good."""
    try:
        kids = psutil.Process().children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for p in kids:
        with contextlib.suppress(psutil.NoSuchProcess):
            p.terminate()
    _, alive = psutil.wait_procs(kids, timeout=grace_s)
    for p in alive:
        with contextlib.suppress(psutil.NoSuchProcess):
            p.kill()


def _exit() -> None:
    stop_own_children()
    os._exit(EXIT_CODE)


def watch_parent(
    env: Mapping[str, str] | None = None, on_gone: Callable[[], None] = _exit
) -> threading.Thread | None:
    """Start watching the app that started this worker; no-op when not started by the app."""
    env = os.environ if env is None else env
    try:
        pid = int(env[PID_ENV])
        created = float(env[CREATED_ENV])
    except (KeyError, ValueError):
        return None
    interval = max(0.2, float(env.get(POLL_ENV, "3") or 3))
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(interval):
            if not parent_alive(pid, created):
                on_gone()
                return

    t = threading.Thread(target=loop, name="parent-watch", daemon=True)
    t.start()
    return t
