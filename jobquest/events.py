"""In-process pub/sub feeding the browser (Server-Sent Events) and desktop notifications.

Each event belongs to the person whose work raised it (db.tenant()), and only their browser tabs get
it: on a shared host, nobody sees anyone else's finds.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from . import db

log = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[asyncio.Queue[str], int] = {}  # queue -> whose tab it is
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, tenant_id: int | None = None) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._subscribers[queue] = db.tenant().id if tenant_id is None else tenant_id
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.pop(queue, None)

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Safe to call from any thread. Goes to the browser tabs of whoever the current work is for."""
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        if self._loop is None:
            return
        tenant_id = db.tenant().id
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._fan_out(message, tenant_id)
        else:
            self._loop.call_soon_threadsafe(self._fan_out, message, tenant_id)

    def _fan_out(self, message: str, tenant_id: int) -> None:
        for queue, owner in list(self._subscribers.items()):
            if owner != tenant_id:
                continue
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass  # slow client; drop rather than block


bus = EventBus()


class DesktopNotifier:
    """Batches job-found notifications so a busy scan doesn't spam toasts."""

    def __init__(self) -> None:
        self._sink: Callable[[str, str], None] | None = None
        self._pending: list[str] = []
        self._last_flush = 0.0

    def set_sink(self, sink: Callable[[str, str], None] | None) -> None:
        self._sink = sink

    def notify(self, title: str, message: str) -> None:
        bus.publish("notify", {"title": title, "message": message})
        self._send(title, message)

    def queue_find(self, line: str) -> None:
        if db.tenant().id == 0:  # pop-ups on this computer are for its own person; others see finds in their tab
            self._pending.append(line)

    def flush(self, min_gap_seconds: float = 20) -> None:
        if not self._pending or time.monotonic() - self._last_flush < min_gap_seconds or db.tenant().id != 0:
            return
        lines, self._pending = self._pending, []
        self._last_flush = time.monotonic()
        if len(lines) == 1:
            self._send("New job found!", lines[0])
        else:
            self._send(f"{len(lines)} new jobs found!", "\n".join(lines[:3]) + ("\n…" if len(lines) > 3 else ""))

    def _send(self, title: str, message: str) -> None:
        if self._sink is None or db.tenant().id != 0:
            return
        try:
            self._sink(title, message)
        except Exception:
            log.exception("Desktop notification failed")


notifier = DesktopNotifier()
