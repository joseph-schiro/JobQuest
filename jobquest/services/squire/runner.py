"""The Squire's hands: a visible Edge window (its own JobQuest profile) that fills application forms.

It runs in its own thread and event loop so browser work never stalls the app. AI calls (answers,
tailored resumes, cover letters) are handed to the main loop, where the "user first" priority lock
lives. Review mode fills and waits for the user to press Submit; auto mode submits by itself, but
only when every required question has a trustworthy answer and no CAPTCHA appears.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import threading
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ... import config, db, llm, settings
from ...db import session_scope
from ...events import bus, notifier
from ...llm.priority import priority
from ...models import Job, Profile
from .. import docx_export, forge, game, letters
from ..profile import contact_info
from . import answers as ans
from .ats import target_for
from .store import Application, facts, missing_essentials, remember, submitted_today, update

log = logging.getLogger(__name__)

PAGE_JS = Path(__file__).with_name("page.js")
PROFILE_DIR = config.DATA_DIR / "squire-browser"
FILES_DIR = config.DATA_DIR / "applications"
REVIEW_WAIT_S = 45 * 60  # how long a filled form waits for the user before the Squire moves on
IDLE_CLOSE_S = 10 * 60
TEXT_KINDS = {"text", "email", "tel", "number", "url", "textarea", "date"}
CONFIRM_TEXT = re.compile(
    r"thank(s| you)[^.!\n]{0,60}(appl|submi)|application (has been |was )?(successfully )?(submitted|received|sent|complete)|"
    r"we('ve| have) received your application|successfully (applied|submitted)|you('ve| have) (successfully )?applied|application submitted",
    re.I,
)
CONFIRM_URL = re.compile(r"confirm|thank|success|submitted|/applied|complete", re.I)
CAPTCHA_FRAMES = re.compile(r"recaptcha/api2/bframe|recaptcha/enterprise/bframe|hcaptcha\.com/.*(challenge|captcha)|challenges\.cloudflare\.com", re.I)
APPLY_BUTTON = re.compile(r"^\s*(apply( now| for this (job|position|role))?|i'?m interested|start (your )?application)\s*$", re.I)


def close_stray_browsers() -> int:
    """Close Edge/Chrome left running on the Squire's own profile (e.g. after JobQuest crashed), so no
    orphaned application windows linger and the profile isn't locked. Never touches the user's browser."""
    if sys.platform != "win32":
        return 0
    import subprocess

    profile = str(PROFILE_DIR).replace("'", "''")
    script = (
        "$n = 0; Get-CimInstance Win32_Process -Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | "
        f"Where-Object {{ $_.CommandLine -and $_.CommandLine.Contains('{profile}') }} | "
        "ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; $n++ } catch {} }; $n"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                             timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)  # fmt: skip
        closed = int((out.stdout or "0").strip().splitlines()[-1] or 0)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0
    if closed:
        log.info("Closed %d leftover Squire browser process(es)", closed)
    return closed


def resume_file() -> Path | None:
    """The resume file the user uploaded (kept since JobQuest 0.4)."""
    folder = db.tenant().folder / "resume"
    files = sorted((p for p in folder.glob("*") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True) if folder.exists() else []
    return files[0] if files else None


class Runner:
    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._main: asyncio.AbstractEventLoop | None = None
        self._pw: Any = None
        self._ctx: Any = None
        self.current: int | None = None  # application id being worked on
        self._cancel: set[int] = set()
        self._captured: dict[str, Any] | None = None
        self.error: str | None = None

    # ----- control (called from the app's threads) -----

    def bind_main_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._main = loop

    def wake(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run_thread, name="squire", daemon=True)
            self._thread.start()
        elif self._loop and self._wake:
            self._loop.call_soon_threadsafe(self._wake.set)

    def cancel(self, app_id: int) -> None:
        self._cancel.add(app_id)
        self.wake()

    def status(self) -> dict:
        return {"running": bool(self._thread and self._thread.is_alive()), "browser_open": self._ctx is not None,
                "current": self.current, "error": self.error}  # fmt: skip

    def shutdown(self) -> None:
        if self._loop and self._ctx:
            fut = asyncio.run_coroutine_threadsafe(self._close_browser(), self._loop)
            try:
                fut.result(timeout=10)
            except Exception:
                pass

    # ----- the thread -----

    def _run_thread(self) -> None:
        loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()  # Playwright needs subprocesses
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main_loop())
        except Exception:
            log.exception("Squire thread crashed")
        finally:
            loop.run_until_complete(self._close_browser())
            loop.close()
            self._loop = None

    async def _main_loop(self) -> None:
        self._wake = asyncio.Event()
        idle_since = datetime.now(timezone.utc)
        while True:
            app_id = _next_queued()
            if app_id is not None:
                self.current = app_id
                try:
                    await self._process(app_id)
                except Exception as exc:
                    log.exception("Squire failed on application %s", app_id)
                    _set(app_id, status="failed", message=f"Something went wrong: {str(exc)[:200]}")
                finally:
                    self.current = None
                    self._cancel.discard(app_id)
                idle_since = datetime.now(timezone.utc)
                continue
            if self._ctx is not None and (datetime.now(timezone.utc) - idle_since).total_seconds() > IDLE_CLOSE_S:
                await self._close_browser()
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=30)
            except TimeoutError:
                pass

    async def _on_main(self, factory: Callable[[], Awaitable[Any]], timeout: float = 900) -> Any:
        """Run a coroutine on the app's main loop (AI work queues behind the user's own requests there)."""
        if self._main is None:
            return await factory()

        async def wrapped() -> Any:
            async with priority.interactive():
                return await factory()

        return await asyncio.wait_for(asyncio.wrap_future(asyncio.run_coroutine_threadsafe(wrapped(), self._main)), timeout)

    # ----- browser -----

    async def _browser(self) -> Any:
        if self._ctx is not None:
            return self._ctx
        from playwright.async_api import async_playwright

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(close_stray_browsers)
        self._pw = await async_playwright().start()
        last_error: Exception | None = None
        for channel in ("msedge", "chrome"):
            try:
                self._ctx = await self._pw.chromium.launch_persistent_context(
                    str(PROFILE_DIR), channel=channel, headless=os.environ.get("JOBQUEST_SQUIRE_HEADLESS") == "1",
                    no_viewport=True, args=["--start-maximized"],
                )
                break
            except Exception as exc:  # that browser isn't installed
                last_error = exc
        if self._ctx is None:
            raise RuntimeError(f"Couldn't open Microsoft Edge or Google Chrome: {last_error}")
        await self._ctx.add_init_script(path=str(PAGE_JS))
        await self._ctx.expose_binding("jqCapture", self._on_capture)
        self._ctx.on("close", lambda _: setattr(self, "_ctx", None))
        self.error = None
        return self._ctx

    async def _close_browser(self) -> None:
        try:
            if self._ctx is not None:
                await self._ctx.close()
        except Exception:
            pass
        self._ctx = None
        try:
            if self._pw is not None:
                await self._pw.stop()
        except Exception:
            pass
        self._pw = None

    def _on_capture(self, _source: Any, payload: dict) -> None:
        self._captured = payload

    # ----- one application -----

    async def _process(self, app_id: int) -> None:
        cfg = settings.get_all()
        with session_scope() as s:
            app = s.get(Application, app_id)
            job = s.get(Job, app.job_id) if app else None
            if app is None or job is None:
                return
            mode = app.mode
            target = target_for(job)
            job_info = {"id": job.id, "title": job.title, "company": job.company, "description": job.description or ""}
            profile = s.get(Profile, 1)
            resume_text = (profile.resume_text or "") if profile else ""
        if target.support == "none":
            _set(app_id, status="failed", ats=target.ats, url=target.url, message=target.note)
            return
        f = facts()
        missing = missing_essentials(f)
        if missing:
            _set(app_id, status="needs_you", message=f"Add your applicant details first (Squire setup): {', '.join(missing)}.")
            return
        if mode == "auto" and target.support == "full" and submitted_today() >= int(cfg["squire_daily_cap"]):
            mode = "review"
            _set(app_id, mode="review")
        if target.support != "full":
            mode = "review"
        _set(app_id, status="working", ats=target.ats, url=target.url, message="Getting your documents ready…")

        files = await self._documents(app_id, job_info, cfg)
        if files.get("resume") is None:
            _set(app_id, status="needs_you", message="Upload your resume file in Squire setup (or turn on tailored resumes) so the Squire has something to attach.")
            return

        _set(app_id, message="Opening the application…")
        ctx = await self._browser()
        page = await ctx.new_page()
        self._captured = None
        outcome = None
        try:
            await page.goto(target.url, wait_until="domcontentloaded", timeout=60000)
            await _settle(page)
            outcome = await self._fill_and_finish(app_id, page, mode, target, f, files, job_info, resume_text, cfg)
        finally:
            # A submitted or stopped application's tab closes; one still waiting on the user stays open.
            if outcome in ("submitted", "cancelled") and not page.is_closed():
                await page.close()

    async def _documents(self, app_id: int, job: dict, cfg: dict) -> dict[str, str | None]:
        folder = FILES_DIR / str(app_id)
        folder.mkdir(parents=True, exist_ok=True)
        files: dict[str, str | None] = {"resume": None, "cover": None}
        provider = llm.get_provider("interactive")
        if cfg["squire_tailor"] and provider is not None:
            _set(app_id, message="Forging a resume for this job…")
            data = forge.get(job["id"])
            try:
                data = data or await self._on_main(lambda: forge.forge(provider, job["id"]))
            except Exception as exc:
                log.warning("Tailored resume failed for job %s: %s", job["id"], exc)
                data = None
            if data:
                contact = forge.contact_for_export()
                with session_scope() as s:
                    name = forge.filename(s.get(Job, job["id"]), contact)
                path = folder / name
                try:
                    try:
                        blob = forge.build_docx(data["data"], contact)
                    except forge.StaleResume:  # their resume changed since this job's was forged
                        data = await self._on_main(lambda: forge.forge(provider, job["id"]))
                        blob = forge.build_docx(data["data"], contact)
                    path.write_bytes(blob)
                    files["resume"] = str(path)
                except Exception as exc:
                    log.warning("Tailored resume file failed for job %s: %s", job["id"], exc)
        if files["resume"] is None and (original := resume_file()):
            files["resume"] = str(original)
        if cfg["squire_cover_letter"] == "always":
            files["cover"] = await self._cover_letter(app_id, job, folder)
        _set(app_id, resume_file=files["resume"], cover_file=files["cover"])
        return files

    async def _cover_letter(self, app_id: int, job: dict, folder: Path) -> str | None:
        """The newest finished letter for this job, writing one first if there isn't any."""
        ready = [x for x in letters.list_for_job(job["id"]) if x["status"] == "ready" and x.get("content")]
        if not ready and llm.get_provider("interactive") is not None:
            _set(app_id, message="Writing a cover letter…")
            from ...schemas import LetterOptions

            letter_id = letters.create(job["id"], LetterOptions())
            try:
                await self._on_main(lambda: letters.generate(letter_id))
            except Exception as exc:
                log.warning("Cover letter failed for job %s: %s", job["id"], exc)
            ready = [x for x in letters.list_for_job(job["id"]) if x["status"] == "ready" and x.get("content")]
        if not ready:
            return None
        content = ready[0]["content"]
        with session_scope() as s:
            p = s.get(Profile, 1)
            contact = contact_info(p) if p else {}
        path = folder / docx_export.letter_filename(job["company"], job["title"])
        path.write_bytes(docx_export.cover_letter_docx(content, contact, job["company"]))
        (folder / "cover-letter.txt").write_text(content, encoding="utf-8")
        return str(path)

    async def _fill_and_finish(self, app_id, page, mode, target, f, files, job, resume_text, cfg) -> str:
        frames_seen: dict[int, str] = {}
        resolved: dict[str, ans.Resolved] = {}  # "frame:id" → answer
        field_meta: dict[str, dict] = {}
        by_signature: dict[str, ans.Resolved] = {}  # pages that re-render get new element ids; don't ask twice
        tried_apply_button = False
        submitted_click = False
        submitted_at = 0.0
        form_url = page.url
        deadline = asyncio.get_running_loop().time() + REVIEW_WAIT_S
        last_report = ""

        while True:
            if app_id in self._cancel:
                _set(app_id, status="cancelled", message="Stopped.")
                return "cancelled"
            if page.is_closed():
                return self._closed(app_id, resolved, submitted_click)
            if await _confirmed(page, form_url, bool(resolved)):
                return await self._submitted(app_id, page, resolved, field_meta)

            new_fields = await self._scan(page, frames_seen)
            fresh = []
            for fld in (x for x in new_fields if x["key"] not in resolved):
                known = by_signature.get(_signature(fld))
                if known is not None:  # the same question, re-rendered: refill only if it was emptied
                    resolved[fld["key"]] = known
                    field_meta[fld["key"]] = {k: v for k, v in fld.items() if k != "frame"}
                    if known.value and not (fld.get("value") or "").strip() and fld["kind"] in TEXT_KINDS:
                        await self._fill(page, fld, known)
                else:
                    fresh.append(fld)
            if not resolved and len([x for x in new_fields if x["kind"] != "file"]) < 2 and not tried_apply_button:
                tried_apply_button = True
                if await _click_apply(page):
                    await _settle(page)
                    continue
            if fresh:
                _set(app_id, message=f"Filling in {len(fresh)} question{'s' if len(fresh) != 1 else ''}…")
                if cfg["squire_cover_letter"] == "if_asked" and not files.get("cover") and any(
                    ans.COVER_FILE.search(x.get("label") or "") for x in fresh
                ):
                    files["cover"] = await self._cover_letter(app_id, job, FILES_DIR / str(app_id))
                await self._answer(fresh, f, files, job, resume_text, resolved, field_meta)
                for fld in fresh:
                    await self._fill(page, fld, resolved[fld["key"]])
                    by_signature[_signature(fld)] = resolved[fld["key"]]
                form_url = page.url
                _set(app_id, fields=[_public(r, field_meta.get(k)) for k, r in resolved.items()])

            todo = ans.needs_user(list(resolved.values()))
            captcha = await _captcha_showing(page)
            summary = _summary(resolved, todo, captcha, mode)
            if summary != last_report:
                last_report = summary
                await _banner(page, summary, "warn" if todo or captcha else "ok")
                auto_ready = mode == "auto" and target.support == "full" and not submitted_click
                status = "needs_you" if (todo or captcha) else "working" if auto_ready else "waiting_you"
                _set(app_id, status=status, message=_plain(resolved, todo, captcha, mode))
                if status == "needs_you":
                    notifier.notify("The Squire needs you", f"{job['title']} at {job['company']}: {_plain(resolved, todo, captcha, mode)}")

            can_submit = mode == "auto" and target.support == "full" and resolved and not todo and not captcha and not submitted_click
            if can_submit and not fresh:
                if await _click_submit(page):
                    submitted_click = True
                    submitted_at = asyncio.get_running_loop().time()
                    _set(app_id, message="Submitted; waiting for the confirmation page…")
                    await _settle(page, 6000)
                    continue
            if submitted_click and mode == "auto" and asyncio.get_running_loop().time() - submitted_at > 45:
                # Pressed Submit but no thank-you page: a validation error or a check the Squire can't see.
                mode = "review"
                last_report = ""
                _set(app_id, status="needs_you", message="Pressed Submit, but no confirmation appeared. Look at the browser window: the form may be pointing at a problem.")
                notifier.notify("The Squire needs you", f"{job['title']} at {job['company']}: the form didn't confirm the application.")
            if asyncio.get_running_loop().time() > deadline:
                _set(app_id, status="waiting_you", message="Filled and waiting. Submit it in the Squire's browser window when you're ready, then tell JobQuest it's done.")
                return "timeout"
            await asyncio.sleep(2)

    async def _scan(self, page, frames_seen: dict[int, str]) -> list[dict]:
        out: list[dict] = []
        for frame in page.frames:
            try:
                fields = await frame.evaluate("() => window.__jq ? window.__jq.scan() : []")
            except Exception:
                continue
            if not fields:
                continue
            tag = frames_seen.setdefault(id(frame), f"fr{len(frames_seen)}")
            for fld in fields:
                fld["key"] = f"{tag}:{fld['id']}"
                fld["frame"] = frame
                out.append(fld)
        return out

    async def _answer(self, fresh, f, files, job, resume_text, resolved, field_meta) -> None:
        plain = [{k: v for k, v in x.items() if k != "frame"} | {"id": x["key"]} for x in fresh]
        results = ans.resolve_known(plain, f, files)
        meta = {x["id"]: x for x in plain}
        unknown = ans.for_ai(results, meta)
        provider = llm.get_provider("interactive")
        if unknown and provider is not None:
            try:
                ai = await self._on_main(lambda: ans.ask_ai(provider, unknown, meta, f, resume_text, job), timeout=600)
                ans.merge_ai(results, ai, meta)
            except Exception as exc:
                log.warning("Squire AI answers failed: %s", exc)
        for r, x in zip(results, fresh, strict=True):
            resolved[x["key"]] = r
            field_meta[x["key"]] = {k: v for k, v in x.items() if k != "frame"}

    async def _fill(self, page, fld: dict, r: ans.Resolved) -> None:
        frame = fld["frame"]
        raw_id = fld["id"]
        loc = frame.locator(f'[data-jq="{raw_id}"]')
        state = "missing" if (r.required and not r.value) else "drafted" if r.source in ("drafted", "consent") else "filled"
        try:
            if r.value:
                kind = r.kind
                if kind in TEXT_KINDS:
                    if not (fld.get("value") or "").strip():
                        await loc.fill(r.value, timeout=5000)
                        if (await loc.input_value()).strip() != r.value.strip():
                            await loc.click()
                            await loc.press_sequentially(r.value, delay=10)
                elif kind == "select":
                    await loc.select_option(label=r.value, timeout=5000)
                elif kind in ("radio", "checkboxgroup"):
                    options = fld.get("options") or []
                    wanted = [v.strip() for v in r.value.split(",")] if kind == "checkboxgroup" else [r.value]
                    group = frame.locator(f'[data-jq-group="{raw_id}"]')
                    for w in wanted:
                        if w in options:
                            await _tick(group.nth(options.index(w)))
                elif kind == "checkbox":
                    if ans.YES.match(r.value) and not fld.get("checked"):
                        await _tick(loc)
                elif kind == "file":
                    await loc.set_input_files(r.value, timeout=10000)
                elif kind == "combobox":
                    chosen = await _choose_combobox(frame, loc, r.value)
                    if chosen:
                        r.value = chosen
                    else:
                        r.note = r.note or f"Couldn't pick “{r.value}” from the list; choose it yourself."
                        state = "missing" if r.required else "filled"
                        r.value, r.source = "", "unknown"
        except Exception as exc:
            log.info("Squire couldn't fill %r: %s", r.label, exc)
            r.note = "Couldn't fill this one automatically."
            if r.required:
                r.value, r.source, state = "", "unknown", "missing"
        try:
            await frame.evaluate("([id, s, n]) => window.__jq && window.__jq.mark(id, s, n)", [raw_id, state, r.note])
        except Exception:
            pass

    def _closed(self, app_id: int, resolved: dict, submitted_click: bool) -> str:
        if self._captured and self._captured.get("reason") in ("submit", "click"):
            self._learn(app_id, resolved)
            _set(app_id, status="waiting_you", message="The window closed right after you pressed Submit. Did it go through? Tell JobQuest below.")
        else:
            _set(app_id, status="cancelled", message="The application tab was closed before it was submitted.")
        return "closed"

    async def _submitted(self, app_id: int, page, resolved: dict, field_meta: dict) -> str:
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        shot = FILES_DIR / str(app_id) / "confirmation.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        try:
            await page.screenshot(path=str(shot), full_page=False)
        except Exception:
            shot = None  # type: ignore[assignment]
        learned = self._learn(app_id, resolved)
        mark_applied(app_id)
        _set(app_id, status="submitted", submitted_at=datetime.now(timezone.utc), screenshot=str(shot) if shot else None, learned=learned,
             message="Submitted! JobQuest saw the confirmation page." + (f" Learned {learned} new answer{'s' if learned != 1 else ''}." if learned else ""))  # fmt: skip
        bus.publish("squire", {"id": app_id, "status": "submitted"})
        return "submitted"

    def _learn(self, app_id: int, resolved: dict) -> int:
        """Remember what the user typed into questions the Squire couldn't answer."""
        payload = self._captured or {}
        values = payload.get("values") or {}
        count = 0
        for key, r in resolved.items():
            raw_id = key.split(":", 1)[1]
            value = str(values.get(raw_id) or "").strip()
            if r.source != "unknown" or not value or r.kind in ("file",) or ans.fact_for(r.label):
                continue
            if r.kind == "textarea" and len(value) > 400:
                continue  # long free text is usually job-specific
            if remember(r.label, value):
                count += 1
        return count


