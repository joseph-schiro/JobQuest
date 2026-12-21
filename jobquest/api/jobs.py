from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from .. import llm, settings
from ..db import session_scope
from ..llm.priority import priority
from ..models import Job, Profile, XPEvent
from ..services import brief as briefs
from ..services import experience, followup, forge, game, ghost, insights, interview, letters, manual, people, tracker
from ..services.scanner import rarity, scanner

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

TRACKED = ("saved", "applied", "interviewing", "offer", "closed")
STATUS_XP = {"saved": "job_saved", "applied": "job_applied", "interviewing": "status_interviewing", "offer": "status_offer"}


def _card(job: Job, letter_count: int = 0) -> dict:
    return {
        "letter_count": letter_count,
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "remote": job.remote,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_text": job.salary_text,
        "employment_type": job.employment_type,
        "source": job.source,
        "url": job.url,
        "posted_at": job.posted_at,
        "found_at": job.found_at,
        "ready_at": job.ready_at,
        "stage": job.stage,
        "match_score": job.match_score,
        "legit_score": job.legit_score,
        "legit_label": (job.legit_detail or {}).get("label"),
        "verdict": (job.match_detail or {}).get("verdict"),
        "toward_goal": (job.match_detail or {}).get("toward_goal"),
        "rarity": rarity(job.match_score),
        "user_status": job.user_status,
        "status_updated_at": job.status_updated_at,
        "seen": job.seen,
        "duplicate_count": job.duplicate_count,
        "also_at": job.also_at or [],  # the same job on other boards: [{"source", "url"}]
        "fresh": experience.is_fresh(job),  # posted in the last 3 days: early applicants hear back more often
        "age_days": None if (age := experience.age_days(job, posted_only=True)) is None else int(age),
        "fit": job.fit,  # level, years asked, tools they have and lack, who may apply (services/prefilter.py)
        "glance": briefs.glance(briefs.brief_for(job)),
        "via": next((t[4:] for t in job.tags or [] if isinstance(t, str) and t.startswith("via ")), None) if job.source == "google_jobs" else None,
        "applied_at": job.applied_at,
        "close_reason": job.close_reason,
        "skip_reason": next((n.split(": ", 1)[1] for n in job.prefilter_notes or [] if n.startswith("Bramble: ")), None)
        if job.stage == "skipped" else None,
        "rule_reason": (job.prefilter_notes or [None])[0] if job.stage == "ruled_out" else None,  # e.g. "Needs someone living in Texas"
    }


@router.get("")
def list_jobs(view: Literal["feed", "tracker", "hidden", "rejected"] = "feed", limit: int = 200) -> list[dict]:
    cfg = settings.get_all()
    stmt = select(Job)
    if view == "feed":
        stmt = stmt.where(
            Job.stage == "ready",
            Job.match_score >= int(cfg["min_match"]),
            Job.legit_score >= int(cfg["min_legit"]),
            or_(Job.user_status.is_(None), Job.user_status == "saved"),
        ).order_by(Job.seen, Job.match_score.desc(), Job.ready_at.desc())
    elif view == "tracker":
        stmt = stmt.where(Job.user_status.in_(TRACKED)).order_by(Job.status_updated_at.desc())
    elif view == "hidden":
        stmt = stmt.where(Job.user_status == "hidden").order_by(Job.status_updated_at.desc())
    else:  # jobs screened out after AI review or by something the user told Bramble, for transparency
        stmt = stmt.where(Job.stage.in_(("match_low", "legit_low", "skipped", "ruled_out"))).order_by(Job.found_at.desc())
    letter_counts = letters.counts_by_job()
    known = people.known_companies()  # referred applicants reach interviews far more often than cold ones
    with session_scope() as s:
        jobs = list(s.scalars(stmt.limit(limit)))
        ghosts = ghost.assess_many(jobs)
        cards = [{**_card(j, letter_counts.get(j.id, 0)), "ghost": ghosts.get(j.id), "knows": known.get(people.company_key(j.company or ""), [])[:3]}
                 for j in jobs]  # fmt: skip
    if view == "tracker":
        upcoming = tracker.next_for([c["id"] for c in cards])
        cards = [{**c, "next_event": upcoming.get(c["id"])} for c in cards]
    return cards


class ManualJob(BaseModel):
    text: str = ""
    url: str | None = None
    title: str | None = None
    company: str | None = None


