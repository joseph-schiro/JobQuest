"""Bramble, the job scout: the character who does the searching, and who you can tell what's off.

You talk to Bramble in plain words ("some of these need too much experience, or COBOL. I don't want
that"). The AI turns that into a few concrete changes, Bramble lists them in plain words, and nothing
changes until you say yes:

  lessons      things to skip, remembered for every future search and applied right away to the jobs
               waiting in New jobs (cleared jobs show under Matches -> Screened out, with the reason)
  preferences  the same settings as Profile -> Job preferences (roles, pay, places, work modes...)
  path         lean the search toward your path or away from it, or plan a new one

Lessons are checked in code, not by the AI, so "no COBOL" really means no COBOL. The fit check is told
about them too, so softer wishes ("prefers small teams") count when jobs are scored.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import llm, prompts, settings
from ..db import Base, session_scope
from ..events import bus
from ..llm.priority import priority
from ..models import Job, Profile, utcnow
from ..schemas import Preferences
from ..sources.textmatch import contains_phrase
from . import brief as briefs
from . import path as paths

log = logging.getLogger(__name__)

SCOUT_NAME = "Bramble"
MIN_PREFILTER = 25  # same bar as the scanner: below it a job never reaches the AI anyway

RULE_KINDS = ("avoid_skill", "avoid_title", "avoid_company", "avoid_level", "max_years")
LESSON_KINDS = (*RULE_KINDS, "note")
PREF_KINDS = ("min_salary", "work_modes", "add_role", "remove_role", "add_location", "remove_location", "seniority")
PATH_KINDS = ("path_focus", "path_goal")
ALL_KINDS = (*LESSON_KINDS, *PREF_KINDS, *PATH_KINDS)

LEVELS: dict[str, tuple[str, str, str]] = {
    # level: (title pattern, "Skip ..." label, reason on a skipped job)
    "intern": (r"\bintern(ship)?s?\b", "internships", "An internship"),
    "entry": (r"\bentry[- ]level\b|\bentry\b", "entry-level jobs", "An entry-level role"),
    "junior": (r"\bjunior\b|\bjr\b", "junior jobs", "A junior role"),
    "senior": (r"\bsenior\b|\bsr\b|\biii\b|\biv\b", "senior jobs", "A senior role"),
    "lead": (r"\blead\b|\bstaff\b|\bprincipal\b", "lead, staff and principal jobs", "A lead-level role"),
    "manager": (r"\bmanager\b|\bmanagement\b", "manager jobs", "A manager role"),
    "director": (r"\bdirector\b|\bhead of\b|\bvp\b|\bvice president\b|\bchief\b", "director and executive jobs", "A director-level role"),
}
WORK_MODES = {"remote": "remote", "hybrid": "hybrid", "onsite": "on-site"}
SENIORITY = ("entry", "junior", "mid", "senior", "lead")
FOCUS_LABEL = {
    "stay": "Search only your current line of work",
    "blend": "Mix in jobs that lead toward your path",
    "pivot": "Lean the search hard toward your path",
}


class ScoutLesson(Base):
    __tablename__ = "scout_lessons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    value: Mapped[Any] = mapped_column(JSON)
    said: Mapped[str | None] = mapped_column(Text)  # the user's own words, when it came from the chat
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScoutMessage(Base):
    __tablename__ = "scout_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    who: Mapped[str] = mapped_column(String(8))  # you | scout
    text: Mapped[str] = mapped_column(Text, default="")
    job_id: Mapped[int | None] = mapped_column(Integer)  # the job they were looking at, if any
    proposal: Mapped[dict | None] = mapped_column(JSON)  # {changes, status: proposed | applied | declined, result}
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------------------------------------------------------- reading a posting

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
              "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}  # fmt: skip
_YEARS_RE = re.compile(
    r"(?<![\w.$])(\d{1,2}|" + "|".join(_NUM_WORDS) + r")(?:\s*\(\d{1,2}\))?\s*(?:\+|plus)?\s*"
    r"(?:(?:-|–|—|to)\s*\d{1,2}\s*)?(?:or more\s*)?\+?\s*(?:years?|yrs?)\b",
    re.I,
)
_EXPERIENCE = re.compile(r"experience|\bexp\b|background|working|professional|industry|hands[- ]on|track record|in (a|an) [\w -]{2,40} (role|position|environment)", re.I)
_NOT_REQUIREMENT_AFTER = re.compile(r"^\W{0,3}(old|of age|ago|in business|in operation|of history|of service)\b", re.I)
_RECENCY_BEFORE = re.compile(r"(within|in) the (last|past)\s*$|(last|past)\s*$", re.I)
OPTIONAL = re.compile(r"nice[- ]to[- ]have|preferred|prefer\b|a plus|\bplus\b|bonus|ideally|desired|desirable|not required|helpful|advantage", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text or "") if s.strip()]


def _years_in(text: str) -> tuple[list[int], list[int]]:
    """(required, preferred) minimum years mentioned in experience contexts."""
    required: list[int] = []
    preferred: list[int] = []
    for sentence in _sentences(text):
        if not _EXPERIENCE.search(sentence):
            continue
        for m in _YEARS_RE.finditer(sentence):
            raw = m.group(1).lower()
            years = int(raw) if raw.isdigit() else _NUM_WORDS[raw]
            if not 1 <= years <= 20:
                continue
            if _NOT_REQUIREMENT_AFTER.search(sentence[m.end():]) or _RECENCY_BEFORE.search(sentence[: m.start()]):
                continue
            (preferred if OPTIONAL.search(sentence) else required).append(years)
    return required, preferred


def required_years(job: Job) -> int | None:
    """The most years of experience the posting *requires* (not "preferred"), or None if it doesn't say.

    An AI brief's own reading wins when there is one; otherwise the posting text is read in code."""
    brief = job.brief or {}
    if brief.get("source") == "ai" and brief.get("experience"):
        found, _ = _years_in(f"{brief['experience']} experience")
        if found:
            return max(found)
    found, _ = _years_in(f"{job.title}\n{job.description or ''}")
    return max(found) if found else None


