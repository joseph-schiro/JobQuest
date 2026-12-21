"""One copy per person of the services that keep state while they work (the scanner, the realm sync)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Generic, TypeVar

from . import db

T = TypeVar("T")


class PerTenant(Generic[T]):
    """Looks like a single service; underneath, each person gets their own, picked by db.tenant().

    The desktop app only ever has one person, so there it is exactly the old single instance."""

    def __init__(self, factory: Callable[[], T]) -> None:
        object.__setattr__(self, "_factory", factory)
        object.__setattr__(self, "_items", {})

    def mine(self) -> T:
        items: dict[int, T] = self._items  # type: ignore[attr-defined]
        tenant_id = db.tenant().id
        if tenant_id not in items:
            items[tenant_id] = self._factory()  # type: ignore[attr-defined]
        return items[tenant_id]

    def every(self) -> list[tuple[int, T]]:
        return list(self._items.items())  # type: ignore[attr-defined]

    def drop(self, tenant_id: int) -> T | None:
        return self._items.pop(tenant_id, None)  # type: ignore[attr-defined]

    def __getattr__(self, name: str) -> Any:
        return getattr(self.mine(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self.mine(), name, value)


class Background:
    """The background work each person gets (their job search, their realm sync), started and stopped together."""

    def __init__(self) -> None:
        self._parts: list[tuple[Callable[[], None], Callable[[], Awaitable[None]]]] = []
        self._running: set[int] = set()
        self.live = False  # set while the app runs; before then (or in tests), nothing starts

    def register(self, start: Callable[[], None], stop: Callable[[], Awaitable[None]]) -> None:
        self._parts.append((start, stop))

    def start(self, tenant_id: int) -> None:
        """Must run on the event loop: the work's tasks remember whose they are."""
        if not self.live or tenant_id in self._running:
            return
        self._running.add(tenant_id)
        with db.acting_for(db.tenant_by_id(tenant_id)):
            for start, _ in self._parts:
                start()

    async def stop(self, tenant_id: int) -> None:
        if tenant_id not in self._running:
            return
        self._running.discard(tenant_id)
        with db.acting_for(db.tenant_by_id(tenant_id)):
            for _, stop in self._parts:
                await stop()

    async def stop_all(self) -> None:
        for tenant_id in sorted(self._running, reverse=True):
            await self.stop(tenant_id)


background = Background()
