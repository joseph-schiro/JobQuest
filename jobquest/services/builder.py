"""The resume builder: Mossworth the frog asks easy questions and writes the resume as you talk.

For people with no resume, or an old one. The conversation is a short script run here, so the typed chat
and the voice call share it: contact details, the kind of work you want, then each job (title and place,
dates, what you did, one follow-up question to draw out a detail), school and certificates, skills, and a
summary. With an old resume, Mossworth reads it first and asks what's changed.

The AI only writes from your own words. Checks back that up:
  - a bullet with a number you never said, or a tool or product you never named, is held back (shown, off)
  - skills come from your words; ones the AI only guessed are offered, not ticked
  - titles, employers and dates are yours, copied from what you said
The result is a clean Word file. "Use as my resume" makes it your JobQuest resume, so the Forge can tailor
it in place for each job.
"""

from __future__ import annotations

import io
import logging
import re
from datetime import date, datetime
from typing import Any

import docx
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import llm, prompts, settings
from ..db import Base, session_scope
from ..models import Profile, utcnow
from ..schemas import StrList, Text
from . import brief as briefs
from . import forge_docx, timeline
from .letters import number_issues
from .resume import extract_contact

log = logging.getLogger(__name__)

FROG_NAME = "Mossworth"
MAX_JOBS = 6
MUTED = RGBColor(0x55, 0x5D, 0x68)
HEADING_COLOR = RGBColor(0x1F, 0x5C, 0x52)


class ResumeDraft(Base):
    __tablename__ = "resume_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), default="new")  # new | update
    status: Mapped[str] = mapped_column(String(8), default="active")  # active | used
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    step: Mapped[dict] = mapped_column(JSON, default=dict)  # {"name": ..., "job": i, ...}
    chat: Mapped[list] = mapped_column(JSON, default=list)  # [{who: frog | you, text}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


def blank() -> dict:
    return {
        "contact": {"name": "", "email": "", "phone": "", "location": "", "links": []},
        "target": "",
        "headline": "",
        "summary": "",
        "jobs": [],  # {title, company, location, start, end, notes, bullets: [{text, on, flag}], asked}
        "education": [],  # {school, degree, year}
        "certifications": [],
        "skills": [],
        "skill_ideas": [],  # suggested by the AI but not in their words: offered, never ticked for them
    }


# ---------------------------------------------------------------- what the AI returns


class JobBasics(BaseModel):
    title: Text = Field(default="", description="Their job title, in their words (capitalized)")
    company: Text = Field(default="", description="The employer, in their words, or empty")
    location: Text = Field(default="", description="City and state if they said it, else empty")
    start: Text = Field(default="", description="When they started, e.g. 'Mar 2021' or '2021', or empty")
    end: Text = Field(default="", description="When they finished, e.g. 'Jun 2023', 'Present', or empty")


class Bullets(BaseModel):
    bullets: StrList = Field(default_factory=list, description="3-5 resume bullets built only from what they said")
    follow_up: Text = Field(default="", description="One short question that would draw out a specific detail, or empty")


class School(BaseModel):
    school: Text = ""
    degree: Text = Field(default="", description="Degree, diploma, program or course, in their words")
    year: Text = Field(default="", description="Year finished (or 'Expected 2027'), or empty")


class Schooling(BaseModel):
    education: list[School] = Field(default_factory=list)
    certifications: StrList = Field(default_factory=list, description="Licenses and certificates, in their words")


class SkillList(BaseModel):
    skills: StrList = Field(default_factory=list, description="6-14 concrete skills shown by their words, 1-4 words each")


class Summary(BaseModel):
    headline: Text = Field(default="", description="A short professional headline, under 10 words")
    summary: Text = Field(default="", description="2-3 sentences, under 60 words, only from the facts given")


class ImportedJob(BaseModel):
    title: Text = ""
    company: Text = ""
    location: Text = ""
    start: Text = ""
    end: Text = ""
    bullets: StrList = Field(default_factory=list, description="The role's bullet points, copied exactly")


class Imported(BaseModel):
    headline: Text = ""
    summary: Text = Field(default="", description="The summary or profile paragraph, copied exactly, or empty")
    jobs: list[ImportedJob] = Field(default_factory=list, description="Every job, most recent first, copied exactly")
    education: list[School] = Field(default_factory=list)
    certifications: StrList = Field(default_factory=list)
    skills: StrList = Field(default_factory=list, description="The skills listed, copied exactly")


# ---------------------------------------------------------------- honesty checks

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                 "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
                 "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                 "eighty": 80, "ninety": 90, "dozen": 12, "a hundred": 100, "hundred": 100, "a thousand": 1000, "thousand": 1000}  # fmt: skip
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_UNITS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def spoken_numbers(text: str) -> str:
    """'about twenty-five people, a dozen stores' -> '25 12': numbers said in words, as digits, so a bullet
    that writes them as figures isn't flagged."""
    out: list[str] = []
    lowered = text.lower()
    for tens in _TENS:
        for unit in _UNITS:
            if re.search(rf"\b{tens}[- ]{unit}\b", lowered):
                out.append(str(_NUMBER_WORDS[tens] + _NUMBER_WORDS[unit]))
    for m in re.finditer(r"\b(\w+)[- ]hundred\b", lowered):
        if m.group(1) in _NUMBER_WORDS:
            out.append(str(_NUMBER_WORDS[m.group(1)] * 100))
    for word, value in _NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", lowered):
            out.append(str(value))
    return " ".join(out)


_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9&+#]{1,6}\b")
_CAMEL = re.compile(r"\b[A-Za-z]*[a-z][A-Z][A-Za-z]*\b")
_ORDINARY_CAPS = {"I", "A", "OK", "US", "USA", "AM", "PM", "TV", "ID", "IT"}


def invented_terms(line: str, source: str) -> list[str]:
    """Named tools, products or acronyms in a line that never appear in what they said."""
    lowered = source.lower()
    found = [name for name, pattern in briefs._TOOL_RES if pattern.search(line)]
    found += [m.group(0) for m in _ACRONYM.finditer(line) if m.group(0) not in _ORDINARY_CAPS]
    found += [m.group(0) for m in _CAMEL.finditer(line)]
    out = []
    for term in dict.fromkeys(found):
        if term.lower() not in lowered and re.sub(r"[^a-z0-9]", "", term.lower()) not in re.sub(r"[^a-z0-9]", "", lowered):
            out.append(term)
    return out