def term_need(job: Job, term: str) -> str | None:
    """'required' when the posting needs this skill, 'optional' when it's only a plus, None when absent."""
    if contains_phrase(job.title, term):
        return "required"
    brief = job.brief or {}
    if any(contains_phrase(item, term) for item in (brief.get("must_have") or []) + (brief.get("tools") or [])):
        return "required"
    sections = briefs._sections(job.description or "")
    if any(contains_phrase(item, term) for item in sections.get("must_have", [])):
        return "required"
    mentions = [s for s in _sentences(job.description or "") if contains_phrase(s, term)]
    if not mentions and not any(contains_phrase(item, term) for item in brief.get("nice_to_have") or []):
        return None
    in_plus_section = any(contains_phrase(item, term) for item in sections.get("nice_to_have", []) + (brief.get("nice_to_have") or []))
    if in_plus_section or all(OPTIONAL.search(s) for s in mentions):
        return "optional"
    return "required"


def _norm_company(name: str) -> str:
    name = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    name = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|group|the)\b", " ", name)
    return " ".join(name.split())


def violation(job: Job, lesson: dict) -> str | None:
    """Why this lesson rules the job out (a short reason), or None."""
    kind, value = lesson["kind"], lesson["value"]
    if kind == "avoid_skill":
        return f"Needs {value}" if term_need(job, str(value)) == "required" else None
    if kind == "avoid_title":
        return f"“{value}” is in the title" if contains_phrase(job.title, str(value)) else None
    if kind == "avoid_company":
        want = _norm_company(str(value))
        return f"At {job.company}" if want and want == _norm_company(job.company or "") else None
    if kind == "avoid_level":
        pattern, _, reason = LEVELS.get(str(value), ("", "", ""))
        return reason if pattern and re.search(pattern, job.title.lower()) else None
    if kind == "max_years":
        years = required_years(job)
        return f"Asks for {years}+ years of experience" if years is not None and years > int(value) else None
    return None


def check(job: Job, rules: list[dict]) -> str | None:
    """The first lesson that rules this job out, as a note for the job (or None)."""
    for lesson in rules:
        reason = violation(job, lesson)
        if reason:
            return f"{SCOUT_NAME}: {reason}"
    return None


def soft_penalty(job: Job, rules: list[dict]) -> tuple[int, list[str]]:
    """Skills they asked to avoid that a posting only mentions as a plus: a nudge down, not a skip."""
    notes = [f"Mentions {r['value']} as a plus (you asked {SCOUT_NAME} to avoid it)"
             for r in rules if r["kind"] == "avoid_skill" and term_need(job, str(r["value"])) == "optional"]  # fmt: skip
    return 15 * len(notes), notes


# ---------------------------------------------------------------- lessons

def _lesson_dict(row: ScoutLesson) -> dict:
    return {"id": row.id, "kind": row.kind, "value": row.value, "said": row.said, "created_at": row.created_at, "label": label(row.kind, row.value)}


