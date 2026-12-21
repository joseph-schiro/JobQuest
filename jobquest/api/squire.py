"""The Squire (application helper): setup, queue, and per-job actions."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config, db, settings
from ..db import session_scope
from ..models import Job
from ..services import squire
from ..services.squire import store
from ..services.squire.ats import target_for

router = APIRouter(prefix="/api/squire", tags=["squire"])
MAX_FILE_BYTES = 10 * 1024 * 1024


@router.get("")
def overview() -> dict:
    f = store.facts()
    original = squire.resume_file()
    return {
        "facts": f,
        "fact_labels": store.FACT_FIELDS,
        "missing": store.missing_essentials(f),
        "resume_file": original.name if original else None,
        "applications": squire.list_applications(),
        "candidates": squire.candidates(),
        "answers": store.list_answers(),
        "submitted_today": store.submitted_today(),
        "runner": squire.runner.status(),
        "settings": {k: v for k, v in settings.get_all().items() if k.startswith("squire_")},
    }


@router.put("/facts")
def save_facts(changes: dict[str, str]) -> dict:
    unknown = set(changes) - set(store.FACT_FIELDS)
    if unknown:
        raise HTTPException(400, f"Unknown fields: {', '.join(sorted(unknown))}")
    current = dict(settings.get("applicant") or {})
    current.update({k: (v or "").strip()[:500] for k, v in changes.items()})
    settings.update({"applicant": current})
    f = store.facts()
    return {"facts": f, "missing": store.missing_essentials(f)}


@router.post("/resume-file")
async def upload_resume_file(file: UploadFile) -> dict:
    """The file the Squire attaches to applications (PDF or Word)."""
    name = (file.filename or "").strip()
    if not name.lower().endswith((".pdf", ".docx", ".doc")):
        raise HTTPException(400, "Use a PDF or Word file; that's what application forms accept.")
    data = await file.read()
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "That file is over 10 MB.")
    save_resume_file(name, data)
    return {"resume_file": squire.resume_file().name}  # type: ignore[union-attr]


def save_resume_file(name: str, data: bytes) -> None:
    folder = db.tenant().folder / "resume"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*"):
        if old.is_file():
            old.unlink()
    safe = "".join(c for c in name if c not in '<>:"/\\|?*').strip() or "resume.pdf"
    (folder / safe[-120:]).write_bytes(data)


class ApplyBody(BaseModel):
    mode: Literal["review", "auto"] | None = None


@router.get("/target/{job_id}")
def target(job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        t = target_for(job)
    return {"url": t.url, "ats": t.ats, "support": t.support, "note": t.note}


@router.post("/apply/{job_id}")
def apply(job_id: int, body: ApplyBody | None = None) -> dict:
    try:
        return squire.enqueue(job_id, (body.mode if body else None))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/applications/{app_id}/cancel")
def cancel(app_id: int) -> dict:
    data = squire.cancel(app_id)
    if data is None:
        raise HTTPException(404, "No such application")
    return data


@router.post("/applications/{app_id}/submitted")
def mark_submitted(app_id: int) -> dict:
    data = squire.confirm_submitted(app_id)
    if data is None:
        raise HTTPException(404, "No such application")
    return data


@router.get("/applications/{app_id}/screenshot")
def screenshot(app_id: int) -> FileResponse:
    with session_scope() as s:
        app = s.get(store.Application, app_id)
        path = app.screenshot if app else None
    if not path:
        raise HTTPException(404, "No screenshot")
    return FileResponse(path, media_type="image/png")


class AnswerBody(BaseModel):
    question: str = Field(default="", max_length=1000)
    answer: str = Field(default="", max_length=4000)


@router.post("/answers")
def add_answer(body: AnswerBody) -> dict:
    if not store.remember(body.question, body.answer):
        raise HTTPException(400, "Give both a question and an answer.")
    return {"answers": store.list_answers()}


@router.put("/answers/{answer_id}")
def edit_answer(answer_id: int, body: AnswerBody) -> dict:
    try:
        store.update_answer(answer_id, body.question or None, body.answer)
    except KeyError as exc:
        raise HTTPException(404, "No such answer") from exc
    return {"answers": store.list_answers()}


@router.delete("/answers/{answer_id}")
def remove_answer(answer_id: int) -> dict:
    store.delete_answer(answer_id)
    return {"answers": store.list_answers()}
