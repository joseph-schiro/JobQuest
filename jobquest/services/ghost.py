"""Ghost-job hints: listings that may not be a real, open job right now.

Studies put "ghost" listings at roughly one in five (Greenhouse data; an arXiv study found up to 21%), and a
third of ads on big boards are over a month old. Nobody has published accuracy figures for any detector, so
these are hints with their reasons shown, never verdicts, and they never hide a job:

  age        how long ago it was posted (30+ days is common for ghosts; 60+ more so)
  reposts    JobQuest's own memory: the same company and title keeps reappearing across weeks
  evergreen  wording for "talent pools" and "future openings" rather than a job
  history    this company never wrote back the last times you applied
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import func, select

from ..db import session_scope
from ..models import Job

EVERGREEN = re.compile(
    r"talent (pool|community|network|pipeline)|future (openings|opportunities|roles|positions)|evergreen|"
    r"always (hiring|looking|accepting)|ongoing (recruitment|hiring|basis)|pipeline (role|requisition|position)|"
    r"(not|isn.t) (a |an )?(current|active|open) (opening|vacancy|position)|general application|expressions? of interest",
    re.IGNORECASE,
)


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _history(s, keys: set[str]) -> dict[str, dict]:  # type: ignore[no-untyped-def]
    """Per company+title key: when JobQuest first and last saw it, and how many listings it's had."""
    if not keys:
        return {}
    rows = s.execute(
        select(Job.dedupe_key, func.min(Job.found_at), func.max(Job.found_at), func.count()).where(Job.dedupe_key.in_(keys)).group_by(Job.dedupe_key)
    ).all()
    return {key: {"first": _aware(first), "last": _aware(last), "count": count} for key, first, last, count in rows}


def _ghosted_by(s, companies: set[str]) -> dict[str, int]:  # type: ignore[no-untyped-def]
    if not companies:
        return {}
    rows = s.execute(
        select(func.lower(Job.company), func.count()).where(func.lower(Job.company).in_(companies), Job.close_reason == "no_reply").group_by(func.lower(Job.company))
    ).all()
    return dict(rows)


def assess_many(jobs: list[Job]) -> dict[int, dict | None]:
    """Hints for a batch of jobs (one query each for history), keyed by job id. None when nothing stands out."""
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        history = _history(s, {j.dedupe_key for j in jobs if j.dedupe_key})
        ghosted = _ghosted_by(s, {j.company.lower() for j in jobs if j.company})
    out: dict[int, dict | None] = {}
    for job in jobs:
        points, reasons = 0, []
        posted = _aware(job.posted_at)
        days = (now - posted).days if posted else None
        if days is not None and days >= 30:
            points += 3 if days >= 90 else 2 if days >= 60 else 1
            reasons.append(f"Posted {days} days ago" + (": most real openings fill or close within a month or two" if days >= 60 else ""))
        seen = history.get(job.dedupe_key or "")
        if seen and seen["count"] >= 2 and seen["first"] and seen["last"]:
            span = (seen["last"] - seen["first"]).days
            first_days = (now - seen["first"]).days
            if span >= 21:
                points += 2
                reasons.append(f"Listed again and again: JobQuest first saw this role {first_days} days ago ({seen['count']} listings since)")
        m = EVERGREEN.search(f"{job.title}\n{job.description or ''}")
        if m:
            points += 2
            reasons.append(f"Reads like a talent pool, not an opening (“{m.group(0)}”)")
        times = ghosted.get((job.company or "").lower(), 0)
        if times and job.close_reason != "no_reply":
            points += 1
            reasons.append(f"{job.company} never replied to you before" + (f" ({times} times)" if times > 1 else ""))
        if points >= 2:
            out[job.id] = {"level": "likely" if points >= 4 else "maybe", "reasons": reasons, "days": days}
        else:
            out[job.id] = None
    return out


def assess(job: Job) -> dict | None:
    return assess_many([job]).get(job.id)
