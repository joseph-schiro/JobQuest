"""Background scanning loop + job processing pipeline.

scan:    sources → normalize → dedupe → prefilter → queue the best N for AI
worker:  queued_match → AI fit score → queued_legit → legitimacy check → ready (+ notify)
"""

from __future__ import annotations

import asyncio
import time
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, or_, select

from .. import config, db, hosting, llm, settings
from ..db import session_scope
from ..events import bus, notifier
from ..tenancy import PerTenant
from ..llm.priority import priority
from . import power
from ..models import Job, Profile, ScanLog
from ..sources import ALL_SOURCES, JobPosting, SearchQuery
from ..sources.polite import Blocked
from . import brief as briefs
from . import dedupe, experience, game, legitimacy, matching, prefilter, scout, tracker, updates

log = logging.getLogger(__name__)

MIN_PREFILTER = 25  # below this a job isn't worth an AI call
RULES_BUDGET = 60  # jobs per scan the rules judge when the AI is off (an AI judges ai_budget_per_scan, 15 by default)
FORCED_SCAN_MIN_GAP = timedelta(minutes=10)  # even "Scan now" won't hammer an API faster than this
GUEST_FORCED_GAP = timedelta(minutes=60)  # a guest's "Search now", per board
BLOCKED_COOLDOWN = (timedelta(hours=6), timedelta(hours=24))  # after a site pushes back: once, twice in a row

# Shared by everyone on this computer (one person on the desktop app; several on a shared host):
_ai_turn = asyncio.Lock()  # one background AI job at a time, taking turns in order
_source_locks: dict[str, asyncio.Lock] = {}  # one search at a time per job board, so a site never sees a burst
_site_blocked: dict[str, datetime] = {}  # a site that pushed back rests for everyone on this computer


def rarity(match: int | None) -> str:
    m = match or 0
    return "Legendary" if m >= 90 else "Epic" if m >= 80 else "Rare" if m >= 70 else "Uncommon" if m >= 60 else "Common"


