"""Database tables. Single-user app: one Profile row (id=1), one GameState row (id=1)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class Profile(Base):
    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resume_filename: Mapped[str | None] = mapped_column(String(255))
    resume_text: Mapped[str | None] = mapped_column(Text)
    # none | running | done | error
    analysis_status: Mapped[str] = mapped_column(String(16), default="none")
    analysis_progress: Mapped[str | None] = mapped_column(String(255))
    analysis_error: Mapped[str | None] = mapped_column(Text)
    analysis: Mapped[dict | None] = mapped_column(JSON)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preferences: Mapped[dict | None] = mapped_column(JSON)
    contact: Mapped[dict | None] = mapped_column(JSON)  # letter header: name, email, phone, location, links
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Job(Base):
    """A job posting plus everything JobQuest has worked out about it.

    Pipeline `stage` values:
      duplicate      the same job already stored, from this or another board (counted on the original)
      filtered       rejected by the cheap rule-based prefilter
      queued_match   waiting for the AI fit check
      match_low      fit score under the user's threshold
      queued_legit   waiting for the legitimacy check
      legit_low      legitimacy under the user's threshold
      ready          passed everything; shown in the feed
      skipped        ruled out by something the user told Bramble, the scout (services/scout.py)
      error          processing failed (retried on next pass)
    """

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(500))
    company: Mapped[str] = mapped_column(String(255))
    company_url: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(500))
    remote: Mapped[bool | None] = mapped_column(Boolean)
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    salary_text: Mapped[str | None] = mapped_column(String(255))
    employment_type: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list | None] = mapped_column(JSON)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    dedupe_key: Mapped[str] = mapped_column(String(500), index=True)  # company|title|place, tidied (services/dedupe.py)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    also_at: Mapped[list | None] = mapped_column(JSON)  # the same job listed elsewhere: [{"source", "url"}]
    simhash: Mapped[str | None] = mapped_column(String(16))  # fingerprint of the description, for spotting reposts

    stage: Mapped[str] = mapped_column(String(16), default="filtered", index=True)
    stage_error: Mapped[str | None] = mapped_column(Text)
    prefilter_score: Mapped[float] = mapped_column(Float, default=0)
    prefilter_notes: Mapped[list | None] = mapped_column(JSON)
    fit: Mapped[dict | None] = mapped_column(JSON)  # what the rules worked out: level, years, skills, eligibility (services/prefilter.py)
    match_score: Mapped[int | None] = mapped_column(Integer)
    match_detail: Mapped[dict | None] = mapped_column(JSON)
    legit_score: Mapped[int | None] = mapped_column(Integer)
    legit_detail: Mapped[dict | None] = mapped_column(JSON)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    brief: Mapped[dict | None] = mapped_column(JSON)  # the posting boiled down (see services/brief.py)

    # User-side tracking: None | saved | applied | interviewing | offer | closed | hidden
    user_status: Mapped[str | None] = mapped_column(String(16), index=True)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    pass_reason: Mapped[str | None] = mapped_column(String(32))  # why it was passed in the Hunt
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # first moved to Applied (services/tracker.py)
    close_reason: Mapped[str | None] = mapped_column(String(16))  # rejected | no_reply | withdrew | filled | declined | other
    offer: Mapped[dict | None] = mapped_column(JSON)  # what was offered, once it reaches Offer (services/offers.py)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)


class CoverLetter(Base):
    """One saved version of a cover letter for a job. New drafts add versions; edits update in place."""

    __tablename__ = "cover_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    # generating | checking | ready | error
    status: Mapped[str] = mapped_column(String(16), default="generating")
    progress: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(Text)
    tone: Mapped[str] = mapped_column(String(32), default="warm")
    length: Mapped[str] = mapped_column(String(16), default="standard")
    instructions: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, default="")
    gaps: Mapped[list | None] = mapped_column(JSON)  # job asks for it, resume doesn't show it: left out on purpose
    fact_check: Mapped[dict | None] = mapped_column(JSON)  # {issues, verdict, ai_checked, checked_at, stale, fixed}
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class GameState(Base):
    __tablename__ = "game_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    xp: Mapped[int] = mapped_column(Integer, default=0)
    streak: Mapped[int] = mapped_column(Integer, default=0)
    best_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_active_day: Mapped[str | None] = mapped_column(String(10))  # YYYY-MM-DD (local)
    last_rest_week: Mapped[str | None] = mapped_column(String(10))  # ISO year-week of last rest token use


class XPEvent(Base):
    __tablename__ = "xp_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    xp: Mapped[int] = mapped_column(Integer)
    job_id: Mapped[int | None] = mapped_column(Integer)
    day: Mapped[str] = mapped_column(String(10), index=True)  # local YYYY-MM-DD
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    note: Mapped[str | None] = mapped_column(String(255))


class Achievement(Base):
    __tablename__ = "achievements"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScanLog(Base):
    __tablename__ = "scan_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