@router.post("/manual")
async def add_manual(body: ManualJob) -> dict:
    """Bring in a job from anywhere: paste the posting (or a recruiter's message), or give a link."""
    text = body.text.strip()
    url = (body.url or "").strip() or None
    if len(text) < 120 and url:
        try:
            text = await manual.fetch_posting(url)
        except manual.FetchRefused as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(422, f"Couldn't open that link ({exc.__class__.__name__}). Paste the posting text instead.") from exc
    if len(text) < 120:
        raise HTTPException(422, "Paste the whole posting (or message): there isn't enough text to go on yet.")
    text = text[:20000]
    provider = llm.get_provider("interactive")
    basics = manual.guess_basics(text)
    if provider is not None:
        try:
            async with priority.interactive():
                basics = await manual.ai_basics(provider, text)
        except Exception:
            pass  # fall back to the rule-based guess
        if not basics.is_job and not (body.title and body.company):
            raise HTTPException(422, "That doesn't look like a job posting or recruiter message.")
    if provider is None and not (body.title or basics.title):
        raise HTTPException(422, "Add the job title (and company) so JobQuest knows what this is.")
    job = manual.build_job(text, url, basics, body.title, body.company)
    with session_scope() as s:
        existing = s.scalar(select(Job).where(Job.source == "manual", Job.external_id == job.external_id))
        if existing is not None:
            return {"id": existing.id, "existing": True}
        if basics.notes:
            job.notes = "Noticed when added: " + "; ".join(basics.notes)
        job.status_updated_at = datetime.now(timezone.utc)
        s.add(job)
        s.flush()
        job_id = job.id
    scanner.wake_worker()
    game.award("job_saved", job_id=job_id)
    game.award("manual_added", job_id=job_id)
    return {"id": job_id, "existing": False}


PASS_REASONS = ("pay", "location", "skills", "seniority", "sketchy", "company", "vibe")


class Decision(BaseModel):
    action: Literal["claim", "pass", "undo"]
    reason: Literal["pay", "location", "skills", "seniority", "sketchy", "company", "vibe"] | None = None


@router.post("/{job_id}/decide")
def decide(job_id: int, body: Decision) -> dict:
    """A Hunt decision: claim (save to the Quest Log), pass (hide), or undo the last one."""
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        job.seen = True
        old = job.user_status
        if body.action == "undo":
            job.user_status, job.pass_reason = None, None
        else:
            job.user_status = "saved" if body.action == "claim" else "hidden"
            job.pass_reason = body.reason if body.action == "pass" else None
        tracker.status_changed(s, job, old, job.user_status)
        job.status_updated_at = datetime.now(timezone.utc)
    reward: dict = {}
    if body.action != "undo":
        reward = game.award("hunt_decision", job_id=job_id)
        if body.action == "claim":
            extra = game.award("job_saved", job_id=job_id)
            reward = {**extra, "xp_gained": reward.get("xp_gained", 0) + extra.get("xp_gained", 0)}
    return {"ok": True, "reward": reward}


@router.post("/{job_id}/pass-reason")
def pass_reason(job_id: int, body: Decision) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        job.pass_reason = body.reason
    return {"ok": True}


@router.get("/hunt/insights")
def hunt_insights() -> dict:
    """Why the user passes on jobs, so the Hunt can suggest tuning preferences."""
    with session_scope() as s:
        rows = dict(s.execute(select(Job.pass_reason, func.count()).where(Job.pass_reason.isnot(None)).group_by(Job.pass_reason)).all())
    return {"pass_reasons": rows}


@router.get("/stats")
def job_stats() -> dict:
    with session_scope() as s:
        by_stage = dict(s.execute(select(Job.stage, func.count()).group_by(Job.stage)).all())
        by_status = dict(
            s.execute(select(Job.user_status, func.count()).where(Job.user_status.isnot(None)).group_by(Job.user_status)).all()
        )
        unseen = s.scalar(select(func.count()).select_from(Job).where(Job.stage == "ready", Job.seen.is_(False)))
        reached = dict(s.execute(select(XPEvent.kind, func.count(func.distinct(XPEvent.job_id)))
                                 .where(XPEvent.kind.in_(("job_saved", "job_applied", "status_interviewing", "status_offer")))
                                 .group_by(XPEvent.kind)).all())  # fmt: skip
    journey = {
        "scouted": sum(v for k, v in by_stage.items() if k != "duplicate"),
        "reviewed": sum(by_stage.get(k, 0) for k in ("ready", "match_low", "legit_low")),
        "passed": by_stage.get("ready", 0),
        "claimed": max(reached.get("job_saved", 0), sum(by_status.get(k, 0) for k in ("saved", "applied", "interviewing", "offer"))),
        "applied": reached.get("job_applied", 0),
        "interviews": reached.get("status_interviewing", 0),
        "offers": reached.get("status_offer", 0),
    }
    return {"by_stage": by_stage, "by_status": by_status, "unseen": unseen, "total": sum(by_stage.values()), "journey": journey}