_MONEY = re.compile(r"\$\s?\d[\d,.]*\s?(?:[kmb]\b|million\b|billion\b|thousand\b)?|\b\d[\d,.]*\s?(?:million|billion)\b", re.I)


def check_line(line: str, source: str) -> str:
    """Why a written line can't go on the resume as is ('' when it's fine)."""
    words = f"{source}\n{spoken_numbers(source)}"
    issues = number_issues(line, words)
    if issues:
        bad = issues[0].reason.split('"')[1] if '"' in issues[0].reason else "a number"
        return f"Has a number you didn't mention ({bad})"
    for m in _MONEY.finditer(line):  # "$1M": the figure check lets a lone 1 through, money never
        digits = re.sub(r"[^\d.]", "", m.group(0)).strip(".")
        if digits and not re.search(rf"(?<![\d.]){re.escape(digits)}(?!\d)", words):
            return f"Has a number you didn't mention ({m.group(0).strip()})"
    terms = invented_terms(line, source)
    if terms:
        return f"Mentions {', '.join(terms[:2])}, which you didn't say"
    return ""


def _bullets(lines: list[str], source: str) -> list[dict]:
    out = []
    for text in lines:
        text = re.sub(r"^\s*[-•*·]\s*", "", str(text)).strip().rstrip(";")
        if not text:
            continue
        flag = check_line(text, source)
        out.append({"text": text, "on": not flag, "flag": flag})
    return out[:6]


# ---------------------------------------------------------------- dates

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_NOW_RE = re.compile(r"\b(still|currently|present|now|today|ongoing|current)\b", re.I)


def _fmt_point(text: str) -> str:
    t = text.strip()
    if re.fullmatch(timeline._NOW, t, re.I):
        return "Present"
    point = timeline._parse_point(t, False, date.today())
    if point is None:
        return t
    if re.fullmatch(r"(19|20)\d{2}", t):
        return t
    return f"{_MONTHS[point.month - 1]} {point.year}"


def parse_dates(text: str) -> tuple[str, str] | None:
    """('Mar 2021', 'Present') from 'march 2021 to now', 'since 2019', '2018-2020', '3/2020 - 6/2022'."""
    t = text.strip()
    m = timeline.RANGE_RE.search(t)
    if m:
        return _fmt_point(m.group(1)), _fmt_point(m.group(2))
    points = re.findall(timeline._POINT, t, re.I)
    if len(points) >= 2:
        return _fmt_point(points[0]), _fmt_point(points[1])
    if len(points) == 1:
        if _NOW_RE.search(t) or re.search(r"\b(since|from|started)\b", t, re.I):
            return _fmt_point(points[0]), "Present"
        return _fmt_point(points[0]), _fmt_point(points[0])
    return None


def years_of(jobs: list[dict]) -> float | None:
    """Years worked across these jobs, measured in code (overlaps once)."""
    text = "Experience\n" + "\n".join(f"{j.get('title', '')}\t{j.get('start', '')} - {j.get('end', '')}" for j in jobs if j.get("start"))
    _, total = timeline.describe(text)
    return total


# ---------------------------------------------------------------- the script

STEPS: dict[str, dict] = {
    "contact": {"kind": "contact"},
    "target": {"kind": "text", "placeholder": "e.g. office work, something with computers, warehouse jobs", "skip": "Not sure yet"},
    "job_title": {"kind": "text", "placeholder": "e.g. Cashier at Target in Denver"},
    "job_dates": {"kind": "text", "placeholder": "e.g. March 2021 to June 2023", "choices": ["I still work here"]},
    "job_duties": {"kind": "text", "placeholder": "Describe a normal day there, in your own words…", "long": True},
    "job_more": {"kind": "text", "placeholder": "Your answer…", "skip": "Skip this one"},
    "job_review": {"kind": "choices", "choices": ["Looks good", "Add more about this job"]},
    "job_next": {"kind": "choices", "choices": ["Yes, another job", "No, that’s all"]},
    "still_there": {"kind": "choices", "choices": ["Yes, still there", "No, I left"]},
    "left_when": {"kind": "text", "placeholder": "e.g. May 2025"},
    "new_job": {"kind": "choices", "choices": ["Yes", "No new jobs"]},
    "freshen": {"kind": "choices", "choices": ["Yes, tidy them up", "No, keep them as they are"]},
    "education": {"kind": "text", "placeholder": "e.g. High school diploma, Lincoln High, 2015", "skip": "Nothing to add"},
    "skills": {"kind": "skills"},
    "summary": {"kind": "summary", "placeholder": "Anything to change? e.g. mention that I speak Spanish"},
    "done": {"kind": "done"},
}


def _first(data: dict) -> str:
    return (data["contact"].get("name") or "").split(" ")[0]


def _job_name(job: dict) -> str:
    return " at ".join(x for x in (job.get("title"), job.get("company")) if x) or "that job"


