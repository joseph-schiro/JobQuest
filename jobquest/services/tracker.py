"""The application tracker's memory: when you applied, interviews on the calendar, follow-ups due, and how
each job ended.

Written for someone who's worn down by the search:
  * applying schedules a gentle follow-up reminder a week later, so nothing has to be remembered
  * an interview gets a date, a reminder the day before and an hour before, and a thank-you nudge after
  * closing a job asks what happened. A rejection is logged as a real answer (with XP and a short recovery
    moment that shows the plan the person wrote for this day), and a month of silence is named for what it
    usually is: the company never wrote back, which says nothing about the applicant
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import settings
from ..db import Base, session_scope
from ..events import bus, notifier
from ..models import Job, utcnow
from . import game

log = logging.getLogger(__name__)

FOLLOWUP_DAYS = 7  # first nudge after applying; a second one comes a week after that
QUIET_DAYS = 30  # applied, no word, nothing scheduled: offer to close it as "no reply"
REMINDER_KINDS = ("followup", "thanks")  # to-dos that disappear when done or when the job closes
HISTORY_KINDS = ("applied", "interviewing", "offer", "closed", "reopened", "heard_back")
EVENT_KINDS = ("interview", *REMINDER_KINDS, *HISTORY_KINDS)

CLOSE_REASONS: dict[str, str] = {
    "rejected": "They said no",
    "no_reply": "Never heard back",
    "withdrew": "I withdrew",
    "filled": "The job was filled or pulled",
    "declined": "I turned down the offer",
    "other": "Something else",
}
INTERVIEW_KINDS: dict[str, str] = {
    "phone": "Phone call",
    "video": "Video call",
    "onsite": "In person",
    "assessment": "Test or assignment",
    "other": "Interview",
}


class JobEvent(Base):
    """One thing on a job's timeline: something that happened, or something scheduled (an interview, a reminder)."""

    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # when it happened, or is due
    title: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(String(32), default="")  # interview kind, close reason...
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    notified: Mapped[str] = mapped_column(String(32), default="")  # which desktop reminders already went out
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def as_dict(e: JobEvent) -> dict:
    return {
        "id": e.id,
        "job_id": e.job_id,
        "kind": e.kind,
        "at": _aware(e.at),
        "title": e.title,
        "note": e.note,
        "detail": e.detail,
        "done": e.done,
    }


def _pending(s, job_id: int, kinds: tuple[str, ...]) -> list[JobEvent]:  # type: ignore[no-untyped-def]
    return list(s.scalars(select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.kind.in_(kinds), JobEvent.done.is_(False))))


def _clear_reminders(s, job_id: int) -> None:  # type: ignore[no-untyped-def]
    for e in _pending(s, job_id, REMINDER_KINDS):
        s.delete(e)


def _schedule_followup(s, job: Job, days: int = FOLLOWUP_DAYS) -> None:  # type: ignore[no-untyped-def]
    if _pending(s, job.id, ("followup",)):
        return
    s.add(JobEvent(job_id=job.id, kind="followup", at=_now() + timedelta(days=days), title="Follow up if you haven’t heard back"))


def status_changed(s, job: Job, old: str | None, new: str | None) -> None:  # type: ignore[no-untyped-def]
    """Keep the timeline in step with the tracker. Call inside the session that changed `job.user_status`."""
    if old == new:
        return
    now = _now()
    if new == "applied":
        if job.applied_at is None:
            job.applied_at = now
            s.add(JobEvent(job_id=job.id, kind="applied", at=now, title="Applied", done=True))
        _schedule_followup(s, job)
    elif new in ("interviewing", "offer"):
        if job.applied_at is None:
            job.applied_at = now  # skipped a step on the board: they must have applied
        for e in _pending(s, job.id, ("followup",)):
            s.delete(e)
        s.add(JobEvent(job_id=job.id, kind=new, at=now, title="Interviewing" if new == "interviewing" else "Got an offer", done=True))
    elif new in ("closed", "hidden", None):
        _clear_reminders(s, job.id)
        for e in _pending(s, job.id, ("interview",)):
            if _aware(e.at) > now:
                s.delete(e)  # an interview that won't happen now
            else:
                e.done = True
        if old == "closed":
            job.close_reason = None
            if new is None:
                s.add(JobEvent(job_id=job.id, kind="reopened", at=now, title="Reopened", done=True))
    if old == "closed" and new not in ("closed", None):
        job.close_reason = None


