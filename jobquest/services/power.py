"""How hard the local AI works: Low, Balanced or Full power.

A model running on your own computer is heavy. While it thinks it can take most of a graphics card,
several GB of memory and a good share of the processor, much like a game. The power level decides
how much of that JobQuest asks for:

  - processor threads per request (the big lever on computers without a graphics card),
  - rests between background jobs, a duty cycle (on Low it works a minute, then rests a few),
  - how long the model stays loaded after use (on Low the memory comes back sooner).

Work you're waiting on (a cover letter, the interview call) never rests; it only follows the thread
limit. Changing the thread count makes Ollama reload the model once, so it depends on the level only.

Automatic switches, each of which can be turned off:
  - Full power while you're away (no keyboard or mouse for a while),
  - Low power on battery,
  - background work pauses while a game, video or presentation is full-screen.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
import time
from dataclasses import asdict, dataclass

from .. import settings
from ..events import bus

log = logging.getLogger(__name__)

MODES = ("low", "balanced", "full")


@dataclass(frozen=True)
class Level:
    key: str
    name: str
    thread_share: float | None  # share of the processor's threads the model may use (None: Ollama decides, all cores)
    rest_factor: float  # after a background job, rest this many times as long as the job took
    rest_min: float  # seconds
    rest_max: float  # seconds
    keep_alive: str  # how long the model stays loaded after its last request


LEVELS: dict[str, Level] = {
    "low": Level("low", "Low", 0.25, 3.0, 20, 600, "2m"),
    "balanced": Level("balanced", "Balanced", 0.5, 1.0, 5, 180, "5m"),
    "full": Level("full", "Full", None, 0.0, 0, 0, "30m"),
}


# ---------------------------------------------------------------- what the computer is doing (Windows)


def idle_seconds() -> float | None:
    """Seconds since the last keyboard or mouse input in this session, or None where unknown."""
    if sys.platform != "win32":
        return None

    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = LastInput()
    info.cbSize = ctypes.sizeof(info)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    except (AttributeError, OSError):
        return None
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000  # both counters wrap every ~49 days


def battery() -> dict | None:
    """{"plugged": bool, "percent": int | None} on a computer with a battery, else None."""
    if sys.platform != "win32":
        return None

    class PowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                    ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]  # fmt: skip

    status = PowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return None
    except (AttributeError, OSError):
        return None
    if status.BatteryFlag & 128 or status.BatteryFlag == 255:  # no system battery, or unknown
        return None
    return {"plugged": status.ACLineStatus == 1, "percent": None if status.BatteryLifePercent == 255 else int(status.BatteryLifePercent)}


def fullscreen_busy() -> bool:
    """A game, full-screen video or presentation is up (Windows' own "don't disturb" signal)."""
    if sys.platform != "win32":
        return False
    state = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
    except (AttributeError, OSError):
        return False
    return state.value in (2, 3, 4)  # QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE


# ---------------------------------------------------------------- the level in force right now


@dataclass
class State:
    mode: str  # what the user picked
    level: Level  # what's in force
    reason: str  # why it differs from the pick: "" | "away" | "battery"
    paused: bool  # background work on hold
    pause_reason: str  # "" | "fullscreen"


def current() -> State:
    cfg = settings.get_all()
    mode = cfg["power_mode"] if cfg["power_mode"] in LEVELS else "balanced"
    level, reason = LEVELS[mode], ""
    paused = bool(cfg["power_pause_fullscreen"]) and fullscreen_busy()
    power = battery()
    idle = idle_seconds()
    if cfg["power_battery_low"] and power is not None and not power["plugged"]:
        level, reason = LEVELS["low"], "battery"
    elif cfg["power_away_full"] and idle is not None and idle >= max(1, int(cfg["power_away_minutes"])) * 60:
        level, reason = LEVELS["full"], "away"
    if level.key == mode:
        reason = ""
    return State(mode, level, reason, paused, "fullscreen" if paused else "")


def num_threads(level: Level, cpu_threads: int | None = None) -> int | None:
    """Threads per request at this level (None: let Ollama use its default, every core)."""
    if level.thread_share is None:
        return None
    if cpu_threads is None:
        from ..hardware import detect

        try:
            cpu_threads = detect().cpu_threads
        except Exception:
            cpu_threads = 4
    return max(2, int((cpu_threads or 4) * level.thread_share))


def request_options() -> tuple[dict, str]:
    """(Ollama options, keep_alive) for a request made now."""
    level = current().level
    threads = num_threads(level)
    return ({"num_thread": threads} if threads else {}), level.keep_alive


# ---------------------------------------------------------------- pacing background work


class Pacer:
    """Background AI work takes turns with rests, sized to how long the last job took and the level."""

    def __init__(self) -> None:
        self._last_end = 0.0
        self._last_work = 0.0
        self.activity = "idle"  # idle | working | resting | paused

    def _set(self, activity: str) -> None:
        if activity != self.activity:
            self.activity = activity
            bus.publish("power", {"activity": activity})

    def rest_left(self, state: State | None = None) -> float:
        level = (state or current()).level
        if level.rest_factor <= 0 or self._last_work < 2:  # quick jobs that barely used the model don't need a rest
            return 0.0
        rest = min(level.rest_max, max(level.rest_min, self._last_work * level.rest_factor))
        return max(0.0, self._last_end + rest - time.monotonic())

    async def turn(self) -> None:
        """Wait until background work may run: not while a full-screen app is up, and not during a rest."""
        while True:
            state = current()
            if state.paused:
                self._set("paused")
                await asyncio.sleep(15)
                continue
            left = self.rest_left(state)
            if left <= 0:
                self._set("working")
                return
            self._set("resting")
            await asyncio.sleep(min(left, 5))  # re-check: stepping away can switch to Full and end the rest

    def done(self, seconds: float) -> None:
        self._last_end = time.monotonic()
        self._last_work = seconds
        self._set("resting" if self.rest_left() > 0 else "idle")

    def idle(self) -> None:
        if self.activity in ("working", "resting") and self.rest_left() <= 0:
            self._set("idle")


pacer = Pacer()


def snapshot() -> dict:
    """Everything the power meter shows (Ollama's own memory figures are added by the API)."""
    cfg = settings.get_all()
    state = current()
    if pacer.activity == "resting" and pacer.rest_left(state) <= 0:
        pacer.idle()
    threads = num_threads(state.level)
    try:
        from ..hardware import detect

        cpu_threads = detect().cpu_threads
    except Exception:
        cpu_threads = None
    return {
        "mode": state.mode,
        "level": state.level.key,
        "reason": state.reason,
        "paused": state.paused,
        "pause_reason": state.pause_reason,
        "activity": "paused" if state.paused else pacer.activity,
        "rest_left": round(pacer.rest_left(state)),
        "threads": threads,
        "cpu_threads": cpu_threads,
        "battery": battery(),
        "away_full": bool(cfg["power_away_full"]),
        "away_minutes": int(cfg["power_away_minutes"]),
        "battery_low": bool(cfg["power_battery_low"]),
        "pause_fullscreen": bool(cfg["power_pause_fullscreen"]),
        "explained": bool(cfg["power_explained"]),
        "levels": {k: asdict(v) for k, v in LEVELS.items()},
    }
