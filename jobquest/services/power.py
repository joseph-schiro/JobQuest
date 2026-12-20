"""How hard the local AI works (Low, Balanced, Full, or only while you're away), and when it goes quiet.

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
  - quiet during games and full-screen video (exclusive full-screen or a borderless window covering the
    screen), and while another app keeps an NVIDIA graphics card busy: no AI work, no job searches, and the
    model is unloaded from memory at once instead of when its keep-alive runs out (see watch()),
  - a pause the user sets (an hour, a few hours, or until they resume).
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import settings
from ..events import bus

log = logging.getLogger(__name__)

MODES = ("low", "balanced", "full", "away")  # away: background work only while you're away from the computer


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


_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}


def _foreground_app() -> tuple[int, str] | None:
    """(window handle, program name) of the window in front, e.g. (1234, "eldenring.exe")."""
    if sys.platform != "win32":
        return None
    try:
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        name = ""
        if handle:
            buf = ctypes.create_unicode_buffer(520)
            size = ctypes.c_ulong(len(buf))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                name = buf.value.rsplit("\\", 1)[-1]
            kernel32.CloseHandle(handle)
        return hwnd, name
    except (AttributeError, OSError):
        return None


def fullscreen_app() -> str | None:
    """The program that's full-screen right now (a game, a video, a presentation), or None.

    Windows' own signal catches exclusive full-screen games and presentations; many games now run as a
    borderless window the size of the screen, so a foreground window that covers its whole monitor counts too.
    """
    if sys.platform != "win32":
        return None
    front = _foreground_app()
    name = (front[1] if front else "") or "a full-screen app"
    if fullscreen_busy():
        return name
    if not front:
        return None

    class Rect(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", Rect), ("rcWork", Rect), ("dwFlags", ctypes.c_ulong)]

    try:
        user32 = ctypes.windll.user32
        hwnd = front[0]
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if cls.value in _SHELL_CLASSES or front[1].lower() == "explorer.exe":
            return None  # the desktop itself
        rect = Rect()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        m = info.rcMonitor
        covers = rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
        if not covers:
            return None
        # A maximized window also covers the screen when the taskbar auto-hides. Full-screen games and videos have no
        # title bar and aren't "maximized"; ordinary maximized windows (a browser, File Explorer) are, or keep a caption.
        style = user32.GetWindowLongW(hwnd, -16)  # GWL_STYLE
        if user32.IsZoomed(hwnd) or (style & 0x00C00000) == 0x00C00000:  # WS_CAPTION
            return None
        return name
    except (AttributeError, OSError):
        return None


class _Nvml:
    """The NVIDIA driver's own monitoring library (nvml.dll, installed with the driver): how busy the graphics card is.
    Loaded once; absent on AMD/Intel graphics, where the full-screen check is what's used."""

    def __init__(self) -> None:
        self._lib: Any = None
        self._device = ctypes.c_void_p()
        self._tried = False

    def _load(self) -> bool:
        if self._tried:
            return self._lib is not None
        self._tried = True
        if sys.platform != "win32":
            return False
        for path in ("nvml.dll", r"C:\Windows\System32\nvml.dll", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"):
            try:
                lib = ctypes.CDLL(path)
                if lib.nvmlInit_v2() == 0 and lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._device)) == 0:
                    self._lib = lib
                    return True
            except (OSError, AttributeError):
                continue
        return False

    def utilization(self) -> int | None:
        """Percent of the last sample period the graphics card was busy, or None without an NVIDIA card."""
        if not self._load():
            return None

        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        util = Util()
        try:
            if self._lib.nvmlDeviceGetUtilizationRates(self._device, ctypes.byref(util)) != 0:
                return None
        except OSError:
            return None
        return int(util.gpu)


nvml = _Nvml()
GPU_BUSY = 40  # percent, over two checks in a row, while JobQuest's own AI isn't running


def ai_running() -> bool:
    """JobQuest has a request in Ollama right now (so the graphics card being busy is our own doing)."""
    from ..llm import ollama

    return ollama._ollama_lock.locked()  # noqa: SLF001


def user_session() -> bool:
    """Something the user is doing right now needs the AI (a call, a chat, a cover letter they asked for)."""
    from ..llm.priority import priority

    return priority.held() or not priority._idle.is_set()  # noqa: SLF001


# ---------------------------------------------------------------- the level in force right now


@dataclass
class State:
    mode: str  # what the user picked: low | balanced | full | away (only while away)
    level: Level  # what's in force
    reason: str  # why it differs from the pick: "" | "away" | "battery"
    paused: bool  # quiet: no background AI, no job searches, model memory let go
    pause_reason: str  # "" | "game" (something's full-screen) | "gpu" (another app is using the graphics card) | "snoozed" | "waiting" (away-only mode)
    app: str = ""  # the full-screen program, when pause_reason is "game"


class _Watch:
    """What the watcher saw last: the graphics card's recent load, and when it last let go of the model."""

    gpu_samples: list[int] = []
    released = False  # memory let go during this quiet spell


