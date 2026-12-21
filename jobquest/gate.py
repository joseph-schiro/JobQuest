"""Who may do what on a shared JobQuest (host mode).

The desktop app answers only this computer (see app.py). A shared host is reached from the internet
through a tunnel, so it asks everyone to sign in, works on the signed-in person's own data, and keeps
the computer-wide controls (AI models, power, updates, invites, the Squire's browser) for the owner.
"""

from __future__ import annotations

import json
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

from . import builtin_realm, config, db, hosting

COOKIE = "jq_session"
OPEN_PATHS = ("/api/health", "/api/auth/")
OWNER_ONLY = ("/api/ollama", "/api/updates", "/api/desktop", "/api/autostart", "/api/host", "/api/squire",
              "/api/llm/test", "/api/notify/test")  # fmt: skip
OWNER_ONLY_CHANGES = ("/api/power",)  # everyone may see whether the host computer is busy
GUEST_CHANGES = (300, 600)  # a guest's changes per 10 minutes: plenty for a person, a wall for a runaway script
# Requests that set the shared AI to work (letters, the Forge, practice calls, briefs, chats): one person can't hog it.
AI_WORDS = ("letter", "forge", "interview", "brief", "email", "builder", "scout", "followup", "thanks", "counter", "reach", "draft",
            "path", "analyze", "resume", "manual", "debrief", "reflect")  # fmt: skip
GUEST_AI = (60, 600)


def _cookie(header: str) -> str | None:
    if not header:
        return None
    jar = SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return None
    morsel = jar.get(COOKIE)
    return morsel.value if morsel else None


def same_site(origin: str, headers: dict[str, str]) -> bool:
    """The request came from a JobQuest page itself, not from some other site the person has open."""
    netloc = urlsplit(origin).netloc
    if not netloc:
        return False
    own = {headers.get("host", ""), headers.get("x-forwarded-host", "")}
    own |= {urlsplit(u).netloc for u in config.PUBLIC_URLS}
    return netloc in own - {""}


async def _reply(send, status: int, detail: str, **extra: object) -> None:  # type: ignore[no-untyped-def]
    body = json.dumps({"detail": detail, **extra}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})  # fmt: skip
    await send({"type": "http.response.body", "body": body})


class HostGate:
    """ASGI middleware: sign-in, the owner's controls, and whose database each request works on."""

    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        path, method = scope.get("path", ""), scope.get("method", "GET")
        origin = headers.get("origin")
        if origin and not same_site(origin, headers):
            await _reply(send, 403, "Cross-origin request blocked")
            return
        if path.startswith(builtin_realm.CLOSED_PATHS):  # realm accounts are only made inside, for people on the host
            await _reply(send, 404, "Not found")
            return
        who = hosting.member_for_token(_cookie(headers.get("cookie", "")))
        if path.startswith("/api/") and not path.startswith(OPEN_PATHS):
            if who is None:
                await _reply(send, 401, "Please sign in.", signin=True)
                return
            if not who.is_owner:
                if path.startswith(OWNER_ONLY) or (method != "GET" and path.startswith(OWNER_ONLY_CHANGES)):
                    await _reply(send, 403, "Only the person who runs this JobQuest can change that.")
                    return
                if method not in ("GET", "HEAD") and not hosting.limiter.allow(f"changes:{who.id}", *GUEST_CHANGES):
                    await _reply(send, 429, "That's a lot at once. Give it a minute.")
                    return
                if method == "POST" and any(w in path for w in AI_WORDS) and not hosting.limiter.allow(f"ai:{who.id}", *GUEST_AI):
                    await _reply(send, 429, "The AI is shared, and you've kept it busy for a while. Give it a few minutes.")
                    return
        member_token = hosting.current.set(who)
        tenant_token = db._current.set(hosting.tenant_for(who)) if who is not None else None  # noqa: SLF001
        try:
            await self.app(scope, receive, send)
        finally:
            if tenant_token is not None:
                db._current.reset(tenant_token)  # noqa: SLF001
            hosting.current.reset(member_token)