def events_for(job_id: int) -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.at))
        return [as_dict(e) for e in rows]


def next_for(job_ids: list[int]) -> dict[int, dict]:
    """The next scheduled thing per job (an interview first, else the earliest reminder), for cards on the board."""
    if not job_ids:
        return {}
    out: dict[int, dict] = {}
    with session_scope() as s:
        rows = s.scalars(
            select(JobEvent)
            .where(JobEvent.job_id.in_(job_ids), JobEvent.kind.in_(("interview", *REMINDER_KINDS)), JobEvent.done.is_(False))
            .order_by(JobEvent.at)
        )
        for e in rows:
            current = out.get(e.job_id)
            if current is None or (e.kind == "interview" and current["kind"] != "interview"):
                out[e.job_id] = as_dict(e)
    return out


# ----- scheduling -----


def add_interview(job_id: int, at: datetime, kind: str = "video", with_whom: str = "", note: str = "") -> dict:
    """Put an interview on the calendar. Moves the job to Interviewing if it wasn't there yet."""
    kind = kind if kind in INTERVIEW_KINDS else "other"
    moved = False
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        if job.user_status in (None, "saved", "applied", "hidden", "closed"):
            old, job.user_status = job.user_status, "interviewing"
            job.status_updated_at = _now()
            status_changed(s, job, old, "interviewing")
            moved = True
        title = INTERVIEW_KINDS[kind] + (f" with {with_whom.strip()}" if with_whom.strip() else "")
        event = JobEvent(job_id=job_id, kind="interview", at=_aware(at), title=title[:200], note=note.strip(), detail=kind)
        s.add(event)
        s.flush()
        result = as_dict(event)
    reward = game.award("status_interviewing", job_id=job_id) if moved else {}
    bus.publish("tracker", {"job_id": job_id})
    return {"event": result, "moved": moved, "reward": reward}


def add_interview_pending(job_id: int, to_do: str) -> dict:
    """They want to interview but no time is set yet: move to Interviewing and put the reply on today's list."""
    moved = False
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        if job.user_status != "interviewing":
            old, job.user_status = job.user_status, "interviewing"
            job.status_updated_at = _now()
            status_changed(s, job, old, "interviewing")
            moved = True
    reward = game.award("status_interviewing", job_id=job_id) if moved else {}
    return {"event": add_reminder(job_id, _now(), to_do), "moved": moved, "reward": reward}


def add_reminder(job_id: int, at: datetime, title: str = "", kind: str = "followup") -> dict:
    with session_scope() as s:
        if s.get(Job, job_id) is None:
            raise ValueError("Job not found")
        event = JobEvent(job_id=job_id, kind=kind if kind in REMINDER_KINDS else "followup", at=_aware(at),
                         title=(title.strip() or "Follow up if you haven’t heard back")[:200])  # fmt: skip
        s.add(event)
        s.flush()
        result = as_dict(event)
    bus.publish("tracker", {"job_id": job_id})
    return result


def update_event(event_id: int, changes: dict) -> dict:
    with session_scope() as s:
        e = s.get(JobEvent, event_id)
        if e is None:
            raise ValueError("Not found")
        if changes.get("at") is not None:
            e.at = _aware(changes["at"])
            e.notified = ""  # moved: remind again
        for key in ("title", "note"):
            if changes.get(key) is not None:
                setattr(e, key, str(changes[key])[:200] if key == "title" else str(changes[key]))
        if changes.get("detail") is not None and e.kind == "interview" and changes["detail"] in INTERVIEW_KINDS:
            e.detail = changes["detail"]
        followed_up = False
        if changes.get("done") is not None:
            followed_up = bool(changes["done"]) and not e.done and e.kind == "followup"
            e.done = bool(changes["done"])
            if e.done and e.kind == "interview":
                _thank_you(s, e)
        result = as_dict(e)
        job = s.get(Job, e.job_id)
        if followed_up and job is not None and job.user_status == "applied":
            sent_before = s.scalar(select(JobEvent.id).where(JobEvent.job_id == job.id, JobEvent.kind == "followup", JobEvent.done.is_(True), JobEvent.id != e.id))
            if not sent_before:
                s.flush()
                _schedule_followup(s, job)  # one more gentle nudge a week later, then it's up to them
    bus.publish("tracker", {"job_id": result["job_id"]})
    return result


