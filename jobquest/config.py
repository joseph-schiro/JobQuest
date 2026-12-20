"""Static configuration: paths, host/port, app metadata."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import truststore

# Verify TLS with the OS certificate store (like browsers do). Python's bundled CA list can't
# complete the chain for some real company sites, which would wrongly count as "no website".
truststore.inject_into_ssl()

APP_NAME = "JobQuest"
VERSION = "0.13.0"
HOST = "127.0.0.1"
PORT = int(os.environ.get("JOBQUEST_PORT", "8765"))
BASE_URL = f"http://{HOST}:{PORT}"


def _package_dir() -> Path:
    # PyInstaller unpacks bundled files into sys._MEIPASS
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir) / "jobquest"
    return Path(__file__).resolve().parent


PACKAGE_DIR = _package_dir()
STATIC_DIR = PACKAGE_DIR / "static"
PROMPTS_DIR = PACKAGE_DIR / "prompts"

_LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home()))
USING_DEFAULT_DATA_DIR = not os.environ.get("JOBQUEST_DATA_DIR")
DATA_DIR = Path(os.environ.get("JOBQUEST_DATA_DIR") or _LOCAL_APPDATA / APP_NAME)
LEGACY_DATA_DIR = _LOCAL_APPDATA / "JobBot"  # where data lived before the rename to JobQuest
DB_PATH = DATA_DIR / "jobquest.db"
UPLOAD_DIR = DATA_DIR / "uploads"
LOG_PATH = DATA_DIR / "jobquest.log"



def ensure_dirs() -> None:
    """Create the data folders. Called at startup, not on import, so build scripts and tools that
    merely import this module never leave an empty JobQuest folder behind."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Identifies us politely to public job APIs.
USER_AGENT = f"{APP_NAME}/{VERSION} (personal job-search assistant; local desktop app)"