def ask(draft: dict) -> str:
    """What Mossworth asks at the current step."""
    step, data = draft["step"], draft["data"]
    name = step["name"]
    job = data["jobs"][step["job"]] if "job" in step and step["job"] < len(data["jobs"]) else {}
    if name == "contact":
        return "First, the basics: the name for the top of your resume, and how an employer can reach you. City and state is plenty for where you live."
    if name == "target":
        return "What kind of work are you hoping to find next? Rough is fine."
    if name == "job_title":
        if draft.get("mode") == "update":
            return "Tell me about the new job: what's your job title, and where is it?"
        if not data["jobs"]:
            return "Let's start with your most recent job, or the one you have now. What was your job title, and where was it?"
        return "What was the job before that? The title and where it was."
    if name == "job_dates":
        return f"When did you start at {job.get('company') or 'that job'}, and when did you finish? Month and year is perfect, or just the year."
    if name == "job_duties":
        return "What did you do there, day to day? Just talk it through the way you'd tell a friend. I'll do the tidying."
    if name == "job_more":
        return step.get("question") or "Anything else about that job you're proud of? Numbers help if you remember any."
    if name == "job_review":
        return f"Here's how I wrote up {_job_name(job)}. Click any line in the resume to change it, or switch off one you don't like."
    if name == "job_next":
        return "Did you have another job before that? Even part-time or short ones count."
    if name == "still_there":
        return f"Your resume says you work at {job.get('company') or 'your last job'}. Are you still there?"
    if name == "left_when":
        return "When did you leave?"
    if name == "new_job":
        last = data["jobs"][0] if data["jobs"] else {}
        return f"Have you had a new job since {last.get('company') or 'then'}?"
    if name == "freshen":
        return "Want me to tidy up the bullet points under your jobs? I'll only reword what's already there, never add to it."
    if name == "education":
        if data["education"] or data["certifications"]:
            return "Any new school, courses, licenses or certificates since this was written?"
        return "Any school or training? Diplomas, degrees, trade school, courses, licenses and certificates all count. What, where, and the year if you remember."
    if name == "skills":
        return "These are the skills I heard. Untick any that aren't right, and add others you're good at, like software, equipment or languages."
    if name == "summary":
        if not data.get("summary"):
            return "Last thing: would you like a short summary at the top? Type a sentence or two about yourself, or skip it."
        return "Last thing: a short summary for the top. How does this sound? Tell me if you'd like anything changed."
    return "All done! Your resume is ready. Download it, or use it as your resume in JobQuest so I can tell Bramble what to look for."


def to_dict(row: ResumeDraft | None) -> dict | None:
    if row is None:
        return None
    out = {"id": row.id, "mode": row.mode, "status": row.status, "data": row.data, "step": row.step, "chat": row.chat, "updated_at": row.updated_at}
    out["input"] = STEPS.get(row.step.get("name", "done"), STEPS["done"]) | ({"choices": ["I haven’t had a job yet"]} if row.step.get("name") == "job_title" and not row.data.get("jobs") and row.mode == "new" else {})
    out["years"] = years_of(row.data.get("jobs") or [])
    return out


def current() -> dict | None:
    with session_scope() as s:
        return to_dict(s.scalars(select(ResumeDraft).where(ResumeDraft.status == "active").order_by(ResumeDraft.id.desc()).limit(1)).first())


def _save(draft: dict) -> dict:
    with session_scope() as s:
        row = s.get(ResumeDraft, draft["id"])
        assert row is not None
        row.data, row.step, row.chat = dict(draft["data"]), dict(draft["step"]), list(draft["chat"])
        row.status = draft.get("status", row.status)
        s.flush()
        return to_dict(row)  # type: ignore[return-value]


def _known_contact() -> dict:
    """Whatever JobQuest already knows: saved letter details, the Squire's facts, the old resume."""
    from .profile import contact_info

    with session_scope() as s:
        profile = s.get(Profile, 1)
        contact = dict(contact_info(profile)) if profile else {}
        text = (profile.resume_text or "") if profile else ""
    facts = settings.get("applicant") or {}
    found = extract_contact(text)
    name = contact.get("name") or " ".join(str(facts.get(k) or "").strip() for k in ("first_name", "last_name")).strip() or found["name"]
    return {
        "name": name,
        "email": contact.get("email") or str(facts.get("email") or "") or found["email"],
        "phone": contact.get("phone") or str(facts.get("phone") or "") or found["phone"],
        "location": contact.get("location") or str(facts.get("city") or ""),
        "links": contact.get("links") or found["links"],
    }


async def start(provider: llm.LLMProvider | None, mode: str) -> dict:
    """A fresh draft. 'update' reads their current resume first."""
    data = blank()
    data["contact"] = _known_contact()
    chat: list[dict] = []
    if mode == "update":
        with session_scope() as s:
            profile = s.get(Profile, 1)
            text = (profile.resume_text or "") if profile else ""
        if not text:
            mode = "new"
        else:
            data = await import_resume(provider, text, data)
    with session_scope() as s:
        for row in s.scalars(select(ResumeDraft).where(ResumeDraft.status == "active")):
            row.status = "dropped"
        row = ResumeDraft(mode=mode, data=data, step={"name": "contact"}, chat=chat)
        s.add(row)
        s.flush()
        draft = to_dict(row)
    assert draft is not None
    hello = (f"Hello{', ' + _first(data) if _first(data) else ''}! I'm {FROG_NAME}. I've read your resume, and I'll ask what's changed. "
             "You talk, I write." if mode == "update" else  # fmt: skip
             f"Hello! I'm {FROG_NAME}. I'll ask you a few easy questions and write your resume as we go. You talk, I write. "
             "There are no wrong answers, and you can change anything later.")  # fmt: skip
    draft["chat"] = [{"who": "frog", "text": hello}, {"who": "frog", "text": ask(draft)}]
    return _save(draft)


def _go(draft: dict, name: str, said: list[str], **extra: Any) -> None:
    draft["step"] = {"name": name, **extra}
    said.append(ask(draft))