def lessons() -> list[dict]:
    with session_scope() as s:
        return [_lesson_dict(r) for r in s.scalars(select(ScoutLesson).order_by(ScoutLesson.id))]


def rules() -> list[dict]:
    """The lessons that are hard rules (checked in code), for the prefilter."""
    return [lesson for lesson in lessons() if lesson["kind"] in RULE_KINDS]


def prompt_lines() -> list[str]:
    """What the fit check should know: everything they've told the scout, in plain words."""
    return [label(lesson["kind"], lesson["value"]) for lesson in lessons()]


def label(kind: str, value: Any) -> str:
    """A change or lesson in plain words."""
    if kind == "avoid_skill":
        return f"Skip jobs that need {value}"
    if kind == "max_years":
        return f"Skip jobs asking for more than {value} years of experience"
    if kind == "avoid_level":
        return f"Skip {LEVELS.get(str(value), ('', str(value), ''))[1]}"
    if kind == "avoid_title":
        return f"Skip jobs with “{value}” in the title"
    if kind == "avoid_company":
        return f"Skip jobs at {value}"
    if kind == "note":
        return f"Keep in mind: {value}"
    if kind == "min_salary":
        return f"Only jobs that pay at least ${int(value):,} a year" if value else "Remove your minimum pay"
    if kind == "work_modes":
        modes = [WORK_MODES.get(m, m) for m in value or []]
        return f"Only {_join(modes)} jobs" if modes else "Any work mode"
    if kind == "add_role":
        return f"Also search for “{value}”"
    if kind == "remove_role":
        return f"Stop searching for “{value}”"
    if kind == "add_location":
        return f"Also look in {value}"
    if kind == "remove_location":
        return f"Stop looking in {value}"
    if kind == "seniority":
        return f"Prefer {_join(list(value or []))} level jobs" if value else "Any level"
    if kind == "path_focus":
        return FOCUS_LABEL.get(str(value), str(value))
    if kind == "path_goal":
        return f"Plan a new path toward “{value}”"
    return str(value)


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------- the jobs waiting in New jobs

def _thresholds() -> tuple[int, int]:
    cfg = settings.get_all()
    return int(cfg["min_match"]), int(cfg["min_legit"])


def _waiting(s) -> list[Job]:  # type: ignore[no-untyped-def]
    """Undecided jobs a new lesson can clear: in the feed or still waiting for the AI."""
    return list(s.scalars(select(Job).where(Job.stage.in_(("ready", "queued_match", "queued_legit")), Job.user_status.is_(None))))


def _feed_count(jobs: list[Job]) -> int:
    min_match, min_legit = _thresholds()
    return sum(1 for j in jobs if j.stage == "ready" and (j.match_score or 0) >= min_match and (j.legit_score or 0) >= min_legit)


def impact(change: dict) -> int | None:
    """How many jobs now in New jobs this change would clear (None when it isn't that kind of change)."""
    kind = change["kind"]
    min_match, min_legit = _thresholds()
    with session_scope() as s:
        feed = [j for j in _waiting(s) if j.stage == "ready" and (j.match_score or 0) >= min_match and (j.legit_score or 0) >= min_legit]
        if kind in RULE_KINDS:
            return sum(1 for j in feed if violation(j, change))
        if kind == "min_salary" and change["value"]:
            return sum(1 for j in feed if j.salary_max and j.salary_max < int(change["value"]) * 0.85)
    return None


def rescreen() -> int:
    """Apply every lesson to the jobs waiting in New jobs. Returns how many were cleared out."""
    current = rules()
    if not current:
        return 0
    cleared = 0
    with session_scope() as s:
        for job in _waiting(s):
            reason = check(job, current)
            if reason:
                in_feed = _feed_count([job])
                job.stage = "skipped"
                job.prefilter_notes = [reason, *[n for n in job.prefilter_notes or [] if not n.startswith(f"{SCOUT_NAME}:")]]
                cleared += in_feed
    return cleared


