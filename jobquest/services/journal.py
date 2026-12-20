"""The journal: a private place to write things down. Never scored, never sent to any AI.

Why it's here: in a study of laid-off engineers (Spera, Buhrfeind and Pennebaker, 1994), those who wrote
about their thoughts and feelings for 20 minutes a day, five days running, were re-employed sooner
(52% vs under 19% eight months later). They didn't get more interviews; they did better in them. So the
journal offers that five-day "write it out" series, gentle everyday prompts, and a few for before an
interview or after a hard day. Writing about hard things can feel worse before it feels better, so the
series says so and every prompt can be skipped.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, session_scope
from ..models import utcnow

SERIES = [
    "What has losing your job, or looking for one, been like for you? Write about what happened and how it has felt, as honestly as you can. Nobody else will read this.",
    "What worries you most right now about work, money, or what people think? Let yourself write all of it down.",
    "Has this time changed how you see yourself or your work? Write about anything you've noticed, hard or surprising.",
    "Imagine a good friend were going through exactly this. What would you want them to know? Now read it as if it were written to you.",
    "Looking ahead: what kind of work, and what kind of days, do you want next? What's one small thing that would move you toward them?",
]
PROMPTS = [
    "What's one thing that went okay today, even a small one?",
    "What's taking up the most room in your head right now?",
    "What did you do today that past-you would be glad about?",
    "What would make tomorrow a little easier?",
    "Who or what helped you this week?",
    "What's something you're good at that a job posting would never ask about?",
    "If today were a weather report, what would it say?",
    "What's one thing you can let go of for tonight?",
]
MOMENTS = {
    "interview": "An interview is coming up. What are you nervous about? Write it all down, then write the best thing that could happen.",
    "rejection": "You got a no. How does it feel, honestly? What would you say to a friend who got the same email?",
    "win": "Something went well. What was it, and what did you do that helped it happen?",
}


class JournalEntry(Base):
    __tablename__ = "journal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16), default="free")  # series | prompt | moment | free
    step: Mapped[int | None] = mapped_column(Integer)  # 1-5 for the write-it-out series
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


def as_dict(e: JournalEntry) -> dict:
    return {"id": e.id, "day": e.day.isoformat(), "prompt": e.prompt, "kind": e.kind, "step": e.step, "text": e.text, "created_at": e.created_at}


def entries(limit: int = 200) -> list[dict]:
    with session_scope() as s:
        return [as_dict(e) for e in s.scalars(select(JournalEntry).order_by(JournalEntry.day.desc(), JournalEntry.id.desc()).limit(limit))]


def series_done() -> int:
    with session_scope() as s:
        steps = {e.step for e in s.scalars(select(JournalEntry).where(JournalEntry.kind == "series", JournalEntry.text != ""))}
    return len(steps - {None})


def today_prompts(moment: str | None = None) -> dict:
    """What to offer today: the next step of the series (if started or not yet tried), a daily prompt, and a moment
    prompt when something just happened (an interview soon, a rejection)."""
    d = date.today()
    done = series_done()
    if moment is None:
        moment = _moment_now(d)
    with session_scope() as s:
        wrote_series_today = s.scalar(select(JournalEntry.id).where(JournalEntry.kind == "series", JournalEntry.day == d)) is not None
    seed = int(hashlib.sha256(d.isoformat().encode()).hexdigest(), 16)
    return {
        "series": {"step": done + 1, "of": len(SERIES), "prompt": SERIES[done]} if done < len(SERIES) and not wrote_series_today else None,
        "series_done": done,
        "daily": PROMPTS[seed % len(PROMPTS)],
        "moment": {"kind": moment, "prompt": MOMENTS[moment]} if moment in MOMENTS else None,
    }


def _moment_now(d: date) -> str | None:
    """A rejection logged today, or an interview in the next two days, gets its own prompt."""
    from datetime import timedelta, timezone

    from ..models import XPEvent
    from .tracker import JobEvent

    with session_scope() as s:
        if s.scalar(select(XPEvent.id).where(XPEvent.kind == "rejection_logged", XPEvent.day == d.isoformat())):
            return "rejection"
        now = datetime.now(timezone.utc)
        soon = s.scalar(select(JobEvent.id).where(JobEvent.kind == "interview", JobEvent.done.is_(False), JobEvent.at >= now, JobEvent.at <= now + timedelta(days=2)))
        if soon:
            return "interview"
        if s.scalar(select(XPEvent.id).where(XPEvent.kind.in_(("status_interviewing", "status_offer")), XPEvent.day == d.isoformat())):
            return "win"
    return None


def write(text: str, prompt: str = "", kind: str = "free", step: int | None = None, entry_id: int | None = None) -> dict:
    text = text.strip()
    with session_scope() as s:
        if entry_id is not None:
            e = s.get(JournalEntry, entry_id)
            if e is None:
                raise ValueError("Not found")
            e.text = text
        else:
            kind = kind if kind in ("series", "prompt", "moment", "free") else "free"
            e = JournalEntry(day=date.today(), prompt=prompt[:1000], kind=kind, step=step if kind == "series" else None, text=text)
            s.add(e)
        s.flush()
        return as_dict(e)


def delete(entry_id: int) -> None:
    with session_scope() as s:
        e = s.get(JournalEntry, entry_id)
        if e is not None:
            s.delete(e)
