"""A concurrency limit shared by every thread and event loop of one process.

The subscription runners are called from DBOS worker threads, and each call runs in its own
`asyncio.run(...)` event loop. An `asyncio.Semaphore` binds itself to the first loop that
has to wait on it, so a second loop (another worker thread) waiting on the same semaphore
failed with "is bound to a different event loop" (run 2691e2fd, 2026-12-10). It also never
limited calls across threads, because asyncio primitives are not thread-safe.

`CallLimit` keeps the permits in a `threading.BoundedSemaphore`. Waiting polls the
semaphore without blocking the event loop, so a cancelled waiter never holds a permit.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class CallLimit:
    def __init__(self, limit: int, poll_s: float = 0.05) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self.limit = limit
        self._sem = threading.BoundedSemaphore(limit)
        self._poll_s = poll_s
        self._lock = threading.Lock()
        self._in_use = 0

    @property
    def in_use(self) -> int:
        with self._lock:
            return self._in_use

    async def acquire(self) -> None:
        while not self._sem.acquire(blocking=False):
            await asyncio.sleep(self._poll_s)
        with self._lock:
            self._in_use += 1

    def release(self) -> None:
        with self._lock:
            self._in_use -= 1
        self._sem.release()

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        await self.acquire()
        try:
            yield
        finally:
            self.release()