async def reply(provider: llm.LLMProvider | None, draft: dict, payload: dict) -> dict:
    """They answered the current question (text, a choice, the contact form or the skills list)."""
    step = draft["step"]
    name = step["name"]
    data = draft["data"]
    text = str(payload.get("text") or "").strip()
    choice = str(payload.get("choice") or "").strip()
    said: list[str] = []
    if text:
        draft["chat"].append({"who": "you", "text": text})
    elif choice:
        draft["chat"].append({"who": "you", "text": choice})

    job_i = step.get("job", 0)
    job = data["jobs"][job_i] if job_i < len(data["jobs"]) else None

    if name == "contact":
        contact = payload.get("contact") or {}
        for key in ("name", "email", "phone", "location"):
            if isinstance(contact.get(key), str):
                data["contact"][key] = contact[key].strip()[:200]
        if isinstance(contact.get("links"), list):
            data["contact"]["links"] = [str(x).strip()[:200] for x in contact["links"] if str(x).strip()][:3]
        if not data["contact"]["name"]:
            said.append("I'll need a name for the top of the page. Just your first and last name is perfect.")
            return _finish(draft, said)
        draft["chat"].append({"who": "you", "text": " · ".join(x for x in (data["contact"]["name"], data["contact"]["email"], data["contact"]["phone"], data["contact"]["location"]) if x)})
        said.append(f"Lovely to meet you, {_first(data)}.")
        _go(draft, "target", said)

    elif name == "target":
        data["target"] = "" if choice else text[:200]
        said.append("Noted. I'll keep that in mind as I write." if data["target"] else "That's fine. We'll figure it out together.")
        if draft["mode"] == "update" and data["jobs"]:
            latest = data["jobs"][0]
            if (latest.get("end") or "").lower() == "present":
                _go(draft, "still_there", said, job=0)
            else:
                _go(draft, "new_job", said)
        else:
            _go(draft, "job_title", said, job=len(data["jobs"]))

    elif name == "job_title":
        if choice:  # "I haven't had a job yet"
            said.append("That's perfectly all right. Everyone starts somewhere, and school, volunteering and skills count for a lot.")
            _go(draft, "education", said)
            return _finish(draft, said)
        basics = await parse_job(provider, text)
        if not basics.title:
            said.append("Sorry, I didn't catch the job title. What did they call your role?")
            return _finish(draft, said)
        new = {"title": tidy_case(basics.title), "company": tidy_case(basics.company), "location": basics.location, "start": "", "end": "", "notes": "",
               "bullets": [], "asked": False}  # fmt: skip
        dates = parse_dates(text) or ((basics.start, basics.end or "") if basics.start else None)
        if dates:
            new["start"], new["end"] = _fmt_point(dates[0]), _fmt_point(dates[1]) if dates[1] else ""
        insert_at = 0 if draft["mode"] == "update" else len(data["jobs"])
        data["jobs"].insert(insert_at, new)
        said.append(f"{_job_name(new)}. Got it.")
        if new["start"] and new["end"]:
            _go(draft, "job_duties", said, job=insert_at)
        else:
            _go(draft, "job_dates", said, job=insert_at)

    elif name == "job_dates" and job is not None:
        if choice:  # still works here
            found = parse_dates(text) if text else None
            job["end"] = "Present"
            if found:
                job["start"] = found[0]
            if not job["start"]:
                said.append("Lovely. And when did you start there? Month and year, or just the year.")
                draft["step"] = {"name": "job_dates", "job": job_i, "still": True}
                return _finish(draft, said)
        else:
            found = parse_dates(text)
            if not found:
                said.append("Hmm, I couldn't read those dates. Something like “March 2021 to June 2023” or “2019 to now” works.")
                return _finish(draft, said)
            job["start"], job["end"] = found
            if step.get("still") and job["end"] == job["start"]:
                job["end"] = "Present"
        said.append("Thank you.")
        _go(draft, "job_duties", said, job=job_i)

    elif name == "job_duties" and job is not None:
        if len(text.split()) < 3:
            said.append("Tell me a little more, even a sentence or two. What would a normal day look like?")
            return _finish(draft, said)
        job["notes"] = text[:4000]
        written = await write_bullets(provider, job, data["target"])
        job["bullets"] = _bullets(written.bullets, job["notes"])
        question = written.follow_up.strip()
        if question and not job.get("asked"):
            job["asked"] = True
            said.append("That's good material. I've started writing it up.")
            _go(draft, "job_more", said, job=job_i, question=question)
        else:
            _go(draft, "job_review", said, job=job_i)

    elif name == "job_more" and job is not None:
        if text:
            job["notes"] = f"{job['notes']}\n{text}"[:5000]
            job["followup"] = {"q": step.get("question") or "", "a": text[:1000]}
            written = await write_bullets(provider, job, data["target"])
            job["bullets"] = _bullets(written.bullets, job["notes"])
            said.append("Perfect, that helps.")
        _go(draft, "job_review", said, job=job_i)

    elif name == "job_review" and job is not None:
        if choice.startswith("Add"):
            _go(draft, "job_more", said, job=job_i, question="What else should I add about this job? Anything you did, fixed, learned or were trusted with.")
        else:
            said.append("Splendid.")
            if draft["mode"] == "update":
                _after_jobs(draft, said)
            elif len(data["jobs"]) >= MAX_JOBS:
                said.append("That's plenty for one page. The last ten years or so is what employers read.")
                _go(draft, "education", said)
            else:
                _go(draft, "job_next", said)

    elif name == "job_next":
        if choice.startswith("Yes") or (text and re.match(r"(?i)y(es|eah|ep)\b", text)):
            _go(draft, "job_title", said, job=len(data["jobs"]))
        else:
            _go(draft, "education", said)

    elif name == "still_there" and job is not None:
        if choice.startswith("Yes") or re.match(r"(?i)y(es|eah|ep)\b", text):
            said.append("Good to know.")
            _after_jobs(draft, said)
        else:
            _go(draft, "left_when", said, job=0)

    elif name == "left_when" and job is not None:
        found = parse_dates(text)
        if not found:
            said.append("Something like “May 2025” is perfect.")
            return _finish(draft, said)
        job["end"] = found[1] or found[0]
        said.append("Thank you.")
        _go(draft, "new_job", said)

    elif name == "new_job":
        if choice == "Yes" or re.match(r"(?i)y(es|eah|ep)\b", text):
            _go(draft, "job_title", said, job=0)
        else:
            _go(draft, "freshen", said)

    elif name == "freshen":
        if choice.startswith("Yes"):
            said.append("Tidying now. I'll only reword what's there.")
            for item in data["jobs"]:
                if item.get("notes") or not item.get("bullets"):
                    continue  # new jobs are already written up
                source = "\n".join(b["text"] for b in item["bullets"])
                item["notes"] = source
                written = await write_bullets(provider, item, data["target"], tidy=True)
                if written.bullets:
                    item["bullets"] = _bullets(written.bullets, source)
        else:
            said.append("Right you are. I'll leave them be.")
        _go(draft, "education", said)

    elif name == "education":
        if text:
            school = await parse_education(provider, text)
            for e in school.education:
                if e.school or e.degree:
                    data["education"].append({"school": tidy_case(e.school), "degree": tidy_case(e.degree), "year": e.year.strip()})
            data["certifications"] = list(dict.fromkeys([*data["certifications"], *[tidy_case(c) for c in school.certifications if c.strip()]]))
            said.append("Wonderful, I've added that.")
        _after_education(draft, said)
        await _offer_skills(provider, draft)

    elif name == "skills":
        chosen = payload.get("skills")
        if isinstance(chosen, list):
            data["skills"] = list(dict.fromkeys(str(s).strip()[:60] for s in chosen if str(s).strip()))[:24]
        said.append("Very good.")
        await _write_summary(provider, draft, "")
        _go(draft, "summary", said)

    elif name == "summary":
        if text and not choice:
            if provider is None:
                data["summary"] = text[:600]  # their own words: no AI to rewrite them
                said.append("Thank you. How's that look?")
            else:
                await _write_summary(provider, draft, text)
                said.append("How about this?")
            draft["step"] = {"name": "summary"}
        else:
            said.append("Then we're finished! That's a proper resume.")
            _go(draft, "done", said)

    return _finish(draft, said)