def _signature(fld: dict) -> str:
    return f"{fld['key'].split(':', 1)[0]}|{fld.get('kind')}|{fld.get('name')}|{fld.get('label')}"


def _next_queued() -> int | None:
    with session_scope() as s:
        return s.scalar(select(Application.id).where(Application.status == "queued").order_by(Application.id).limit(1))


def _set(app_id: int, **fields: object) -> None:
    data = update(app_id, **fields)
    if data:
        bus.publish("squire", {"id": app_id, "status": data["status"]})


def _public(r: ans.Resolved, meta: dict | None) -> dict:
    value = r.value
    if r.kind == "file" and value:
        value = Path(value).name
    return {"label": r.label, "kind": r.kind, "required": r.required, "value": value[:600], "source": r.source, "note": r.note,
            "options": (meta or {}).get("options", [])[:30]}  # fmt: skip


def _summary(resolved: dict, todo: list, captcha: bool, mode: str) -> str:
    filled = sum(1 for r in resolved.values() if r.value)
    drafted = sum(1 for r in resolved.values() if r.source in ("drafted", "consent"))
    lines = [f"<b>🛡️ JobQuest Squire</b><br>Filled {filled} of {len(resolved)} fields."]
    if drafted:
        lines.append(f"<span style='color:#9db8ff'>Blue</span> = {drafted} AI-written or agreement answer{'s' if drafted != 1 else ''}: please read.")
    if todo:
        lines.append(f"<span style='color:#f5a524'>Yellow</span> = {len(todo)} question{'s' if len(todo) != 1 else ''} only you can answer.")
    if captcha:
        lines.append("<b>A human check (CAPTCHA) appeared.</b> Solve it and the Squire carries on.")
    if mode == "auto" and not todo and not captcha:
        lines.append("Submitting for you…")
    else:
        lines.append("Check everything, then press the form's <b>Submit</b> button.")
    return "<br>".join(lines)


