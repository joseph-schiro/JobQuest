"""A copy of everyone's data once a day, the last week of them kept (a shared JobQuest).

Databases are copied with SQLite's own backup API, so a copy taken while someone is using JobQuest is still
whole; uploaded files go in the same zip. Logs, locks and Auto-apply's browser profile are left out. The zips
live in DATA_DIR/backups. A copy on the same disk doesn't survive the disk, so HOSTING.md also suggests
copying that folder somewhere else now and then.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .. import config

log = logging.getLogger(__name__)

KEEP = 7
SKIP_DIRS = {"backups", "squire-browser", "__pycache__"}
SKIP_ENDINGS = (".db-wal", ".db-shm", ".db-journal", ".log", ".lock", ".tmp", ".part")
CHECK_EVERY = 3600  # seconds between "is one due?" checks


def folder() -> Path:
    return config.DATA_DIR / "backups"


def _zips() -> list[Path]:
    return sorted(folder().glob("jobquest-*.zip"))


def status() -> dict:
    """For the owner's Family panel: when the last one was made, and how many are kept."""
    zips = _zips()
    last = datetime.fromtimestamp(zips[-1].stat().st_mtime, timezone.utc).isoformat(timespec="seconds") if zips else None
    return {"last": last, "kept": len(zips), "folder": str(folder())}


def due(today: str | None = None) -> bool:
    return not (folder() / f"jobquest-{today or datetime.now().strftime('%Y-%m-%d')}.zip").exists()


def _wanted(path: Path, root: Path) -> bool:
    if any(part in SKIP_DIRS for part in path.relative_to(root).parts[:-1]):
        return False
    name = path.name.lower()
    return not (name.endswith(SKIP_ENDINGS) or ".log." in name)  # jobquest.log.1 and friends too


def run(today: str | None = None) -> Path:
    """Make today's backup (replacing one already made today) and drop the oldest beyond KEEP."""
    root = config.DATA_DIR
    day = today or datetime.now().strftime("%Y-%m-%d")
    folder().mkdir(parents=True, exist_ok=True)
    target = folder() / f"jobquest-{day}.zip"
    with tempfile.TemporaryDirectory(dir=folder(), prefix=".making-") as tmp:
        staging = Path(tmp)
        for path in sorted(root.rglob("*")):
            if not path.is_file() or not _wanted(path, root):
                continue
            copy = staging / path.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.lower() == ".db":
                source = sqlite3.connect(path, timeout=30)  # only read; waits out a write in progress
                dest = sqlite3.connect(copy)
                try:
                    source.backup(dest)  # a consistent snapshot, even mid-write
                finally:
                    dest.close()
                    source.close()
            else:
                shutil.copy2(path, copy)
        partial = folder() / f".jobquest-{day}.zip.part"
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(staging).as_posix())
        partial.replace(target)
    for old in _zips()[:-KEEP]:
        old.unlink(missing_ok=True)
    return target


async def keep_daily() -> None:
    """Runs for the life of a shared JobQuest: today's backup as soon as it's due, then a check every hour."""
    while True:
        try:
            if due():
                made = await asyncio.to_thread(run)
                log.info("Backed up everyone's data to %s", made)
        except Exception:  # a failed backup must never take the app down; try again next hour
            log.exception("Couldn't make today's backup")
        await asyncio.sleep(CHECK_EVERY)
