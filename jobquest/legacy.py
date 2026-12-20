"""One-time move from the app's old name, JobBot: data folder, saved API keys, start-at-login.

Runs at startup before the database is opened. Data is copied, never deleted, so the old
folder stays as a backup. The only things removed are old keychain entries (after they're copied)
and the old start-at-login entry, which would otherwise launch a file that no longer exists.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import sys
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

LEGACY_NAME = "JobBot"


def migrate() -> list[str]:
    done: list[str] = []
    # Only the real install migrates: a dev/test copy (custom data folder) must never touch the real
    # keychain entries or the start-at-login setting.
    if not config.USING_DEFAULT_DATA_DIR:
        return []
    for step in (_data, migrate_secrets, migrate_autostart):
        try:
            done += step()
        except Exception:
            log.exception("Migrating from JobBot failed at %s; continuing", step.__name__)
    for line in done:
        log.info("Migrated from JobBot: %s", line)
    return done


def _data() -> list[str]:
    return migrate_data(config.LEGACY_DATA_DIR, config.DATA_DIR) if config.USING_DEFAULT_DATA_DIR else []


def migrate_data(old: Path, new: Path) -> list[str]:
    old_db, new_db = old / "jobbot.db", new / config.DB_PATH.name
    if not old_db.exists() or new_db.exists():
        return []
    new.mkdir(parents=True, exist_ok=True)
    partial = new_db.with_name(new_db.name + ".partial")
    # SQLite's backup API takes a consistent snapshot, even if the old app still has the file open.
    source = sqlite3.connect(old_db)
    try:
        target = sqlite3.connect(partial)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    partial.replace(new_db)  # only a complete copy ever gets the real name
    copied = ["your data"]
    if (old / "uploads").is_dir():
        shutil.copytree(old / "uploads", new / "uploads", dirs_exist_ok=True)
        copied.append("uploaded resumes")
    return [f"copied {' and '.join(copied)} from {old}"]


def migrate_secrets() -> list[str]:
    import keyring
    from keyring.errors import KeyringError

    from . import settings

    moved = []
    for name in sorted(settings.SECRET_NAMES):
        try:
            value = keyring.get_password(LEGACY_NAME, name)
            if not value:
                continue
            if not keyring.get_password(settings.KEYRING_SERVICE, name):
                keyring.set_password(settings.KEYRING_SERVICE, name, value)
            keyring.delete_password(LEGACY_NAME, name)
            moved.append(name)
        except KeyringError:
            log.warning("Couldn't move the saved %s from JobBot", name)
    return [f"moved saved keys: {', '.join(moved)}"] if moved else []


def migrate_autostart() -> list[str]:
    if sys.platform != "win32":
        return []
    import winreg

    from . import autostart

    access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, autostart.RUN_KEY, 0, access) as key:
            winreg.QueryValueEx(key, LEGACY_NAME)
            winreg.DeleteValue(key, LEGACY_NAME)
    except FileNotFoundError:
        return []
    autostart.set_enabled(True)  # same setting, new name, pointing at the new launcher
    return ["moved start-at-login"]