class Scanner:
    def __init__(self) -> None:
        self.scanning = False
        self.current: str | None = None  # what the scanner/worker is doing right now
        self.last_scan_at: datetime | None = None
        self.last_summary: dict = {}
        self._wake_worker = asyncio.Event()
        self._scan_requested = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    # ----- lifecycle -----

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        with session_scope() as s:
            self.last_scan_at = s.scalar(select(func.max(ScanLog.started_at)))
            # Jobs interrupted mid-check last session go back in the queue.
            s.query(Job).filter(Job.stage == "error").update({"stage": "queued_match"})
        self._tasks = [asyncio.create_task(self._scan_loop()), asyncio.create_task(self._worker_loop())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # These may be called from sync API handlers running in worker threads.
    def request_scan(self) -> None:
        self._signal(self._scan_requested)

    def wake_worker(self) -> None:
        self._signal(self._wake_worker)

    def _signal(self, event: asyncio.Event) -> None:
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(event.set)

    def next_scan_at(self) -> datetime | None:
        if self.last_scan_at is None:
            return None
        last = self.last_scan_at if self.last_scan_at.tzinfo else self.last_scan_at.replace(tzinfo=timezone.utc)
        minutes = int(settings.get("scan_interval_minutes"))
        if db.tenant().id != 0:  # a guest on a shared host: searches are spaced out so everyone's fit
            minutes = max(minutes, hosting.MEMBER_SCAN_FLOOR)
        return last + timedelta(minutes=minutes)

    def status(self) -> dict:
        with session_scope() as s:
            queued = s.scalar(
                select(func.count()).select_from(Job).where(Job.stage.in_(("queued_match", "queued_legit")))
            )
        return {
            "scanning": self.scanning,
            "current": self.current,
            "queued": queued,
            "last_scan_at": self.last_scan_at,
            "next_scan_at": self.next_scan_at(),
            "last_summary": self.last_summary,
            "paused": settings.get("paused"),
        }

    def _set_current(self, text: str | None) -> None:
        self.current = text
        bus.publish("scanner", {"current": text, "scanning": self.scanning})

    # ----- scanning -----

    async def _scan_loop(self) -> None:
        await asyncio.sleep(3)
        while True:
            try:
                forced = self._scan_requested.is_set()
                self._scan_requested.clear()
                due = self.next_scan_at() is None or datetime.now(timezone.utc) >= self.next_scan_at()  # type: ignore[operator]
                quiet = not power.searching_allowed()  # a game is up, or JobQuest is paused: the search waits
                owner = db.tenant().id == 0
                wanted = owner or hosting.wants_background(db.tenant().id)  # guests who stopped coming get no searches
                if (forced or (due and wanted and not settings.get("paused") and not quiet)) and _profile_ready():
                    await self.run_scan(forced=forced)
                if not power.current().app:  # no pop-ups over a full-screen game or video; they wait
                    notifier.flush()
                    tracker.send_reminders()
                if owner:
                    await asyncio.to_thread(updates.loop_check)
            except Exception:
                log.exception("Scan loop error")
            try:
                await asyncio.wait_for(self._scan_requested.wait(), timeout=20)
            except TimeoutError:
                pass

    async def run_scan(self, forced: bool = False) -> dict:
        self.scanning = True
        self._set_current("Getting ready to search…")
        try:
            summary = await self._scan(forced)
        finally:
            self.scanning = False
            self._set_current(None)
        bus.publish("scan_done", summary)
        self.wake_worker()
        return summary

    async def _scan(self, forced: bool) -> dict:
        cfg = settings.get_all()
        secrets = settings.secrets_status()
        analysis, prefs = _profile_data()
        ctx = prefilter.ProfileContext.from_profile(analysis, prefs)
        ctx.rules = scout.rules()
        query = SearchQuery(
            terms=ctx.search_terms(analysis),
            keywords=ctx.keywords,
            remote_ok="remote" in ctx.work_modes,
            onsite_ok=bool({"onsite", "hybrid"} & set(ctx.work_modes)),
            locations=ctx.locations,
            country=prefs.get("country") or "United States",
            watchlist=cfg["watchlist"],
            also=list(ctx.also_called),
        )
        summary = {"sources": {}, "fetched": 0, "new": 0, "queued": 0, "started_at": datetime.now(timezone.utc)}
        new_ids: list[int] = []
        async with httpx.AsyncClient(
            headers={"User-Agent": config.USER_AGENT}, timeout=30, follow_redirects=True
        ) as client:
            for key, source in ALL_SOURCES.items():
                if not cfg["sources"].get(key) or not source.configured(cfg, secrets):
                    continue
                if source.unofficial and not cfg["scrapers_ok"]:
                    continue
                if (until := blocked_until(key)) is not None:
                    summary["sources"][key] = {"skipped": f"backing off until {until:%H:%M}"}
                    continue
                if not _source_due(key, source.min_interval_minutes, forced):
                    summary["sources"][key] = {"skipped": "polled recently"}
                    continue
                self._set_current(f"Searching {source.label}…")
                entry = ScanLog(source=key, fetched=0, new=0)
                lock = _source_locks.setdefault(key, asyncio.Lock())
                try:
                    async with lock:
                        if (until := blocked_until(key)) is not None:  # the site pushed back while this search waited its turn
                            summary["sources"][key] = {"skipped": f"backing off until {until:%H:%M}"}
                            continue
                        postings = await source.fetch(query, client)
                    ids = _store(postings)
                    entry.fetched, entry.new = len(postings), len(ids)
                    new_ids.extend(ids)
                    summary["sources"][key] = {"fetched": len(postings), "new": len(ids)}
                except Blocked as exc:
                    log.warning("Source %s pushed back: %s", key, exc)
                    entry.error = f"Blocked: {exc}"[:500]
                    summary["sources"][key] = {"error": str(exc)[:500], "blocked": True}
                    _site_blocked.setdefault(key, datetime.now(timezone.utc) + BLOCKED_COOLDOWN[0])
                except Exception as exc:
                    log.warning("Source %s failed: %s", key, exc)
                    entry.error = str(exc)[:500]
                    summary["sources"][key] = {"error": entry.error}
                with session_scope() as s:
                    s.add(entry)
                summary["fetched"] += entry.fetched
                summary["new"] += entry.new

        self._set_current("Sorting new jobs…")
        budget = int(cfg["ai_budget_per_scan"])
        if db.tenant().id != 0:
            budget = min(budget, hosting.MEMBER_AI_BUDGET)
        if llm.get_provider("background") is None:  # the rules cost nothing; the trust check's web lookups still need a limit
            budget = max(budget, RULES_BUDGET)
        summary["queued"] = _prefilter_and_queue(new_ids, ctx, budget)
        self.last_scan_at = summary["started_at"]
        self.last_summary = summary
        return summary

    # ----- processing -----

    async def _worker_loop(self) -> None:
        while True:
            job_id = _next_job_id()
            if job_id is None and await self._backfill_brief():
                continue
            if job_id is None:
                power.pacer.idle()
                self._wake_worker.clear()
                try:
                    await asyncio.wait_for(self._wake_worker.wait(), timeout=30)
                except TimeoutError:
                    pass
                continue
            async with _ai_turn:  # on a shared host, everyone's background jobs take turns
                await priority.wait_until_idle()  # the user's own requests go first
                await power.pacer.turn()  # then the power level's rest, and no work over a full-screen game
                started = time.monotonic()
                try:
                    await self._process(job_id)
                except Exception as exc:
                    log.exception("Processing job %s failed", job_id)
                    with session_scope() as s:
                        job = s.get(Job, job_id)
                        if job:
                            job.stage, job.stage_error = "error", str(exc)[:1000]
                    await asyncio.sleep(5)
                finally:
                    power.pacer.done(time.monotonic() - started)
                    if not self.scanning:
                        self._set_current(None)
            notifier.flush()

    async def _backfill_brief(self) -> bool:
        """When there's nothing to screen, have the AI write briefs for jobs in the feed, best first."""
        provider = llm.get_provider("background")
        # Only free local models write briefs ahead of time. With a paid API, a brief is written when the
        # user actually opens a job, so nobody gets billed for postings they never look at.
        if provider is None or provider.name != "ollama":
            return False
        cfg = settings.get_all()
        with session_scope() as s:
            candidates = s.scalars(
                select(Job).where(Job.stage == "ready", Job.match_score >= int(cfg["min_match"]),
                                  Job.legit_score >= int(cfg["min_legit"]), or_(Job.user_status.is_(None), Job.user_status != "hidden"))
                .order_by(Job.match_score.desc()).limit(200)
            ).all()  # fmt: skip
            job = next((j for j in candidates if (j.brief or {}).get("source") != "ai" and not (j.brief or {}).get("ai_failed")), None)
            if job is None:
                return False
            s.expunge(job)
        async with _ai_turn:
            await priority.wait_until_idle()
            await power.pacer.turn()
            self._set_current(f"Reading the fine print: {job.title}")
            started = time.monotonic()
            try:
                brief = await briefs.ai_brief(provider, job)
            except Exception as exc:
                log.warning("AI brief for job %s failed: %s", job.id, exc)
                with session_scope() as s:
                    row = s.get(Job, job.id)
                    if row is not None:
                        row.brief = {**briefs.brief_for(row), "ai_failed": True}
                await asyncio.sleep(5)
                return True
            finally:
                power.pacer.done(time.monotonic() - started)
                if not self.scanning:
                    self._set_current(None)
        _update(job.id, brief=brief)
        bus.publish("job_brief", {"id": job.id})
        return True

    async def _process(self, job_id: int) -> None:
        with session_scope() as s:
            job = s.get(Job, job_id)
            assert job is not None
        cfg = settings.get_all()
        provider = llm.get_provider("background")  # may be a lighter model than letters use
        analysis, prefs = _profile_data()

        if job.stage == "queued_match":
            self._set_current(f"Sizing up: {job.title} @ {job.company}")
            if provider is None:
                rules, notes = job.prefilter_score, job.prefilter_notes or []
                if job.source == "manual":  # queued with a stand-in score to jump the line: score it by the rules now
                    found = prefilter.score(job, prefilter.ProfileContext.from_profile(analysis, prefs))
                    rules, notes = found.score, found.notes
                score, detail = matching.rules_fit(rules), {"rule_only": True, "rules_score": round(rules), "why_fits": notes}
            else:
                result = await matching.score_match(provider, job, analysis, prefs)
                score, detail = result.score, result.model_dump()
            # Jobs the user brought in always get the legitimacy check: "is this real?" is often the point.
            next_stage = "queued_legit" if score >= int(cfg["min_match"]) or job.source == "manual" else "match_low"
            _update(job_id, match_score=score, match_detail=detail, stage=next_stage, stage_error=None)
            bus.publish("job", {"id": job_id, "stage": next_stage})
            return

        if job.stage == "queued_legit":
            self._set_current(f"Investigating {job.company}…")
            score, detail = await legitimacy.check(job, provider)
            passed = score >= int(cfg["min_legit"])
            stage = "ready" if passed else "legit_low"
            _update(
                job_id,
                legit_score=score,
                legit_detail=detail,
                stage=stage,
                stage_error=None,
                ready_at=datetime.now(timezone.utc) if passed else None,
            )
            bus.publish("job", {"id": job_id, "stage": stage})
            if passed:
                age = experience.age_days(job, posted_only=True)
                fresh = "Posted today: " if age is not None and age < 1 else ""  # early applicants hear back more often
                line = f"{fresh}{job.title} at {job.company} ({job.match_score}% fit)"
                bus.publish("job_found", {"id": job_id, "line": line, "rarity": rarity(job.match_score)})
                if cfg["notifications"]:
                    notifier.queue_find(line)
                game.check_achievements()
                from .squire import autopilot_offer

                autopilot_offer(job_id, job.match_score, score)


def _profile_ready() -> bool:
    with session_scope() as s:
        p = s.get(Profile, 1)
        return bool(p and p.analysis and p.preferences)


def _profile_data() -> tuple[dict, dict]:
    with session_scope() as s:
        p = s.get(Profile, 1)
        return (p.analysis or {}, p.preferences or {}) if p else ({}, {})


def _source_due(key: str, min_minutes: int, forced: bool) -> bool:
    with session_scope() as s:
        last = s.scalar(select(func.max(ScanLog.started_at)).where(ScanLog.source == key, ScanLog.error.is_(None)))
    if last is None:
        return True
    last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
    gap = FORCED_SCAN_MIN_GAP if forced else timedelta(minutes=min_minutes)
    if forced and db.tenant().id != 0:
        gap = max(gap, GUEST_FORCED_GAP)  # on a shared host, one home connection searches for everyone
    return datetime.now(timezone.utc) - last >= gap


def blocked_until(key: str) -> datetime | None:
    """When a site last refused us, the time until which JobQuest leaves it alone (else None)."""
    shared = _site_blocked.get(key)
    if shared is not None:
        if shared > datetime.now(timezone.utc):
            return shared
        _site_blocked.pop(key, None)
    with session_scope() as s:
        recent = s.execute(
            select(ScanLog.started_at, ScanLog.error).where(ScanLog.source == key).order_by(ScanLog.id.desc()).limit(2)
        ).all()
    if not recent or not (recent[0].error or "").startswith("Blocked"):
        return None
    twice = len(recent) > 1 and (recent[1].error or "").startswith("Blocked")
    last = recent[0].started_at if recent[0].started_at.tzinfo else recent[0].started_at.replace(tzinfo=timezone.utc)
    until = last + BLOCKED_COOLDOWN[1 if twice else 0]
    return until if until > datetime.now(timezone.utc) else None


def source_status() -> dict[str, dict]:
    """Per source: when it last ran, what it found, and any error or back-off (for Settings)."""
    out: dict[str, dict] = {}
    with session_scope() as s:
        for key in ALL_SOURCES:
            row = s.scalars(select(ScanLog).where(ScanLog.source == key).order_by(ScanLog.id.desc()).limit(1)).first()
            if row is None:
                continue
            until = blocked_until(key)
            out[key] = {
                "at": row.started_at,
                "fetched": row.fetched,
                "new": row.new,
                "error": (row.error or "").removeprefix("Blocked: ") or None,
                "blocked_until": until,
            }
    return out


def _store(postings: list[JobPosting]) -> list[int]:
    """Insert unseen postings; returns ids of new, non-duplicate jobs."""
    new_ids: list[int] = []
    seen: set[tuple[str, str]] = set()
    with session_scope() as s:
        for p in postings:
            if not p.external_id or not p.url or not p.title or (p.source, p.external_id) in seen:
                continue
            seen.add((p.source, p.external_id))
            exists = s.scalar(select(Job.id).where(Job.source == p.source, Job.external_id == p.external_id))
            if exists:
                continue
            p.yearly_pay()  # pay a job page filled in after the card was read
            job = Job(**{k: v for k, v in p.__dict__.items()}, dedupe_key=dedupe.key(p.company, p.title, p.location, p.remote),
                      simhash=dedupe.simhash(p.description))  # fmt: skip
            original = dedupe.find_original(s, job)  # the same job from another board, a repost, or a retitled copy
            if original is not None:
                dedupe.merge_into(original, job)
                job.stage = "duplicate"
                s.add(job)
                continue
            job.stage = "filtered"
            s.add(job)
            s.flush()
            new_ids.append(job.id)
    return new_ids


def _prefilter_and_queue(job_ids: list[int], ctx: prefilter.ProfileContext, budget: int) -> int:
    if not job_ids:
        return 0
    with session_scope() as s:
        jobs = s.scalars(select(Job).where(Job.id.in_(job_ids))).all()
        candidates = []
        for job in jobs:
            result = prefilter.score(job, ctx)
            job.prefilter_score, job.prefilter_notes, job.fit = result.score, result.notes, result.fit or None
            if result.scout and result.score >= MIN_PREFILTER:
                job.stage = "skipped"  # would have been a candidate: list it under Screened out, with Bramble's reason
            elif result.ruled_out:
                job.stage = "ruled_out"  # the right kind of job, but not one they can take: Screened out says why
            if not result.rejected and result.score >= MIN_PREFILTER:
                candidates.append(job)
        candidates.sort(key=lambda j: j.prefilter_score, reverse=True)
        for job in candidates[:budget]:
            job.stage = "queued_match"
        for job in candidates[budget:]:
            job.prefilter_notes = [*(job.prefilter_notes or []), "Over this scan's AI budget"]
        return min(len(candidates), budget)


def _next_job_id() -> int | None:
    with session_scope() as s:
        job_id = s.scalar(select(Job.id).where(Job.stage == "queued_legit").order_by(Job.match_score.desc()).limit(1))
        if job_id is None:
            job_id = s.scalar(
                select(Job.id).where(Job.stage == "queued_match").order_by(Job.prefilter_score.desc()).limit(1)
            )
        return job_id


def _update(job_id: int, **fields: object) -> None:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job:
            for k, v in fields.items():
                setattr(job, k, v)


def apply_thresholds() -> None:
    """After thresholds change, move already-scored jobs across the new lines."""
    cfg = settings.get_all()
    with session_scope() as s:
        s.query(Job).filter(Job.stage == "match_low", Job.match_score >= int(cfg["min_match"])).update(
            {"stage": "queued_legit"}
        )
        s.query(Job).filter(Job.stage == "legit_low", Job.legit_score >= int(cfg["min_legit"])).update(
            {"stage": "ready", "ready_at": datetime.now(timezone.utc)}
        )
    scanner.wake_worker()


scanner: Scanner = PerTenant(Scanner)  # type: ignore[assignment]  # each person's own search and queue
