"""In-process pub/sub feeding the browser (Server-Sent Events) and desktop notifications."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.discard(queue)

    def publish(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Safe to call from any thread."""
        message = json.dumps({"type": event_type, "data": data or {}}, default=str)
        if self._loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._fan_out(message)
        else:
            self._loop.call_soon_threadsafe(self._fan_out, message)

    def _fan_out(self, message: str) -> None:
        for queue in list(self._subscribers):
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
        self._pending.append(line)

    def flush(self, min_gap_seconds: float = 20) -> None:
        if not self._pending or time.monotonic() - self._last_flush < min_gap_seconds:
            return
        lines, self._pending = self._pending, []
        self._last_flush = time.monotonic()
        if len(lines) == 1:
            self._send("New job found!", lines[0])
        else:
            self._send(f"{len(lines)} new jobs found!", "\n".join(lines[:3]) + ("\n…" if len(lines) > 3 else ""))

    def _send(self, title: str, message: str) -> None:
        if self._sink is None:
            return
        try:
            self._sink(title, message)
        except Exception:
            log.exception("Desktop notification failed")


notifier = DesktopNotifier()