@router.get("/{job_id}")
def get_job(job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        first_view = not job.seen
        job.seen = True
        data = {
            **_card(job, letters.counts_by_job().get(job.id, 0)),
            "description": job.description,
            "apply_url": job.apply_url,
            "tags": job.tags,
            "prefilter_score": job.prefilter_score,
            "prefilter_notes": job.prefilter_notes,
            "match_detail": job.match_detail,
            "legit_detail": job.legit_detail,
            "notes": job.notes,
            "stage_error": job.stage_error,
            "brief": briefs.brief_for(job),
        }
        data["events"] = tracker.events_for(job.id)
        data["ghost"] = ghost.assess(job)
        data["people"] = people.at_company(job.company)
        data["pay_compare"] = insights.compare_pay(job, insights.pay_range())
        data["tailored"] = s.scalar(select(forge.TailoredResume.id).where(forge.TailoredResume.job_id == job.id)) is not None
        profile = s.get(Profile, 1)
        analysis = (profile.analysis if profile else None) or {}
        gaps = (job.match_detail or {}).get("gaps") or []
        data["brief_checks"] = {
            "must_have": briefs.check_requirements(data["brief"].get("must_have") or [], analysis, gaps),
            "nice_to_have": briefs.check_requirements(data["brief"].get("nice_to_have") or [], analysis, gaps),
        }
    if first_view and data["stage"] == "ready":
        game.award("job_viewed", job_id=job_id)
    return data


class StatusChange(BaseModel):
    status: Literal["saved", "applied", "interviewing", "offer", "closed", "hidden"] | None


@router.post("/{job_id}/status")
def set_status(job_id: int, change: StatusChange) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        old = job.user_status
        job.user_status = change.status
        job.status_updated_at = datetime.now(timezone.utc)
        tracker.status_changed(s, job, old, change.status)
    reward = {}
    kind = STATUS_XP.get(change.status or "")
    if kind:
        reward = game.award(kind, job_id=job_id)
    return {"ok": True, "reward": reward}


class NotesUpdate(BaseModel):
    notes: str


@router.put("/{job_id}/notes")
def set_notes(job_id: int, body: NotesUpdate) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        had_notes = bool(job.notes)
        job.notes = body.notes
        job.status_updated_at = datetime.now(timezone.utc)
    if body.notes.strip() and not had_notes:
        game.award("note_added", job_id=job_id)
    return {"ok": True}


@router.post("/{job_id}/recheck")
def recheck(job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        job.stage = "queued_match"
    scanner.wake_worker()
    return {"ok": True}


@router.post("/{job_id}/brief")
async def make_brief(job_id: int) -> dict:
    """Have the AI read the posting and fill in the brief now (the user is looking at it)."""
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings to get AI briefs.")
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        s.expunge(job)
    try:
        async with priority.interactive():
            brief = await briefs.ai_brief(provider, job)
    except llm.LLMError as exc:
        raise HTTPException(502, f"The AI couldn't read this posting: {exc}") from exc
    except Exception as exc:  # network trouble, model not loaded, etc.
        raise HTTPException(502, f"The AI couldn't read this posting: {exc}") from exc
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is not None:
            job.brief = brief
    return {"brief": brief}


@router.get("/{job_id}/interview")
def get_interview(job_id: int) -> dict:
    return {"prep": interview.get(job_id)}


@router.post("/{job_id}/interview")
async def make_interview(job_id: int) -> dict:
    """Summon the boss: likely questions for this job (classic questions when no AI is set up)."""
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            prep = await interview.prepare(provider, job_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"The AI couldn't prepare questions: {exc}") from exc
    return {"prep": prep}


class PracticeAnswer(BaseModel):
    index: int
    answer: str
    spoken: bool = False  # transcribed from speech in the interview call


@router.post("/{job_id}/interview/answer")
async def answer_interview(job_id: int, body: PracticeAnswer) -> dict:
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings to get feedback on practice answers.")
    if len(body.answer.strip()) < 20:
        raise HTTPException(422, "Give it a real try: a few sentences at least.")
    try:
        async with priority.interactive():
            return await interview.grade_answer(provider, job_id, body.index, body.answer.strip(), body.spoken)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(502, f"The AI couldn't grade that: {exc}") from exc


class CallTurnBody(BaseModel):
    index: int
    answer: str = Field(max_length=6000)
    earlier: str = Field(default="", max_length=6000)  # their first answer, when this replies to a follow-up
    allow_follow_up: bool = True


@router.post("/{job_id}/interview/call/react")
async def interview_call_react(job_id: int, body: CallTurnBody) -> dict:
    """What the dragon says right after an answer in the mock call (maybe a follow-up). Grading is separate."""
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings so the dragon can listen and respond.")
    if not body.answer.strip():
        raise HTTPException(422, "No answer heard.")
    try:
        async with priority.interactive():
            return await interview.call_react(provider, job_id, body.index, body.answer.strip(), body.earlier.strip(), body.allow_follow_up)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(502, f"The dragon lost its train of thought: {exc}") from exc


class CallQuestionBody(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@router.post("/{job_id}/interview/call/ask")
async def interview_call_ask(job_id: int, body: CallQuestionBody) -> dict:
    """The candidate's own question at the end of the call, answered in character."""
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings first.")
    try:
        async with priority.interactive():
            return {"answer": await interview.call_reply(provider, job_id, body.question.strip())}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(502, f"The dragon lost its train of thought: {exc}") from exc


class CallHoldBody(BaseModel):
    seconds: int = Field(default=90, ge=0, le=180)
    warm: bool = True  # also load the model now (a call or the resume builder); a quick chat only holds


@router.post("/interview/call/hold")
async def interview_call_hold(body: CallHoldBody) -> dict:
    """Pause background AI work while someone is in a live session: a mock call, the resume builder or a chat with
    Bramble (the page renews this every minute)."""
    if body.seconds:
        starting = not priority.held()
        priority.hold(body.seconds)
        provider = llm.get_provider("interactive") if starting and body.warm else None
        if provider is not None:
            _warming.add(task := asyncio.create_task(provider.warm()))  # load the model while the phone rings
            task.add_done_callback(_warming.discard)
    else:
        priority.release()
    return {"held": priority.held()}


_warming: set[asyncio.Task] = set()  # keeps warm-up tasks referenced until they finish


class CallFinishBody(BaseModel):
    mode: Literal["voice", "text"] = "text"
    seconds: int = 0
    transcript: list[dict] = Field(default_factory=list)
    results: list[dict] = Field(default_factory=list)


@router.post("/{job_id}/interview/call/finish")
def interview_call_finish(job_id: int, body: CallFinishBody) -> dict:
    priority.release()  # background work can pick up again
    try:
        return interview.finish_call(job_id, body.mode, body.seconds, body.transcript, body.results)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/{job_id}/followup")
async def make_followup(job_id: int, kind: Literal["followup", "thanks"] = "followup") -> dict:
    """Draft a friendly follow-up email ("send a raven") for a quiet application, or a thank-you after an interview."""
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            return await followup.draft(provider, job_id, kind)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"The AI couldn't draft that: {exc}") from exc


@router.post("/{job_id}/followup/sent")
def followup_sent(job_id: int, kind: Literal["followup", "thanks"] = "followup") -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        job.notes = ((job.notes or "") + f"\n[{stamp}] Sent a {'thank-you note' if kind == 'thanks' else 'follow-up email'}.").strip()
        job.status_updated_at = datetime.now(timezone.utc)  # quiet timer restarts
    tracker.followed_up(job_id, kind)
    return {"ok": True, "reward": game.award("followup_sent", job_id=job_id)}


@router.get("/{job_id}/resume")
def get_tailored(job_id: int) -> dict:
    return {"resume": forge.get(job_id)}


@router.post("/{job_id}/resume")
async def make_tailored(job_id: int) -> dict:
    """The Forge: a resume tailored to this job, from your real resume only."""
    provider = llm.get_provider("interactive")
    if provider is None:
        raise HTTPException(409, "Set up an AI in Settings to forge tailored resumes.")
    try:
        async with priority.interactive():
            return {"resume": await forge.forge(provider, job_id)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(502, f"The AI couldn't forge that: {exc}") from exc


class ForgeEditBody(BaseModel):
    n: int
    on: bool


@router.post("/{job_id}/resume/edit")
def tailored_edit(job_id: int, body: ForgeEditBody) -> dict:
    """Switch one reworded line of an in-place tailored resume on or off."""
    row = forge.set_edit(job_id, body.n, body.on)
    if row is None:
        raise HTTPException(404, "No in-place tailored resume for this job")
    return {"resume": row}


@router.get("/{job_id}/resume/docx")
def tailored_docx(job_id: int) -> Response:
    row = forge.get(job_id)
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None or row is None:
            raise HTTPException(404, "No tailored resume yet")
        s.expunge(job)
    contact = forge.contact_for_export()
    try:
        blob = forge.build_docx(row["data"], contact)
    except forge.StaleResume as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(
        blob,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(forge.filename(job, contact))}"},
    )


@router.get("/{job_id}/resume/text")
def tailored_text(job_id: int) -> dict:
    row = forge.get(job_id)
    if row is None:
        raise HTTPException(404, "No tailored resume yet")
    try:
        return {"text": forge.build_text(row["data"], forge.contact_for_export())}
    except forge.StaleResume as exc:
        raise HTTPException(409, str(exc)) from exc
