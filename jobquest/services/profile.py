"""The user's profile: resume, AI character sheet, and preferences."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from .. import db, llm, prompts
from ..db import session_scope
from ..events import bus
from ..llm.priority import priority
from ..models import Profile
from ..schemas import CharacterSheet, Contact, Preferences, RoleResearch, Skill
from . import game, resume, timeline

log = logging.getLogger(__name__)

_analysis_tasks: dict[int, asyncio.Task] = {}  # whose resume is being read


def get_or_create() -> Profile:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        if profile is None:
            profile = Profile(id=1)
            s.add(profile)
            s.flush()
        return profile


def to_dict(p: Profile) -> dict:
    return {
        "has_resume": bool(p.resume_text),
        "resume_filename": p.resume_filename,
        "analysis_status": p.analysis_status,
        "analysis_progress": p.analysis_progress,
        "analysis_error": p.analysis_error,
        "analysis": p.analysis,
        "analyzed_at": p.analyzed_at,
        "preferences": p.preferences,
        "contact": contact_info(p),
    }


def contact_info(p: Profile) -> dict:
    """Saved letter-header details, or a best guess from the resume until the user saves their own."""
    if p.contact:
        return Contact.model_validate(p.contact).model_dump()
    found = resume.extract_contact(p.resume_text or "")
    sheet = (p.analysis or {}).get("sheet") or {}
    name = sheet.get("name") if sheet.get("name") not in (None, "", "Adventurer") else found["name"]
    return Contact(
        name=name or "",
        email=found["email"],
        phone=found["phone"],
        location=sheet.get("location") or "",
        links=found["links"],
    ).model_dump()


def save_contact(contact: Contact) -> dict:
    get_or_create()
    _set(contact=contact.model_dump())
    return contact.model_dump()


def _set(**fields: object) -> None:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        assert profile is not None
        for key, value in fields.items():
            setattr(profile, key, value)
    bus.publish("profile", {k: v for k, v in fields.items() if k in ("analysis_status", "analysis_progress")})


def save_resume(filename: str, text: str) -> None:
    get_or_create()
    _set(resume_filename=filename, resume_text=text)


def recover_interrupted() -> None:
    """An analysis can't survive an app restart; don't leave it 'running' forever."""
    p = get_or_create()
    if p.analysis_status == "running":
        if p.analysis:
            _set(analysis_status="done", analysis_progress=None)
        else:
            _set(analysis_status="error", analysis_progress=None, analysis_error="Analysis was interrupted. Try again.")


def start_analysis() -> None:
    running = _analysis_tasks.get(db.tenant().id)
    if running and not running.done():
        return
    _set(analysis_status="running", analysis_progress="Summoning the oracle…", analysis_error=None)
    _analysis_tasks[db.tenant().id] = asyncio.create_task(_run_analysis())


async def _run_analysis() -> None:
    try:
        async with priority.interactive():
            await _analyze()
    except Exception as exc:
        log.exception("Resume analysis failed")
        _set(analysis_status="error", analysis_progress=None, analysis_error=str(exc))


async def _analyze() -> None:
    provider = llm.get_provider()
    if provider is None:  # the AI is off (or not set up yet): read what the resume says, in code
        _read_plainly()
        return
    ok, message = await provider.health()
    if not ok:
        raise llm.LLMError(message)

    profile = get_or_create()
    _set(analysis_progress="Reading your resume and rolling your stats…")
    work_history, total_years = timeline.describe(profile.resume_text or "")
    sheet = await provider.complete_json(
        prompts.system("analyze_resume"),
        prompts.render("analyze_resume", resume=profile.resume_text, timeline=work_history),
        CharacterSheet,
        max_tokens=8000,
    )
    if total_years is not None:  # measured in code; the model only says which jobs count as their field
        sheet.years_experience = total_years
        sheet.relevant_years = timeline.years_for(profile.resume_text or "", sheet.relevant_entries)
    fill_gaps(sheet, profile.resume_text or "", profile.contact)

    if provider.supports_web:
        _set(analysis_progress="Researching the job market for your class…")
        research_instructions = (
            "Use web search to check current demand and salary ranges for the strongest candidate roles "
            "(e.g. recent salary surveys, job-board listings). Base salary ranges on what you find."
        )
    else:
        _set(analysis_progress="Consulting the guild on which quests suit you…")
        research_instructions = "Use your knowledge of the current job market."
    research = await provider.complete_json(
        prompts.system("research_roles"),
        prompts.render(
            "research_roles",
            sheet=sheet.model_dump_json(indent=1),
            research_instructions=research_instructions,
        ),
        RoleResearch,
        max_tokens=6000,
        web_research=True,
    )
    research.roles.sort(key=lambda r: r.fit, reverse=True)

    previous = get_or_create().analysis
    first_time = previous is None
    analysis = {"sheet": sheet.model_dump(), "research": research.model_dump(), "provider": provider.name, "model": provider.model}
    if previous and previous.get("path"):
        analysis["path"] = previous["path"]  # a re-read resume keeps the path they chose
    _set(
        analysis=analysis,
        analysis_status="done",
        analysis_progress=None,
        analyzed_at=datetime.now(timezone.utc),
    )
    if first_time:
        game.award("profile_created")
    bus.publish("profile", {"analysis_status": "done"})


def _read_plainly() -> None:
    """The character sheet without AI (services/plain_read.py): titles, years, skills and certificates from the resume."""
    from . import plain_read

    profile = get_or_create()
    _set(analysis_progress="Reading your resume…")
    sheet, research = plain_read.read(profile.resume_text or "", profile.contact)
    previous = profile.analysis
    analysis = {"sheet": sheet.model_dump(), "research": research.model_dump(), "provider": "rules", "model": None}
    if previous and previous.get("path"):
        analysis["path"] = previous["path"]
    _set(analysis=analysis, analysis_status="done", analysis_progress=None, analyzed_at=datetime.now(timezone.utc))
    if previous is None:
        game.award("profile_created")
    bus.publish("profile", {"analysis_status": "done"})


def fill_gaps(sheet: CharacterSheet, text: str, contact: dict | None) -> None:
    """A local model sometimes comes back thin (a cut-off reply, then a short retry). The name and the skills the
    resume itself lists are facts JobQuest can read on its own, so a sheet never ends up nameless or skill-less."""
    if not sheet.name.strip() or sheet.name == "Adventurer":
        sheet.name = (contact or {}).get("name") or resume.extract_contact(text)["name"] or sheet.name
    if not sheet.skills:
        from .builder import outline_resume

        listed = list(dict.fromkeys(outline_resume(text)["skills"]))[:20]
        sheet.skills = [Skill(name=name, level=5, evidence="Listed on your resume") for name in listed if 1 < len(name) <= 60]


def default_preferences() -> Preferences:
    """Seed preferences from the analysis so the form starts useful."""
    profile = get_or_create()
    prefs = Preferences()
    analysis = profile.analysis or {}
    research = analysis.get("research") or {}
    sheet = analysis.get("sheet") or {}
    prefs.target_roles = [r["title"] for r in research.get("roles", []) if r.get("fit", 0) >= 60][:6]
    prefs.keywords = research.get("keywords", [])[:12]
    # avoid_keywords are offered as suggestions in the form, never pre-applied: a silent exclusion
    # hides jobs the user never knew they missed.
    if sheet.get("location"):
        prefs.locations = [sheet["location"]]
    return prefs


def save_preferences(prefs: Preferences) -> dict:
    first_time = get_or_create().preferences is None
    _set(preferences=json.loads(prefs.model_dump_json()))
    if first_time:
        game.award("preferences_set")
    return prefs.model_dump()


def is_ready() -> bool:
    p = get_or_create()
    return p.analysis_status == "done" and p.preferences is not None