def _after_jobs(draft: dict, said: list[str]) -> None:
    _go(draft, "freshen" if any(not j.get("notes") for j in draft["data"]["jobs"]) else "education", said)


def _after_education(draft: dict, said: list[str]) -> None:
    _go(draft, "skills", said)


def _finish(draft: dict, said: list[str]) -> dict:
    draft["chat"].extend({"who": "frog", "text": line} for line in said if line)
    draft["chat"] = draft["chat"][-80:]
    return _save(draft)


def _said(data: dict) -> str:
    """What they told Mossworth (or wrote on their old resume) and nothing the AI wrote: what skills are checked against."""
    parts = [data.get("target", "")]
    for job in data["jobs"]:
        parts += [job.get("title", ""), job.get("company", ""), job.get("location", "")]
        parts += [job["notes"]] if job.get("notes") else [b["text"] for b in job.get("bullets", [])]
    parts += [f"{e.get('degree', '')} {e.get('school', '')}" for e in data["education"]]
    parts += data["certifications"] + data["skills"]
    return "\n".join(p for p in parts if p)


def _words(data: dict) -> str:
    """The facts a summary may use: what they said, plus the bullets already checked against it."""
    return "\n".join([_said(data), *[b["text"] for j in data["jobs"] for b in j.get("bullets", []) if b.get("on")]])


_SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}


def tidy_case(text: str) -> str:
    """'high school diploma' -> 'High School Diploma'. Words that already have capitals ('BS', 'iPhone') stay as typed."""
    out = []
    for i, word in enumerate(text.strip().split()):
        if word != word.lower() or not word[:1].isalpha() or (i and word in _SMALL_WORDS):
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def _years_label(years: float | None) -> str:
    if years is None:
        return "unknown"
    return f"about {round(years)}" if years >= 2 else f"{years:g}"


_SUFFIXES = ("ings", "ing", "ers", "er", "ed", "es", "ments", "ment", "ions", "ion", "s", "ly")
_SKILL_FILLER = {"and", "the", "with", "for", "skills", "skill", "experience", "basic", "strong", "general"}


def _root(word: str) -> str:
    for suffix in _SUFFIXES:
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def skill_shown(skill: str, words: str) -> bool:
    """Do their words show this skill? 'Cash handling' is shown by 'handled cash'; 'Customer service' is not shown by 'ran the register'."""
    lowered = words.lower()
    if forge_docx.skill_in(skill, lowered, re.sub(r"[^a-z0-9+#]", "", lowered)):
        return True
    roots = {_root(w) for w in re.findall(r"[a-z0-9+#]+", lowered)}
    need = [_root(w) for w in re.findall(r"[a-z0-9+#]+", skill.lower()) if w not in _SKILL_FILLER and len(w) > 2]
    return bool(need) and all(n in roots or any(len(r) >= 4 and len(n) >= 4 and (r.startswith(n) or n.startswith(r)) for r in roots) for n in need)


async def _offer_skills(provider: llm.LLMProvider | None, draft: dict) -> None:
    data = draft["data"]
    words = _said({**data, "skills": []})
    certs = {c.lower() for c in data["certifications"]}
    found = [s for s in (await find_skills(provider, words) if provider else []) if s.lower() not in certs]
    literal = [s for s in found if skill_shown(s, words)]
    ideas = [s for s in found if s not in literal]
    data["skills"] = list(dict.fromkeys([*data["skills"], *literal]))[:24]
    data["skill_ideas"] = [s for s in ideas if s not in data["skills"]][:10]


async def _write_summary(provider: llm.LLMProvider | None, draft: dict, wish: str) -> None:
    data = draft["data"]
    if provider is None:
        return
    years = years_of(data["jobs"])
    facts = "\n".join([
        f"Wants next: {data.get('target') or 'not sure yet'}",
        f"Years worked (measured): {_years_label(years)}",
        "Jobs: " + "; ".join(f"{j.get('title')} at {j.get('company')} ({j.get('start')} to {j.get('end')})" for j in data["jobs"]) if data["jobs"] else "Jobs: none yet",
        "What they did: " + " | ".join(b["text"] for j in data["jobs"] for b in j.get("bullets", []) if b.get("on")),
        "Education: " + "; ".join(f"{e.get('degree')} {e.get('school')}".strip() for e in data["education"]),
        "Certificates: " + "; ".join(data["certifications"]),
        "Skills: " + ", ".join(data["skills"]),
    ])  # fmt: skip
    result = await provider.complete_json(
        prompts.system("builder_summary"), prompts.render("builder_summary", facts=facts, wish=wish.strip()[:400] or "none"), Summary, max_tokens=700, quick=True
    )
    source = f"{_words(data)}\n{wish}\n{years or ''} {round(years) if years else ''}"
    sentences = re.split(r"(?<=[.!?])\s+", result.summary.strip())
    kept = [s for s in sentences if s and not check_line(s, source)]
    data["summary"] = " ".join(kept)
    data["headline"] = result.headline.strip() if result.headline and not check_line(result.headline, source) else data.get("headline", "")


# ---------------------------------------------------------------- AI helpers (each one small, so the call stays quick)


