"""What the Squire remembers: applications it worked on, answers the user taught it, and the
applicant facts (contact details, work authorization, EEO choices) it fills forms with."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from ... import settings
from ...db import Base, session_scope
from ...models import Profile, utcnow
from ..profile import contact_info

# queued → working → (waiting_you | needs_you) → submitted / failed / cancelled
OPEN_STATES = ("queued", "working", "waiting_you", "needs_you")


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    mode: Mapped[str] = mapped_column(String(8), default="review")  # review | auto
    ats: Mapped[str | None] = mapped_column(String(32))
    url: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)  # one plain sentence for the UI
    fields: Mapped[list | None] = mapped_column(JSON)  # what was asked and what was filled (and where it came from)
    learned: Mapped[int] = mapped_column(Integer, default=0)  # answers picked up from the user this time
    resume_file: Mapped[str | None] = mapped_column(Text)
    cover_file: Mapped[str | None] = mapped_column(Text)
    screenshot: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SavedAnswer(Base):
    __tablename__ = "saved_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- applicant facts

FACT_FIELDS: dict[str, str] = {
    "first_name": "First name",
    "last_name": "Last name",
    "email": "Email",
    "phone": "Phone",
    "address": "Street address",
    "city": "City",
    "state": "State / province",
    "zip": "ZIP / postal code",
    "country": "Country",
    "linkedin": "LinkedIn URL",
    "github": "GitHub URL",
    "website": "Website / portfolio",
    "current_title": "Current job title",
    "current_company": "Current employer",
    "years_experience": "Years of relevant experience",
    "citizenship": "Country of citizenship",
    "work_authorized": "Legally authorized to work in the country of the job? (yes/no)",
    "needs_sponsorship": "Will you now or later need visa sponsorship? (yes/no)",
    "clearance": "Security clearance (e.g. None, Secret, Top Secret, TS/SCI with poly)",
    "willing_to_relocate": "Willing to relocate? (yes/no)",
    "salary_expectation": "Salary expectation (as you'd write it)",
    "start_date": "When can you start? (e.g. Two weeks after an offer)",
    "how_heard": "How did you hear about us? (default answer)",
    "gender": "Gender (EEO)",
    "race": "Race / ethnicity (EEO)",
    "hispanic": "Hispanic or Latino? (EEO)",
    "veteran": "Veteran status (EEO)",
    "disability": "Disability status (EEO)",
}
EEO_KEYS = ("gender", "race", "hispanic", "veteran", "disability")
DECLINE = "decline"  # EEO default: pick the form's "I don't wish to answer" option


def facts() -> dict[str, str]:
    """The applicant facts, with blanks filled from the resume's contact details where possible."""
    saved = dict(settings.get("applicant") or {})
    with session_scope() as s:
        profile = s.get(Profile, 1)
        contact = contact_info(profile) if profile else {}
    name = (contact.get("name") or "").split()
    guesses = {
        "first_name": name[0] if name else "",
        "last_name": " ".join(name[1:]) if len(name) > 1 else "",
        "email": contact.get("email") or "",
        "phone": contact.get("phone") or "",
        "linkedin": next((u for u in contact.get("links") or [] if "linkedin" in u.lower()), ""),
        "github": next((u for u in contact.get("links") or [] if "github" in u.lower()), ""),
        "country": "United States",
        "how_heard": "Online job board",
    }
    location = contact.get("location") or ""
    if "," in location:
        guesses["city"], guesses["state"] = (p.strip() for p in location.split(",", 1))
    out = {key: (saved.get(key) or guesses.get(key) or "") for key in FACT_FIELDS}
    for key in EEO_KEYS:
        out[key] = saved.get(key) or DECLINE
    return out


def missing_essentials(f: dict[str, str]) -> list[str]:
    """Facts nearly every application asks for; the Squire won't start without them."""
    needed = ("first_name", "last_name", "email", "phone", "work_authorized", "needs_sponsorship")
    return [FACT_FIELDS[k] for k in needed if not str(f.get(k) or "").strip()]


# ---------------------------------------------------------------- saved answers


def question_key(question: str) -> str:
    q = re.sub(r"\(required\)|\*|\boptional\b", " ", question.lower())
    q = re.sub(r"[^a-z0-9 ]+", " ", q)
    return re.sub(r"\s+", " ", q).strip()[:300]


_FILLER = {"are", "you", "your", "the", "and", "for", "with", "have", "has", "any", "this", "that", "our", "does", "did",
           "will", "would", "can", "please", "currently", "now"}  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in question_key(text).split() if len(w) > 2 and w not in _FILLER}


def find_answer(question: str) -> str | None:
    """A remembered answer to this question (same wording, or nearly so)."""
    key = question_key(question)
    if not key:
        return None
    with session_scope() as s:
        row = s.scalar(select(SavedAnswer).where(SavedAnswer.key == key))
        if row is None:
            want = _words(question)
            best, score = None, 0.0
            for cand in s.scalars(select(SavedAnswer)):
                have = _words(cand.question)
                if want and have:
                    overlap = len(want & have) / len(want | have)
                    if overlap > score:
                        best, score = cand, overlap
            row = best if score >= 0.8 else None
        if row is None:
            return None
        row.uses += 1
        return row.answer


def remember(question: str, answer: str) -> bool:
    key = question_key(question)
    answer = (answer or "").strip()
    if not key or not answer or len(key) < 4:
        return False
    with session_scope() as s:
        row = s.scalar(select(SavedAnswer).where(SavedAnswer.key == key))
        if row is None:
            s.add(SavedAnswer(key=key, question=question.strip()[:1000], answer=answer[:4000]))
        else:
            row.answer = answer[:4000]
    return True


def list_answers() -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(SavedAnswer).order_by(SavedAnswer.updated_at.desc())).all()
        return [{"id": r.id, "question": r.question, "answer": r.answer, "uses": r.uses} for r in rows]


def update_answer(answer_id: int, question: str | None, answer: str | None) -> None:
    with session_scope() as s:
        row = s.get(SavedAnswer, answer_id)
        if row is None:
            raise KeyError(answer_id)
        if question:
            row.question, row.key = question.strip(), question_key(question)
        if answer is not None:
            row.answer = answer.strip()


def delete_answer(answer_id: int) -> None:
    with session_scope() as s:
        row = s.get(SavedAnswer, answer_id)
        if row is not None:
            s.delete(row)


# ---------------------------------------------------------------- applications


def to_dict(a: Application) -> dict:
    return {
        "id": a.id,
        "job_id": a.job_id,
        "status": a.status,
        "mode": a.mode,
        "ats": a.ats,
        "url": a.url,
        "message": a.message,
        "fields": a.fields or [],
        "learned": a.learned,
        "has_screenshot": bool(a.screenshot),
        "created_at": a.created_at,
        "updated_at": a.updated_at,
        "submitted_at": a.submitted_at,
    }


def submitted_today() -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    with session_scope() as s:
        return s.scalar(
            select(func.count()).select_from(Application).where(Application.status == "submitted", Application.submitted_at >= start)
        ) or 0


def update(app_id: int, **fields: object) -> dict | None:
    with session_scope() as s:
        row = s.get(Application, app_id)
        if row is None:
            return None
        for k, v in fields.items():
            setattr(row, k, v)
        s.flush()
        return to_dict(row)
