"""Reading a resume without AI: the character sheet and starting search roles, from what the resume itself says.

Plainer than the AI's read (no judgment of strengths, no market research), but every word comes from the resume:
the name and contact lines, job titles and dates (years measured in code), the skills and tools it lists, schools,
certificates and clearance. Used when someone runs JobQuest with the AI off.
"""

from __future__ import annotations

import re

from ..schemas import Attribute, CharacterSheet, Perk, RoleFit, RoleResearch, Skill
from . import experience, timeline
from .builder import outline_resume
from .prefilter import _tools_in
from .resume import extract_contact

# A fun class from the most recent title, first match wins (the AI invents better ones).
_CLASSES = [
    (r"help ?desk|service desk|desktop support|it support|technical support|support (specialist|technician|analyst)", "Support Cleric",
     "Keeps people working: fixes what breaks and explains it kindly."),
    (r"security|cyber|soc\b|infosec", "Shield Warden", "Guards the walls: finds the weak spots before anyone else does."),
    (r"data|analyst|analytics|\bbi\b|reporting|scientist", "Data Sage", "Reads the signs in the numbers and tells the story."),
    (r"devops|sre|site reliability|cloud|platform|infrastructure|system|sysadmin|network|admin", "Infrastructure Artificer",
     "Builds and tends the machinery everything else runs on."),
    (r"developer|engineer|programmer|software|coder", "Code Artificer", "Turns problems into working software."),
    (r"design|ux|ui\b|graphic|writer|content|editor|marketing|social media", "Story Bard", "Makes things people want to read and use."),
    (r"nurse|\brn\b|medical|clinical|health|pharmacy|therapist|caregiver", "Healer Cleric", "Looks after people when it matters most."),
    (r"teach|tutor|education|paraprofessional|instructor|trainer", "Lore Sage", "Helps others learn and grow."),
    (r"project|program|operations|coordinator|manager|director|lead", "Quest Captain", "Keeps the party organized and moving."),
    (r"receptionist|front desk|administrative|office|secretary|clerk|scheduler|assistant", "Guild Steward",
     "Keeps the hall running: people, schedules and paperwork."),
    (r"sales|account|customer|retail|cashier|server|barista|host", "Trade Merchant", "Wins people over and keeps them coming back."),
    (r"warehouse|driver|courier|forklift|material|logistics|delivery|technician|mechanic", "Road Ranger", "Gets things where they need to go."),
]
_CLEARANCE = re.compile(r"\b(top secret(?:/sci)?|ts/sci|secret|public trust)\b(?=[^.\n]{0,40}clearance)|clearance[^.\n]{0,20}\b(top secret|ts/sci|secret|public trust)\b", re.I)
_TITLE_SPLIT = re.compile(r"\s+[—–|]\s+|\s+-\s+|\s+at\s+|\s{2,}|,\s")
_PLACE = re.compile(r"\b([A-Z][A-Za-z.'\-]+(?: [A-Z][A-Za-z.'\-]+){0,3}, (?:[A-Z]{2}|[A-Z][a-z]+(?: [A-Z][a-z]+)?))\b(?![@\w])")
_RESULT = re.compile(r"\d|reduc|increas|improv|saved|cut\b|grew|faster", re.I)
_LEAD = re.compile(r"\b(led|lead|managed|supervised|mentored|trained|coached|oversaw|owned)\b", re.I)
_TALK = re.compile(r"\b(wrote|documented|presented|trained|taught|explained|articles?|documentation|stakeholders?)\b", re.I)


_MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*$", re.I)
_BULLET = ("-", "•", "*", "·", "–")


def _clean_title(part: str) -> str:
    head = _TITLE_SPLIT.split(part.strip(), maxsplit=1)[0]
    head = _MONTH.sub("", re.sub(r"\b(19|20)\d\d\b.*$", "", head)).strip(" -–—|,·")
    return head if 2 <= len(head) <= 60 and len(head.split()) <= 8 and not part.strip().startswith(_BULLET) else ""


def _title(line: str) -> str:
    """The job title from a timeline line ("Systems Administrator — Acme, Denver | Mar 2020 – Jun 2023"): the part with
    the dates, or the line just above it when the dates stand on their own. Never a bullet from the job before."""
    parts = [p for p in line.split(" · ") if p.strip()]
    for i, part in enumerate(parts):
        if re.search(r"\b(19|20)\d\d\b", part):
            return _clean_title(part) or (_clean_title(parts[i - 1]) if i else "")
    return ""


