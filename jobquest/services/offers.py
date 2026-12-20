"""Offers: write down what was offered, see it against typical pay, compare offers, and draft a polite counter.

Most people never negotiate, and the ones who are worn out least of all, though asking politely is normal
and rarely costs an offer. So once a job reaches Offer, JobQuest keeps the details, puts the decision
deadline on the calendar, and can draft a short, warm counter-offer email from the user's own numbers and
reasons (the AI may not invent competing offers or figures).
"""

from __future__ import annotations

from datetime import datetime, time, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import prompts
from ..db import session_scope
from ..llm import LLMProvider
from ..models import Job, Profile
from ..schemas import Text
from . import insights, tracker

FIELDS = ("base", "period", "bonus", "equity", "pto_days", "work_mode", "start_date", "deadline", "benefits", "notes", "ask", "reasons")


def _clean(data: dict) -> dict:
    out = {k: data.get(k) for k in FIELDS if data.get(k) not in (None, "")}
    for k in ("base", "bonus", "pto_days", "ask"):
        if k in out:
            try:
                out[k] = float(out[k])
            except (TypeError, ValueError):
                out.pop(k)
    if out.get("period") not in ("year", "hour", "month"):
        out["period"] = "year"
    return out


def yearly(offer: dict) -> float | None:
    base = offer.get("base")
    if not base:
        return None
    return base * {"hour": 2080, "month": 12}.get(offer.get("period", "year"), 1)


def save(job_id: int, data: dict) -> dict:
    offer = _clean(data)
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        old_deadline = (job.offer or {}).get("deadline")
        job.offer = offer
        title = job.title
    if offer.get("deadline") and offer["deadline"] != old_deadline:
        try:
            day = datetime.fromisoformat(offer["deadline"]).date()
            at = datetime.combine(day, time(9, 0)).astimezone().astimezone(timezone.utc)
            tracker.add_reminder(job_id, at, f"Decide on the {title} offer (deadline today)")
        except ValueError:
            pass
    return view(job_id)


def view(job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        offer = dict(job.offer or {})
    rng = insights.pay_range()
    pay = yearly(offer)
    where = None
    if pay and rng:
        where = "below" if pay < rng["low"] else "above" if pay > rng["high"] else "typical"
    return {"offer": offer, "yearly": pay, "range": rng, "where": where}


def compare() -> list[dict]:
    """Every job at the Offer stage with what's known, side by side."""
    with session_scope() as s:
        jobs = list(s.scalars(select(Job).where(Job.user_status == "offer")))
        rows = [{"job_id": j.id, "title": j.title, "company": j.company, "match_score": j.match_score, "offer": dict(j.offer or {})} for j in jobs]
    for r in rows:
        r["yearly"] = yearly(r["offer"])
    return rows


class Counter(BaseModel):
    subject: Text = Field(default="", description="Short subject line")
    body: Text = Field(default="", description="The email: 90-160 words, warm and confident, signed with the candidate's name")


def _money(n: float | None) -> str:
    return f"${n:,.0f}" if n else "not set"


def template(job: Job, offer: dict, name: str) -> dict:
    ask = offer.get("ask")
    reasons = (offer.get("reasons") or "").strip()
    line = f"Based on {reasons}, I was hoping we could get closer to {_money(ask)}." if ask and reasons else (
        f"I was hoping we could get closer to {_money(ask)}." if ask else "I was hoping there might be some flexibility on the base salary."
    )
    body = (
        f"Hello,\n\nThank you so much for the offer for the {job.title} role. I'm excited about the team and the work, and I'd love to make "
        f"this work. {line} Is there any room to move?\n\nEither way, thank you for your time and for the offer.\n\nBest regards,\n{name or '[Your name]'}"
    )
    return {"subject": f"{job.title} offer", "body": body}


async def draft_counter(provider: LLMProvider | None, job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if job is None:
            raise ValueError("Job not found")
        s.expunge(job)
        name = ((profile.contact or {}).get("name") if profile else "") or (((profile.analysis or {}).get("sheet") or {}).get("name") if profile else "") or ""
    offer = dict(job.offer or {})
    if provider is None:
        return template(job, offer, name) | {"ai": False}
    rng = insights.pay_range()
    typical = f"${rng['low']:,} to ${rng['high']:,} a year (middle half of {rng['count']} similar listings)" if rng else "unknown"
    result = await provider.complete_json(
        prompts.system("counter_offer"),
        prompts.render("counter_offer", title=job.title, company=job.company, base=_money(offer.get("base")), period=offer.get("period", "year"),
                       ask=_money(offer.get("ask")), reasons=offer.get("reasons") or "none given", typical=typical,
                       other=offer.get("notes") or "none", candidate=name or "the candidate"),  # fmt: skip
        Counter,
        max_tokens=900,
        quick=True,
    )
    data = result.model_dump()
    if not data["body"].strip():
        return template(job, offer, name) | {"ai": False}
    return data | {"ai": True}