async def parse_job(provider: llm.LLMProvider | None, text: str) -> JobBasics:
    if provider is None:
        m = re.match(r"(?i)\s*(?:i was (?:a|an)\s+|i'?m (?:a|an)\s+)?(.+?)(?:\s+(?:at|for|with)\s+(.+?))?(?:\s+in\s+([^,.]+(?:,\s*[A-Z]{2})?))?[.!]?\s*$", text)
        if not m:
            return JobBasics()
        return JobBasics(title=m.group(1).strip().title(), company=(m.group(2) or "").strip(), location=(m.group(3) or "").strip())
    return await provider.complete_json(prompts.system("builder_job"), prompts.render("builder_job", said=text[:800]), JobBasics, max_tokens=300, quick=True)


async def write_bullets(provider: llm.LLMProvider | None, job: dict, target: str, tidy: bool = False) -> Bullets:
    if provider is None:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", job.get("notes") or "") if len(s.split()) >= 3]
        return Bullets(bullets=[s[0].upper() + s[1:].rstrip(".") for s in sentences[:5]])
    current = (job.get("end") or "").lower() == "present"
    return await provider.complete_json(
        prompts.system("builder_bullets"),
        prompts.render("builder_bullets", job=_job_name(job), dates=f"{job.get('start') or '?'} to {job.get('end') or '?'}",
                       tense="present tense (they still work there)" if current else "past tense", said=(job.get("notes") or "")[:4000],
                       target=target or "not sure yet", followup=_followup_block(job),
                       task="Reword these existing bullets more clearly. Same facts, nothing added, no follow-up question." if tidy else
                       "Write the bullets, and one follow-up question." if not job.get("followup") else "Write the bullets. No more questions."),  # fmt: skip
        Bullets,
        max_tokens=900,
        quick=True,
    )


def _followup_block(job: dict) -> str:
    f = job.get("followup") or {}
    if not f.get("a"):
        return ""
    return f'THEIR ANSWER TO YOUR QUESTION "{f.get("q", "")}": "{f["a"]}"\nThis is the most specific thing they told you: put it in the bullet it belongs to.'


async def parse_education(provider: llm.LLMProvider | None, text: str) -> Schooling:
    if provider is None:
        return Schooling(education=[School(degree=text[:120])])
    return await provider.complete_json(prompts.system("builder_education"), prompts.render("builder_education", said=text[:1500]), Schooling, max_tokens=500, quick=True)


async def find_skills(provider: llm.LLMProvider, words: str) -> list[str]:
    try:
        result = await provider.complete_json(prompts.system("builder_skills"), prompts.render("builder_skills", said=words[:6000]), SkillList, max_tokens=400, quick=True)
    except llm.LLMError:
        return []
    return [s.strip()[:60] for s in result.skills if 1 < len(s.strip()) <= 60][:16]


class Part(BaseModel):
    n: int = 0
    title: Text = ""
    company: Text = ""
    location: Text = ""
    school: Text = ""
    degree: Text = ""


class Parts(BaseModel):
    items: list[Part] = Field(default_factory=list)


_GLYPH = re.compile(r"^\s*[•●○◦▪■□➢➤►✓✔*\-–·]\s*")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")


def outline_resume(text: str) -> dict:
    """The old resume's parts, found in code (the same line reader the Forge uses): each job's heading lines, dates and
    bullets, the school and certificate lines, skills, summary and headline. Everything is copied, nothing reworded."""
    from .resume import section_heading

    out: dict = {"headline": "", "summary": [], "jobs": [], "schools": [], "certifications": [], "skills": []}
    section: str | None = None
    job: dict | None = None
    waiting: list[str] = []  # a title line just above the next job's dates
    for i, line in enumerate(forge_docx.read_text_lines(text)):
        raw = line.text.replace("\t", "  ").strip()
        plain = _GLYPH.sub("", raw).strip()
        if line.kind == "heading":
            found = section_heading(line.text)
            keys = found[1] if found else []
            section = next((k for k in ("experience", "education", "certifications", "skills", "summary") if k in keys), "extra" if found else section)
            job, waiting = None, []
            continue
        if line.kind in ("name", "contact"):
            if 0 < i <= 3 and not forge_docx._CONTACT.search(raw) and not out["headline"] and 2 <= len(raw.split()) <= 10 and section is None:
                out["headline"] = raw
            continue
        if section == "experience":
            if line.kind == "role":
                job = {"header": [*waiting, plain], "dates": parse_dates(line.text), "bullets": []}
                waiting = []
                out["jobs"].append(job)
            elif job is not None and line.kind == "bullet":
                job["bullets"].append(plain)
            elif job is not None and not job["bullets"] and len(job["header"]) < 3 and len(plain.split()) < 12:
                job["header"].append(plain)  # the company or place under the dates line
            elif len(plain.split()) < 12:
                waiting = [*waiting, plain][-2:]
            elif job is not None:
                job["bullets"].append(plain)
        elif section == "education" and plain:
            last = out["schools"][-1] if out["schools"] else ""
            if last and not _YEAR.search(plain) and _YEAR.search(last) and last.count(" · ") < 2:
                out["schools"][-1] = f"{last} · {plain}"  # "B.S. Information Systems 2021" then "University of Vermont"
            else:
                out["schools"].append(plain)
        elif section == "certifications" and plain:
            out["certifications"].append(plain)
        elif section == "skills" and plain:
            items = forge_docx._list_items(plain.split(":", 1)[-1]) if line.kind == "list" or re.search(r"[,|•·;]", plain) else [plain]
            out["skills"] += [x.strip() for x in items if x.strip()]
        elif section == "summary" and plain:
            out["summary"].append(plain)
    return out


def _split_heading(text: str) -> dict:
    """Without an AI: 'Title — Company, City, ST' / 'Title | Company | City' / 'Title at Company'."""
    rest = timeline.RANGE_RE.sub("", text)
    parts = [x.strip(" ,|–—-") for x in re.split(r"\s+[|–—]\s+|\s+-\s+|\s{2,}| at |·", rest) if x.strip(" ,|–—-")]
    if len(parts) == 1 and "," in parts[0]:
        parts = [x.strip() for x in parts[0].split(",") if x.strip()]
    if len(parts) == 2 and (m := re.match(r"^(.*?),\s*([A-Za-z .]+,\s*[A-Z]{2})$", parts[1])):
        parts = [parts[0], m.group(1), m.group(2)]  # "Lakeside Hospital, Burlington, VT"
    elif len(parts) >= 3 and re.fullmatch(r"[A-Z]{2}", parts[-1]):
        parts = [*parts[:-2], f"{parts[-2]}, {parts[-1]}"]
    return {"title": parts[0] if parts else "", "company": parts[1] if len(parts) > 1 else "", "location": ", ".join(parts[2:])}


