"""Entry point: `python -m jobquest` (or JobQuest.exe once packaged).

The tray icon appears first (on the main thread), then the web server boots in the background,
so there's immediate feedback. Only one JobQuest runs per data folder: a second launch (e.g. an
impatient double-click) just opens the existing one in the browser.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from typing import IO, Any

import httpx

from . import config, legacy

# Held open for the life of the process; the OS releases the lock when we exit.
_instance_lock: IO[str] | None = None


def _setup_logging() -> None:
    handlers: list[logging.Handler] = [RotatingFileHandler(config.LOG_PATH, maxBytes=2_000_000, backupCount=3)]
    if sys.stdout is not None:  # windowed builds have no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _acquire_instance_lock() -> bool:
    """True if we're the only JobQuest using this data folder."""
    global _instance_lock
    handle = open(config.DATA_DIR / "jobquest.lock", "a+")  # noqa: SIM115 (must stay open)
    try:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    _instance_lock = handle
    return True


def _running_app() -> str | None:
    """Name of the app answering on our port, if any."""
    try:
        return httpx.get(f"{config.BASE_URL}/api/health", timeout=2).json().get("app")
    except (httpx.HTTPError, ValueError):
        return None


def _already_running() -> bool:
    return _running_app() == config.APP_NAME


def _tell(title: str, message: str) -> None:
    """A plain message box: works before the tray or browser exist."""
    logging.warning("%s: %s", title, message)
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, title, 0x40)  # MB_ICONINFORMATION


def _show_existing_instance(open_browser: bool) -> None:
    for _ in range(60):  # the other instance may still be starting up
        if _already_running():
            break
        time.sleep(0.5)
    if open_browser:
        webbrowser.open(config.BASE_URL)


def _make_server() -> Any:
    import uvicorn

    from .app import create_app

    return uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host=config.BIND,
            port=config.PORT,
            log_level="warning",
            log_config=None,
            timeout_graceful_shutdown=3,  # open browser tabs hold live-event streams; don't wait on them
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="jobquest")
    parser.add_argument("--no-tray", action="store_true", help="run without the tray icon (dev mode)")
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser on start")
    args = parser.parse_args()

    config.ensure_dirs()
    _setup_logging()
    if _running_app() == legacy.LEGACY_NAME:
        _tell(
            "Please close the old JobBot first",
            "JobBot (this app's old name) is still running.\n\n"
            "Right-click the shield icon in your system tray, choose Quit, then start JobQuest again. "
            "Your data comes along automatically.",
        )
        return
    if not _acquire_instance_lock() or _already_running():
        _show_existing_instance(open_browser=not args.no_browser)
        return
    legacy.migrate()  # one-time: bring data, keys and start-at-login over from the JobBot name

    if args.no_tray:
        server = _make_server()
        from . import desktop

        desktop.register_server(server)
        if not args.no_browser:
            threading.Timer(1.5, webbrowser.open, args=(config.BASE_URL,)).start()
        server.run()
        return

    from .tray import Tray

    state: dict[str, Any] = {}

    def shutdown() -> None:
        if "server" in state:
            state["server"].should_exit = True

    tray = Tray(on_quit=shutdown)

    def boot(icon: Any) -> None:
        """Runs in pystray's setup thread once the icon exists."""
        icon.visible = True
        try:
            server = _make_server()
        except Exception:
            logging.exception("JobQuest failed to initialize")
            tray.set_status(f"{config.APP_NAME}: failed to start (see log)")
            tray.notify("JobQuest couldn't start", f"Details are in {config.LOG_PATH}")
            return
        state["server"] = server
        thread = threading.Thread(target=server.run, name="jobquest-server", daemon=True)
        state["thread"] = thread
        thread.start()
        for _ in range(300):  # first start can be slow (antivirus scans, cold disk)
            if server.started or not thread.is_alive():
                break
            time.sleep(0.1)
        if not server.started:
            logging.error("Server failed to start (is port %s in use?)", config.PORT)
            tray.set_status(f"{config.APP_NAME}: failed to start (see log)")
            tray.notify("JobQuest couldn't start", f"Port {config.PORT} may be in use. Details are in {config.LOG_PATH}")
            return

        from . import desktop, settings
        from .events import notifier

        def on_settings_change(changes: dict[str, Any]) -> None:
            if changes.keys() & {"power_mode", "power_away_full", "power_snooze_until"}:  # changed in the web UI: keep the tray in sync
                tray.refresh_menu()

        settings.on_change(on_settings_change)
        notifier.set_sink(tray.notify)
        desktop.register_tray(tray)
        desktop.register_server(server)
        tray.mark_ready(f"{config.APP_NAME}: scouting for jobs")
        if not args.no_browser:
            webbrowser.open(config.BASE_URL)

    tray.run(setup=boot)
    if "thread" in state:
        state["thread"].join(timeout=10)


if __name__ == "__main__":
    main()
