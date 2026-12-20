"""Updates: JobQuest looks at the newest release on GitHub (joseph-schiro/JobQuest), and when there's a newer
version it says what's new and, if the user agrees, downloads the installer, checks it against the SHA-256
fingerprint GitHub publishes for the file, closes itself and runs the installer, which starts JobQuest again.

It asks GitHub at most once a day (plus "Check now" in Settings) and sends nothing about the user: an anonymous
request for public release information, like opening the Releases page in a browser.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

from .. import config, settings

log = logging.getLogger(__name__)

REPO = "joseph-schiro/JobQuest"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
CHECK_EVERY = 24 * 3600
ASSET = re.compile(r"^JobQuest-Setup-[\w.\-]+\.exe$", re.IGNORECASE)


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.10.0' -> (0, 10, 0). Anything after the numbers (like -beta) is ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def newer(candidate: str, current: str = config.VERSION) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    width = max(len(a), len(b))
    return bool(a) and a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


class Updater:
    def __init__(self) -> None:
        self.latest: dict | None = None  # what GitHub said last time
        self.checked_at = 0.0
        self.error: str | None = None
        self.download = {"state": "idle", "done": 0, "total": 0, "error": None, "path": None}  # idle | downloading | ready | error
        self._etag: str | None = None
        self._lock = threading.Lock()

    def status(self) -> dict:
        latest = self.latest
        available = bool(latest and latest.get("asset") and newer(latest["version"]))
        return {
            "current": config.VERSION,
            "latest": latest,
            "available": available,
            "dismissed": available and settings.get("update_seen") == (latest or {}).get("version"),
            "checked_at": self.checked_at or None,
            "error": self.error,
            "download": dict(self.download),
            "page": RELEASES_PAGE,
            "auto_check": settings.get("update_check"),
            "can_install": getattr(sys, "frozen", False) and sys.platform == "win32",
        }

    def check(self, force: bool = False) -> dict:
        if not force and time.time() - self.checked_at < CHECK_EVERY:
            return self.status()
        with self._lock:
            headers = {"Accept": "application/vnd.github+json", "User-Agent": config.USER_AGENT, "X-GitHub-Api-Version": "2022-11-28"}
            if self._etag and self.latest is not None:
                headers["If-None-Match"] = self._etag
            try:
                resp = httpx.get(LATEST, headers=headers, timeout=15, follow_redirects=True)
                self.checked_at = time.time()
                if resp.status_code == 304:
                    self.error = None
                elif resp.status_code == 404:  # no releases published yet
                    self.latest, self.error = None, None
                elif resp.status_code == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
                    self.error = "GitHub asked us to wait a bit (too many checks from this network). Try again later."
                else:
                    resp.raise_for_status()
                    self._etag = resp.headers.get("etag")
                    self.latest = self._parse(resp.json())
                    self.error = None
            except httpx.HTTPError as exc:
                self.checked_at = time.time()
                self.error = f"Couldn't reach GitHub ({exc.__class__.__name__})."
                log.info("Update check failed: %s", exc)
        return self.status()

    @staticmethod
    def _parse(data: dict) -> dict:
        asset = next((a for a in data.get("assets") or [] if ASSET.match(a.get("name", ""))), None)
        digest = (asset or {}).get("digest") or ""
        return {
            "version": (data.get("tag_name") or "").lstrip("vV"),
            "name": data.get("name") or data.get("tag_name") or "",
            "notes": (data.get("body") or "").strip()[:20000],
            "published_at": data.get("published_at"),
            "url": data.get("html_url") or RELEASES_PAGE,
            "asset": {
                "name": asset["name"],
                "url": asset["browser_download_url"],
                "size": asset.get("size") or 0,
                "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
            } if asset else None,
        }  # fmt: skip

    # ----- downloading and installing -----

    def start_download(self) -> dict:
        latest = self.latest
        if not latest or not latest.get("asset") or not newer(latest["version"]):
            raise ValueError("There's no newer version to download.")
        if self.download["state"] == "downloading":
            return self.status()
        self.download = {"state": "downloading", "done": 0, "total": latest["asset"]["size"], "error": None, "path": None}
        threading.Thread(target=self._download, args=(latest["asset"],), name="update-download", daemon=True).start()
        return self.status()

    def _download(self, asset: dict) -> None:
        folder = Path(tempfile.gettempdir()) / "JobQuest-update"
        folder.mkdir(exist_ok=True)
        path = folder / Path(asset["name"]).name
        digest = hashlib.sha256()
        try:
            with httpx.stream("GET", asset["url"], headers={"User-Agent": config.USER_AGENT}, timeout=60, follow_redirects=True) as resp:
                resp.raise_for_status()
                self.download["total"] = int(resp.headers.get("content-length") or asset["size"] or 0)
                with open(path, "wb") as f:
                    for chunk in resp.iter_bytes(1 << 16):
                        f.write(chunk)
                        digest.update(chunk)
                        self.download["done"] += len(chunk)
            if not asset.get("sha256"):
                raise ValueError("GitHub didn't publish a fingerprint for this file, so it can't be checked.")
            if digest.hexdigest() != asset["sha256"]:
                raise ValueError("The download doesn't match GitHub's fingerprint for it, so it wasn't kept. Try again.")
            self.download.update(state="ready", path=str(path))
        except Exception as exc:
            log.warning("Update download failed: %s", exc)
            path.unlink(missing_ok=True)
            self.download.update(state="error", error=str(exc)[:300])

    def install(self) -> dict:
        """Run the checked installer quietly, then close JobQuest so it can be replaced. The installer starts it again."""
        path = self.download.get("path")
        if self.download["state"] != "ready" or not path or not os.path.exists(path):
            raise ValueError("Download the update first.")
        if not (getattr(sys, "frozen", False) and sys.platform == "win32"):
            raise ValueError("Updating in place only works in the installed app.")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"], creationflags=flags, close_fds=True)  # noqa: S603
        threading.Timer(1.0, _quit_app).start()
        return {"ok": True}


def _quit_app() -> None:
    from .. import desktop

    tray = desktop._tray  # noqa: SLF001
    if tray is not None:
        tray._quit()  # noqa: SLF001  (stops the icon and the server, as the tray menu's Quit does)
    else:
        os._exit(0)


updater = Updater()


def loop_check() -> None:
    """Called from the scanner's loop: once a day, if the user hasn't turned it off."""
    if settings.get("update_check"):
        before = updater.status()["available"]
        status = updater.check()
        if status["available"] and not before and not status["dismissed"]:
            from ..events import bus

            bus.publish("update", {"version": status["latest"]["version"]})
