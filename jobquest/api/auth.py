"""Signing in, invite links, and the owner's view of who uses a shared JobQuest (host mode)."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import builtin_realm, config, db, desktop, hosting
from ..events import bus
from ..gate import COOKIE
from ..services import backup
from ..tenancy import background

router = APIRouter(prefix="/api/auth", tags=["auth"])
host = APIRouter(prefix="/api/host", tags=["host"])


def _ip(request: Request) -> str:
    return hosting.client_ip(request.client.host if request.client else None, {k.lower(): v for k, v in request.headers.items()})


def _limit(request: Request, what: str, limit: int, seconds: int) -> None:
    if not hosting.limiter.allow(f"{what}:{_ip(request)}", limit, seconds):
        raise HTTPException(429, "Too many tries. Wait a few minutes and try again.")


def _start_session(request: Request, response: Response, token: str) -> None:
    host = request.url.hostname or ""
    # A tunnel may not say the visitor came over HTTPS, so the configured https:// address counts too.
    public_https = {urlparse(u).hostname for u in config.PUBLIC_URLS if u.lower().startswith("https://")}
    secure = request.url.scheme == "https" or host in ("localhost", "127.0.0.1") or host in public_https
    response.set_cookie(COOKIE, token, max_age=hosting.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=secure, path="/")


def _base(request: Request) -> str:
    """The address to put in links: the configured public one, else whatever this page was opened at."""
    if config.PUBLIC_URLS:
        return config.PUBLIC_URLS[0]
    return f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}"


def _signed_in() -> hosting.Member:
    who = hosting.signed_in()
    if who is None:
        raise HTTPException(401, "Please sign in.")
    return who


def _owner() -> hosting.Member:
    who = _signed_in()
    if not who.is_owner:
        raise HTTPException(403, "Only the person who runs this JobQuest can do that.")
    return who


@router.get("/me")
def me() -> dict:
    if not config.HOST_MODE:
        return {"host_mode": False, "signed_in": True, "role": "owner", "name": None, "username": None, "needs_setup": False}
    who = hosting.signed_in()
    return {
        "host_mode": True,
        "signed_in": who is not None,
        "house": hosting.meta("house_name") or "",  # what the owner calls this JobQuest, e.g. "The Rivera house"
        "needs_setup": not hosting.has_owner(),
        "role": who.role if who else None,
        "name": who.display_name if who else None,
        "username": who.username if who else None,
    }


class Credentials(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response) -> dict:
    if not config.HOST_MODE:
        raise HTTPException(404, "Not a shared JobQuest.")
    _limit(request, "login", 10, 900)
    if not hosting.limiter.allow(f"login-name:{body.username.strip().lower()}", 20, 3600):
        raise HTTPException(429, "Too many tries for that username. Wait a while, or ask for a reset link.")
    result = await asyncio.to_thread(hosting.sign_in, body.username, body.password, request.headers.get("user-agent", ""))
    if result is None:
        raise HTTPException(401, "That username and password don't match.")
    token, who = result
    _start_session(request, response, token)
    return {"ok": True, "name": who.display_name, "role": who.role}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    hosting.sign_out(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class NewAccount(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)
    display_name: str = Field(max_length=60)
    code: str = Field(default="", max_length=100)


@router.post("/setup")
async def setup(body: NewAccount, request: Request, response: Response) -> dict:
    """The first person in, with the setup code from the host computer's log, becomes the owner."""
    if not config.HOST_MODE:
        raise HTTPException(404, "Not a shared JobQuest.")
    _limit(request, "setup", 10, 900)
    if not hosting.limiter.allow("setup:everyone", 60, 3600):  # the code can't be guessed from many addresses either
        raise HTTPException(429, "Too many tries. Wait a while and try again.")
    try:
        await asyncio.to_thread(hosting.create_owner, body.username, body.password, body.display_name, body.code)
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    result = await asyncio.to_thread(hosting.sign_in, body.username, body.password, request.headers.get("user-agent", ""))
    assert result is not None
    _start_session(request, response, result[0])
    return {"ok": True}


@router.get("/invite/{code}")
def invite(code: str, request: Request) -> dict:
    _limit(request, "invite", 30, 900)
    info = hosting.invite_info(code) if config.HOST_MODE else None
    if info is None:
        raise HTTPException(404, "This link has expired or was already used. Ask for a new one.")
    return info


@router.post("/join")
async def join(body: NewAccount, request: Request, response: Response) -> dict:
    if not config.HOST_MODE:
        raise HTTPException(404, "Not a shared JobQuest.")
    _limit(request, "join", 10, 900)
    try:
        who = await asyncio.to_thread(hosting.join, body.code, body.username, body.password, body.display_name)
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    with db.acting_for(hosting.tenant_for(who)):
        try:
            builtin_realm.connect(who.id, who.username, who.display_name)  # the Tavern, ready with everyone else on the host
        except Exception:
            pass  # the Tavern can be joined later; it must never stop someone signing up
    background.start(who.tenant_id)  # their own job search, from now on
    house = hosting.meta("house_name") or "your JobQuest"
    house = "the " + house[4:] if house.lower().startswith("the ") else house  # "joined the Rivera house"
    with db.acting_for(db.OWNER):  # the owner's open tabs hear that the invite worked
        bus.publish("notify", {"title": f"{who.display_name} joined {house}", "message": f"Your invite worked: @{who.username} can use JobQuest now."})
    result = await asyncio.to_thread(hosting.sign_in, body.username, body.password, request.headers.get("user-agent", ""))
    assert result is not None
    _start_session(request, response, result[0])
    return {"ok": True, "name": who.display_name}


class Reset(BaseModel):
    code: str = Field(max_length=100)
    password: str = Field(max_length=200)


