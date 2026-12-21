"""Settings, AI provider setup, scanner control, game state, and the live event stream."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import autostart, config, hosting, llm, settings
from ..events import bus, notifier
from ..gate import COOKIE
from ..llm.ollama import OllamaProvider
from ..llm.ollama import queue_depth as ollama_queue
from ..services.model_advisor import pretty_name
from ..services import game, power, profile
from ..services.scanner import apply_thresholds, scanner, source_status
from ..sources import ALL_SOURCES

router = APIRouter(prefix="/api", tags=["system"])
log = logging.getLogger(__name__)


@router.get("/health")
def health() -> dict:
    return {"ok": True, "app": config.APP_NAME, "version": config.VERSION}


# ---------------------------------------------------------------- power: how hard the local AI works


_ollama_down_until = [0.0]  # Ollama didn't answer: don't make every power change wait on it again for a bit


async def _ollama_memory() -> dict | None:
    """What the local models hold in memory right now, from Ollama itself (None when not using Ollama)."""
    import time

    cfg = settings.get_all()
    if cfg["llm_provider"] != "ollama" or time.monotonic() < _ollama_down_until[0]:
        return None
    import httpx

    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            loaded = (await client.get(f"{cfg['ollama_url'].rstrip('/')}/api/ps")).json().get("models", [])
    except (httpx.HTTPError, ValueError):
        _ollama_down_until[0] = time.monotonic() + 15  # on Windows a refused local connection can take a second or two
        return None
    models = [{"name": pretty_name(m.get("name", "")), "gb": round(m.get("size", 0) / 1024**3, 1),
               "vram_gb": round(m.get("size_vram", 0) / 1024**3, 1)} for m in loaded]  # fmt: skip
    return {"models": models, "gb": round(sum(m["gb"] for m in models), 1), "vram_gb": round(sum(m["vram_gb"] for m in models), 1)}


@router.get("/power")
async def get_power() -> dict:
    snap = power.snapshot() | {"doing": scanner.current, "memory": await _ollama_memory(), "local": settings.get("llm_provider") == "ollama"}
    if hosting.is_guest():  # whether the host computer is busy, yes; what its owner is playing, or their battery, no
        snap |= {"app": "", "battery": None}
    return snap


class PowerBody(BaseModel):
    mode: Literal["low", "balanced", "full", "away"] | None = None
    pause_gpu: bool | None = None
    snooze_minutes: int | None = Field(default=None, ge=-1, le=24 * 60)  # 0 resumes, -1 pauses until resumed
    away_full: bool | None = None
    away_minutes: int | None = Field(default=None, ge=1, le=240)
    battery_low: bool | None = None
    pause_fullscreen: bool | None = None
    explained: bool | None = None


@router.put("/power")
async def put_power(body: PowerBody) -> dict:
    data = body.model_dump(exclude_none=True)
    snooze = data.pop("snooze_minutes", None)
    if snooze is not None:
        power.snooze(None if snooze < 0 else snooze)
    changes = {f"power_{key}": value for key, value in data.items()}
    if changes:
        settings.update(changes)
        bus.publish("power", {})
    return await get_power()


@router.get("/status")
def status() -> dict:
    p = profile.get_or_create()
    cfg = settings.get_all()
    provider_configured = llm.get_provider() is not None
    return {
        "version": config.VERSION,
        "onboarded": p.analysis_status == "done" and p.preferences is not None,
        "has_resume": bool(p.resume_text),
        "analysis_status": p.analysis_status,
        "has_preferences": p.preferences is not None,
        "llm_provider": cfg["llm_provider"],
        "llm_configured": provider_configured,
        "tour_done": cfg["tour_done"],
        "avatar": cfg["avatar"],
        "intro_done": cfg["intro_done"],
        "theme": cfg["theme"],
        "notifications": cfg["notifications"],
        "ai_queue": ollama_queue(),  # AI requests running or waiting, from everyone on this computer
        "scrapers_ok": cfg["scrapers_ok"],
        "scanner": scanner.status(),
    }


# ----- settings -----


@router.get("/settings")
def get_settings() -> dict:
    cfg = settings.get_all()
    secrets = settings.secrets_status()
    status = source_status()
    return {
        "settings": cfg,
        "secrets": secrets,
        "sources": [
            {
                "key": s.key,
                "label": s.label,
                "description": s.description,
                "homepage": s.homepage,
                "needs_keys": list(s.needs_keys),
                "configured": s.configured(cfg, secrets),
                "attribution": s.attribution,
                "min_interval_minutes": s.min_interval_minutes,
                "unofficial": s.unofficial,
                "status": status.get(s.key),
            }
            for s in ALL_SOURCES.values()
        ],
    }


# On a shared host, guests keep their hands off the computer-wide settings and the Squire (it drives a browser
# on the host computer, which they can't see).
GUEST_LOCKED = settings.HOST_KEYS | {"squire_mode", "squire_daily_cap", "squire_tailor", "squire_cover_letter", "squire_autopilot",
                                     "squire_autopilot_min_fit"}  # fmt: skip


@router.put("/settings")
def put_settings(changes: dict[str, Any]) -> dict:
    if hosting.is_guest() and set(changes) & GUEST_LOCKED:
        raise HTTPException(403, "Only the person who runs this JobQuest can change that.")
    try:
        updated = settings.update(changes)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if {"min_match", "min_legit"} & set(changes):
        apply_thresholds()
    if "paused" in changes and not changes["paused"]:
        scanner.request_scan()
    bus.publish("settings", {})
    return updated


class SecretBody(BaseModel):
    name: str
    value: str | None


@router.put("/settings/secret")
def put_secret(body: SecretBody) -> dict:
    if hosting.is_guest() and body.name in settings.HOST_SECRETS:
        raise HTTPException(403, "Only the person who runs this JobQuest can change the AI's key.")
    try:
        settings.set_secret(body.name, (body.value or "").strip() or None)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "secrets": settings.secrets_status()}


@router.post("/llm/test")
async def test_llm(purpose: Literal["interactive", "background"] = "interactive") -> dict:
    provider = llm.get_provider(purpose)
    if provider is None:
        return {"ok": False, "message": "No AI provider configured yet."}
    ok, message = await provider.health()
    if not ok or not isinstance(provider, OllamaProvider):
        return {"ok": ok, "message": message}
    try:
        bench = await provider.benchmark()  # also records real memory use for the model picker
    except llm.LLMError as exc:
        return {"ok": False, "message": str(exc)}
    words = round((bench["tokens_per_sec"] or 0) * 0.75)  # ~0.75 English words per token
    memory = bench.get("memory") or {}
    on_gpu = memory.get("on_gpu", 0)
    where = (
        "fully on your graphics card" if on_gpu >= 0.99
        else f"{on_gpu:.0%} on your graphics card, the rest on the processor" if on_gpu > 0
        else "on your processor"
    )  # fmt: skip
    verdict = "fast" if words >= 25 else "fine" if words >= 8 else "slow"
    return {
        "ok": True,
        "message": f"{pretty_name(provider.model)} is working: about {words} words per second, {where}.",
        "speed": verdict,
        "words_per_sec": words,
        "memory": memory,
        "reply": bench["reply"],
    }


class ClientError(BaseModel):
    kind: str = Field(max_length=40)
    message: str = Field(max_length=2000)
    stack: str = Field(default="", max_length=12000)
    url: str = Field(default="", max_length=500)


@router.post("/client-error")
def client_error(err: ClientError) -> dict:
    """Browser-side crashes land in jobquest.log, so a blank screen still leaves evidence."""
    log.warning("Browser %s at %s: %s\n%s", err.kind, err.url, err.message, err.stack)
    return {"ok": True}


@router.post("/notify/test")
def test_notification() -> dict:
    notifier.notify("JobQuest test", "Notifications are working. You'll see one like this when a good job turns up.")
    return {"ok": True}


class AutostartBody(BaseModel):
    enabled: bool


@router.get("/autostart")
def get_autostart() -> dict:
    return {"supported": autostart.supported(), "enabled": autostart.is_enabled()}


@router.put("/autostart")
def put_autostart(body: AutostartBody) -> dict:
    try:
        autostart.set_enabled(body.enabled)
    except (RuntimeError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"supported": True, "enabled": autostart.is_enabled()}


# ----- scanner -----


@router.post("/scan")
def scan_now() -> dict:
    if not profile.is_ready():
        raise HTTPException(400, "Finish your character and preferences first.")
    scanner.request_scan()
    return {"ok": True}


# ----- game -----


@router.get("/game")
def get_game() -> dict:
    game.award("daily_checkin")  # capped to once per day
    return game.summary()


class EnergyIn(BaseModel):
    level: str


@router.post("/game/energy")
def set_energy(body: EnergyIn) -> dict:
    try:
        game.set_energy(body.level)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return game.summary()


@router.post("/game/chest")
def open_chest() -> dict:
    return game.open_daily_chest()


class PlanIn(BaseModel):
    text: str = Field(default="", max_length=200)


@router.post("/game/plan")
def plan_tomorrow(body: PlanIn) -> dict:
    """The end-of-day wrap: pick tomorrow's first step tonight, so tomorrow starts without deciding."""
    return game.plan_tomorrow(body.text)


@router.post("/game/rest")
def rest_day() -> dict:
    return game.award("rest_day")


# ----- live events (Server-Sent Events) -----


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    queue = bus.subscribe()
    token = request.cookies.get(COOKIE)
    who = hosting.signed_in()

    def still_signed_in() -> bool:
        """On a shared JobQuest, a stream stays open only while its sign-in does (signing out ends it)."""
        return not config.HOST_MODE or (who is not None and hosting.member_for_token(token) == who)

    async def stream():  # type: ignore[no-untyped-def]
        try:
            yield "retry: 3000\n\n"
            while not await request.is_disconnected() and still_signed_in():
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                    if still_signed_in():
                        yield f"data: {message}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