def restore() -> int:
    """After a lesson is forgotten, bring back the jobs nothing rules out any more. Returns how many."""
    current = rules()
    min_match, min_legit = _thresholds()
    back = 0
    with session_scope() as s:
        for job in s.scalars(select(Job).where(Job.stage == "skipped")):
            reason = check(job, current)
            if reason:
                job.prefilter_notes = [reason, *[n for n in job.prefilter_notes or [] if not n.startswith(f"{SCOUT_NAME}:")]]
                continue
            job.prefilter_notes = [n for n in job.prefilter_notes or [] if not n.startswith(f"{SCOUT_NAME}:")]
            if job.match_score is not None and job.legit_score is not None:
                job.stage = "match_low" if job.match_score < min_match else "legit_low" if job.legit_score < min_legit else "ready"
                back += job.stage == "ready"
            elif job.match_score is not None:
                job.stage = "queued_legit" if job.match_score >= min_match else "match_low"
            else:
                job.stage = "queued_match" if (job.prefilter_score or 0) >= MIN_PREFILTER else "filtered"
    from .scanner import scanner

    scanner.wake_worker()  # jobs back in the queue get their AI checks
    return back


def skipped_by_lesson() -> dict[int, int]:
    """How many screened-out jobs each lesson accounts for (shown next to the lesson)."""
    current = rules()
    counts = {lesson["id"]: 0 for lesson in current}
    with session_scope() as s:
        for job in s.scalars(select(Job).where(Job.stage == "skipped")):
            for lesson in current:
                if violation(job, lesson):
                    counts[lesson["id"]] += 1
                    break
    return counts


# ---------------------------------------------------------------- understanding what they said


class ScoutChange(BaseModel):
    kind: str = ""
    value: Any = None


class ScoutReply(BaseModel):
    reply: str = Field(default="", description="1-2 short sentences in Bramble's voice")
    changes: list[ScoutChange] = Field(default_factory=list)
    question: str = Field(default="", description="One short question when the request is unclear, else empty")


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    return re.sub(r"\s+", " ", str(value or "")).strip().strip("\"'“”").strip()[:120]


_GENERIC_TAIL = re.compile(r"\s+(programming\s+)?(language|languages|programming|experience|skills?|jobs?|roles?|positions?|work|stuff|development)$", re.I)


def _core(text: str) -> str:
    """'COBOL language' -> 'COBOL', 'sales jobs' -> 'sales': the thing itself, as a posting would name it."""
    while True:
        trimmed = _GENERIC_TAIL.sub("", text).strip()
        if trimmed == text or not trimmed:
            return text
        text = trimmed


def _number(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    m = re.search(r"(\d[\d,.]*)\s*(k)?", str(value or "").lower())
    if not m:
        return None
    number = float(m.group(1).replace(",", ""))
    return int(number * 1000 if m.group(2) else number)


def _list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,/]| and ", value)
    return [str(v).strip().lower() for v in value or [] if str(v).strip()]


