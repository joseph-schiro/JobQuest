"""People you know, matched to the companies you're applying to (services/people.py)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import llm
from ..llm.priority import priority
from ..services import people

router = APIRouter(prefix="/api/people", tags=["people"])


@router.get("")
def list_people() -> list[dict]:
    return people.all_people()


@router.get("/at")
def at_company(company: str) -> list[dict]:
    return people.at_company(company)


class PersonBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    company: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=200)
    how: Literal["friend", "coworker", "school", "recruiter", "met", "other"] = "other"
    email: str = Field(default="", max_length=200)
    link: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)
    next_contact: datetime | None = None


@router.post("")
def add_person(body: PersonBody) -> dict:
    return people.save(body.model_dump())


@router.put("/{person_id}")
def update_person(person_id: int, body: PersonBody) -> dict:
    try:
        return people.save(body.model_dump(), person_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/{person_id}")
def delete_person(person_id: int) -> dict:
    people.delete(person_id)
    return {"ok": True}


class ContactedBody(BaseModel):
    check_back_days: int | None = Field(default=None, ge=1, le=365)


@router.post("/{person_id}/contacted")
def contacted(person_id: int, body: ContactedBody) -> dict:
    try:
        return people.contacted(person_id, body.check_back_days)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class DraftBody(BaseModel):
    ask: Literal["referral", "checkin", "thanks", "intro"] = "checkin"
    job_id: int | None = None


@router.post("/{person_id}/draft")
async def draft(person_id: int, body: DraftBody) -> dict:
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            return await people.draft(provider, person_id, body.ask, body.job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"The AI couldn't draft that: {exc}") from exc