def snoozed_until() -> datetime | None:
    raw = settings.get("power_snooze_until") or ""
    if raw == "forever":
        return datetime.max.replace(tzinfo=timezone.utc)
    try:
        until = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return until if until > datetime.now(timezone.utc) else None


def snooze(minutes: int | None) -> None:
    """Pause JobQuest: for some minutes, 0 to resume now, or None until the user turns it back on."""
    value = "forever" if minutes is None else "" if minutes <= 0 else (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
    settings.update({"power_snooze_until": value})
    bus.publish("power", {})


def gpu_busy_elsewhere(cfg: dict) -> bool:
    if not cfg["power_pause_gpu"]:
        return False
    samples = _Watch.gpu_samples[-2:]
    return len(samples) == 2 and min(samples) >= GPU_BUSY


def current() -> State:
    cfg = settings.get_all()
    picked = cfg["power_mode"] if cfg["power_mode"] in (*LEVELS, "away") else "balanced"
    mode = picked
    idle = idle_seconds()
    away = idle is not None and idle >= max(1, int(cfg["power_away_minutes"])) * 60
    level, reason = LEVELS["full" if picked == "away" else picked], ""
    power = battery()
    if cfg["power_battery_low"] and power is not None and not power["plugged"]:
        level, reason = LEVELS["low"], "battery"
    elif picked != "away" and cfg["power_away_full"] and away:
        level, reason = LEVELS["full"], "away"
    if level.key == picked:
        reason = ""
    app = fullscreen_app() if cfg["power_pause_fullscreen"] else None
    if snoozed_until():
        quiet = "snoozed"
    elif app:
        quiet = "game"
    elif gpu_busy_elsewhere(cfg):
        quiet = "gpu"
    elif picked == "away" and not away:
        quiet = "waiting"
    else:
        quiet = ""
    return State(mode, level, reason, bool(quiet), quiet, app or "")


def searching_allowed(state: State | None = None) -> bool:
    """Job searches wait during games, heavy graphics-card use and pauses (they're light, but nothing should run then).
    In away-only mode searches still run, so there's work queued for when you step away."""
    state = state or current()
    return state.pause_reason in ("", "waiting")


async def release_memory() -> list[str]:
    """Ask Ollama to unload JobQuest's models now (their memory, on the graphics card too, comes straight back),
    and put the voices away. Models the user loaded for something else are left alone."""
    import httpx

    from .voice import voices

    if user_session():
        return []  # you're in the middle of something with JobQuest: don't pull the rug out
    voices.unload()
    cfg = settings.get_all()
    if cfg["llm_provider"] != "ollama" or ai_running():
        return []
    ours = {m for m in (cfg["ollama_model"], cfg["ollama_background_model"]) if m}
    ours |= {f"{m}:latest" for m in ours if ":" not in m}
    base = cfg["ollama_url"].rstrip("/")
    released = []
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            loaded = (await client.get(f"{base}/api/ps")).json().get("models", [])
            for m in loaded:
                name = m.get("name") or m.get("model") or ""
                if name in ours:
                    await client.post(f"{base}/api/generate", json={"model": name, "keep_alive": 0})
                    released.append(name)
    except (httpx.HTTPError, ValueError):
        return released
    if released:
        log.info("Let go of %s (JobQuest is quiet)", ", ".join(released))
    return released


async def watch() -> None:
    """Every few seconds: is a game up, is the graphics card busy, is JobQuest paused? On going quiet, let go of the
    model's memory right away instead of waiting for it to time out."""
    last = ""
    ai_seen = 0.0
    tick = 0
    while True:
        try:
            tick += 1
            cfg = settings.get_all()
            if ai_running():
                ai_seen = time.monotonic()
                _Watch.gpu_samples = []  # our own work: not a reason to stop
            elif cfg["power_pause_gpu"] and time.monotonic() - ai_seen > 10:  # the card's load lags a few seconds behind
                util = nvml.utilization()
                if util is not None:
                    _Watch.gpu_samples = (_Watch.gpu_samples + [util])[-3:]
            state = current()
            key = f"{state.pause_reason}:{state.app}:{state.level.key}"
            if key != last:
                last = key
                bus.publish("power", {"quiet": state.pause_reason, "app": state.app})
            if state.paused and state.pause_reason != "waiting":
                # Right away on going quiet, then every ~12 s in case something you opened yourself loaded the model again.
                if not _Watch.released or tick % 3 == 0:
                    await release_memory()
                    _Watch.released = True
            else:
                _Watch.released = False
            from .voice import voices

            voices.unload_if_idle()
        except Exception:
            log.exception("Power watch failed")
        await asyncio.sleep(4)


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
        "app": state.app,
        "snoozed_until": (cfg["power_snooze_until"] or None) if state.pause_reason == "snoozed" else None,
        "pause_gpu": bool(cfg["power_pause_gpu"]),
        "gpu_watch": nvml.utilization() is not None,  # an NVIDIA card JobQuest can watch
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
