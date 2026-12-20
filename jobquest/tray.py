"""System tray icon: open the UI, scan now, pause/resume, quit. Also shows desktop notifications."""

from __future__ import annotations

import logging
import webbrowser
from collections.abc import Callable

import httpx
import pystray

from . import config
from .branding import shield

log = logging.getLogger(__name__)


def _api(method: str, path: str, **kwargs) -> dict | None:  # type: ignore[no-untyped-def]
    try:
        resp = httpx.request(method, f"{config.BASE_URL}{path}", timeout=5, **kwargs)
        return resp.json()
    except (httpx.HTTPError, ValueError):
        log.warning("Tray API call %s %s failed", method, path)
        return None


class Tray:
    def __init__(self, on_quit: Callable[[], None]) -> None:
        self._on_quit = on_quit
        self.ready = False  # True once the server (and its database) is up
        self.icon = pystray.Icon(
            config.APP_NAME,
            shield(64),
            f"{config.APP_NAME}: starting…",
            menu=pystray.Menu(
                pystray.MenuItem("Open JobQuest", self._open, default=True),
                pystray.MenuItem("Review new jobs", self._hunt),
                pystray.MenuItem("Scan now", self._scan),
                pystray.MenuItem(
                    "Pause JobQuest",
                    pystray.Menu(
                        pystray.MenuItem("For 1 hour", self._snooze(60)),
                        pystray.MenuItem("For 3 hours", self._snooze(180)),
                        pystray.MenuItem("Until I turn it back on", self._snooze(-1)),
                        pystray.Menu.SEPARATOR,
                        pystray.MenuItem("Resume now", self._snooze(0), enabled=lambda _: bool(self._setting("power_snooze_until"))),
                    ),
                ),
                pystray.MenuItem(
                    "AI power",
                    pystray.Menu(
                        pystray.MenuItem("Low: slower, leaves your PC free", self._power("low"), checked=lambda _: self._setting("power_mode") == "low", radio=True),
                        pystray.MenuItem("Balanced", self._power("balanced"), checked=lambda _: self._setting("power_mode") == "balanced", radio=True),
                        pystray.MenuItem("Full: fastest, for when you're away", self._power("full"), checked=lambda _: self._setting("power_mode") == "full", radio=True),
                        pystray.MenuItem("Only while I'm away from the computer", self._power("away"), checked=lambda _: self._setting("power_mode") == "away", radio=True),
                        pystray.Menu.SEPARATOR,
                        pystray.MenuItem("Full power while I'm away", self._toggle_away, checked=lambda _: bool(self._setting("power_away_full"))),
                    ),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._quit),
            ),
        )

    def run(self, setup: Callable[[pystray.Icon], None] | None = None) -> None:
        # Blocks; must be on the main thread on some platforms. `setup` runs in its own thread
        # once the icon exists (and must make it visible).
        self.icon.run(setup=setup)

    def set_status(self, text: str) -> None:
        self.icon.title = text[:120]  # tooltip

    def mark_ready(self, status: str) -> None:
        self.ready = True
        self.set_status(status)
        self.refresh_menu()

    def refresh_menu(self) -> None:
        # pystray builds the menu once; checkmarks only change when asked to rebuild it.
        self.icon.update_menu()

    def notify(self, title: str, message: str) -> None:
        self.icon.notify(message[:250], title[:60])

    def _setting(self, key: str) -> object:
        if not self.ready:
            return None  # nothing to ask yet; avoids stalling the tray while the server boots
        from . import settings  # same process: read directly instead of over HTTP

        try:
            return settings.get(key)
        except Exception:
            log.exception("Couldn't read the %s setting", key)
            return None

    def _power(self, mode: str) -> Callable[..., None]:
        def choose(*_: object) -> None:
            _api("PUT", "/api/power", json={"mode": mode, "explained": True})
            self.refresh_menu()

        return choose

    def _snooze(self, minutes: int) -> Callable[..., None]:
        """Pause everything (no AI, no searches, model memory let go), or resume with 0."""

        def choose(*_: object) -> None:
            _api("PUT", "/api/power", json={"snooze_minutes": minutes})
            self.refresh_menu()

        return choose

    def _toggle_away(self, *_: object) -> None:
        _api("PUT", "/api/power", json={"away_full": not self._setting("power_away_full")})
        self.refresh_menu()

    def _hunt(self, *_: object) -> None:
        webbrowser.open(f"{config.BASE_URL}/#hunt")

    def _open(self, *_: object) -> None:
        webbrowser.open(config.BASE_URL)

    def _scan(self, *_: object) -> None:
        _api("POST", "/api/scan")


    def _quit(self, *_: object) -> None:
        self.icon.stop()
        self._on_quit()
