"""App settings (stored in SQLite) and secrets (stored in the OS keyring, never in the DB)."""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from typing import Any

import keyring
from keyring.errors import KeyringError

from . import config
from .db import session_scope
from .models import Setting

log = logging.getLogger(__name__)

# Dev/test copies (custom data folder) get their own keychain namespace, so they never read or
# overwrite the real install's saved keys.
KEYRING_SERVICE = "JobQuest" if config.USING_DEFAULT_DATA_DIR else f"JobQuest-dev-{config.DATA_DIR.name}"

DEFAULTS: dict[str, Any] = {
    # AI
    "llm_provider": "ollama",  # "ollama" | "claude"
    "ollama_url": "http://localhost:11434",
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


def get_all() -> dict[str, Any]:
    result = copy.deepcopy(DEFAULTS)
    with session_scope() as s:
        for row in s.query(Setting).all():
            if row.key not in DEFAULTS:
                continue
            if row.key in _DICT_KEYS and isinstance(row.value, dict):
                result[row.key].update(row.value)
            else:
                result[row.key] = row.value
    return result


def get(key: str) -> Any:
    return get_all()[key]


_listeners: list[Callable[[dict[str, Any]], None]] = []


def on_change(callback: Callable[[dict[str, Any]], None]) -> None:
    """Call `callback(changes)` after every settings update (from any thread)."""
    _listeners.append(callback)


def update(changes: dict[str, Any]) -> dict[str, Any]:
    unknown = set(changes) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    with session_scope() as s:
        for key, value in changes.items():
            row = s.get(Setting, key)
            if row is None:
                s.add(Setting(key=key, value=value))
            else:
                row.value = value
    for callback in list(_listeners):
        try:
            callback(changes)
        except Exception:
            log.exception("Settings listener failed")
    return get_all()


def migrate_look() -> None:
    """0.8: the calm look replaces the old default. Someone still on Tabletop (the 0.6-0.7 default) moves to Auto
    once; every other look someone picked stays. Tabletop remains in Settings -> Display."""
    if get("ui_version") >= 8:
        return
    with session_scope() as s:
        row = s.get(Setting, "theme")
        moved = row is not None and row.value == "tabletop"
    update({"ui_version": 8, **({"theme": "auto"} if moved else {})})


def get_secret(name: str) -> str | None:
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret {name}")
    try:
        return keyring.get_password(KEYRING_SERVICE, name)
    except KeyringError:
        log.exception("Keyring read failed for %s", name)
        return None


def set_secret(name: str, value: str | None) -> None:
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret {name}")
    if value:
        keyring.set_password(KEYRING_SERVICE, name, value)
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except KeyringError:
            pass


def secrets_status() -> dict[str, bool]:
    return {name: bool(get_secret(name)) for name in sorted(SECRET_NAMES)}
