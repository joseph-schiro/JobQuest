"""App settings (stored in SQLite) and secrets (stored in the OS keyring, never in the DB)."""

from __future__ import annotations

import copy
import logging
import os
from collections.abc import Callable
from typing import Any

import keyring
from keyring.errors import KeyringError

from . import config, db
from .db import session_scope
from .models import Setting

log = logging.getLogger(__name__)

# Dev/test copies (custom data folder) get their own keychain namespace, so they never read or
# overwrite the real install's saved keys.
KEYRING_SERVICE = "JobQuest" if config.USING_DEFAULT_DATA_DIR else f"JobQuest-dev-{config.DATA_DIR.name}"

DEFAULTS: dict[str, Any] = {
    # AI
    "llm_provider": "ollama",  # "ollama" | "claude"
    "ollama_url": os.environ.get("JOBQUEST_OLLAMA_URL", "http://localhost:11434"),  # a server can point at its Ollama container
    "ollama_model": "",
    # Optional lighter model for background job screening ("" = same as ollama_model), so scans
    # go easy on the PC while the main model handles letters and resume analysis.
    "ollama_background_model": "",
    "ollama_measured_gb": {},  # model -> real memory use when loaded (see llm.ollama.record_measurement)
    "ollama_num_ctx": 12288,
    "claude_model": "claude-sonnet-5-5",
    "claude_web_research": True,
    # Scanning
    "paused": False,
    "scan_interval_minutes": 60,
    "ai_budget_per_scan": 15,  # max new jobs per scan sent to the (slow/paid) AI checks
    "min_match": 65,
    "min_legit": 70,
    "notifications": True,
    "tour_done": False,  # first-launch welcome tour (tray, bookmark, shortcut)
    "intro_done": False,  # the Hub's "how to play" panel
    # The big boards (Indeed, LinkedIn, Dice, ClearanceJobs) read public pages without an API, which
    # their terms forbid; they stay off until the user reads the warning and opts in.
    "scrapers_ok": False,
    "sources": {
        "indeed": True,
        "linkedin": True,
        "dice": True,
        "clearancejobs": False,
        "google_jobs": True,  # runs once a SerpApi key is saved
        "builtin": True,
        "remotive": True,
        "remoteok": True,
        "himalayas": True,
        "jobicy": True,
        "arbeitnow": False,
        "weworkremotely": True,
        "greenhouse": True,
        "lever": True,
        "ashby": True,
        "workable": True,
        "recruitee": True,
        "smartrecruiters": True,
        "workday": True,
        "usajobs": False,
        "adzuna": False,
        "jooble": False,
    },
    # Company boards to watch, by slug (e.g. greenhouse: ["spacex"])
    "watchlist": {"greenhouse": [], "lever": [], "ashby": [], "workable": [], "recruitee": [], "smartrecruiters": [], "workday": []},
    # Non-secret parts of API credentials
    "adzuna_app_id": "",
    "adzuna_country": "us",
    "usajobs_email": "",
    "google_jobs_monthly": 250,  # SerpApi searches a month (the free plan's allowance)
    "google_jobs_used": {},  # {"month": "YYYY-MM", "count": n}
    # Realm (the online social side). Empty url = not connected.
    "realm_url": "",
    "realm_user": "",  # username signed in as (display only; the token lives in the keyring)
    "realm_share_details": False,  # include job titles/companies in shared milestones
    "realm_synced": {},  # sync bookkeeping: last shared XP event id, achievements, level
    "avatar": "",  # chosen avatar emoji ("" = from the character class)
    "theme": "auto",  # look: auto (calm, light or dark like the computer), calm, calm-night, a table style or a palette
    "ui_version": 0,  # one-time look migrations already applied (see migrate_look)
    # The Squire (application helper)
    "applicant": {},  # contact details, work authorization, EEO choices (see services/squire/store.py)
    "squire_mode": "review",  # review: fill, the user presses Submit · auto: submit when every answer is trustworthy
    "squire_daily_cap": 10,  # most applications auto mode sends in a day
    "squire_tailor": False,  # attach a resume tailored to each job (the Forge) instead of the uploaded one
    "squire_cover_letter": "if_asked",  # if_asked | always | never
    "squire_autopilot": False,  # queue every new find above the fit bar below
    "squire_autopilot_min_fit": 80,
    # How hard the local AI works (services/power.py)
    "power_mode": "balanced",  # low | balanced | full
    "power_away_full": True,  # full power while nobody's using the computer
    "power_away_minutes": 10,
    "power_battery_low": True,  # low power on battery
    "power_pause_fullscreen": True,
    "power_pause_gpu": True,  # also go quiet while another app keeps an NVIDIA graphics card busy
    "power_snooze_until": "",  # ISO time, or "forever": JobQuest paused by the user  # background AI waits while a game, video or presentation is full-screen
    "power_explained": False,  # the user has seen what local AI costs and picked a level
    # Kindness (services/tracker.py, services/wellbeing.py)
    "setback_plan": "",  # "When I get a rejection, I will...": written by the user, shown back on hard days
    "day_plan": {},  # {"for": "YYYY-MM-DD", "text": "..."}: the first step someone picked for tomorrow
    # Character voices (services/voice.py)
    "voice_engine": "auto",  # auto: natural voices made on this PC, falling back to the browser's | browser: the browser's only
    "voices": {},  # character -> Phonon voice name, when changed from the default
    # Updates (services/updates.py)
    "update_check": True,  # look for a new version once a day
    "update_seen": "",  # the newest version the user already dismissed
}

SECRET_NAMES = {"claude_api_key", "adzuna_app_key", "usajobs_api_key", "jooble_api_key", "serpapi_api_key", "realm_token"}
_DICT_KEYS = {"sources", "watchlist", "applicant", "voices"}