def followed_up(job_id: int, kind: str = "followup") -> None:
    """A follow-up or thank-you email went out: tick off the reminder it answers (the earliest one due)."""
    kinds = ("thanks",) if kind == "thanks" else REMINDER_KINDS
    with session_scope() as s:
        due = s.scalar(
            select(JobEvent.id)
            .where(JobEvent.job_id == job_id, JobEvent.kind.in_(kinds), JobEvent.done.is_(False), JobEvent.at <= _now() + timedelta(days=2))
            .order_by(JobEvent.at)
        )
    if due is not None:
        update_event(due, {"done": True})


def _thank_you(s, interview: JobEvent) -> None:  # type: ignore[no-untyped-def]
    if not _pending(s, interview.job_id, ("thanks",)):
        due = max(_now(), (_aware(interview.at) or _now()) + timedelta(hours=1))
        s.add(JobEvent(job_id=interview.job_id, kind="thanks", at=due, title="Send a short thank-you note"))


def delete_event(event_id: int) -> None:
    with session_scope() as s:
        e = s.get(JobEvent, event_id)
        if e is not None:
            job_id = e.job_id
            s.delete(e)
        else:
            return
    bus.publish("tracker", {"job_id": job_id})


# ----- closing a job, kindly -----

CARE: dict[str, list[dict]] = {
    "rejected": [
        {"title": "That one stung. You still got an answer.",
         "body": "A no is closure, and most companies never even send one. It’s a judgment on one application, on one day, by a few busy people. It isn’t a judgment on you."},
        {"title": "You put yourself out there. That took nerve.",
         "body": "Every person who’s ever been hired heard a pile of no’s first. This one is behind you now, and nothing about it shrinks what you can do."},
        {"title": "Rejections hurt because you cared.",
         "body": "Caring is the right instinct. Give yourself a minute: you showed up, you tried, and you got a real answer back."},
    ],
    "no_reply": [
        {"title": "Silence is on them, not you.",
         "body": "Most applications never get a reply at all; many listings were never really open. Closing it frees up the space it was taking in your head."},
        {"title": "Closing the loop yourself counts.",
         "body": "They didn’t write back, so you decided for them. That’s you taking charge of your search, not giving up."},
    ],
    "withdrew": [
        {"title": "Knowing what you don’t want is progress.",
         "body": "Walking away from a poor fit saves your energy for the ones that matter."},
    ],
    "filled": [
        {"title": "Timing, not talent.",
         "body": "Jobs get filled, frozen and pulled every day for reasons nobody outside ever hears. This one just closed its door."},
    ],
    "declined": [
        {"title": "You turned down an offer. Look at you.",
         "body": "Getting to choose means you’re worth choosing. Trust what told you no."},
    ],
    "other": [
        {"title": "Closed and filed away.",
         "body": "One less thing to carry. On to the next."},
    ],
}
NEXT_STEPS: dict[str, list[str]] = {
    "rejected": ["Take the rest of the day off if you want it: a rest day keeps your streak.", "Get a glass of water and step outside for five minutes.",
                 "Text someone who's on your side.", "Look at just one new job, only if you feel like it."],
    "no_reply": ["Look at two new jobs while you're here.", "Send a follow-up on another application that's gone quiet."],
}