def _plain(resolved: dict, todo: list, captcha: bool, mode: str) -> str:
    if captcha:
        return "A CAPTCHA appeared in the Squire's browser window. Solve it there."
    if todo:
        names = ", ".join(f"“{r.label[:60]}”" for r in todo[:3])
        return f"Needs your answer{'s' if len(todo) != 1 else ''} in the browser window: {names}{' and more' if len(todo) > 3 else ''}."
    if mode == "auto":
        return "Everything's filled; submitting."
    return "Filled in. Check it in the browser window and press Submit."


async def _settle(page, ms: int = 2500) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=ms + 6000)
    except Exception:
        pass
    await asyncio.sleep(ms / 1000)


async def _banner(page, html: str, tone: str) -> None:
    try:
        await page.main_frame.evaluate("([h, t]) => window.__jq && window.__jq.banner(h, t)", [html, tone])
    except Exception:
        pass


async def _confirmed(page, form_url: str, had_form: bool) -> bool:
    """A thank-you message after leaving the form (or the form disappearing), or a confirmation address."""
    if not had_form:
        return False
    try:
        url = page.url
        text = await page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 6000)")
        fields_left = await page.evaluate("() => [...document.querySelectorAll('[data-jq]')].filter(e => e.getClientRects().length).length")
    except Exception:
        return False
    left_form = url != form_url
    if left_form and CONFIRM_URL.search(url) and not CONFIRM_URL.search(form_url):
        return True
    return bool(CONFIRM_TEXT.search(text or "")) and (left_form or fields_left == 0)


