"""Desktop touches the welcome tour can ask for: point at the tray icon, open Windows' taskbar
settings, add a desktop shortcut. The web UI can't do these itself; the app running on the PC can.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import config, tray_pointer
from .hardware import NO_WINDOW

if TYPE_CHECKING:
    from .tray import Tray

_tray: Tray | None = None
_server: Any = None  # the running uvicorn server, so JobQuest can restart itself


def register_tray(tray: Tray) -> None:
    global _tray
    _tray = tray


def register_server(server: Any) -> None:
    global _server
    _server = server


def restart() -> None:
    """Start a fresh JobQuest once this one has exited (e.g. after switching sharing on), then exit.

    A small hidden PowerShell waits for this process to end, so the new one can take over the data folder
    and the port; it inherits the same environment (data folder, port)."""
    args = [a for a in sys.argv[1:] if a != "--no-browser"] + ["--no-browser"]  # the open tab reconnects by itself
    if getattr(sys, "frozen", False):
        exe, arguments = sys.executable, args
    else:
        exe, arguments = sys.executable, ["-m", "jobquest", *args]
    quoted = ",".join("'" + a.replace("'", "''") + "'" for a in arguments)
    script = (f"Wait-Process -Id {os.getpid()} -Timeout 60 -ErrorAction SilentlyContinue; "
              f"Start-Process -FilePath '{exe.replace(chr(39), chr(39) * 2)}' -WorkingDirectory '{os.getcwd().replace(chr(39), chr(39) * 2)}'"
              + (f" -ArgumentList {quoted}" if arguments else ""))  # fmt: skip
    if sys.platform == "win32":
        # A hidden console, not DETACHED_PROCESS: PowerShell's Start-Process silently does nothing without a console.
        # Breaking away from any job object keeps the helper alive when this process exits (if the job allows it).
        command = ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script]
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | NO_WINDOW
        try:
            subprocess.Popen(command, creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000), close_fds=True)
        except OSError:
            subprocess.Popen(command, creationflags=flags, close_fds=True)
    else:
        subprocess.Popen(["sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; do sleep 1; done; exec \"$0\" \"$@\"", exe, *arguments],
                         start_new_session=True, close_fds=True)  # fmt: skip
    if _tray is not None and _tray.ready:
        _tray.icon.stop()
    if _server is not None:
        _server.should_exit = True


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
