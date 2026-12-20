"""Realm settings, all from environment variables so the same code runs locally and in a container."""

from __future__ import annotations

import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("REALM_DATA_DIR") or Path(__file__).resolve().parent.parent / "realm-data")
DATABASE_URL = os.environ.get("REALM_DATABASE_URL") or f"sqlite:///{DATA_DIR / 'realm.db'}"
HOST = os.environ.get("REALM_HOST", "127.0.0.1")
PORT = int(os.environ.get("REALM_PORT", "8800"))
# Browser origins allowed to call the API directly (a future JobQuest website). The desktop app
# talks server-to-server through its own backend, so it needs no entry here.
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("REALM_ALLOWED_ORIGINS", "").split(",") if o.strip()]
SESSION_DAYS = int(os.environ.get("REALM_SESSION_DAYS", "90"))
# Set behind a TLS-terminating proxy you trust, so rate limits see the real client address.
TRUST_PROXY = os.environ.get("REALM_TRUST_PROXY", "") == "1"

PARTY_MAX = 6
GUILD_MAX = 50