async def _captcha_showing(page) -> bool:
    for frame in page.frames:
        if not CAPTCHA_FRAMES.search(frame.url or ""):
            continue
        try:
            el = await frame.frame_element()
            box = await el.bounding_box()
            if box and box["width"] > 60 and box["height"] > 60 and await el.is_visible():
                return True
        except Exception:
            continue
    return False


async def _click_apply(page) -> bool:
    for frame in page.frames:
        try:
            buttons = frame.get_by_role("button", name=APPLY_BUTTON).or_(frame.get_by_role("link", name=APPLY_BUTTON))
            if await buttons.count():
                await buttons.first.click(timeout=5000)
                return True
        except Exception:
            continue
    return False


async def _click_submit(page) -> bool:
    for frame in page.frames:
        candidates = frame.locator(
            "[data-qa='btn-submit'], button[type='submit'], input[type='submit'], "
            "button:has-text('Submit application'), button:has-text('Submit Application'), button:has-text('Submit')"
        )
        try:
            count = await candidates.count()
            for i in range(count):
                btn = candidates.nth(i)
                if await btn.is_visible() and await btn.is_enabled():
                    await btn.click(timeout=5000)
                    return True
        except Exception:
            continue
    return False


async def _tick(box) -> None:
    """Check a radio button or checkbox. Styled ones often sit under a label or icon that swallows a
    real click, so fall back to the element's own click() and confirm it took."""
    try:
        await box.check(force=True, timeout=4000)
        return
    except Exception:
        pass
    await box.evaluate("el => { if (!el.checked) el.click(); }")
    if not await box.is_checked():
        raise RuntimeError("the choice wouldn't stay selected")


