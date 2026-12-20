"""Interview prep as a boss battle: likely questions for one specific job, practice answers, AI feedback.

The "boss" is the interview panel. Its HP is 100 per question; every practiced answer deals damage equal
to its score. Beat the boss = you've rehearsed every question to a decent standard.

The interview call is the same battle as a mock video call: a dragon interviewer asks the questions out
loud, reacts like a person would, sometimes asks a follow-up, and answers the candidate's own questions
at the end. To keep the conversation snappy, each answer gets a small, fast "react" request (what the
dragon says back), while the full grading runs alongside and only shows up in the after-call summary.
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import prompts
from ..db import Base, session_scope
from ..llm import LLMProvider
from ..models import Job, Profile, utcnow
from ..schemas import Score100, StrList, Text
from . import game

MAX_RESUME_CHARS = 9000


class InterviewPrep(Base):
    __tablename__ = "interview_preps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True, index=True)
    boss: Mapped[dict] = mapped_column(JSON)  # {name, title, emoji, taunt}
    questions: Mapped[list] = mapped_column(JSON)  # [{question, kind, why, tip, outline}]
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # "index" -> {answer, grade, at}
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    defeated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    calls: Mapped[list | None] = mapped_column(JSON)  # recent mock calls: [{at, mode, seconds, transcript, results}]


# ---------- AI shapes ----------


class Question(BaseModel):
    question: str
    kind: Text = Field(default="behavioral", description="behavioral | technical | role | company | curveball")
    why: Text = Field(default="", description="What the interviewer is really checking, one sentence")
    tip: Text = Field(default="", description="One concrete tip for answering well")
    outline: Text = Field(default="", description="A short answer outline using ONLY real experience from the resume; if none fits, say what kind of example to use")


class Boss(BaseModel):
    name: Text = Field(default="The Hiring Panel", description="Fun RPG boss name themed on the company/role, e.g. 'The Ledger Wyrm of Acme Finance'")
    emoji: Text = Field(default="🐉", description="One emoji for the boss")
    taunt: Text = Field(default="", description="One playful, encouraging line the boss says before battle")


class PrepResult(BaseModel):
    boss: Boss = Field(default_factory=Boss)
    questions: list[Question] = Field(default_factory=list, description="6-8 questions this interviewer is likely to ask")


class Grade(BaseModel):
    score: Score100 = Field(description="0-100: how strong this answer is for this job")
    verdict: Text = Field(default="", description="One encouraging sentence")
    strengths: StrList = Field(default_factory=list)
    improve: StrList = Field(default_factory=list, description="2-3 specific, kind improvements")
    stronger_answer: Text = Field(default="", description="A tightened version of THEIR answer using only facts they gave or the resume shows")


class CallReaction(BaseModel):
    reaction: Text = Field(default="", description="What you say back out loud: 1-2 short, natural sentences that acknowledge something specific they said. No score, no coaching, no next question.")
    follow_up: Text = Field(default="", description="One short follow-up question ONLY if the answer left out something important (the result, their own part, a concrete example); otherwise empty")


class CallReply(BaseModel):
    answer: Text = Field(default="", description="Your spoken answer as the interviewer, 1-3 natural sentences")


# Used without AI: classic questions every interviewer leans on.
CLASSIC = [
    ("Tell me about yourself.", "behavioral", "A 60-second story: where you've been, what you're great at, why this role is next."),
    ("Why do you want this job?", "role", "Connect two things from the posting to two things you've done or love doing."),
    ("Tell me about a time you solved a hard problem.", "behavioral", "Use STAR: Situation, Task, Action, Result. Spend most of it on Action."),
    ("Describe a conflict with a coworker and how you handled it.", "behavioral", "Show empathy and a fair outcome. Never blame."),
    ("What's your biggest strength?", "behavioral", "Pick one that the posting needs, and prove it with a quick example."),
    ("Tell me about a mistake you made.", "behavioral", "Own it, show the fix, and what you do differently now."),
    ("Where do you want to be in a few years?", "role", "Show growth that this job helps with. Ambition, not a plan to leave."),
    ("Do you have any questions for us?", "company", "Always yes: ask what success looks like in the first 90 days."),
]


def _job_text(job: Job) -> str:
    brief = job.brief or {}
    must = "; ".join(brief.get("must_have") or [])
    return f"{job.title} at {job.company}\nKey requirements: {must}\n\n{(job.description or '')[:6000]}"


def to_dict(prep: InterviewPrep | None) -> dict | None:
    if prep is None:
        return None
    answers = prep.answers or {}
    hp_max = 100 * max(1, len(prep.questions))
    damage = sum(int((a.get("grade") or {}).get("score", 0)) for a in answers.values())
    return {
        "id": prep.id, "boss": prep.boss, "questions": prep.questions, "answers": answers, "model": prep.model,
        "hp_max": hp_max, "hp": max(0, hp_max - damage), "defeated": prep.defeated_at is not None,
        "calls": [{k: c.get(k) for k in ("at", "mode", "seconds", "results")} for c in (prep.calls or [])][-5:],
    }  # fmt: skip


def get(job_id: int) -> dict | None:
    with session_scope() as s:
        return to_dict(s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id)))


def classic(job: Job) -> dict:
    """The no-AI fallback: a classic question set, no grading."""
    return {
        "boss": {"name": f"The {job.company} Panel", "emoji": "🐉", "taunt": "Every great hire was nervous once. Show us what you've got."},
        "questions": [{"question": q, "kind": k, "why": "", "tip": t, "outline": ""} for q, k, t in CLASSIC],
    }


async def prepare(provider: LLMProvider | None, job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if job is None:
            raise ValueError("Job not found")
        s.expunge(job)
        resume = (profile.resume_text or "")[:MAX_RESUME_CHARS] if profile else ""
    if provider is None:
        data, model = classic(job), None
    else:
        result = await provider.complete_json(
            prompts.system("interview_prep"),
            prompts.render("interview_prep", job=_job_text(job), resume=resume or "(no resume)"),
            PrepResult,
            max_tokens=3500,
        )
        data, model = result.model_dump(), provider.model
        data["questions"] = data["questions"][:8] or classic(job)["questions"]
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        if prep is None:
            prep = InterviewPrep(job_id=job_id, boss=data["boss"], questions=data["questions"], answers={}, model=model)
            s.add(prep)
        else:  # a fresh set of questions: the boss returns at full health
            prep.boss, prep.questions, prep.answers, prep.model, prep.defeated_at = data["boss"], data["questions"], {}, model, None
        s.flush()
        return to_dict(prep)  # type: ignore[return-value]


async def grade_answer(provider: LLMProvider, job_id: int, index: int, answer: str, spoken: bool = False) -> dict:
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if prep is None or job is None or not 0 <= index < len(prep.questions):
            raise ValueError("Question not found")
        question = prep.questions[index]
        job_text = _job_text(job)
        resume = (profile.resume_text or "")[:MAX_RESUME_CHARS] if profile else ""
    result = await provider.complete_json(
        prompts.system("interview_grade"),
        prompts.render("interview_grade", job=job_text, resume=resume or "(no resume)", question=question["question"], answer=answer[:4000],
                       spoken=SPOKEN_NOTE if spoken else ""),  # fmt: skip
        Grade,
        max_tokens=1500,
    )
    return _record(job_id, index, answer, result.model_dump())


SPOKEN_NOTE = ("This answer was spoken out loud in a mock video interview and transcribed by speech recognition: "
               "ignore filler words, small transcription mistakes and missing punctuation, and judge the content.")  # fmt: skip


def _context(job_id: int, index: int | None = None) -> tuple[dict, str, str, dict | None, str]:
    """(boss, job text, resume, the question at `index`, company) for one job's prep."""
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if prep is None or job is None or (index is not None and not 0 <= index < len(prep.questions)):
            raise ValueError("Question not found")
        question = prep.questions[index] if index is not None else None
        resume = (profile.resume_text or "")[:MAX_RESUME_CHARS] if profile else ""
        return dict(prep.boss or {}), _job_text(job), resume, question, job.company


