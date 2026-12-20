"""Build or update a resume by talking with Mossworth the frog."""

from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import llm
from ..llm.priority import priority
from ..services import builder, profile

router = APIRouter(prefix="/api/builder", tags=["builder"])


@router.get("")
def get_draft() -> dict:
    return {"draft": builder.current(), "ai": llm.get_provider("interactive") is not None}


class StartBody(BaseModel):
    mode: Literal["new", "update"] = "new"


@router.post("/start")
async def start(body: StartBody) -> dict:
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            draft = await builder.start(provider, body.mode)
    except llm.LLMError as exc:
        raise HTTPException(502, f"Mossworth couldn't read your resume just now ({exc}). Try again, or start a new one.") from exc
    return {"draft": draft}


class ReplyBody(BaseModel):
    text: str = Field(default="", max_length=5000)
    choice: str = Field(default="", max_length=100)
    contact: dict | None = None
    skills: list[str] | None = None


@router.post("/reply")
async def reply(body: ReplyBody) -> dict:
    draft = builder.current()
    if draft is None:
        raise HTTPException(404, "There's no resume in progress. Start a new one.")
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            draft = await builder.reply(provider, draft, body.model_dump())
    except llm.LLMError as exc:
        raise HTTPException(502, f"Mossworth lost his train of thought ({exc}). Try sending that again.") from exc
    return {"draft": draft}


@router.put("/data")
def edit(body: builder.EditData) -> dict:
    draft = builder.current()
    if draft is None:
        raise HTTPException(404, "There's no resume in progress.")
    return {"draft": builder.edit(draft["id"], body)}


@router.delete("")
def discard() -> dict:
    builder.discard()
    return {"draft": None}


@router.get("/docx")
def download() -> Response:
    draft = builder.current()
    if draft is None:
        raise HTTPException(404, "There's no resume in progress.")
    name = builder.filename(draft["data"])
    return Response(
        builder.build_docx(draft["data"]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.post("/use")
async def use() -> dict:  # async: the resume analysis starts on the running loop
    draft = builder.current()
    if draft is None:
        raise HTTPException(404, "There's no resume in progress.")
    try:
        name = builder.use_as_resume(draft["id"])
    except (LookupError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    profile.start_analysis()
    return {"ok": True, "filename": name}