def clean_changes(raw: list[Any], prefs: dict, path: dict | None, existing: list[dict]) -> list[dict]:
    """Keep only well-formed changes, one per thing, that would actually change something."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    have = {(lesson["kind"], str(lesson["value"]).lower()) for lesson in existing}

    def add(kind: str, value: Any) -> None:
        key = (kind, str(value).lower())
        if key in seen or key in have:
            return
        seen.add(key)
        out.append({"kind": kind, "value": value})

    for item in raw:
        change = item.model_dump() if isinstance(item, BaseModel) else dict(item) if isinstance(item, dict) else {}
        kind = str(change.get("kind") or "").strip().lower().replace("-", "_").replace(" ", "_")
        value = change.get("value")
        if kind not in ALL_KINDS:
            continue
        if kind in ("avoid_skill", "avoid_title", "avoid_company", "add_role", "remove_role", "add_location", "remove_location"):
            values = value if isinstance(value, (list, tuple)) else [value]
            for v in values:
                text = _text(v)
                if kind in ("avoid_skill", "avoid_title"):
                    text = _core(text)
                if len(text) < 1 or len(text) > 60:
                    continue
                if kind == "remove_role" and text.lower() not in {r.lower() for r in prefs.get("target_roles") or []}:
                    continue
                if kind == "add_role" and text.lower() in {r.lower() for r in prefs.get("target_roles") or []}:
                    continue
                if kind == "remove_location" and text.lower() not in {loc.lower() for loc in prefs.get("locations") or []}:
                    continue
                add(kind, text)
        elif kind == "note":
            text = _text(value)
            if 3 <= len(text) <= 120:
                add(kind, text)
        elif kind == "path_goal":
            text = _text(value)
            if 2 <= len(text) <= 120:
                add(kind, text)
        elif kind == "avoid_level":
            for v in value if isinstance(value, (list, tuple)) else [value]:
                level = _text(v).lower().removesuffix(" jobs").removesuffix(" roles").rstrip("s")
                level = {"internship": "intern", "entry level": "entry", "entry-level": "entry", "management": "manager",
                         "executive": "director", "principal": "lead", "staff": "lead", "sr": "senior", "jr": "junior"}.get(level, level)  # fmt: skip
                if level in LEVELS:
                    add(kind, level)
        elif kind == "max_years":
            years = _number(value)
            if years is not None and 0 <= years <= 30:
                add(kind, years)
        elif kind == "min_salary":
            amount = _number(value)
            if value in (None, "", 0, "null", "none"):
                if prefs.get("min_salary"):
                    add(kind, None)
            elif amount is not None:
                amount = amount * 1000 if amount < 1000 else amount  # "60" meant $60k
                if 10_000 <= amount <= 1_000_000 and amount != prefs.get("min_salary"):
                    add(kind, amount)
        elif kind == "work_modes":
            modes = [m.replace("on-site", "onsite").replace("on site", "onsite").replace("in office", "onsite").replace("in-office", "onsite") for m in _list(value)]
            modes = list(dict.fromkeys(m for m in modes if m in WORK_MODES))
            if modes and sorted(modes) != sorted(prefs.get("work_modes") or []):
                add(kind, modes)
        elif kind == "seniority":
            levels = list(dict.fromkeys(level for level in _list(value) if level in SENIORITY))
            if levels and sorted(levels) != sorted(prefs.get("seniority") or []):
                add(kind, levels)
        elif kind == "path_focus":
            focus = _text(value).lower()
            if path and focus in FOCUS_LABEL and focus != path.get("focus"):
                add(kind, focus)
    return out[:8]


def guess_changes(text: str, relevant_years: float | None) -> list[dict]:
    """Without an AI: the common requests, read with plain patterns."""
    t = text.lower()
    out: list[dict] = []
    m = re.search(r"(?:more than|over|above|max(?:imum)?(?: of)?|at most|no more than|up to|beyond)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", t)
    if m:
        out.append({"kind": "max_years", "value": int(m.group(1))})
    elif "experience" in t and re.search(r"too (much|many|senior|high)|overqualified|way more|too long", t):
        out.append({"kind": "max_years", "value": round((relevant_years or 2) + 2)})
    for m in re.finditer(r"\b(?:no|not|without|skip|avoid|hate|don'?t (?:want|know|like|do)|never)\s+(?:any\s+|more\s+)?([a-z][a-z0-9#+.]{0,15})(?:\s+(?:language|programming|jobs?|roles?|positions?|stuff))?", t):
        word = m.group(1)
        if word in {"senior", "lead", "manager", "director", "intern", "junior"}:
            out.append({"kind": "avoid_level", "value": word})
        elif word in {"sales", "retail", "call", "night", "commission"}:
            out.append({"kind": "avoid_title", "value": word.title()})
        elif word not in {"the", "a", "an", "more", "jobs", "job", "that", "this", "it", "those", "these", "want", "like", "too", "so", "very", "experience", "interested", "sure", "really", "longer", "one", "way"}:
            out.append({"kind": "avoid_skill", "value": word.upper() if len(word) <= 5 else word.title()})
    if re.search(r"\b(no|not|don'?t|never|without|skip|avoid|hate|unfamiliar|stop)\b", t):  # "...or cobol language. I don't want that"
        for m in re.finditer(r"\b([a-z][a-z0-9#+.]{0,15})\s+(?:language|programming|framework)s?\b", t):
            word = m.group(1)
            if word not in {"a", "the", "any", "another", "programming", "foreign", "body", "sign"}:
                out.append({"kind": "avoid_skill", "value": word.upper() if len(word) <= 5 else word.title()})
    m = re.search(r"(?:under|less than|below|at least|minimum(?: of)?|min)\s*\$?\s*(\d{2,3})\s*(k|,000)", t)
    if m:
        out.append({"kind": "min_salary", "value": int(m.group(1)) * 1000})
    if re.search(r"\b(only|just)\s+remote\b|\bremote only\b|\bfully remote\b", t):
        out.append({"kind": "work_modes", "value": ["remote"]})
    return out


def _profile_line(analysis: dict) -> str:
    sheet = analysis.get("sheet") or {}
    skills = ", ".join(s.get("name", "") for s in (sheet.get("skills") or [])[:15])
    years = sheet.get("relevant_years") or sheet.get("years_experience")
    return (f"{sheet.get('headline') or sheet.get('character_class') or ''}; about {years} years in their field "
            f"({sheet.get('years_experience', '?')} total); seniority {sheet.get('seniority', '?')}; skills: {skills}")  # fmt: skip


def _settings_line(prefs: dict) -> str:
    return "; ".join([
        f"searching for: {', '.join(prefs.get('target_roles') or []) or 'nothing set'}",
        f"work modes: {', '.join(prefs.get('work_modes') or []) or 'any'}",
        f"locations: {', '.join(prefs.get('locations') or []) or 'none'}",
        f"minimum pay: {('$' + format(prefs['min_salary'], ',')) if prefs.get('min_salary') else 'none'}",
        f"levels: {', '.join(prefs.get('seniority') or []) or 'any'}",
        f"title words to skip: {', '.join(prefs.get('excluded_keywords') or []) or 'none'}",
    ])  # fmt: skip


def _job_line(job: Job) -> str:
    brief = briefs.brief_for(job)
    years = required_years(job)
    tools = ", ".join((brief.get("tools") or [])[:6])
    return f"- {job.title} · {job.company} · asks {years if years is not None else '?'} yrs" + (f" · tools: {tools}" if tools else "")


def _context(job_id: int | None) -> dict:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        analysis = (profile.analysis if profile else None) or {}
        prefs = dict((profile.preferences if profile else None) or {})
        min_match, min_legit = _thresholds()
        feed = s.scalars(
            select(Job).where(Job.stage == "ready", Job.user_status.is_(None), Job.match_score >= min_match, Job.legit_score >= min_legit)
            .order_by(Job.seen, Job.match_score.desc()).limit(8)
        ).all()  # fmt: skip
        jobs = "\n".join(_job_line(j) for j in feed) or "(none waiting right now)"
        focus = ""
        if job_id:
            job = s.get(Job, job_id)
            if job is not None:
                brief = briefs.brief_for(job)
                focus = (f"THE JOB THEY'RE LOOKING AT: {job.title} at {job.company}; asks {required_years(job) or '?'} years; "
                         f"must have: {'; '.join((brief.get('must_have') or [])[:8])}; tools: {', '.join((brief.get('tools') or [])[:10])}")  # fmt: skip
    return {"analysis": analysis, "prefs": prefs, "jobs": jobs, "focus": focus}


def _history(limit: int = 6) -> str:
    with session_scope() as s:
        rows = list(s.scalars(select(ScoutMessage).order_by(ScoutMessage.id.desc()).limit(limit)))
    return "\n".join(f"{'Them' if r.who == 'you' else SCOUT_NAME}: {r.text}" for r in reversed(rows)) or "(this is the first message)"


async def interpret(provider: llm.LLMProvider | None, text: str, job_id: int | None) -> dict:
    """What Bramble says back, and the changes he proposes (cleaned and labelled, with how many jobs each clears)."""
    ctx = _context(job_id)
    prefs, analysis = ctx["prefs"], ctx["analysis"]
    path = analysis.get("path")
    existing = lessons()
    sheet = analysis.get("sheet") or {}
    if provider is None:
        changes = clean_changes(guess_changes(text, sheet.get("relevant_years") or sheet.get("years_experience")), prefs, path, existing)
        reply = ("Got it. Here's what I'll change:" if changes else
                 "I can only understand simple requests without an AI set up, like “no COBOL” or “nothing over 5 years”. "
                 "You can also add a rule by hand below.")  # fmt: skip
        return {"reply": reply, "question": "", "changes": _labelled(changes)}
    path_line = f"goal: {path.get('goal') or path.get('wish')}; focus: {path.get('focus', 'stay')}" if path else "none chosen"
    result = await provider.complete_json(
        prompts.system("scout_chat"),
        prompts.render("scout_chat", message=text.strip()[:1500], profile=_profile_line(analysis), settings=_settings_line(prefs),
                       lessons="; ".join(lesson["label"] for lesson in existing) or "nothing yet", path=path_line,
                       jobs=ctx["jobs"], focus_job=ctx["focus"], history=_history()),  # fmt: skip
        ScoutReply,
        max_tokens=900,
        quick=True,
    )
    changes = clean_changes(result.changes, prefs, path, existing)
    question = result.question.strip() if not changes else ""
    reply = result.reply.strip() or ("Got it. Here's what I'll change:" if changes else "Okay!")
    return {"reply": reply, "question": question, "changes": _labelled(changes)}


def _labelled(changes: list[dict]) -> list[dict]:
    return [{**c, "label": label(c["kind"], c["value"]), "impact": impact(c)} for c in changes]


# ---------------------------------------------------------------- the conversation

def _message_dict(row: ScoutMessage) -> dict:
    return {"id": row.id, "who": row.who, "text": row.text, "job_id": row.job_id, "proposal": row.proposal, "at": row.at}


def _say(who: str, text: str, job_id: int | None = None, proposal: dict | None = None) -> dict:
    with session_scope() as s:
        row = ScoutMessage(who=who, text=text, job_id=job_id, proposal=proposal)
        s.add(row)
        s.flush()
        return _message_dict(row)


def messages(limit: int = 60) -> list[dict]:
    with session_scope() as s:
        rows = list(s.scalars(select(ScoutMessage).order_by(ScoutMessage.id.desc()).limit(limit)))
    return [_message_dict(r) for r in reversed(rows)]


def state() -> dict:
    counts = skipped_by_lesson()
    with session_scope() as s:
        skipped = s.query(Job).filter(Job.stage == "skipped").count()
    return {
        "name": SCOUT_NAME,
        "ai": llm.get_provider("interactive") is not None,
        "messages": messages(),
        "lessons": [lesson | {"skipped": counts.get(lesson["id"], 0)} for lesson in lessons()],
        "skipped": skipped,
    }


async def chat(text: str, job_id: int | None = None) -> dict:
    """They said something; Bramble answers, maybe with changes to approve."""
    text = text.strip()
    _say("you", text, job_id)
    provider = llm.get_provider("interactive")
    try:
        async with priority.interactive():
            result = await interpret(provider, text, job_id)
    except Exception as exc:
        log.warning("Scout couldn't read that: %s", exc)
        result = {"reply": "Sorry, I lost the scent there (the AI didn't answer). Could you say it another way?", "question": "", "changes": []}
    words = result["reply"] if not result["question"] else f"{result['reply']} {result['question']}".strip()
    proposal = {"changes": result["changes"], "status": "proposed"} if result["changes"] else None
    _say("scout", words, job_id, proposal)
    bus.publish("scout", {})
    return state()


_path_tasks: set[asyncio.Task] = set()


async def decide(message_id: int, apply_it: bool, keep: list[int] | None = None) -> dict:
    """Yes (all, or only the changes they kept ticked) or no to a proposal."""
    with session_scope() as s:
        row = s.get(ScoutMessage, message_id)
        if row is None or not row.proposal or row.proposal.get("status") != "proposed":
            raise LookupError("That suggestion isn't waiting for an answer any more.")
        proposal = dict(row.proposal)
        said = s.scalars(select(ScoutMessage.text).where(ScoutMessage.who == "you", ScoutMessage.id < message_id).order_by(ScoutMessage.id.desc()).limit(1)).first()
    if not apply_it:
        proposal["status"] = "declined"
        _update_proposal(message_id, proposal)
        _say("scout", "No problem, nothing changed. Tell me what I got wrong and I'll try again.")
        bus.publish("scout", {})
        return state()
    chosen = [c for i, c in enumerate(proposal["changes"]) if keep is None or i in keep]
    result = apply_changes(chosen, said)
    proposal["status"] = "applied"
    proposal["kept"] = [i for i in range(len(proposal["changes"])) if keep is None or i in keep]
    proposal["result"] = result
    _update_proposal(message_id, proposal)
    _say("scout", _done_line(result))
    bus.publish("scout", {})
    return state()


def _update_proposal(message_id: int, proposal: dict) -> None:
    with session_scope() as s:
        row = s.get(ScoutMessage, message_id)
        if row is not None:
            row.proposal = proposal


def apply_changes(changes: list[dict], said: str | None = None) -> dict:
    """Make the changes: remember lessons, edit preferences, adjust the path. Then clear what no longer fits."""
    pref_changes = [c for c in changes if c["kind"] in PREF_KINDS]
    added = 0
    with session_scope() as s:
        have = {(r.kind, str(r.value).lower()) for r in s.scalars(select(ScoutLesson))}
        for c in changes:
            if c["kind"] in LESSON_KINDS and (c["kind"], str(c["value"]).lower()) not in have:
                s.add(ScoutLesson(kind=c["kind"], value=c["value"], said=(said or "")[:500] or None))
                added += 1
    search_changed = False
    if pref_changes:
        search_changed = _apply_prefs(pref_changes)
    planned = None
    for c in changes:
        if c["kind"] == "path_focus" and paths.set_focus(c["value"]) is not None:
            search_changed = True
        elif c["kind"] == "path_goal":
            planned = c["value"]
            _start_path(c["value"])
    cleared = rescreen()
    if search_changed:
        from .scanner import scanner

        scanner.request_scan()
    if added:
        from . import game

        game.award("scout_taught")
    return {"cleared": cleared, "lessons": added, "search_changed": search_changed, "path_goal": planned}


def _apply_prefs(changes: list[dict]) -> bool:
    from . import profile as profiles

    with session_scope() as s:
        row = s.get(Profile, 1)
        prefs = dict((row.preferences if row else None) or {})
    if not prefs:
        prefs = profiles.default_preferences().model_dump()
    search = False
    for c in changes:
        kind, value = c["kind"], c["value"]
        if kind == "min_salary":
            prefs["min_salary"] = value
        elif kind == "work_modes":
            prefs["work_modes"], search = list(value), True
        elif kind == "seniority":
            prefs["seniority"] = list(value)
        elif kind == "add_role":
            prefs["target_roles"], search = [*(prefs.get("target_roles") or []), value], True
        elif kind == "remove_role":
            prefs["target_roles"] = [r for r in prefs.get("target_roles") or [] if r.lower() != str(value).lower()]
            search = True
        elif kind == "add_location":
            prefs["locations"], search = [*(prefs.get("locations") or []), value], True
        elif kind == "remove_location":
            prefs["locations"] = [loc for loc in prefs.get("locations") or [] if loc.lower() != str(value).lower()]
            search = True
    if not prefs.get("target_roles"):
        prefs["target_roles"] = (profiles.default_preferences().target_roles or [])[:3]
    profiles.save_preferences(Preferences.model_validate(prefs))
    bus.publish("profile", {})
    return search


def _start_path(goal: str) -> None:
    provider = llm.get_provider("interactive")
    if provider is None:
        return
    focus = (paths.get() or {}).get("focus") or "blend"
    focus = "blend" if focus == "stay" else focus

    async def run() -> None:
        try:
            async with priority.interactive():
                plan = await paths.plan(provider, goal, focus)  # type: ignore[arg-type]
            _say("scout", f"Mumblewick finished mapping your path toward {plan.get('goal') or goal}. It's under Profile → Your path, "
                          "and I'm already sniffing out jobs that lead there.")  # fmt: skip
            from .scanner import scanner

            scanner.request_scan()
            bus.publish("profile", {})
        except Exception as exc:
            log.warning("Path planning from the scout failed: %s", exc)
            _say("scout", f"Mumblewick couldn't map that path just now ({exc}). You can try again under Profile → Your path.")
        bus.publish("scout", {})

    task = asyncio.get_running_loop().create_task(run())
    _path_tasks.add(task)
    task.add_done_callback(_path_tasks.discard)


def _done_line(result: dict) -> str:
    parts = []
    n = result["cleared"]
    if n:
        parts.append(f"Done! I cleared {n} job{'s' if n != 1 else ''} out of New jobs, and I'll leave that kind where I find it from now on.")
    elif result["lessons"]:
        parts.append("Done! I'll remember that on every search.")
    else:
        parts.append("Done!")
    if result["search_changed"]:
        parts.append("I'm heading out with the new trail right away.")
    if result["path_goal"]:
        parts.append("Mumblewick is mapping your new path now. It takes a few minutes; I'll tell you when it's ready.")
    if n:
        parts.append("You can see what I cleared under Matches → Screened out.")
    return " ".join(parts)


def add_lesson(kind: str, value: Any) -> dict:
    """A rule added by hand (no AI needed)."""
    cleaned = clean_changes([{"kind": kind, "value": value}], {}, None, lessons())
    if not cleaned or cleaned[0]["kind"] not in LESSON_KINDS:
        raise ValueError("That rule doesn't make sense. Try a skill, a word in the title, a company or a number of years.")
    result = apply_changes(cleaned)
    change = cleaned[0]
    _say("scout", f"Got it: {label(change['kind'], change['value']).lower()}." + (f" I cleared {result['cleared']} job{'s' if result['cleared'] != 1 else ''} out of New jobs." if result["cleared"] else ""))
    bus.publish("scout", {})
    return state()


def forget(lesson_id: int) -> dict:
    with session_scope() as s:
        row = s.get(ScoutLesson, lesson_id)
        if row is None:
            raise LookupError("I don't remember that one.")
        what = label(row.kind, row.value)
        s.delete(row)
    back = restore()
    _say("scout", f"Okay, I forgot “{what}”." + (f" {back} job{'s are' if back != 1 else ' is'} back in New jobs." if back else ""))
    bus.publish("scout", {})
    return state()


def clear_chat() -> dict:
    with session_scope() as s:
        s.query(ScoutMessage).delete()
    bus.publish("scout", {})
    return state()
