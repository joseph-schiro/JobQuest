"""FastAPI application: API routers, background services, and the built web UI."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import mimetypes

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, settings
from .api import builder, desktop, jobs, letters, journal, ollama, people, profile, realm, scout, squire, system, tracker, updates, voice
from .db import init_db
from .events import bus
from .services import letters as letter_service
from .services import power
from .services import profile as profile_service
from .services.realm_sync import realm_sync
from .services.scanner import scanner
from .services.squire import runner as squire_runner


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    settings.migrate_look()
    bus.bind_loop(asyncio.get_running_loop())
    profile_service.recover_interrupted()
    letter_service.recover_interrupted()
    scanner.start()
    watcher = asyncio.create_task(power.watch())  # quiet during games, and memory let go at once
    realm_sync.start()
    squire_runner.bind_main_loop(asyncio.get_running_loop())
    yield
    await asyncio.to_thread(squire_runner.shutdown)
    await realm_sync.stop()
    await scanner.stop()
    watcher.cancel()


mimetypes.add_type("application/manifest+json", ".webmanifest")


def create_app() -> FastAPI:
    app = FastAPI(title=config.APP_NAME, version=config.VERSION, lifespan=lifespan)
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

    for router in (system.router, profile.router, jobs.router, letters.router, ollama.router, desktop.router, realm.router, squire.router,
                   scout.router, builder.router, tracker.router, people.router, journal.router, voice.router, updates.router):
        app.include_router(router)

    assets = config.STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):  # type: ignore[no-untyped-def]
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = config.STATIC_DIR / path
        if path and candidate.is_file() and config.STATIC_DIR in candidate.resolve().parents:
            return FileResponse(candidate)
        index = config.STATIC_DIR / "index.html"
        if index.is_file():
            return FileResponse(index)
        return HTMLResponse("<h1>JobQuest API is running</h1><p>The web UI hasn't been built yet: run build.bat.</p>")

    return app