@router.post("/reset")
async def reset(body: Reset, request: Request, response: Response) -> dict:
    if not config.HOST_MODE:
        raise HTTPException(404, "Not a shared JobQuest.")
    _limit(request, "reset", 10, 900)
    try:
        who = await asyncio.to_thread(hosting.reset_password, body.code, body.password)
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    result = await asyncio.to_thread(hosting.sign_in, who.username, body.password, request.headers.get("user-agent", ""))
    assert result is not None
    _start_session(request, response, result[0])
    return {"ok": True}


class PasswordChange(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(max_length=200)


@router.post("/password")
async def password(body: PasswordChange, request: Request) -> dict:
    who = _signed_in()
    _limit(request, "password", 10, 900)
    try:
        await asyncio.to_thread(hosting.change_password, who.id, body.old, body.new, request.cookies.get(COOKIE))
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


# ---------------------------------------------------------------- the owner: invites and people


@host.get("/people")
def people() -> dict:
    _owner()
    return {"people": hosting.people(), "invites": hosting.invites(), "backups": backup.status()}


class HouseIn(BaseModel):
    name: str = Field(default="", max_length=40)


@host.put("/house")
def set_house(body: HouseIn) -> dict:
    _owner()
    hosting.set_meta("house_name", " ".join(body.name.split())[:40])
    return {"house": hosting.meta("house_name") or ""}


class InviteIn(BaseModel):
    note: str = Field(default="", max_length=60)
    days: int = Field(default=hosting.INVITE_DAYS, ge=1, le=30)


@host.post("/invites")
def new_invite(body: InviteIn, request: Request) -> dict:
    who = _owner()
    code = hosting.create_invite(who.id, body.note, body.days)
    return {"link": f"{_base(request)}/join/{code}", **people()}


@host.delete("/invites/{invite_id}")
def cancel_invite(invite_id: int) -> dict:
    _owner()
    hosting.cancel_invite(invite_id)
    return people()


@host.post("/people/{account_id}/reset")
def reset_link(account_id: int, request: Request) -> dict:
    who = _owner()
    code = hosting.create_invite(who.id, "Password reset", hosting.RESET_DAYS, kind="reset", account_id=account_id)
    return {"link": f"{_base(request)}/reset/{code}"}


class PersonChange(BaseModel):
    disabled: bool


@host.put("/people/{account_id}")
async def change_person(account_id: int, body: PersonChange) -> dict:
    _owner()
    try:
        hosting.set_disabled(account_id, body.disabled)
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    if body.disabled:
        await background.stop(account_id)
    else:
        background.start(account_id)
    return people()


@host.delete("/people/{account_id}")
async def remove_person(account_id: int) -> dict:
    _owner()
    await background.stop(account_id)  # returns at once if nothing was running for them
    try:
        await asyncio.to_thread(hosting.remove, account_id)
    except hosting.AccountError as exc:
        raise HTTPException(400, str(exc)) from exc
    return people()


# ---------------------------------------------------------------- the switch: share this JobQuest


def _saved() -> dict[str, Any]:
    try:
        data = json.loads(config.HOST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _share_state() -> dict:
    saved = _saved()
    # A server (a container) can switch sharing on with environment variables; those win over the file.
    forced = os.environ.get("JOBQUEST_HOST_MODE", "") == "1"
    enabled = forced or saved.get("enabled") is True
    urls = list(config.PUBLIC_URLS) if forced and os.environ.get("JOBQUEST_PUBLIC_URLS") else [str(u) for u in saved.get("public_urls") or []]
    return {
        "running": config.HOST_MODE,  # sharing is on right now
        "enabled": enabled,  # sharing is switched on (takes effect when JobQuest restarts)
        "forced": forced,  # switched on by the server's environment: it can't be turned off from here
        "public_urls": urls,
        "has_owner": hosting.has_owner(),
        "restart_needed": not forced and (enabled != config.HOST_MODE or (enabled and urls != config.PUBLIC_URLS)),
        "port": config.PORT,
    }


@host.post("/restart")
def restart() -> dict:
    """Restart JobQuest (after switching sharing on or off), half a second after answering."""
    if config.HOST_MODE:
        _owner()
    import threading

    threading.Timer(0.5, desktop.restart).start()
    return {"ok": True}


@host.get("/share")
def get_share() -> dict:
    if config.HOST_MODE:
        _owner()
    return _share_state()


class OwnerIn(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)
    display_name: str = Field(max_length=60)


class ShareIn(BaseModel):
    enabled: bool
    public_urls: list[str] = Field(default_factory=list, max_length=4)
    owner: OwnerIn | None = None


@host.put("/share")
async def put_share(body: ShareIn) -> dict:
    """Switch sharing on or off. From the desktop app the owner's account is made right here (this
    computer is the owner's); it takes effect the next time JobQuest starts."""
    if config.HOST_MODE:
        _owner()
    urls = []
    for raw in body.public_urls:
        url = raw.strip().rstrip("/")
        if not url:
            continue
        if not url.startswith("https://") or " " in url or len(url) > 200:
            raise HTTPException(400, "Web addresses start with https:// (the tunnel gives you one).")
        urls.append(url)
    if body.enabled and not hosting.has_owner():
        if body.owner is None:
            raise HTTPException(400, "Pick your own username and password first: you'll sign in with them too.")
        try:
            await asyncio.to_thread(hosting.create_owner, body.owner.username, body.owner.password, body.owner.display_name, trusted=True)
        except hosting.AccountError as exc:
            raise HTTPException(400, str(exc)) from exc
    config.HOST_FILE.write_text(json.dumps({**_saved(), "enabled": body.enabled, "public_urls": urls}, indent=2), encoding="utf-8")
    return _share_state()
