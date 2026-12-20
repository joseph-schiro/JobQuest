"""Check GitHub for a newer JobQuest, download it (fingerprint-checked) and install it (services/updates.py)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from .. import settings
from ..services.updates import updater

router = APIRouter(prefix="/api/updates", tags=["updates"])


@router.get("")
def status() -> dict:
    return updater.status()


@router.post("/check")
async def check() -> dict:
    return await run_in_threadpool(updater.check, True)


@router.post("/download")
def download() -> dict:
    try:
        return updater.start_download()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/install")
def install() -> dict:
    try:
        return updater.install()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/dismiss")
def dismiss() -> dict:
    """'Not now': don't announce this version again (Settings still shows it)."""
    latest = updater.status().get("latest") or {}
    settings.update({"update_seen": latest.get("version", "")})
    return updater.status()
