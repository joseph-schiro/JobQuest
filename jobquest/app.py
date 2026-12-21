"""FastAPI application: API routers, background services, and the built web UI."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import mimetypes

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware

from . import builtin_realm, config, db, hosting, settings
from .api import auth, builder, desktop, jobs, letters, journal, ollama, people, profile, realm, scout, squire, system, tracker, updates, voice
from .db import init_db
from .events import bus
from .gate import HostGate
from .services import backup
from .services import letters as letter_service
from .services import power
from .services import profile as profile_service
from .services.realm_sync import realm_sync
from .services.scanner import scanner
from .services.squire import runner as squire_runner
from .tenancy import background

log = logging.getLogger(__name__)


async def _nothing() -> None:
    return None


def _recover() -> None:
    """A resume read or cover letter cut off by a restart goes back to where it can be tried again."""
    profile_service.recover_interrupted()
    letter_service.recover_interrupted()


async def _stop_scanner() -> None:
    await scanner.stop()
    scanner.drop(db.tenant().id)  # type: ignore[attr-defined]


async def _stop_realm_sync() -> None:
    await realm_sync.stop()
    realm_sync.drop(db.tenant().id)  # type: ignore[attr-defined]


# Each person's own background work: their job search and their realm sync (one person on the desktop app).
background.register(start=lambda: scanner.start(), stop=_stop_scanner)
background.register(start=lambda: realm_sync.start(), stop=_stop_realm_sync)
background.register(start=settings.migrate_look, stop=_nothing)  # each person's one-time look moves
background.register(start=_recover, stop=_nothing)


def _start_sharing() -> None:
    """A shared host: everyone's job search runs, and a first-time host prints its setup code."""
    for member_id in hosting.member_ids():
        background.start(member_id)
    code = hosting.setup_code()
    if code:
        where = config.PUBLIC_URLS[0] if config.PUBLIC_URLS else config.BASE_URL
        log.warning("JobQuest is shared but has no owner yet. Open %s and use setup code %s to create the owner's account.", where, code)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    bus.bind_loop(asyncio.get_running_loop())
    background.live = True
    if config.HOST_MODE:
        builtin_realm.connect_everyone()  # everyone on the host gets a Tavern account before their syncs start
    background.start(0)  # this computer's own person
    if config.HOST_MODE:
        _start_sharing()
    watcher = asyncio.create_task(power.watch())  # quiet during games, and memory let go at once
    backups = asyncio.create_task(backup.keep_daily()) if config.HOST_MODE else None  # everyone's data, once a day
    squire_runner.bind_main_loop(asyncio.get_running_loop())
    yield
    await asyncio.to_thread(squire_runner.shutdown)
    await background.stop_all()
    background.live = False
    watcher.cancel()
    if backups:
        backups.cancel()


mimetypes.add_type("application/manifest+json", ".webmanifest")


class HashedFiles(StaticFiles):
    """Vite's build output: every build gets new file names, so browsers may keep these for a year."""

    def file_response(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"  # already zipped


def create_app() -> FastAPI:
    app = FastAPI(title=config.APP_NAME, version=config.VERSION, lifespan=lifespan)
    if config.HOST_MODE:
        # Shared: reached through a tunnel, so everyone signs in and works on their own data (gate.py).
        app.add_middleware(HostGate)

        @app.exception_handler(HTTPException)
        async def guests_ask_the_owner(request: Request, exc: HTTPException):  # type: ignore[no-untyped-def]
            if isinstance(exc.detail, str) and exc.detail.startswith("Set up an AI"):
                exc = HTTPException(exc.status_code, hosting.no_ai(exc.detail), headers=exc.headers)
            return await http_exception_handler(request, exc)
    else:
        # Only this machine, only our own pages: blocks DNS-rebinding and cross-site requests from other tabs.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

        allowed_origins = {f"http://127.0.0.1:{config.PORT}", f"http://localhost:{config.PORT}",
                           "http://127.0.0.1:5173", "http://localhost:5173"}  # fmt: skip

        @app.middleware("http")
        async def same_origin_only(request: Request, call_next):  # type: ignore[no-untyped-def]
            origin = request.headers.get("origin")
            if origin and origin not in allowed_origins:
                return JSONResponse({"detail": "Cross-origin request blocked"}, status_code=403)
            return await call_next(request)

    # Compressed, the app's script is a fifth of its size. Tunnels like Tailscale Funnel pass bytes through as
    # they are, so a phone opening a shared JobQuest feels this. Live updates (text/event-stream) are left alone.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6, exclude_content_types=(*DEFAULT_EXCLUDED_CONTENT_TYPES, DOCX))

    for router in (system.router, profile.router, jobs.router, letters.router, ollama.router, desktop.router, realm.router, squire.router,
                   scout.router, builder.router, tracker.router, people.router, journal.router, voice.router, updates.router,
                   auth.router, auth.host):
        app.include_router(router)

    if config.HOST_MODE:
        builtin_realm.mount(app)  # the Tavern's realm, built in: /realm/v1

    assets = config.STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", HashedFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):  # type: ignore[no-untyped-def]
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = config.STATIC_DIR / path
        if path and candidate.is_file() and config.STATIC_DIR in candidate.resolve().parents:
            return FileResponse(candidate)
        index = config.STATIC_DIR / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})  # always checked, so an update shows up at once
        return HTMLResponse("<h1>JobQuest API is running</h1><p>The web UI hasn't been built yet: run build.bat.</p>")

    return app
