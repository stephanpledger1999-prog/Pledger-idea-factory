"""A job worker stops itself when the app that started it is gone."""

from __future__ import annotations

import subprocess
import sys
import time

import psutil

from idea_factory.ops import parent_watch as pw

CHILD = """
import sys, time
from idea_factory.ops.parent_watch import watch_parent
watch_parent()
time.sleep(60)
"""

PARENT = """
import os, subprocess, sys
from idea_factory.ops.parent_watch import parent_env
env = dict(os.environ) | parent_env() | {"FACTORY_PARENT_POLL_S": "0.2"}
p = subprocess.Popen([sys.executable, "-c", sys.argv[1]], env=env)
print(p.pid, flush=True)
import time; time.sleep(60)
"""


def test_no_parent_env_means_no_watch() -> None:
    assert pw.watch_parent({}) is None


def test_parent_alive_checks_pid_and_start_time() -> None:
    me = psutil.Process()
    assert pw.parent_alive(me.pid, me.create_time())
    assert not pw.parent_alive(me.pid, me.create_time() - 100)  # a reused pid
    assert not pw.parent_alive(2**22 + 12345, 0.0)


def test_worker_exits_when_the_app_is_killed() -> None:
    app = subprocess.Popen(  # noqa: S603 - fixed test scripts
        [sys.executable, "-c", PARENT, CHILD], stdout=subprocess.PIPE, text=True
    )
    try:
        assert app.stdout is not None
        worker = psutil.Process(int(app.stdout.readline()))
        assert worker.is_running()
        app.kill()  # a hard kill: no shutdown handler runs
        app.wait(10)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and worker.is_running():
            if worker.status() == psutil.STATUS_ZOMBIE:
                break
            time.sleep(0.2)
        assert not worker.is_running() or worker.status() == psutil.STATUS_ZOMBIE
    finally:
        app.kill()
        app.wait(10)
        if app.stdout is not None:
            app.stdout.close()


def test_watch_calls_on_gone_for_a_dead_parent() -> None:
    gone: list[bool] = []
    t = pw.watch_parent(
        {pw.PID_ENV: str(2**22 + 12345), pw.CREATED_ENV: "0", pw.POLL_ENV: "0.2"},
        on_gone=lambda: gone.append(True),
    )
    assert t is not None
    t.join(5)
    assert gone == [True]