def close(job_id: int, reason: str, note: str = "") -> dict:
    """Close a job with what happened. Returns the reward and a short recovery card for the UI."""
    reason = reason if reason in CLOSE_REASONS else "other"
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        old = job.user_status
        job.user_status = "closed"
        job.status_updated_at = _now()
        status_changed(s, job, old, "closed")
        job.close_reason = reason
        s.add(JobEvent(job_id=job_id, kind="closed", at=_now(), title=CLOSE_REASONS[reason], note=note.strip(), detail=reason, done=True))
        applied = job.applied_at is not None
        title, company = job.title, job.company
        answers = _count_closed(s, ("rejected",)) if reason == "rejected" else 0
    kind = "rejection_logged" if reason == "rejected" and applied else "loop_closed" if reason in ("no_reply", "withdrew", "filled", "declined") else ""
    reward = game.award(kind, job_id=job_id) if kind else {}
    bus.publish("tracker", {"job_id": job_id})
    return {"reward": reward, "care": care(reason, title, company, answers)}


def _count_closed(s, reasons: tuple[str, ...]) -> int:  # type: ignore[no-untyped-def]
    since = _now() - timedelta(days=30)
    return len(list(s.scalars(select(JobEvent.id).where(JobEvent.kind == "closed", JobEvent.detail.in_(reasons), JobEvent.at >= since))))


def care(reason: str, title: str = "", company: str = "", answers: int = 0) -> dict:
    words = random.choice(CARE.get(reason, CARE["other"]))
    plan = (settings.get("setback_plan") or "").strip()
    out = {
        "reason": reason,
        "label": CLOSE_REASONS.get(reason, ""),
        "title": words["title"],
        "body": words["body"],
        "plan": plan,
        "ask_plan": reason == "rejected" and not plan,
        "steps": NEXT_STEPS.get(reason, [])[:3],
        "reflect": reason == "rejected",
        "job": f"{title} at {company}" if title else "",
    }
    if reason == "rejected" and answers >= 2:
        out["count_line"] = f"That’s {answers} real answers this month. Each one means you were in the running."
    return out


def reflect(job_id: int, text: str) -> None:
    """Save the private 'what would you tell a friend?' note on the job's closing entry."""
    text = text.strip()
    if not text:
        return
    with session_scope() as s:
        e = s.scalar(select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.kind == "closed").order_by(JobEvent.id.desc()))
        if e is not None:
            e.note = (e.note + "\n\n" if e.note else "") + text


# ----- the agenda (Home's "Coming up") and desktop reminders -----


def agenda(days: int = 14) -> dict:
    """Interviews in the next two weeks, reminders that are due, and applications that have gone quiet."""
    now = _now()
    horizon = now + timedelta(days=days)
    with session_scope() as s:
        rows = list(s.scalars(
            select(JobEvent)
            .where(JobEvent.kind.in_(("interview", *REMINDER_KINDS)), JobEvent.done.is_(False), JobEvent.at <= horizon)
            .order_by(JobEvent.at)
        ))  # fmt: skip
        jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_({e.job_id for e in rows})))} if rows else {}
        items = []
        for e in rows:
            job = jobs.get(e.job_id)
            if job is None or job.user_status in ("closed", "hidden"):
                continue
            at = _aware(e.at)
            if e.kind == "interview":
                if at < now - timedelta(hours=3):
                    continue  # it's over: the Timeline asks how it went
            elif at > now + timedelta(days=1):
                continue  # reminders only show once they're due (today or overdue)
            items.append({**as_dict(e), "job_title": job.title, "job_company": job.company})
        quiet = []
        pending_jobs = {e.job_id for e in rows}
        cutoff = now - timedelta(days=QUIET_DAYS)
        for job in s.scalars(select(Job).where(Job.user_status == "applied")):
            since = _aware(job.applied_at) or _aware(job.status_updated_at)
            if since and since < cutoff and job.id not in pending_jobs and not _pending(s, job.id, ("followup",)):
                quiet.append({"job_id": job.id, "job_title": job.title, "job_company": job.company, "days": (now - since).days})
        past = list(s.scalars(
            select(JobEvent).where(JobEvent.kind == "interview", JobEvent.done.is_(False), JobEvent.at < now - timedelta(hours=3))
        ))  # fmt: skip
        how_did_it_go = []
        for e in past:
            job = s.get(Job, e.job_id)
            if job is not None and job.user_status not in ("closed", "hidden"):
                how_did_it_go.append({**as_dict(e), "job_title": job.title, "job_company": job.company})
    from .people import due as people_due

    return {"items": items, "quiet": sorted(quiet, key=lambda q: -q["days"])[:5], "past_interviews": how_did_it_go[:5], "people": people_due()[:5]}


