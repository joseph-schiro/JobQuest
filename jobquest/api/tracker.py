"""The application timeline: interviews, reminders, and closing a job kindly (services/tracker.py)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import settings
from ..services import game, tracker

router = APIRouter(prefix="/api/tracker", tags=["tracker"])


@router.get("/agenda")
def agenda() -> dict:
    return tracker.agenda()


@router.get("/jobs/{job_id}/events")
def events(job_id: int) -> list[dict]:
    return tracker.events_for(job_id)


class InterviewBody(BaseModel):
    at: datetime
    kind: Literal["phone", "video", "onsite", "assessment", "other"] = "video"
    with_whom: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=4000)


@router.post("/jobs/{job_id}/interview")
def add_interview(job_id: int, body: InterviewBody) -> dict:
    try:
        return tracker.add_interview(job_id, body.at, body.kind, body.with_whom, body.note)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class ReminderBody(BaseModel):
    at: datetime
    title: str = Field(default="", max_length=200)
    kind: Literal["followup", "thanks"] = "followup"


@router.post("/jobs/{job_id}/reminder")
def add_reminder(job_id: int, body: ReminderBody) -> dict:
    try:
        return tracker.add_reminder(job_id, body.at, body.title, body.kind)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class EventChange(BaseModel):
    at: datetime | None = None
    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=4000)
    detail: str | None = None
    done: bool | None = None


@router.patch("/events/{event_id}")
def update_event(event_id: int, body: EventChange) -> dict:
    try:
        return tracker.update_event(event_id, body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/events/{event_id}")
def delete_event(event_id: int) -> dict:
    tracker.delete_event(event_id)
    return {"ok": True}


class HowItWent(BaseModel):
    feeling: Literal["great", "okay", "rough"]
    note: str = Field(default="", max_length=4000)


@router.post("/events/{event_id}/debrief")
def debrief(event_id: int, body: HowItWent) -> dict:
    """After an interview: how it felt, plus anything worth remembering. Marks it done and queues a thank-you."""
    label = {"great": "Went well", "okay": "Went okay", "rough": "Was rough"}[body.feeling]
    note = f"{label}." + (f" {body.note.strip()}" if body.note.strip() else "")
    try:
        event = tracker.update_event(event_id, {"done": True, "note": note})
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    reward = game.award("interview_logged", job_id=event["job_id"])
    return {"event": event, "reward": reward}


@router.get("/events/{event_id}/calendar")
def calendar(event_id: int) -> Response:
    try:
        body, name = tracker.ics(event_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(body, media_type="text/calendar", headers={"Content-Disposition": f'attachment; filename="{name}"'})


class CloseBody(BaseModel):
    reason: Literal["rejected", "no_reply", "withdrew", "filled", "declined", "other"]
    note: str = Field(default="", max_length=4000)


@router.post("/jobs/{job_id}/close")
def close(job_id: int, body: CloseBody) -> dict:
    try:
        return tracker.close(job_id, body.reason, body.note)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/jobs/{job_id}/keep-waiting")
def keep_waiting(job_id: int) -> dict:
    try:
        return tracker.keep_waiting(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class ReflectBody(BaseModel):
    text: str = Field(max_length=4000)


@router.post("/jobs/{job_id}/reflect")
def reflect(job_id: int, body: ReflectBody) -> dict:
    tracker.reflect(job_id, body.text)
    return {"ok": True}


class PlanBody(BaseModel):
    plan: str = Field(max_length=1000)


@router.put("/setback-plan")
def setback_plan(body: PlanBody) -> dict:
    settings.update({"setback_plan": body.plan.strip()})
    return {"plan": body.plan.strip()}


class EmailBody(BaseModel):
    text: str = Field(min_length=20, max_length=20000)


@router.post("/email/read")
async def read_email(body: EmailBody) -> dict:
    """Paste an email from an employer: what it means and which application it's about. Changes nothing."""
    from ..services import inbox

    return await inbox.read(body.text)


class EmailApply(BaseModel):
    job_id: int
    kind: Literal["interview", "next_step", "offer", "received", "other"]
    summary: str = Field(default="", max_length=400)
    interview_at: datetime | None = None
    interview_kind: str = ""
    with_whom: str = Field(default="", max_length=120)
    to_do: str = Field(default="", max_length=200)


@router.post("/email/apply")
def apply_email(body: EmailApply) -> dict:
    """Update the tracker from an email the user confirmed. (Rejections go through /jobs/{id}/close for the care card.)"""
    from ..services import inbox

    try:
        return inbox.apply(body.job_id, body.kind, body.summary, body.interview_at, body.interview_kind, body.with_whom, body.to_do)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/pay")
def pay() -> dict:
    """Typical pay among jobs that fit you (the middle half), once enough of them list pay."""
    from ..services import insights

    return {"range": insights.pay_range()}


@router.get("/numbers")
def numbers() -> dict:
    """What's getting replies: rates by source, fit and tailoring, from the user's own applications."""
    from ..services import insights

    return insights.numbers()


class OfferBody(BaseModel):
    base: float | None = Field(default=None, ge=0)
    period: Literal["year", "hour", "month"] = "year"
    bonus: float | None = Field(default=None, ge=0)
    equity: str = Field(default="", max_length=200)
    pto_days: float | None = Field(default=None, ge=0, le=365)
    work_mode: str = Field(default="", max_length=40)
    start_date: str = Field(default="", max_length=20)
    deadline: str = Field(default="", max_length=20)
    benefits: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)
    ask: float | None = Field(default=None, ge=0)
    reasons: str = Field(default="", max_length=1000)


@router.get("/jobs/{job_id}/offer")
def get_offer(job_id: int) -> dict:
    from ..services import offers

    try:
        return offers.view(job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/jobs/{job_id}/offer")
def save_offer(job_id: int, body: OfferBody) -> dict:
    from ..services import offers

    try:
        return offers.save(job_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/offers")
def compare_offers() -> list[dict]:
    from ..services import offers

    return offers.compare()


@router.post("/jobs/{job_id}/counter")
async def counter(job_id: int) -> dict:
    from .. import llm
    from ..llm.priority import priority
    from ..services import offers

    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            return await offers.draft_counter(provider, job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"The AI couldn't draft that: {exc}") from exc