async def _choose_combobox(frame, loc, value: str) -> str | None:
    """Open a custom dropdown, pick the best-matching choice, return its text (None if nothing fits).
    Short lists are read as-is; long ones (countries) are narrowed by typing first."""
    await loc.click(timeout=5000)
    # Only the list this dropdown opened: pages keep other (hidden) option lists around, like phone country codes.
    listbox = await loc.get_attribute("aria-controls") or await loc.get_attribute("aria-owns")
    options = (frame.locator(f"[id='{listbox}'] [role='option']") if listbox else frame.locator("[role='option']")).filter(visible=True)

    async def read(wait_s: float) -> list[str]:
        for _ in range(int(wait_s / 0.25)):
            texts = [t.strip() for t in await options.all_inner_texts()]
            if any(texts):
                return texts
            await asyncio.sleep(0.25)
        return []

    texts = await read(2.0)
    choice = ans.pick_option(value, [t for t in texts if t])
    if choice is None and value != ans.DECLINE:
        try:
            if await loc.evaluate("el => el.tagName === 'INPUT'"):
                await loc.fill("")
                await loc.press_sequentially(value[:30], delay=20)
                texts = await read(2.5)
                choice = ans.pick_option(value, [t for t in texts if t])
        except Exception:
            pass
    if choice is None:
        await loc.press("Escape")
        return None
    await options.nth(texts.index(choice)).click(timeout=5000)
    return choice


def mark_applied(app_id: int) -> None:
    with session_scope() as s:
        app = s.get(Application, app_id)
        job = s.get(Job, app.job_id) if app else None
        if job is None or job.user_status in ("applied", "interviewing", "offer"):
            return
        job.user_status = "applied"
        job.status_updated_at = datetime.now(timezone.utc)
        job_id = job.id
    game.award("job_applied", job_id=job_id)  # publishes its own XP event for the UI


runner = Runner()
