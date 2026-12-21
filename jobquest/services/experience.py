"""Level, years and freshness: three cheap facts that decide a lot about whether a posting is worth a look.

  level      intern (0), entry (1), mid (2), senior (3), lead/staff (4), principal (5), director and up (6), read from
             the title. Two or more levels above what someone's aiming at is a long shot: Indeed and LinkedIn both drop
             those before ranking. Titles are messy ("Shift Lead" is not a tech lead, "Staff Accountant" is not staff
             level), so only clear words count, and only the clearest ever rule a job out.
  years      "5+ years of experience" against the years on the resume. "Or equivalent" softens it.
  freshness  applying in the first few days gets more replies (Fradkin, Bhole & Horton), so newer postings rise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from ..models import Job
from .brief import _SECTIONS, _STOP_SECTION

LEVEL_NAMES = ["intern", "entry-level", "mid-level", "senior", "lead", "principal", "director"]
CANDIDATE_LEVELS = {"intern": 0, "entry": 1, "junior": 1, "mid": 2, "senior": 3, "lead": 4, "staff": 4, "principal": 5, "director": 6}
FRESH_HALF_LIFE_DAYS = 7
FRESH_HOURS = 72  # "apply early": the window the research says matters most

# (pattern, level, clear): only clear words can rule a job out; the rest just nudge the score. First match wins.
_LEVEL_WORD = re.compile(r"\b(senior|sr|junior|jr|lead|principal|staff|intern|entry|mid)\b")
_TITLE_LEVELS: list[tuple[re.Pattern[str], int, bool]] = [
    (re.compile(r"\b(shift|crew) lead(er)?\b|\bassistant (store )?manager\b"), 2, False),
    (re.compile(r"\bassociate director\b|\bsenior manager\b"), 5, False),
    (re.compile(r"\b(vice president|vp|svp|evp|chief|cto|cio|ciso|cfo|coo|ceo|head of|director)\b"), 6, True),
    (re.compile(r"\b(principal|distinguished)\b|\b(technical|senior|distinguished|research) fellow\b"), 5, True),  # a plain "Fellow" is a training program
    (re.compile(r"\bstaff (software |data |machine learning |ml |platform |site reliability |security |product )?(engineer|developer|scientist|designer|architect)\b"), 4, True),
    (re.compile(r"\blead\b(?!\s*gen)|\barchitect\b"), 4, False),  # not "Lead Generation"
    (re.compile(r"\b(intern|internship|co-?op|apprentice(ship)?|trainee)\b"), 0, True),
    (re.compile(r"\b(senior|sr)\b"), 3, True),
    (re.compile(r"\b(junior|jr|entry[- ]level|new grad(uate)?|graduate)\b"), 1, True),
    (re.compile(r"\b(mid[- ]level|intermediate)\b"), 2, False),
    (re.compile(r"\b(iv|4)\s*$"), 4, False),
    (re.compile(r"\b(iii|3)\s*$"), 3, False),
    (re.compile(r"\b(ii|2)\s*$"), 2, False),
    (re.compile(r"\b(i|1)\s*$"), 1, False),
]


def job_level(title: str) -> tuple[int | None, bool]:
    """(level, clear) from a job title; (None, False) when it doesn't say."""
    lowered = re.sub(r"[(\[](.*?)[)\]]", lambda m: f" {m.group(1)} " if _LEVEL_WORD.search(m.group(1)) else " ", title.lower()).replace(".", " ")
    for pattern, level, clear in _TITLE_LEVELS:
        if pattern.search(lowered):
            return level, clear
    return None, False


def candidate_levels(seniority: str | None, wanted: list[str] | None) -> tuple[int, int] | None:
    """The range someone's aiming at: their own picks in preferences, else the resume's level."""
    picks = [CANDIDATE_LEVELS[w.lower()] for w in wanted or [] if w and w.lower() in CANDIDATE_LEVELS]
    if picks:
        return min(picks), max(picks)
    if seniority and seniority.lower() in CANDIDATE_LEVELS:
        level = CANDIDATE_LEVELS[seniority.lower()]
        return level, level
    return None


def seniority_fit(job_lvl: int, lo: int, hi: int) -> float:
    """1 inside their range; -0.35 per level above it, -0.15 per level below the one just under it."""
    up = max(0, job_lvl - hi)
    down = max(0, lo - job_lvl - 1)
    return max(0.0, 1 - 0.35 * up - 0.15 * down)


_YEARS = re.compile(r"(?:(?:minimum|at least|min\.?)\s+(?:of\s+)?)?(?P<a>\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(?P<b>\d{1,2})\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_EXPERIENCE = re.compile(r"experience|background|working|in (a|an|the) .{0,30}role", re.I)
_PREFERRED = re.compile(r"prefer|nice to have|a plus|bonus|desired|ideally|is an asset", re.I)
_EQUIVALENT = re.compile(r"equivalent|in lieu|or (an? )?(related )?(degree|certification)", re.I)


@dataclass
class YearsAsked:
    years: int
    equivalent: bool  # "or equivalent experience/education": a softer bar


def _required_part(description: str) -> str:
    """The posting without its "nice to have" section (headings found the same way the brief finds them)."""
    out, skipping = [], False
    for raw in description.splitlines():
        line = raw.strip()
        if line and len(line.split()) <= 8 and len(line) <= 70 and not re.search(r"[.!?]$", line):
            label = line.rstrip(":").strip()
            kind = next((k for k, pattern in _SECTIONS if pattern.search(label)), None)
            if kind or _STOP_SECTION.search(label) or line.endswith(":"):
                skipping = kind == "nice_to_have"
                continue
        if not skipping:
            out.append(raw)
    return "\n".join(out)


def years_asked(description: str, *, required: str | None = None) -> YearsAsked | None:
    """The years of experience a posting requires (preferred-only mentions don't count). `required`: the posting
    already cut down by _required_part, when the caller has it."""
    if not description:
        return None
    found: list[int] = []
    equivalent = False
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+|•", required if required is not None else _required_part(description[:15000])):
        if not sentence or not _EXPERIENCE.search(sentence) or _PREFERRED.search(sentence):
            continue
        for m in _YEARS.finditer(sentence):
            if re.match(r"\s*(of age|old|in business|of history)", sentence[m.end() : m.end() + 16], re.I):
                continue
            n = int(m["a"])
            if 1 <= n <= 20:
                found.append(n)
                equivalent = equivalent or bool(_EQUIVALENT.search(sentence))
    return YearsAsked(max(found), equivalent) if found else None


def years_fit(asked: YearsAsked, have: float) -> float:
    gap = max(0.0, asked.years - have)
    return max(0.0, 1 - (0.1 if asked.equivalent else 0.2) * gap)


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def age_days(job: Job, *, posted_only: bool = False) -> float | None:
    """How old the posting is: from the board's post date, else (unless posted_only) from when JobQuest found it."""
    when = _aware(job.posted_at) or (None if posted_only else _aware(job.found_at))
    if when is None:
        return None
    return max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 86400)


def freshness(job: Job) -> float:
    """1 for brand new, halving every week."""
    age = age_days(job)
    return 0.5 if age is None else 0.5 ** (age / FRESH_HALF_LIFE_DAYS)


def is_fresh(job: Job) -> bool:
    """Posted in the last three days, by the board's own date (a first scan finds everything 'today', so found-at won't do)."""
    age = age_days(job, posted_only=True)
    return age is not None and age * 24 <= FRESH_HOURS