def keep_waiting(job_id: int) -> dict:
    """'Still hoping': check back in two weeks instead of closing a quiet application."""
    return add_reminder(job_id, _now() + timedelta(days=14), "Check in: still no word?")


def _when(at: datetime) -> str:
    local = at.astimezone()
    hour = local.strftime("%I:%M %p").lstrip("0")
    days = (local.date() - datetime.now().astimezone().date()).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else local.strftime("%A")
    return f"{day} at {hour}"


def send_reminders() -> int:
    """Desktop notifications: the day before an interview, an hour before, and reminders on the day they're due.
    Called from the scanner's loop; each one goes out once."""
    if not settings.get("notifications"):
        return 0
    now = _now()
    sent = 0
    with session_scope() as s:
        rows = list(s.scalars(
            select(JobEvent).where(JobEvent.kind.in_(("interview", *REMINDER_KINDS)), JobEvent.done.is_(False),
                                   JobEvent.at <= now + timedelta(hours=24), JobEvent.at >= now - timedelta(days=3))
        ))  # fmt: skip
        for e in rows:
            job = s.get(Job, e.job_id)
            if job is None or job.user_status in ("closed", "hidden"):
                continue
            at = _aware(e.at)
            flags = set(filter(None, e.notified.split(",")))
            message = None
            if e.kind == "interview":
                if at < now:
                    continue
                if at - now <= timedelta(minutes=70) and "hour" not in flags:
                    flags |= {"hour", "day"}
                    message = ("Interview soon", f"{e.title} for {job.title} at {job.company}, {_when(at)}. You’ve got this.")
                elif "day" not in flags and at - now > timedelta(minutes=70):
                    flags.add("day")
                    message = ("Interview coming up", f"{e.title} for {job.title} at {job.company}, {_when(at)}. A practice call helps.")
            elif at <= now and "due" not in flags:
                flags.add("due")
                text = "Time to send a thank-you note" if e.kind == "thanks" else e.title
                message = (text, f"{job.title} at {job.company}. Open JobQuest for a draft.")
            if message:
                e.notified = ",".join(sorted(flags))
                notifier.notify(*message)
                sent += 1
    return sent


def ics(event_id: int) -> tuple[str, str]:
    """A calendar file for an interview, so it lands in Outlook, Google Calendar or the phone."""
    with session_scope() as s:
        e = s.get(JobEvent, event_id)
        if e is None or e.kind != "interview":
            raise ValueError("Not found")
        job = s.get(Job, e.job_id)
        at = _aware(e.at).astimezone(timezone.utc)
        end = at + timedelta(hours=1)
        summary = f"{e.title}: {job.title} at {job.company}" if job else e.title
        description = ((e.note or "") + ("\n\nPosting: " + (job.apply_url or job.url) if job else "")).strip()
        stamp = "%Y%m%dT%H%M%SZ"

        def esc(text: str) -> str:
            return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

        body = "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//JobQuest//Interview//EN", "BEGIN:VEVENT",
            f"UID:jobquest-{e.id}@localhost", f"DTSTAMP:{_now().strftime(stamp)}", f"DTSTART:{at.strftime(stamp)}",
            f"DTEND:{end.strftime(stamp)}", f"SUMMARY:{esc(summary)}", f"DESCRIPTION:{esc(description)}",
            "BEGIN:VALARM", "TRIGGER:-PT1H", "ACTION:DISPLAY", "DESCRIPTION:Interview in an hour", "END:VALARM",
            "END:VEVENT", "END:VCALENDAR", "",
        ])  # fmt: skip
        name = f"interview-{(job.company if job else 'job')}".replace(" ", "-")[:40] + ".ics"
    return body, name
