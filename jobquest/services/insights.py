"""'Your numbers': what's working in the search, from the user's own applications.

Reply and interview rates, broken down by where the job came from, how well it fit, and whether the
resume was tailored. Framed for someone who's discouraged: these describe the market's response to a
handful of applications, not the person, and small numbers say so instead of pretending to be trends.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from ..db import session_scope
from ..models import Job, XPEvent
from .tracker import JobEvent

EARLY = 10  # fewer applications than this: too early to read much into rates
SOURCE_LABEL = {"manual": "Added by you", "linkedin": "LinkedIn", "indeed": "Indeed", "dice": "Dice", "remoteok": "Remote OK",
                "weworkremotely": "We Work Remotely", "himalayas": "Himalayas", "remotive": "Remotive", "jobicy": "Jobicy",
                "greenhouse": "Company sites", "lever": "Company sites", "ashby": "Company sites", "workable": "Company sites",
                "recruitee": "Company sites", "smartrecruiters": "Company sites", "usajobs": "USAJOBS", "clearancejobs": "ClearanceJobs"}  # fmt: skip


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _bucket(score: int | None) -> str:
    if score is None:
        return "Not scored"
    return "Great fit (85%+)" if score >= 85 else "Good fit (70-84%)" if score >= 70 else "Lower fit (under 70%)"


def _rate(group: list[dict], key: str) -> dict:
    n = len(group)
    hits = sum(1 for a in group if a[key])
    return {"sent": n, "count": hits, "rate": round(100 * hits / n) if n else None}


def numbers() -> dict:
    with session_scope() as s:
        applied_xp = {e.job_id: _aware(e.at) for e in s.scalars(select(XPEvent).where(XPEvent.kind == "job_applied", XPEvent.job_id.isnot(None)))}
        forged = {e.job_id for e in s.scalars(select(XPEvent).where(XPEvent.kind == "resume_forged", XPEvent.job_id.isnot(None)))}
        interviewed = {e.job_id for e in s.scalars(select(XPEvent).where(XPEvent.kind == "status_interviewing", XPEvent.job_id.isnot(None)))}
        offered = {e.job_id for e in s.scalars(select(XPEvent).where(XPEvent.kind == "status_offer", XPEvent.job_id.isnot(None)))}
        jobs = list(s.scalars(select(Job).where((Job.applied_at.isnot(None)) | (Job.id.in_(applied_xp.keys())))))
        answers: dict[int, datetime] = {}
        for e in s.scalars(select(JobEvent).where(JobEvent.kind.in_(("heard_back", "interviewing", "offer", "closed", "interview"))).order_by(JobEvent.at)):
            if e.kind == "closed" and e.detail != "rejected":
                continue
            answers.setdefault(e.job_id, _aware(e.at))
        apps = []
        for job in jobs:
            sent = _aware(job.applied_at) or applied_xp.get(job.id)
            got_interview = job.id in interviewed or job.user_status in ("interviewing", "offer")
            replied = got_interview or job.id in answers or job.close_reason == "rejected"
            first = answers.get(job.id)
            apps.append({
                "source": SOURCE_LABEL.get(job.source, job.source.title()),
                "fit": _bucket(job.match_score),
                "tailored": job.id in forged,
                "replied": replied,
                "interview": got_interview,
                "offer": job.id in offered or job.user_status == "offer",
                "rejected": job.close_reason == "rejected",
                "ghosted": job.close_reason == "no_reply",
                "days": (first - sent).days if first and sent and first >= sent else None,
                "waiting": job.user_status == "applied",
            })  # fmt: skip
    total = len(apps)
    days = sorted(a["days"] for a in apps if a["days"] is not None)

    def breakdown(field: str) -> list[dict]:
        groups: dict[str, list[dict]] = {}
        for a in apps:
            groups.setdefault(str(a[field]), []).append(a)
        rows = [{"label": label, **_rate(group, "replied"), "interviews": sum(1 for g in group if g["interview"])} for label, group in groups.items()]
        return sorted(rows, key=lambda r: -r["sent"])

    tailored = [a for a in apps if a["tailored"]]
    plain = [a for a in apps if not a["tailored"]]
    return {
        "applied": total,
        "early": total < EARLY,
        "replies": _rate(apps, "replied"),
        "interviews": _rate(apps, "interview"),
        "offers": sum(1 for a in apps if a["offer"]),
        "rejections": sum(1 for a in apps if a["rejected"]),
        "no_reply": sum(1 for a in apps if a["ghosted"]),
        "waiting": sum(1 for a in apps if a["waiting"]),
        "median_days_to_reply": days[len(days) // 2] if days else None,
        "by_source": breakdown("source"),
        "by_fit": breakdown("fit"),
        "tailoring": {"tailored": _rate(tailored, "replied"), "plain": _rate(plain, "replied")} if tailored and plain else None,
        "note": _note(total, apps),
    }


def _note(total: int, apps: list[dict]) -> str:
    if total == 0:
        return "Once you’ve sent a few applications, this shows what’s getting replies."
    if total < EARLY:
        return f"{total} application{'s' if total != 1 else ''} so far: too early for the rates to mean much. Keep going; they settle after a dozen or so."
    replied = sum(1 for a in apps if a["replied"])
    if replied == 0:
        return "No replies yet. That's common, and it's about timing and volume more than about you. Tailoring for great-fit jobs tends to help most."
    return "Replies are what the market sends back, not a grade on you. Lean into whatever's working best below."