async def call_react(provider: LLMProvider, job_id: int, index: int, answer: str, earlier: str = "", allow_follow_up: bool = True) -> dict:
    """What the dragon says right after an answer (and maybe one follow-up question). Deliberately small:
    just the question, the answer and the role, so a local model replies in a few seconds."""
    boss, _job_text, _resume, question, company = _context(job_id, index)
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        job = s.get(Job, prep.job_id) if prep else None
        title = job.title if job else "this role"
    may_follow = allow_follow_up and not earlier
    result = await provider.complete_json(
        prompts.system("interview_call"),
        prompts.render("interview_call", interviewer=boss.get("name") or "the hiring manager", company=company, title=title,
                       question=question["question"], earlier=earlier[:2500] or "(none)", answer=answer[:3000],  # type: ignore[index]
                       follow_up_rule="You may ask ONE follow-up if it really helps." if may_follow else "Do NOT ask a follow-up this time."),  # fmt: skip
        CallReaction,
        max_tokens=400,
        quick=True,  # the candidate is waiting on the line
    )
    return {"reaction": result.reaction, "follow_up": result.follow_up if may_follow else ""}


async def call_reply(provider: LLMProvider, job_id: int, question: str) -> str:
    """The candidate's own question at the end of the call, answered in character from the posting."""
    boss, job_text, _resume, _q, company = _context(job_id)
    result = await provider.complete_json(
        prompts.system("interview_call_reply"),
        prompts.render("interview_call_reply", interviewer=boss.get("name") or "the hiring manager", company=company, job=job_text, question=question[:1000]),
        CallReply,
        max_tokens=600,
        quick=True,
    )
    return result.answer


