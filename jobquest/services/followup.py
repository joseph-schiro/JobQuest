"""'Send a raven': a short, friendly follow-up email for an application that's gone quiet."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from .. import prompts
from ..db import session_scope
from ..llm import LLMProvider
from ..models import Job, Profile
from ..schemas import Text
from .profile import contact_info


class FollowUp(BaseModel):
    subject: Text = Field(default="", description="Short email subject line")
    body: Text = Field(default="", description="The email body: 70-120 words, warm and brief, signed with the candidate's name")


def _days_since(when: datetime | None) -> int | None:
    if when is None:
        return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - when).days)


def template(job: Job, name: str, days: int | None) -> dict:
    stage = "interview" if job.user_status == "interviewing" else "application"
    when = f"about {days} days ago" if days else "recently"
    thanks = "Thank you again for taking the time to speak with me." if stage == "interview" else ""
    body = (
        f"Hello,\n\nI {'interviewed' if stage == 'interview' else 'applied'} for the {job.title} role at {job.company} {when}, and I wanted to "
        f"follow up to say I'm still very interested. {thanks} I'd be glad to share anything else that would help with your decision.\n\n"
        f"Thank you for your time,\n{name or '[Your name]'}"
    ).replace("  ", " ")
    return {"subject": f"Following up on my {stage}: {job.title}", "body": body}


def thanks_template(job: Job, name: str, interview: dict) -> dict:
    who = interview.get("with_whom") or ""
    first = who.split(',')[0].split(' (')[0].strip().split(' ')[0] if who else ''
    hello = f"Hello {first}," if first else "Hello,"
    body = (
        f"{hello}\n\nThank you for taking the time to speak with me about the {job.title} role at {job.company}. I enjoyed learning more about "
        f"the team and the work, and our conversation made me even more interested in the position.\n\nPlease let me know if there's "
        f"anything else I can share.\n\nBest regards,\n{name or '[Your name]'}"
    )
    return {"subject": f"Thank you: {job.title} interview", "body": body}


def _last_interview(job_id: int) -> dict:
    from sqlalchemy import select

    from .tracker import JobEvent

    with session_scope() as s:
        past = select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.kind == "interview", JobEvent.at <= datetime.now(timezone.utc))
        e = s.scalar(past.order_by(JobEvent.at.desc())) or s.scalar(
            select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.kind == "interview").order_by(JobEvent.at.desc())
        )  # the one that just happened, not the next one on the calendar
        if e is None:
            return {}
        title = e.title
        who = title.split(" with ", 1)[1] if " with " in title else ""
        return {"title": title, "with_whom": who, "note": e.note or ""}


async def draft(provider: LLMProvider | None, job_id: int, kind: str = "followup") -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if job is None:
            raise ValueError("Job not found")
        s.expunge(job)
        contact = contact_info(profile) if profile else {"name": ""}
    if kind == "thanks":
        return await _thanks(provider, job, contact.get("name", ""))
    days = _days_since(job.status_updated_at)
    if provider is None:
        return template(job, contact.get("name", ""), days) | {"days": days, "ai": False}
    stage = "had an interview" if job.user_status == "interviewing" else "applied"
    result = await provider.complete_json(
        prompts.system("followup"),
        prompts.render("followup", title=job.title, company=job.company, stage=stage, days=days if days is not None else "some",
                       candidate=contact.get("name") or "the candidate", notes=(job.notes or "none")[:1500]),  # fmt: skip
        FollowUp,
        max_tokens=800,
    )
    data = result.model_dump()
    if not data["body"].strip():
        data = template(job, contact.get("name", ""), days)
    return data | {"days": days, "ai": True}


async def _thanks(provider: LLMProvider | None, job: Job, name: str) -> dict:
    """A short thank-you note after an interview, using what the user wrote down about it (and nothing invented)."""
    interview = _last_interview(job.id)
    if provider is None:
        return thanks_template(job, name, interview) | {"days": None, "ai": False}
    result = await provider.complete_json(
        prompts.system("thank_you"),
        prompts.render("thank_you", title=job.title, company=job.company, interview=interview.get("title") or "an interview",
                       interviewer=interview.get("with_whom") or "not noted", debrief=(interview.get("note") or "none")[:1500],
                       candidate=name or "the candidate", notes=(job.notes or "none")[:1500]),  # fmt: skip
        FollowUp,
        max_tokens=800,
        quick=True,
    )
    data = result.model_dump()
    if not data["body"].strip():
        data = thanks_template(job, name, interview)
    return data | {"days": None, "ai": True}
