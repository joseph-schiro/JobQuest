"""'Got an email?': paste a reply from an employer and JobQuest works out which application it's about and
what changed (a rejection, an interview invite, an offer, a "we got your application"), then offers to
update the tracker. Nothing changes until the user says so.

The email is read by the local AI when one is set up (the user's own provider; never sent anywhere else),
and by simple phrase rules otherwise. Which job it's about is matched in code first (company and title
words), and the AI may only pick from the user's own tracked jobs. Only a one-line summary is kept, on
the job's timeline; the email itself isn't stored.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import llm, prompts
from ..db import session_scope
from ..llm.priority import priority
from ..models import Job
from ..schemas import Text
from ..sources.textmatch import contains_phrase
from . import tracker

log = logging.getLogger(__name__)

KINDS = ("rejection", "interview", "next_step", "offer", "received", "other")
KIND_LABEL = {
    "rejection": "a rejection",
    "interview": "an interview invitation",
    "next_step": "a next step (a test, a form, or a question for you)",
    "offer": "a job offer",
    "received": "a confirmation that they got your application",
    "other": "a message about your application",
}
RULES: list[tuple[str, str]] = [
    ("offer", r"pleased to (extend|offer)|offer letter|formal offer|we('d| would) like to offer you"),
    ("rejection", r"unfortunately|not (be )?moving forward|decided (not )?to (move|proceed|pursue) (forward )?with other|other candidates"
                  r"|will not be proceeding|position has been filled|no longer (being )?consider|not selected|regret to inform"),
    ("interview", r"\binterview\b.{0,80}(schedule|availability|invite|available|book|slot)|(schedule|book|set up) (a|an|some) (time|call|chat|interview)"
                  r"|calendly\.com|phone screen|would (love|like) to (chat|speak|talk|meet)"),
    ("next_step", r"assessment|take-home|coding (test|challenge)|complete (the|this|a) (form|questionnaire)|background check|references?"),
    ("received", r"(received|receipt of) your application|thank(s| you) for (applying|your application|your interest)"),
]  # fmt: skip
SURE = 2.5  # how strongly an email must name a job before it's picked for them
_LEGAL = re.compile(r"[,\s]+(inc|llc|llp|lp|plc|ltd|limited|corp|corporation|co|company|gmbh|ag|sa|s\.a)\.?\s*$", re.IGNORECASE)
_STOP = {"the", "and", "for", "inc", "llc", "ltd", "corp", "company", "group", "team", "with", "role", "job", "of"}


class EmailRead(BaseModel):
    kind: Text = Field(default="other", description="rejection | interview | next_step | offer | received | other")
    job_id: int | None = Field(default=None, description="The id of the matching job from the list, or null if none matches")
    summary: Text = Field(default="", description="One short plain sentence saying what the email says, e.g. 'They'd like a 30-minute phone screen next week.'")
    interview_at: Text = Field(default="", description="If a specific interview date and time is set, ISO 8601 local time like 2027-01-06T15:00; else empty")
    interview_kind: Text = Field(default="", description="phone | video | onsite | assessment, or empty")
    with_whom: Text = Field(default="", description="Name and role of the person they'll meet or who wrote, if stated; else empty")
    to_do: Text = Field(default="", description="What the candidate needs to do next, in a few words (e.g. 'Reply with times you're free'), or empty")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOP}


def _named(text: str, company: str) -> tuple[bool, str]:
    """Whether the email names this company, and the name without "Inc" or "LLC". A name with a real word in it is
    found as whole words in any case ("Unity" isn't in "opportunity"); a short one ("AT&T", "HP") or one that's all
    filler ("The Limited", "X Corp") only exactly as written, so a stray "x" or "the" can't pick a job."""
    core = _LEGAL.sub("", company).strip(" ,.") or company
    if _words(core):
        return contains_phrase(text, core), core
    whole = company.strip()
    return len(whole) >= 2 and re.search(rf"(?<![A-Za-z0-9]){re.escape(whole)}(?![A-Za-z0-9])", text) is not None, core


def tracked_jobs() -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(select(Job).where(Job.user_status.in_(("saved", "applied", "interviewing", "offer"))).order_by(Job.status_updated_at.desc()))
        return [{"id": j.id, "title": j.title, "company": j.company, "status": j.user_status} for j in rows]


def match_jobs(text: str, jobs: list[dict]) -> list[tuple[int, float]]:
    """Rank tracked jobs by how strongly the email names them: the company counts most, then the title. Only a named
    company can lift a job to SURE: a title alone ("Support Specialist") turns up inside other companies' titles."""
    words = _words(text)
    seen = [(job, *_named(text, job["company"])) for job in jobs]
    named_cores = {core.lower() for _, named, core in seen if named}
    ranked = []
    for job, named, core in seen:
        if named and any(other != core.lower() and contains_phrase(other, core) for other in named_cores):
            named = False  # "Acme" inside "Acme Health": when the email names the longer company, that one wins
        company = _words(core)
        title = _words(job["title"])
        score = 0.0
        if named:
            score += 3
        elif company:
            score += 2.5 * len(company & words) / len(company)
        if title:
            score += 1.5 * len(title & words) / len(title)
            if contains_phrase(text, job["title"]):
                score += 1
        if not (named or (company and company <= words)):
            score = min(score, SURE - 0.1)  # no company in it: on the shortlist, never picked
        if score >= 1.5:
            ranked.append((job["id"], score))
    return sorted(ranked, key=lambda r: -r[1])


def guess_kind(text: str) -> str:
    lowered = re.sub(r"\s+", " ", text.lower())
    for kind, pattern in RULES:
        if re.search(pattern, lowered):
            return kind
    return "other"


def _parse_when(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.astimezone()  # the email's times are the user's local time
    return when.astimezone(timezone.utc)


async def read(text: str) -> dict:
    text = text.strip()[:8000]
    jobs = tracked_jobs()
    ranked = match_jobs(text, jobs)
    # Picked for them only on real evidence (the company named), and only when one job clearly leads; otherwise the
    # jobs are a shortlist to choose from, so a rejection never lands on the wrong application.
    leads = ranked and ranked[0][1] >= SURE and (len(ranked) == 1 or ranked[1][1] < ranked[0][1])
    sure = ranked[0][0] if leads else None
    guess = {"kind": guess_kind(text), "job_id": sure, "summary": "", "interview_at": None,
             "interview_kind": "", "with_whom": "", "to_do": "", "ai": False}  # fmt: skip
    provider = llm.get_provider("interactive")
    if provider is not None:
        listing = "\n".join(f"- id {j['id']}: {j['title']} at {j['company']} ({j['status']})" for j in jobs[:40]) or "(none)"
        try:
            async with priority.interactive():
                result = await provider.complete_json(
                    prompts.system("read_email"), prompts.render("read_email", email=text, jobs=listing), EmailRead, max_tokens=900, quick=True
                )
            known = {j["id"] for j in jobs}
            guess.update({
                "kind": result.kind if result.kind in KINDS else guess["kind"],
                "job_id": result.job_id if result.job_id in known else guess["job_id"],
                "summary": result.summary.strip()[:240],
                "interview_at": _parse_when(result.interview_at),
                "interview_kind": result.interview_kind if result.interview_kind in tracker.INTERVIEW_KINDS else "",
                "with_whom": result.with_whom.strip()[:120],
                "to_do": result.to_do.strip()[:160],
                "ai": True,
            })  # fmt: skip
        except Exception as exc:  # fall back to the phrase rules
            log.warning("Couldn't read the email with the AI: %s", exc)
    job = next((j for j in jobs if j["id"] == guess["job_id"]), None)
    guess["job"] = job
    guess["candidates"] = [j for j in jobs if j["id"] in {r[0] for r in ranked[:5]}] or jobs[:20]
    guess["label"] = KIND_LABEL.get(guess["kind"], KIND_LABEL["other"])
    return guess


def apply(job_id: int, kind: str, summary: str = "", interview_at: datetime | None = None, interview_kind: str = "",
          with_whom: str = "", to_do: str = "") -> dict:  # fmt: skip
    """Update the tracker from an email the user confirmed. Rejections go through tracker.close (the caller
    shows the care card), so this handles the rest."""
    note = summary.strip()
    out: dict = {"kind": kind}
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise ValueError("Job not found")
        s.add(tracker.JobEvent(job_id=job_id, kind="heard_back", at=datetime.now(timezone.utc), title=f"Heard back: {KIND_LABEL.get(kind, 'a message')}",
                               note=note, done=True))  # fmt: skip
        status = job.user_status
    if kind == "rejection":
        out |= tracker.close(job_id, "rejected", note)
    elif kind == "interview":
        if interview_at is not None:
            out |= tracker.add_interview(job_id, interview_at, interview_kind or "video", with_whom, to_do)
        else:
            out |= tracker.add_interview_pending(job_id, to_do or "Reply with times you’re free")
    elif kind == "offer":
        from .game import award

        _set_status(job_id, "offer")
        out["reward"] = award("status_offer", job_id=job_id)
    elif kind in ("received", "next_step", "other"):
        if status in (None, "saved"):
            from .game import award

            _set_status(job_id, "applied")
            out["reward"] = award("job_applied", job_id=job_id)
        if kind == "next_step":
            tracker.add_reminder(job_id, datetime.now(timezone.utc), to_do or "Do the next step they asked for")
    return out


def _set_status(job_id: int, status: str) -> None:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is not None and job.user_status != status:
            old, job.user_status = job.user_status, status
            job.status_updated_at = datetime.now(timezone.utc)
            tracker.status_changed(s, job, old, status)