async def _label(provider: llm.LLMProvider, jobs: list[str], schools: list[str]) -> dict[int, Part]:
    """One small AI call: split each job heading into title, employer and place, and each school line into degree and school."""
    if not jobs and not schools:
        return {}
    listing = "\n".join([f"[{n}] job: {t}" for n, t in enumerate(jobs, 1)] + [f"[{n}] school: {t}" for n, t in enumerate(schools, len(jobs) + 1)])
    result = await provider.complete_json(prompts.system("builder_parts"), prompts.render("builder_parts", lines=listing), Parts, max_tokens=1500, quick=True)
    return {p.n: p for p in result.items}


async def import_resume(provider: llm.LLMProvider | None, text: str, data: dict) -> dict:
    """Their current resume, copied into the builder's shape. Nothing reworded; anything not found in the text is dropped."""
    found = extract_contact(text)
    contact = data["contact"]
    for key in ("name", "email", "phone"):
        contact[key] = contact.get(key) or found[key]
    contact["links"] = contact.get("links") or found["links"]
    parts = outline_resume(text)
    if not parts["jobs"] and provider is not None:
        return await _import_with_ai(provider, text, data)  # a layout the line reader can't follow: the slow, careful way
    source = _tokens(text)
    headings = [" · ".join(j["header"]) for j in parts["jobs"]]
    try:
        labels = await _label(provider, headings, parts["schools"]) if provider else {}
    except llm.LLMError:
        labels = {}
    for n, (job, heading) in enumerate(zip(parts["jobs"], headings), 1):
        guess = _split_heading(heading)
        label = labels.get(n)
        pick = {k: getattr(label, k) if label and getattr(label, k) and _tokens(getattr(label, k)) <= source else guess[k] for k in ("title", "company", "location")}
        start, end = job["dates"] or ("", "")
        data["jobs"].append({**pick, "start": start, "end": end if end != start or not start else end, "notes": "",
                             "bullets": [{"text": b, "on": True, "flag": ""} for b in job["bullets"]], "asked": True})  # fmt: skip
    for n, line in enumerate(parts["schools"], len(headings) + 1):
        label = labels.get(n)
        year = (_YEAR.findall(line) or [""])[-1]
        if label and (label.degree or label.school) and _overlap(f"{label.degree} {label.school}", source) >= 0.99:
            data["education"].append({"school": label.school, "degree": label.degree, "year": year})
        else:
            data["education"].append({"school": "", "degree": _YEAR.sub("", line).strip(" ,|–—-"), "year": year})
    data["certifications"] = parts["certifications"][:12]
    data["skills"] = list(dict.fromkeys(parts["skills"]))[:24]
    data["summary"] = " ".join(parts["summary"])[:1500]
    data["headline"] = parts["headline"]
    return data


async def _import_with_ai(provider: llm.LLMProvider, text: str, data: dict) -> dict:
    result = await provider.complete_json(prompts.system("builder_import"), prompts.render("builder_import", resume=text[:12000]), Imported, max_tokens=5000)
    source = _tokens(text)
    for job in result.jobs:
        if not job.title or not _tokens(job.title) <= source:
            continue
        bullets = [b for b in job.bullets if _overlap(b, source) >= 0.8]
        data["jobs"].append({"title": job.title, "company": job.company if _tokens(job.company) <= source else "", "location": job.location,
                             "start": _fmt_point(job.start) if job.start else "", "end": _fmt_point(job.end) if job.end else "",
                             "notes": "", "bullets": [{"text": b, "on": True, "flag": ""} for b in bullets], "asked": True})  # fmt: skip
    data["education"] = [e.model_dump() for e in result.education if (e.school or e.degree) and _overlap(f"{e.school} {e.degree}", source) >= 0.8]
    data["certifications"] = [c for c in result.certifications if _overlap(c, source) >= 0.8]
    data["skills"] = [s for s in result.skills if _overlap(s, source) >= 0.8][:24]
    if result.summary and _overlap(result.summary, source) >= 0.8:
        data["summary"] = result.summary
    if result.headline and _overlap(result.headline, source) >= 0.8:
        data["headline"] = result.headline
    return data


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", (text or "").lower()) if len(w) > 1 or w.isdigit()}


def _overlap(line: str, source: set[str]) -> float:
    words = _tokens(line)
    return len(words & source) / len(words) if words else 0.0


# ---------------------------------------------------------------- edits from the page


class EditJob(BaseModel):
    title: str = Field(default="", max_length=200)
    company: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    start: str = Field(default="", max_length=40)
    end: str = Field(default="", max_length=40)
    bullets: list[dict] = Field(default_factory=list)


class EditData(BaseModel):
    contact: dict = Field(default_factory=dict)
    headline: str = Field(default="", max_length=200)
    summary: str = Field(default="", max_length=1500)
    jobs: list[EditJob] = Field(default_factory=list, max_length=12)
    education: list[dict] = Field(default_factory=list, max_length=10)
    certifications: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=30)


def edit(draft_id: int, changes: EditData) -> dict:
    """The user edited the resume on the page. What they type themselves is theirs: no checks, no flags."""
    with session_scope() as s:
        row = s.get(ResumeDraft, draft_id)
        if row is None:
            raise LookupError("That resume draft is gone.")
        data = dict(row.data)
    for key in ("name", "email", "phone", "location"):
        if isinstance(changes.contact.get(key), str):
            data["contact"][key] = changes.contact[key].strip()[:200]
    data["headline"], data["summary"] = changes.headline.strip(), changes.summary.strip()
    jobs = []
    for i, j in enumerate(changes.jobs):
        old = data["jobs"][i] if i < len(data["jobs"]) else {}
        bullets = []
        for b in j.bullets[:8]:
            text = str(b.get("text") or "").strip()[:400]
            if not text:
                continue
            before = next((x for x in old.get("bullets", []) if x["text"] == text), None)
            bullets.append({"text": text, "on": bool(b.get("on", True)), "flag": before["flag"] if before and not b.get("on", True) else ""})
        jobs.append({**old, "title": j.title.strip(), "company": j.company.strip(), "location": j.location.strip(), "start": j.start.strip(),
                     "end": j.end.strip(), "bullets": bullets})  # fmt: skip
    data["jobs"] = jobs
    data["education"] = [{"school": str(e.get("school") or "")[:200], "degree": str(e.get("degree") or "")[:200], "year": str(e.get("year") or "")[:40]}
                         for e in changes.education if e.get("school") or e.get("degree")]  # fmt: skip
    data["certifications"] = [c.strip()[:200] for c in changes.certifications if c.strip()]
    data["skills"] = list(dict.fromkeys(c.strip()[:60] for c in changes.skills if c.strip()))
    with session_scope() as s:
        row = s.get(ResumeDraft, draft_id)
        row.data = data  # type: ignore[union-attr]
        s.flush()
        return to_dict(row)  # type: ignore[return-value]


