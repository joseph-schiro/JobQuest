"""The private journal (services/journal.py). Nothing here is scored or sent to an AI."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import journal

router = APIRouter(prefix="/api/journal", tags=["journal"])


@router.get("")
def get_journal(moment: Literal["interview", "rejection", "win"] | None = None) -> dict:
    return {"entries": journal.entries(), "today": journal.today_prompts(moment)}


class EntryBody(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    prompt: str = Field(default="", max_length=1000)
    kind: Literal["series", "prompt", "moment", "free"] = "free"
    step: int | None = Field(default=None, ge=1, le=5)


@router.post("")
def write(body: EntryBody) -> dict:
    return journal.write(body.text, body.prompt, body.kind, body.step)


class EditBody(BaseModel):
    text: str = Field(min_length=1, max_length=50000)


@router.put("/{entry_id}")
def edit(entry_id: int, body: EditBody) -> dict:
    try:
        return journal.write(body.text, entry_id=entry_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/{entry_id}")
def delete(entry_id: int) -> dict:
    journal.delete(entry_id)
    return {"ok": True}
