"""Talk to Bramble, the job scout: tell him what's off about the jobs he brings back."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import scout

router = APIRouter(prefix="/api/scout", tags=["scout"])


@router.get("")
def get_scout() -> dict:
    return scout.state()


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    job_id: int | None = None


@router.post("/chat")
async def chat(body: ChatBody) -> dict:
    return await scout.chat(body.text, body.job_id)


@router.delete("/chat")
def clear_chat() -> dict:
    return scout.clear_chat()


class DecideBody(BaseModel):
    action: Literal["apply", "decline"]
    keep: list[int] | None = None  # indexes of the changes to make (default: all)


@router.post("/proposals/{message_id}")
async def decide(message_id: int, body: DecideBody) -> dict:  # async: a new path is planned in the background
    try:
        return await scout.decide(message_id, body.action == "apply", body.keep)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc


class LessonBody(BaseModel):
    kind: Literal["avoid_skill", "avoid_title", "avoid_company", "avoid_level", "max_years", "note"]
    value: Any


@router.post("/lessons")
def add_lesson(body: LessonBody) -> dict:
    try:
        return scout.add_lesson(body.kind, body.value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/lessons/{lesson_id}")
def forget(lesson_id: int) -> dict:
    try:
        return scout.forget(lesson_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