def discard() -> None:
    with session_scope() as s:
        for row in s.scalars(select(ResumeDraft).where(ResumeDraft.status == "active")):
            row.status = "dropped"


# ---------------------------------------------------------------- the Word file


def _rule_below(paragraph) -> None:  # type: ignore[no-untyped-def]
    """A thin line under a section heading."""
    p_pr = paragraph._p.get_or_add_pPr()
    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "9AA5B1")):
        bottom.set(qn(key), value)
    border.append(bottom)
    p_pr.append(border)


def as_lines(data: dict) -> list[tuple[str, str]]:
    """The resume as (kind, text) lines, in order: what the preview shows and the Word file holds."""
    c = data["contact"]
    out: list[tuple[str, str]] = []
    if c.get("name"):
        out.append(("name", c["name"]))
    details = [c.get("location"), c.get("phone"), c.get("email"), *(c.get("links") or [])]
    line = "  ·  ".join(d.strip() for d in details if d and d.strip())
    if line:
        out.append(("contact", line))
    if data.get("headline"):
        out.append(("headline", data["headline"]))
    if data.get("summary"):
        out += [("heading", "SUMMARY"), ("para", data["summary"])]
    if data.get("skills"):
        out += [("heading", "SKILLS"), ("para", " · ".join(data["skills"]))]
    jobs = [j for j in data.get("jobs", []) if j.get("title")]
    if jobs:
        out.append(("heading", "EXPERIENCE"))
        for j in jobs:
            where = ", ".join(x for x in (j.get("company"), j.get("location")) if x)
            dates = " – ".join(x for x in (j.get("start"), j.get("end")) if x) if j.get("start") != j.get("end") else j.get("start", "")
            out.append(("role", f"{j['title']}{' — ' + where if where else ''}\t{dates}"))
            out += [("bullet", b["text"]) for b in j.get("bullets", []) if b.get("on")]
    schools = [e for e in data.get("education", []) if e.get("school") or e.get("degree")]
    if schools:
        out.append(("heading", "EDUCATION"))
        for e in schools:
            text = ", ".join(x for x in (e.get("degree"), e.get("school")) if x)
            out.append(("line", f"{text}\t{e.get('year') or ''}".rstrip("\t")))
    if data.get("certifications"):
        out.append(("heading", "CERTIFICATIONS"))
        out += [("line", c) for c in data["certifications"]]
    return out


def build_docx(data: dict) -> bytes:
    document = docx.Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(0.7)
    section.left_margin = section.right_margin = Inches(0.8)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(3)
    width = section.page_width - section.left_margin - section.right_margin
    for kind, text in as_lines(data):
        if kind == "bullet":
            p = document.add_paragraph(text, style="List Bullet")
            p.paragraph_format.space_after = Pt(1)
            continue
        p = document.add_paragraph()
        if "\t" in text:
            p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)  # dates against the right margin
            left, right = text.split("\t", 1)
            run = p.add_run(left)
            run.bold = kind == "role"
            tail = p.add_run("\t" + right)
            tail.font.color.rgb = MUTED
        else:
            run = p.add_run(text)
            if kind == "name":
                run.bold, run.font.size = True, Pt(20)
                p.paragraph_format.space_after = Pt(0)
            elif kind == "contact":
                run.font.size, run.font.color.rgb = Pt(9.5), MUTED
            elif kind == "headline":
                run.bold, run.font.size = True, Pt(11.5)
                p.paragraph_format.space_before = Pt(4)
            elif kind == "heading":
                run.bold, run.font.size, run.font.color.rgb = True, Pt(10.5), HEADING_COLOR
                p.paragraph_format.space_before = Pt(10)
                _rule_below(p)
        if kind == "role":
            p.paragraph_format.space_before = Pt(5)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def as_text(data: dict) -> str:
    lines = []
    for kind, text in as_lines(data):
        if kind == "heading":
            lines += ["", text]
        elif kind == "bullet":
            lines.append(f"• {text}")
        else:
            lines.append(text.replace("\t", "  "))
    return "\n".join(lines).strip() + "\n"


def filename(data: dict) -> str:
    name = data["contact"].get("name") or "My"
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", f"{name} Resume")
    return re.sub(r"\s+", " ", safe)[:100].strip() + ".docx"


def use_as_resume(draft_id: int) -> str:
    """Make the built resume their JobQuest resume (the Word file too, so the Forge can tailor it). Returns the file name."""
    from ..api.squire import save_resume_file
    from ..schemas import Contact
    from . import game, profile

    with session_scope() as s:
        row = s.get(ResumeDraft, draft_id)
        if row is None:
            raise LookupError("That resume draft is gone.")
        data = dict(row.data)
    if not data["contact"].get("name") or (not any(j.get("title") for j in data["jobs"]) and not data["education"]):
        raise ValueError("Add your name and at least one job or school first.")
    content = build_docx(data)
    name = filename(data)
    save_resume_file(name, content)
    profile.save_resume(name, as_text(data))
    c = data["contact"]
    profile.save_contact(Contact(name=c.get("name", ""), email=c.get("email", ""), phone=c.get("phone", ""), location=c.get("location", ""), links=c.get("links") or []))
    with session_scope() as s:
        row = s.get(ResumeDraft, draft_id)
        if row is not None:
            row.status = "used"
    game.award("resume_built")
    return name
