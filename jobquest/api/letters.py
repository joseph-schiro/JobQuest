from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..db import session_scope
from ..models import Job
from ..schemas import LetterOptions
from ..services import letters, profile
from ..services.docx_export import cover_letter_docx, letter_filename

router = APIRouter(prefix="/api", tags=["letters"])

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/jobs/{job_id}/letters")
def list_letters(job_id: int) -> list[dict]:
    return letters.list_for_job(job_id)


@router.post("/jobs/{job_id}/letters")
async def create_letter(job_id: int, options: LetterOptions) -> dict:  # async: starts a background task
    try:
        return letters.start(job_id, options)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/letters/{letter_id}")
def get_letter(letter_id: int) -> dict:
    try:
        return letters.get(letter_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class LetterEdit(BaseModel):
    content: str = Field(max_length=20_000)


@router.put("/letters/{letter_id}")
def save_letter(letter_id: int, body: LetterEdit) -> dict:
    try:
        return letters.save_content(letter_id, body.content)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except letters.LetterBusy as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/letters/{letter_id}/check")
async def check_letter(letter_id: int) -> dict:  # async: starts a background task
    try:
        return letters.start_check(letter_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except letters.LetterBusy as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/letters/{letter_id}")
def delete_letter(letter_id: int) -> dict:
    try:
        letters.delete(letter_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.get("/letters/{letter_id}/docx")
def download_letter(letter_id: int) -> Response:
    try:
        letter = letters.get(letter_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not letter["content"].strip():
        raise HTTPException(409, "This letter has no text yet.")
    with session_scope() as s:
        job = s.get(Job, letter["job_id"])
        company, title = (job.company, job.title) if job else ("", "")
    contact = profile.contact_info(profile.get_or_create())
    data = cover_letter_docx(letter["content"], contact, company)
    name = letter_filename(company, title)
    ascii_name = name.encode("ascii", "ignore").decode() or "Cover Letter.docx"
    return Response(
        data,
        media_type=DOCX_MIME,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"},
    )