def _seniority(title: str, years: float | None) -> str:
    level, _ = experience.job_level(title)
    if level is not None:
        return {0: "entry", 1: "entry", 2: "mid", 3: "senior", 4: "lead", 5: "principal", 6: "lead"}.get(level, "mid")
    if years is None:
        return "mid"
    # total years across every field (without AI, JobQuest can't tell which jobs were in their main line), so err low
    return "entry" if years < 1 else "junior" if years < 3 else "mid" if years < 8 else "senior" if years < 12 else "lead"


def _readable(name: str | None) -> str | None:
    """'RILEY EXAMPLE' (a resume's big header) as 'Riley Example'."""
    return name.title() if name and name.isupper() else name


def _place(text: str) -> str | None:
    """A "City, ST" from the resume's top lines, where the contact details sit."""
    head = "\n".join(text.splitlines()[:6])
    found = _PLACE.search(head)
    return found.group(1) if found else None


def _score(base: int, count: int, step: int) -> int:
    return max(30, min(72, base + count * step))


def read(text: str, contact: dict | None = None) -> tuple[CharacterSheet, RoleResearch]:
    """A character sheet and starting roles from the resume alone."""
    contact = contact or extract_contact(text)
    outline = outline_resume(text)
    jobs = timeline.ordered(timeline.roles(text))
    _, years = timeline.describe(text)
    titles = list(dict.fromkeys(t for t in (_title(j.line) for j in jobs) if t))
    latest = titles[0] if titles else ""

    listed = list(dict.fromkeys([*outline["skills"], *_tools_in(text)]))[:24]
    skills = [Skill(name=name, level=5, evidence="Listed on your resume") for name in listed if 1 < len(name) <= 60]
    bullets = [b for job in outline["jobs"] for b in job["bullets"]]

    perks = [Perk(name=c.strip(), kind="certification") for line in outline["certifications"] for c in re.split(r",\s*(?![^()]*\))", line) if c.strip()][:8]
    clearance = None
    if found := _CLEARANCE.search(text):
        clearance = (found.group(1) or found.group(2)).replace("/sci", "/SCI").title().replace("Ts/Sci", "TS/SCI")
        perks.append(Perk(name=f"{clearance} clearance", kind="clearance"))
    education = outline["schools"][0] if outline["schools"] else ""

    lowered = latest.lower()
    character, blurb = next(((c, d) for pattern, c, d in _CLASSES if re.search(pattern, lowered)), ("Wandering Adventurer", "Ready for the next quest."))
    lead, talk, results = sum(bool(_LEAD.search(b)) for b in bullets), sum(bool(_TALK.search(b)) for b in bullets), sum(bool(_RESULT.search(b)) for b in bullets)
    attributes = [
        Attribute(name="Technical Mastery", score=_score(38, len(skills), 2), blurb=f"{len(skills)} skills and tools named on your resume."),
        Attribute(name="Problem Solving", score=_score(40, results, 4), blurb=f"{results} lines with a result or a number."),
        Attribute(name="Communication", score=_score(40, talk, 5), blurb=f"{talk} lines about writing, training or explaining."),
        Attribute(name="Leadership", score=_score(36, lead, 6), blurb=f"{lead} lines about leading, managing or mentoring."),
        Attribute(name="Adaptability", score=_score(40, len(jobs), 5), blurb=f"{len(jobs)} roles on your timeline."),
        Attribute(name="Domain Expertise", score=_score(38, round(years or 0), 3), blurb=f"About {years or 0:g} years of experience, measured from the dates."),
    ]
    sheet = CharacterSheet(
        name=_readable(contact.get("name")) or "Adventurer",
        headline=outline["headline"] or (f"{latest} with {years:g} years of experience" if latest and years else latest),
        character_class=character,
        class_description=blurb,
        years_experience=years or 0,
        relevant_years=years,
        seniority=_seniority(latest, years),
        attributes=attributes,
        skills=skills,
        perks=perks,
        education=education,
        clearance=clearance,
        location=contact.get("location") or _place(text),
        summary="Read from your resume without AI: the titles, dates, skills and certificates it lists. "
                "Turn on an AI in Settings any time for a fuller read and suggestions.",
    )  # fmt: skip
    roles = [RoleFit(title=t, fit=max(60, 85 - 8 * i), why="A role from your own work history.", seniority=sheet.seniority) for i, t in enumerate(titles[:4])]
    research = RoleResearch(roles=roles, keywords=[s.name for s in skills[:12]], market_notes="")
    return sheet, research
