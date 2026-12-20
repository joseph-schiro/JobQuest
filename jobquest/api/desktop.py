"""Desktop helpers for the welcome tour: tray pointer, taskbar settings, desktop shortcut."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import desktop

router = APIRouter(prefix="/api/desktop", tags=["desktop"])


@router.get("")
def get_desktop() -> dict:
    return desktop.status()


@router.post("/point-to-tray")
def point_to_tray() -> dict:
    """Draw an arrow on the real screen pointing at JobQuest's tray icon."""
    return desktop.point_to_tray()


@router.post("/taskbar-settings")
def taskbar_settings() -> dict:
    try:
        desktop.open_taskbar_settings()
    except (RuntimeError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/shortcut")
def shortcut() -> dict:
    try:
        path = desktop.create_shortcut()
    except (RuntimeError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True, "path": str(path)}
