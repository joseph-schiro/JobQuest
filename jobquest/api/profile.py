from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from .. import llm
from ..llm.priority import priority
from ..schemas import Contact, Preferences
from ..services import path, profile, resume

router = APIRouter(prefix="/api/profile", tags=["profile"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@router.get("")
def get_profile() -> dict:
    return profile.to_dict(profile.get_or_create())


@router.get("/export")
def export_everything() -> Response:
    """Everything you keep in JobQuest, as a zip of readable files (services/export.py)."""
    from datetime import date

    from ..services import export

    return Response(export.build(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="JobQuest-{date.today():%Y-%m-%d}.zip"', "Cache-Control": "no-store"})  # fmt: skip


@router.post("/resume")
async def upload_resume(file: UploadFile) -> dict:
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That file is over 10 MB.")
    try:
        text = resume.extract_text(file.filename or "resume.txt", data)
    except resume.ResumeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"Couldn't read that file: {exc}") from exc
    profile.save_resume(file.filename or "resume", text)
    if (file.filename or "").lower().endswith((".pdf", ".docx", ".doc")):
        from .squire import save_resume_file

        save_resume_file(file.filename or "resume.pdf", data)  # the Squire attaches this file to applications
    profile.start_analysis()
    return {"ok": True, "characters": len(text)}


@router.post("/analyze")
async def reanalyze() -> dict:  # async: start_analysis needs the running event loop
    if not profile.get_or_create().resume_text:
        raise HTTPException(400, "Upload a resume first.")
    profile.start_analysis()
    return {"ok": True}


@router.put("/contact")
def save_contact(contact: Contact) -> dict:
    """Name and contact line used in cover letter headers."""
    return profile.save_contact(contact)


@router.get("/preferences/defaults")
def preference_defaults() -> dict:
    return profile.default_preferences().model_dump()


@router.put("/preferences")
def save_preferences(prefs: Preferences) -> dict:
    saved = profile.save_preferences(prefs)
    from ..services.scanner import scanner

    scanner.request_scan()
    return saved


# ----- choose your path -----


class PathRequest(BaseModel):
    goal: str = Field(min_length=2, max_length=300)
    focus: Literal["stay", "blend", "pivot"] = "blend"


@router.get("/path")
def get_path() -> dict:
    return {"path": path.get()}


@router.post("/path")
async def make_path(body: PathRequest) -> dict:
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings first: the wizard needs it to plan a path.")
    try:
        async with priority.interactive():
            plan = await path.plan(provider, body.goal, body.focus)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    _rescan_for(plan.get("focus"))
    return {"path": plan}


class FocusBody(BaseModel):
    focus: Literal["stay", "blend", "pivot"]


@router.put("/path/focus")
def set_path_focus(body: FocusBody) -> dict:
    plan = path.set_focus(body.focus)
    if plan is None:
        raise HTTPException(404, "No path yet.")
    _rescan_for(body.focus)
    return {"path": plan}


class StepBody(BaseModel):
    index: int = Field(ge=0, le=50)
    done: bool


@router.post("/path/step")
def path_step(body: StepBody) -> dict:
    plan, reward = path.toggle_step(body.index, body.done)
    if plan is None:
        raise HTTPException(404, "No path yet.")
    return {"path": plan, "reward": reward}


@router.delete("/path")
def clear_path() -> dict:
    path.clear()
    return {"path": None}


def _rescan_for(focus: str | None) -> None:
    """New path, new searches: look for bridge and goal roles now rather than next hour."""
    if focus and focus != "stay":
        from ..services.scanner import scanner

        scanner.request_scan()
