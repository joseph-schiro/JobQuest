"""The local doorway to the Realm: connect, sign in, and pass social requests through.

The browser never sees the realm session token: it stays in the OS keychain and this backend adds it
to each request. That also means the realm needs no CORS rules for the desktop app.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import builtin_realm, config, hosting, netguard, settings
from ..services.realm_sync import realm_sync

router = APIRouter(prefix="/api/realm", tags=["realm"])
log = logging.getLogger(__name__)
_PATH_RE = re.compile(r"^[A-Za-z0-9_\-/]+$")


def _base() -> str:
    url = settings.get("realm_url")
    if not url:
        raise HTTPException(409, "Not connected to a realm yet.")
    return url.rstrip("/")


def _validate_url(url: str) -> str:
    url = url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(422, "Enter a full address, like https://realm.example.com")
    host = parsed.hostname or ""
    local = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local")
    if parsed.scheme == "http" and not local and not re.match(r"^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", host):
        raise HTTPException(422, "Use https:// for realms on the internet, so your password travels encrypted.")
    return url


async def _call(method: str, url: str, token: str | None = None, **kwargs: Any) -> httpx.Response:
    headers = {"User-Agent": config.USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=15, **netguard.client_options()) as client:
            return await client.request(method, url, headers=headers, **kwargs)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Can't reach the realm right now ({exc.__class__.__name__}).") from exc


def _detail(resp: httpx.Response) -> str:
    try:
        detail = resp.json().get("detail")
    except ValueError:
        return resp.text[:200] or resp.reason_phrase
    if isinstance(detail, list):  # validation errors: show the first message plainly
        first = detail[0] if detail else {}
        return f"{'.'.join(str(x) for x in first.get('loc', [])[1:])}: {first.get('msg', 'invalid')}".strip(": ")
    return str(detail)


@router.get("/status")
def status() -> dict:
    who = hosting.signed_in()
    if config.HOST_MODE and who is not None:
        try:
            builtin_realm.connect(who.id, who.username, who.display_name)  # on a shared JobQuest the Tavern is simply part of it
        except Exception:
            log.exception("Couldn't connect %s to the built-in realm", who.username)
    cfg = settings.get_all()
    return {
        "url": cfg["realm_url"],
        "user": cfg["realm_user"],
        "connected": bool(cfg["realm_url"] and settings.get_secret("realm_token")),
        "builtin": builtin_realm.is_builtin(cfg["realm_url"] or ""),  # this JobQuest's own realm: everyone on it is here
        "share_details": cfg["realm_share_details"],
        "last_sync": realm_sync.last_result,
    }


class Connect(BaseModel):
    url: str = Field(max_length=300)


@router.post("/probe")
async def probe(body: Connect) -> dict:
    """Check an address really is a JobQuest realm before using it."""
    url = _validate_url(body.url)
    resp = await _call("GET", f"{url}/realm/v1/health")
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code != 200 or data.get("app") != "JobQuest Realm":
        raise HTTPException(502, "That address answered, but it isn't a JobQuest realm.")
    return {"ok": True, "url": url, "version": data.get("version")}


class Auth(BaseModel):
    url: str = Field(max_length=300)
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)
    display_name: str | None = Field(default=None, max_length=40)


@router.post("/auth/{action}")
async def auth(action: str, body: Auth) -> dict:
    if action not in ("login", "register"):
        raise HTTPException(404, "Unknown action")
    url = _validate_url(body.url)
    payload: dict[str, Any] = {"username": body.username, "password": body.password}
    if action == "register":
        payload["display_name"] = body.display_name or body.username
    resp = await _call("POST", f"{url}/realm/v1/auth/{action}", json=payload)
    if resp.status_code != 200:
        raise HTTPException(resp.status_code if resp.status_code < 500 else 502, _detail(resp))
    data = resp.json()
    settings.set_secret("realm_token", data["token"])
    if url != settings.get("realm_url"):
        settings.update({"realm_url": url, "realm_synced": {}})  # a new realm starts fresh bookkeeping
    settings.update({"realm_user": data["user"]["username"]})
    await realm_sync.sync(force=True)
    return {"ok": True, "user": data["user"]}


@router.post("/logout")
async def logout() -> dict:
    token = settings.get_secret("realm_token")
    url = settings.get("realm_url")
    if token and url:
        try:
            await _call("POST", f"{url.rstrip('/')}/realm/v1/auth/logout", token)
        except HTTPException:
            pass  # signing out locally still works while offline
    settings.set_secret("realm_token", None)
    settings.update({"realm_user": ""})
    return {"ok": True}


class Prefs(BaseModel):
    share_details: bool


@router.put("/prefs")
def prefs(body: Prefs) -> dict:
    settings.update({"realm_share_details": body.share_details})
    return status()


@router.post("/sync")
async def sync_now() -> dict:
    return await realm_sync.sync(force=True)


@router.api_route("/v1/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
async def passthrough(path: str, request: Request) -> JSONResponse:
    """Forward a social request to the realm with the stored session token."""
    if not _PATH_RE.match(path) or ".." in path:
        raise HTTPException(400, "Bad path")
    token = settings.get_secret("realm_token")
    if not token:
        raise HTTPException(401, "Sign in to the realm first.")
    kwargs: dict[str, Any] = {"params": dict(request.query_params)}
    raw = await request.body()
    if raw:
        try:
            kwargs["json"] = json.loads(raw)
        except ValueError as exc:
            raise HTTPException(400, "Request body must be JSON") from exc
    resp = await _call(request.method, f"{_base()}/realm/v1/{path}", token, **kwargs)
    if resp.status_code == 401:
        settings.set_secret("realm_token", None)
        settings.update({"realm_user": ""})
    try:
        data = resp.json()
    except ValueError:
        data = {"detail": resp.text[:200]}
    if resp.status_code >= 400 and isinstance(data, dict) and not isinstance(data.get("detail"), str):
        data = {"detail": _detail(resp)}
    return JSONResponse(data, status_code=resp.status_code)
