"""Keep guests' web requests off the host's own network.

On a shared host, guests can make JobQuest open web pages: a job link they paste, the company site
the legitimacy check visits, the realm they connect to. Those requests come from the host computer,
so they must never reach its private network (the router's admin page, other computers, Ollama).
The owner's own requests are left alone, just like on the desktop app.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Any

import httpx

from . import config, db


def public_host(host: str) -> bool:
    """True when every address the name points at is on the public internet."""
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        return ip.is_global and not ip.is_multicast
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return True  # can't be resolved: the request fails by itself
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def _own_realm(url: httpx.URL) -> bool:
    """This same JobQuest's built-in realm (see builtin_realm.py)."""
    return url.host in ("127.0.0.1", "localhost") and url.port == config.PORT and url.path.startswith("/realm/v1/")


async def _check(request: httpx.Request) -> None:
    if _own_realm(request.url):
        return
    if not await asyncio.to_thread(public_host, request.url.host):
        raise httpx.ConnectError(f"{request.url.host} is on a private network, which JobQuest won't visit for you.", request=request)


def guarded() -> bool:
    return config.HOST_MODE and db.tenant().id != 0


def client_options() -> dict[str, Any]:
    """Extra httpx.AsyncClient arguments: on a shared host, every request a guest causes (redirects too) is checked."""
    return {"event_hooks": {"request": [_check]}} if guarded() else {}
