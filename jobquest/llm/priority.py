"""Let work the user is waiting on (resume analysis, cover letters) jump ahead of background job reviews.

A local model handles one request at a time. The background worker checks in here before each job,
so it pauses while anything interactive is running instead of interleaving with it.

A live session (the mock interview call) can also *hold* background work for a while, renewing the
hold as it goes: a conversation can't wait half a minute for a job review to finish. Holds expire on
their own, so a closed browser tab never leaves the scanner paused.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

MAX_HOLD_SECONDS = 180


class _Priority:
    def __init__(self) -> None:
        self._active = 0
        self._idle = asyncio.Event()
        self._idle.set()
        self._hold_until = 0.0

    @asynccontextmanager
    async def interactive(self) -> AsyncIterator[None]:
        self._active += 1
        self._idle.clear()
        try:
            yield
        finally:
            self._active -= 1
            if self._active == 0:
                self._idle.set()

    def hold(self, seconds: float) -> None:
        """Keep background AI work from starting for the next `seconds` (capped). Call again to renew."""
        self._hold_until = max(self._hold_until, time.monotonic() + min(max(seconds, 0), MAX_HOLD_SECONDS))

    def release(self) -> None:
        self._hold_until = 0.0

    def held(self) -> bool:
        return time.monotonic() < self._hold_until

    async def wait_until_idle(self) -> None:
        while True:
            await self._idle.wait()
            remaining = self._hold_until - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, 2))


priority = _Priority()
