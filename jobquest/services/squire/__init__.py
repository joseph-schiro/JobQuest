"""The Squire: JobQuest's application helper. It fills job application forms in a visible browser
from your saved details and resume, asks you about anything it can't back up, and (only if you
choose auto mode) submits for you within a daily limit. See runner.py for the browser side."""

from __future__ import annotations

from sqlalchemy import select

from ... import db, settings
from ...db import session_scope
from ...models import Job
from .ats import target_for
from .runner import mark_applied, resume_file, runner
from .store import OPEN_STATES, Application, facts, missing_essentials, submitted_today, to_dict, update

__all__ = ["enqueue", "runner", "list_applications", "confirm_submitted", "cancel", "autopilot_offer", "resume_file", "facts"]


def enqueue(job_id: int, mode: str | None = None) -> dict:
    """Queue a job for the Squire (or return the application already open for it)."""
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise LookupError("Job not found")
        open_app = s.scalar(select(Application).where(Application.job_id == job_id, Application.status.in_(OPEN_STATES)))
        if open_app is not None:
            return to_dict(open_app)
        target = target_for(job)
        app = Application(job_id=job_id, mode=mode or settings.get("squire_mode"), ats=target.ats, url=target.url,
                          status="queued" if target.support != "none" else "failed",
                          message="Waiting its turn…" if target.support != "none" else target.note)  # fmt: skip
        if job.user_status in (None, "hidden"):
            job.user_status = "saved"
        s.add(app)
        s.flush()
        data = to_dict(app)
    if data["status"] == "queued":
        runner.wake()
    return data


def cancel(app_id: int) -> dict | None:
    with session_scope() as s:
        app = s.get(Application, app_id)
        if app is None:
            return None
        status = app.status
    if status == "queued":
        return update(app_id, status="cancelled", message="Removed from the queue.")
    runner.cancel(app_id)
    if status in ("waiting_you", "needs_you") and runner.current != app_id:
        return update(app_id, status="cancelled", message="Stopped.")
    return update(app_id, message="Stopping…")


def confirm_submitted(app_id: int) -> dict | None:
    """The user says they submitted it themselves (e.g. the confirmation page wasn't recognized)."""
    from datetime import datetime, timezone

    mark_applied(app_id)
    return update(app_id, status="submitted", submitted_at=datetime.now(timezone.utc), message="Marked as submitted by you.")


def list_applications(limit: int = 60) -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(Application).order_by(Application.id.desc()).limit(limit)).all()
        jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_({r.job_id for r in rows})))}
        out = []
        for r in rows:
            job = jobs.get(r.job_id)
            out.append(to_dict(r) | {"job": {"id": r.job_id, "title": job.title if job else "?", "company": job.company if job else "?",
                                            "match_score": job.match_score if job else None}})  # fmt: skip
        return out


def autopilot_offer(job_id: int, match: int | None, legit: int | None) -> bool:
    """Called when a scan finds a good job: queue it if the user turned on autopilot."""
    if db.tenant().id != 0:  # the Squire drives a browser on this computer: only for its own person
        return False
    cfg = settings.get_all()
    if not cfg["squire_autopilot"] or (match or 0) < int(cfg["squire_autopilot_min_fit"]) or (legit or 0) < int(cfg["min_legit"]):
        return False
    if missing_essentials(facts()):
        return False
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None or target_for(job).support == "none" or job.user_status in ("hidden", "applied", "interviewing", "offer", "closed"):
            return False
    queued_today = submitted_today()
    if cfg["squire_mode"] == "auto" and queued_today >= int(cfg["squire_daily_cap"]):
        return False
    enqueue(job_id)
    return True


def candidates(limit: int = 40) -> list[dict]:
    """Claimed jobs not yet applied to and not already with the Squire, best fit first."""
    with session_scope() as s:
        busy = set(s.scalars(select(Application.job_id).where(Application.status.in_((*OPEN_STATES, "submitted")))))
        jobs = s.scalars(select(Job).where(Job.user_status == "saved").order_by(Job.match_score.desc().nullslast()).limit(200)).all()
        out = []
        for job in jobs:
            if job.id in busy:
                continue
            t = target_for(job)
            out.append({"id": job.id, "title": job.title, "company": job.company, "match_score": job.match_score,
                        "ats": t.ats, "support": t.support, "note": t.note})  # fmt: skip
            if len(out) >= limit:
                break
        return out