# On a shared host these belong to the computer, not to each person: the owner picks the AI model and
# the power level, and everyone else sees the owner's choice (see hosting.py).
HOST_KEYS = {
    "llm_provider", "ollama_url", "ollama_model", "ollama_background_model", "ollama_measured_gb", "ollama_num_ctx",
    "claude_model", "claude_web_research", "scrapers_ok", "power_mode", "power_away_full", "power_away_minutes",
    "power_battery_low", "power_pause_fullscreen", "power_pause_gpu", "power_snooze_until", "power_explained",
    "voice_engine", "update_check", "update_seen",
}  # fmt: skip
HOST_SECRETS = {"claude_api_key"}


def _shared() -> bool:
    """True while working for someone other than the owner, on a shared host."""
    return config.HOST_MODE and db.tenant().id != 0


def _read_rows(result: dict[str, Any], keys: set[str] | None = None) -> None:
    with session_scope() as s:
        for row in s.query(Setting).all():
            if row.key not in DEFAULTS or (keys is not None and row.key not in keys):
                continue
            if row.key in _DICT_KEYS and isinstance(row.value, dict):
                result[row.key].update(row.value)
            else:
                result[row.key] = row.value


def get_all() -> dict[str, Any]:
    result = copy.deepcopy(DEFAULTS)
    if _shared():
        _read_rows(result, set(DEFAULTS) - HOST_KEYS)
        with db.acting_for(db.OWNER):
            _read_rows(result, HOST_KEYS)
    else:
        _read_rows(result)
    return result


def get(key: str) -> Any:
    return get_all()[key]


_listeners: list[Callable[[dict[str, Any]], None]] = []


def on_change(callback: Callable[[dict[str, Any]], None]) -> None:
    """Call `callback(changes)` after every settings update (from any thread)."""
    _listeners.append(callback)


def _write(changes: dict[str, Any]) -> None:
    with session_scope() as s:
        for key, value in changes.items():
            row = s.get(Setting, key)
            if row is None:
                s.add(Setting(key=key, value=value))
            else:
                row.value = value


def update(changes: dict[str, Any]) -> dict[str, Any]:
    """Save settings. On a shared host the computer-wide ones go to the owner's settings (the API decides
    who may change them; JobQuest itself may, e.g. to remember how much memory a model used)."""
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    if _shared():
        own = {k: v for k, v in changes.items() if k not in HOST_KEYS}
        host = {k: v for k, v in changes.items() if k in HOST_KEYS}
        if own:
            _write(own)
        if host:
            with db.acting_for(db.OWNER):
                _write(host)
    else:
        _write(changes)
    for callback in list(_listeners):
        try:
            callback(changes)
        except Exception:
            log.exception("Settings listener failed")
    return get_all()


def migrate_look() -> None:
    """One-time moves to a new default look; every other look someone picked stays (all remain in Settings).
    0.8: Tabletop (the 0.6-0.7 default) -> Auto. 0.14: the Field Kit replaces Calm, so Calm Day -> Day and
    Calm Night -> Night (Auto already means the Field Kit)."""
    version = get("ui_version")
    if version >= 14:
        return
    with session_scope() as s:
        row = s.get(Setting, "theme")
        theme = row.value if row is not None else None
    moves = {"calm": "field", "calm-night": "field-night"}
    if version < 8 and theme == "tabletop":
        theme = "auto"
        changes = {"theme": "auto"}
    else:
        changes = {"theme": moves[theme]} if theme in moves else {}
    update({"ui_version": 14, **changes})


# Where a secret lives: the owner's in the OS keychain (Windows Credential Manager). On a shared host,
# everyone else's stay in their own data folder, so removing someone removes their keys too; so does a
# computer without a keychain (a Linux server), where the data folder is the only place there is.
_NO_KEYRING: list[bool] = []


def _folder_secret(name: str, value: str | None = None, *, write: bool = False) -> str | None:
    key = f"secret:{name}"
    with session_scope() as s:
        row = s.get(Setting, key)
        if not write:
            return row.value if row is not None and isinstance(row.value, str) else None
        if row is not None:
            s.delete(row)
        if value:
            s.add(Setting(key=key, value=value))
    return None


def _no_keyring(exc: KeyringError) -> bool:
    if type(exc).__name__ == "NoKeyringError":
        _NO_KEYRING.append(True)
        return True
    return False


def get_secret(name: str) -> str | None:
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret {name}")
    if _shared() and name in HOST_SECRETS:  # the owner's (e.g. a Claude key everyone's AI runs on)
        with db.acting_for(db.OWNER):
            return get_secret(name)
    if _shared() or _NO_KEYRING:
        return _folder_secret(name)
    try:
        return keyring.get_password(KEYRING_SERVICE, name)
    except KeyringError as exc:
        if _no_keyring(exc):
            return _folder_secret(name)
        log.exception("Keyring read failed for %s", name)
        return None


def set_secret(name: str, value: str | None) -> None:
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret {name}")
    if _shared() and name in HOST_SECRETS:
        with db.acting_for(db.OWNER):
            set_secret(name, value)
        return
    if _shared() or _NO_KEYRING:
        _folder_secret(name, value, write=True)
        return
    try:
        if value:
            keyring.set_password(KEYRING_SERVICE, name, value)
        else:
            try:
                keyring.delete_password(KEYRING_SERVICE, name)
            except KeyringError as exc:
                if type(exc).__name__ == "NoKeyringError":
                    raise
    except KeyringError as exc:
        if not _no_keyring(exc):
            raise
        _folder_secret(name, value, write=True)


def secrets_status() -> dict[str, bool]:
    return {name: bool(get_secret(name)) for name in sorted(SECRET_NAMES)}
