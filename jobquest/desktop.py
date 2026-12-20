"""Desktop touches the welcome tour can ask for: point at the tray icon, open Windows' taskbar
settings, add a desktop shortcut. The web UI can't do these itself; the app running on the PC can.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from . import config, tray_pointer
from .hardware import NO_WINDOW

if TYPE_CHECKING:
    from .tray import Tray

_tray: Tray | None = None


def register_tray(tray: Tray) -> None:
    global _tray
    _tray = tray


def status() -> dict:
    return {
        "tray": bool(_tray and _tray.ready),
        "windows": sys.platform == "win32",
        "address": config.BASE_URL,
        "shortcut": {"supported": sys.platform == "win32", "exists": _shortcut_path().exists() if sys.platform == "win32" else False},
    }


def point_to_tray() -> dict:
    ready = _tray is not None and _tray.ready
    return tray_pointer.point_at(_tray.icon._hwnd if ready else 0)  # pystray keeps the icon's window handle here


def open_taskbar_settings() -> None:
    """Windows 11: Settings → Personalization → Taskbar, where tray icons can be set to always show."""
    if sys.platform != "win32":
        raise RuntimeError("Taskbar settings are a Windows feature.")
    os.startfile("ms-settings:taskbar")  # type: ignore[attr-defined]


def _desktop_dir() -> Path:
    buffer = ctypes.create_unicode_buffer(260)
    # CSIDL_DESKTOPDIRECTORY; follows OneDrive/folder redirection, unlike ~/Desktop
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buffer) == 0:
        return Path(buffer.value)
    return Path.home() / "Desktop"


def _shortcut_path() -> Path:
    return _desktop_dir() / f"{config.APP_NAME}.lnk"


def create_shortcut() -> Path:
    """A desktop shortcut that opens JobQuest (starting it first if it isn't running)."""
    if sys.platform != "win32":
        raise RuntimeError("Desktop shortcuts are a Windows feature.")
    if getattr(sys, "frozen", False):  # installed JobQuest.exe
        target, args, folder, icon = sys.executable, "", str(Path(sys.executable).parent), f"{sys.executable},0"
    else:  # running from source
        root = Path(__file__).resolve().parent.parent
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        ico = root / "installer" / "assets" / "jobquest.ico"
        target, args, folder = str(pythonw), f'"{root / "JobQuest.pyw"}"', str(root)
        icon = str(ico) if ico.exists() else str(pythonw)
    path = _shortcut_path()
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:JQ_LNK); "
        "$s.TargetPath = $env:JQ_TARGET; $s.Arguments = $env:JQ_ARGS; $s.WorkingDirectory = $env:JQ_DIR; "
        "$s.IconLocation = $env:JQ_ICON; $s.Description = 'Your job hunt, as an adventure'; $s.Save()"
    )
    env = {**os.environ, "JQ_LNK": str(path), "JQ_TARGET": target, "JQ_ARGS": args, "JQ_DIR": folder, "JQ_ICON": icon}
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            capture_output=True, text=True, timeout=30, env=env, creationflags=NO_WINDOW)  # fmt: skip
    if result.returncode != 0 or not path.exists():
        raise RuntimeError(f"Couldn't create the shortcut: {result.stderr.strip()[:200]}")
    return path