def finish_call(job_id: int, mode: str, seconds: int, transcript: list[dict], results: list[dict]) -> dict:
    """Keep the last few calls for this job and pay the XP for showing up to the interview."""
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        if prep is None:
            raise ValueError("No interview prep for this job")
        entry = {"at": datetime.now(timezone.utc).isoformat(), "mode": mode, "seconds": max(0, int(seconds)),
                 "transcript": transcript[-200:], "results": results[:12]}  # fmt: skip
        prep.calls = [*(prep.calls or []), entry][-5:]
        data = to_dict(prep)
    answered = sum(1 for r in results if r.get("score") is not None)
    reward = game.award("boss_call", job_id=job_id, note=mode) if answered else {}
    if answered and mode == "voice":
        game.award("boss_call_voice", job_id=job_id)
    return {"prep": data, "reward": reward}


def _record(job_id: int, index: int, answer: str, grade: dict) -> dict:
    with session_scope() as s:
        prep = s.scalar(select(InterviewPrep).where(InterviewPrep.job_id == job_id))
        assert prep is not None
        previous = int(((prep.answers or {}).get(str(index)) or {}).get("grade", {}).get("score", 0))
        answers = dict(prep.answers or {})
        # Re-tries keep the best score: practice should never make the boss heal.
        best = grade if grade["score"] >= previous else answers[str(index)]["grade"]
        answers[str(index)] = {"answer": answer, "grade": best, "last": grade, "at": datetime.now(timezone.utc).isoformat()}
        prep.answers = answers
        data = to_dict(prep)
        assert data is not None
        newly_defeated = data["hp"] == 0 and prep.defeated_at is None
        if newly_defeated:
            prep.defeated_at = datetime.now(timezone.utc)
            data["defeated"] = True
    game.award("boss_hit", job_id=None, note=str(job_id))
    if newly_defeated:
        game.award("boss_defeated", job_id=job_id)
    return {"prep": data, "grade": grade, "damage": max(0, grade["score"] - previous), "defeated_now": newly_defeated}
