"""Cheap rule-based screening so only promising jobs reach the (slow or paid) AI checks.

Also serves as the fallback match score when no AI provider is configured. Indeed and LinkedIn both work this way:
clear mismatches are ruled out by rules first (with the reason shown), and only then is the rest ranked.

  ruled out   an excluded word in the title, too old, pays too little, the wrong place, something they told Bramble,
              a requirement they clearly don't meet (services/eligibility.py), or a level two or more steps above
              what they're aiming at (services/experience.py)
  score       title, skills and keywords, then nudged by level and years asked, how fresh the posting is, how many
              of the tools it asks for they have, and what their own saves and passes say (services/affinity.py)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from ..models import Job
from ..sources.textmatch import best_title_match, contains_phrase, tokens
from . import eligibility, experience, scout, titles
from .brief import _ALIASES, _TOOLS
from .path import roles_for_search

log = logging.getLogger(__name__)

MAX_AGE_DAYS = 45
OPEN_LOCATIONS = ("worldwide", "anywhere", "global", "remote")
COUNTRY_ALIASES = {
    "united states": ("united states", "usa", "u.s.", "us", "america", "north america", "americas"),
    "canada": ("canada", "north america", "americas"),
    "united kingdom": ("united kingdom", "uk", "u.k.", "great britain", "europe", "emea"),
}

OTHER_NAME_CREDIT = 0.85  # a title that's another name for their role ranks just below their own wording
SEARCHES_WITH_OTHER_NAMES = 5  # other names fill the search list up to this many phrases, never past it


@dataclass
class ProfileContext:
    target_roles: list[str]
    skills: list[tuple[str, int]]  # (name, level 1-10)
    keywords: list[str]
    excluded: list[str]
    work_modes: list[str]
    country: str
    locations: list[str]
    willing_to_relocate: bool
    min_salary: int | None
    extra: dict = field(default_factory=dict)
    rules: list[dict] = field(default_factory=list)  # what they told Bramble to skip (services/scout.py)
    person: eligibility.Person | None = None  # where they live, clearance, sponsorship: who may apply
    levels: tuple[int, int] | None = None  # the seniority range they're aiming at (experience.LEVEL_NAMES)
    years: float | None = None  # years of experience on the resume
    resume: str = ""  # the resume's text, for "do they have the tools this asks for?"
    learned: Any = None  # what their own saves and passes say (affinity.Affinity)

    @classmethod
    def from_profile(cls, analysis: dict, prefs: dict) -> ProfileContext:
        sheet = analysis.get("sheet") or {}
        research = analysis.get("research") or {}
        roles = prefs.get("target_roles") or [r["title"] for r in research.get("roles", [])[:6]]
        path = analysis.get("path")
        path_titles, _ = roles_for_search(path)
        focus = (path or {}).get("focus", "stay")
        path_keywords = (path or {}).get("keywords") or [] if focus != "stay" else []
        if focus == "pivot":
            roles = list(dict.fromkeys(path_titles + roles[:3]))
        elif focus == "blend":
            roles = list(dict.fromkeys(roles[:4] + path_titles))
        ctx = cls(
            target_roles=roles,
            skills=[(s["name"], int(s.get("level", 5))) for s in sheet.get("skills", [])],
            keywords=list(dict.fromkeys((prefs.get("keywords") or []) + path_keywords + (research.get("keywords") or []))),
            excluded=prefs.get("excluded_keywords") or [],
            work_modes=[m.lower() for m in prefs.get("work_modes") or ["remote"]],
            country=eligibility.normalize_country(prefs.get("country")),
            locations=prefs.get("locations") or [],
            willing_to_relocate=bool(prefs.get("willing_to_relocate")),
            min_salary=prefs.get("min_salary"),
            levels=experience.candidate_levels(sheet.get("seniority"), prefs.get("seniority")),
            years=sheet.get("relevant_years") if sheet.get("relevant_years") is not None else sheet.get("years_experience"),
        )
        ctx._load_person(sheet)
        return ctx

    def _load_person(self, sheet: dict) -> None:
        """What the database adds: applicant details, the resume's text, and what their own decisions say."""
        from .. import settings
        from . import affinity
        from .profile import get_or_create

        try:
            applicant = settings.get("applicant") or {}
            home = sheet.get("location") or (self.locations[0] if self.locations else "")
            # A resume that was read but names no clearance: they don't hold one (people with one always list it).
            clearance = sheet.get("clearance") or ("none" if sheet else None)
            self.person = eligibility.Person.from_profile(home, self.country, clearance, applicant)
            self.resume = (get_or_create().resume_text or "").lower()
            self.learned = affinity.build([name for name, _ in self.skills])
        except Exception:  # a scan should never fail over the extras
            log.exception("Couldn't load the profile extras for screening")

    @property
    def also_called(self) -> dict[str, str]:
        """Other names employers use for the same jobs as their target roles: {other name: target role}. Kept in extra,
        not a cached_property, so copying a context through its __dict__ still works."""
        key = ("also_called", *self.target_roles)
        if key not in self.extra:
            self.extra[key] = titles.other_names(self.target_roles)
        return self.extra[key]

    def title_fit(self, title: str) -> tuple[float, str | None]:
        """How well a job title names what they're after (0..1), and the target role it's another name for, when that's why.
        Another name counts only when it is the job ("Senior Help Desk Technician II", not "Help Desk Manager"; see
        titles.names_the_job), and never in part: loose word overlap with names they didn't type is noise."""
        direct = best_title_match(title, self.target_roles)
        if direct < OTHER_NAME_CREDIT:
            for name, role in self.also_called.items():
                if titles.names_the_job(title, name):
                    return OTHER_NAME_CREDIT, role
        return direct, None

    def search_terms(self, analysis: dict) -> list[str]:
        """Job-board search phrases, best first, deduplicated. Someone with only a role or two also gets its other
        names searched (Help Desk Technician for IT Support Specialist), filling the free slots only."""
        terms = list(self.target_roles)
        _, path_phrases = roles_for_search(analysis.get("path"))
        terms.extend(path_phrases)
        for role in (analysis.get("research") or {}).get("roles", []):
            if role["title"] in self.target_roles:
                terms.extend(role.get("search_terms") or [])
        seen, out = set(), []
        for t in terms:
            key = t.strip().lower()
            if key and key not in seen:
                seen.add(key)
                out.append(t.strip())
        for name in self.also_called:
            if len(out) >= SEARCHES_WITH_OTHER_NAMES:
                break
            if name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
        return out[:10]


@dataclass
class PrefilterResult:
    score: float
    notes: list[str]
    rejected: bool
    scout: bool = False  # ruled out by something they told Bramble (shown under Screened out, with why)
    ruled_out: bool = False  # the kind of job they want, but they can't take it (where they live, level): shown under Screened out
    fit: dict = field(default_factory=dict)  # level, years, tools, who may apply, freshness: for the job card


# Tools for "you have 5 of the 7 it asks for". Words that are also everyday English ("React to", "Go-to", "a Swift
# reply", "Chef" in a kitchen job) are left out or matched only in their capitalized form.
_AMBIGUOUS = {"R", "Go", "Chef", "Puppet", "Epic", "Spring", "Agile", "Scrum", "REST", "LLM", "OpenAI", "Adobe"}
_CASE_SENSITIVE = {"React", "Swift", "Rust", "Ruby", "Spark", "Vue", "Angular", "Flask", "Excel", "Looker", "Oracle", "Workday", "Splunk"}
_COVERAGE = [t for t in _TOOLS if t not in _AMBIGUOUS]
_EXACT = {t: t for t in _COVERAGE if t in _CASE_SENSITIVE or len(t) <= 3}  # matched as written
_ANY_CASE = {t.lower(): t for t in _COVERAGE if t not in _EXACT}


def _one_pass(names: list[str], flags: int) -> re.Pattern[str]:
    """Every tool in one regex, longest first ("SQL Server" before "SQL"), so a posting is read once, not once per tool."""
    alternatives = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(r"(?<![\w.+#])(?:" + alternatives + r")(?![\w+#])", flags)


_EXACT_RE = _one_pass(list(_EXACT), 0)
_ANY_CASE_RE = _one_pass(list(_ANY_CASE), re.I)
_TOOL_ALIASES = {**_ALIASES, "aws": ["amazon web services"], "gcp": ["google cloud"], "kubernetes": ["k8s"], "postgresql": ["postgres"],
                 "microsoft 365": ["m365", "office 365", "o365"], "office 365": ["microsoft 365", "m365"], "entra id": ["azure ad", "azure active directory"],
                 "sccm": ["mecm", "configmgr", "configuration manager"], "ci/cd": ["continuous integration"], "node.js": ["nodejs", "node"]}  # fmt: skip


def _tools_in(text: str) -> list[str]:
    found = [_EXACT[m.group(0)] for m in _EXACT_RE.finditer(text)] + [_ANY_CASE[m.group(0).lower()] for m in _ANY_CASE_RE.finditer(text)]
    return list(dict.fromkeys(found))


def _has_tool(tool: str, ctx: ProfileContext) -> bool:
    known = ctx.extra.setdefault("tools_known", {})  # the same few dozen tools come up in every posting: work each out once
    if tool not in known:
        names = [tool.lower(), *_TOOL_ALIASES.get(tool.lower(), [])]
        known[tool] = bool(ctx.resume and any(re.search(r"(?<![\w.+#])" + re.escape(n) + r"(?![\w+#])", ctx.resume) for n in names)) or any(
            contains_phrase(alt, n) or contains_phrase(n, alt) for skill, _ in ctx.skills for alt in _alternatives(skill) for n in names)
    return known[tool]


def _alternatives(skill: str) -> list[str]:
    return [a.strip().lower() for a in re.split(r"[/,()]| or ", skill) if len(a.strip()) >= 2] or [skill.lower()]


def _tool_coverage(job: Job, ctx: ProfileContext, required: str) -> dict | None:
    """Which of the tools the posting asks for they have (the resume or character sheet names them). Needs a few to say anything."""
    if not ctx.skills and not ctx.resume:
        return None
    asked = list(dict.fromkeys(_tools_in(job.title) + _tools_in(required)))
    if len(asked) < 3:
        return None
    have = [t for t in asked if _has_tool(t, ctx)]
    plus = [t for t in _tools_in(job.description or "") if t not in asked]
    return {"asked": asked, "have": have, "missing": [t for t in asked if t not in have], "plus_missing": [t for t in plus if not _has_tool(t, ctx)][:5]}


# Words that put a title in a different line of work: "Power Systems Engineer" matches every word of "Systems Engineer"
# but is an electrical-grid job. A title only drops when the word is nowhere in the roles or keywords the person wants.
OTHER_FIELDS = {
    "power": "power engineering", "electrical": "electrical engineering", "mechanical": "mechanical engineering",
    "civil": "civil engineering", "structural": "structural engineering", "chemical": "chemical engineering",
    "nuclear": "nuclear engineering", "aerospace": "aerospace", "spacecraft": "aerospace", "missile": "defense hardware",
    "propulsion": "aerospace", "avionic": "avionics", "rf": "radio engineering", "antenna": "radio engineering",
    "optical": "optics", "mechatronic": "mechatronics", "manufacturing": "manufacturing", "hvac": "building trades",
    "plumbing": "building trades", "automotive": "automotive", "biomedical": "biomedical", "clinical": "clinical care",
    "nurse": "nursing", "nursing": "nursing", "pharmacy": "pharmacy", "sales": "sales", "marketing": "marketing",
    "geotechnical": "civil engineering", "petroleum": "petroleum engineering", "hydraulic": "mechanical engineering",
    "welding": "the trades", "facilities": "facilities",
}  # fmt: skip


def _other_field(job: Job, ctx: ProfileContext) -> str | None:
    words = ctx.extra.get("own_words")
    if words is None:
        words = set()
        for phrase in [*ctx.target_roles, *ctx.keywords, *ctx.also_called]:  # not tool names: "Power BI" says nothing about power plants
            words |= tokens(phrase)
        ctx.extra["own_words"] = words
    for word in tokens(job.title or ""):
        if word in OTHER_FIELDS and word not in words:
            return OTHER_FIELDS[word]
    return None


def _wanted(job: Job, ctx: ProfileContext) -> bool:
    """The title is the kind of job they're after: worth telling them why it was ruled out, instead of quietly dropping it."""
    return ctx.title_fit(job.title)[0] >= 0.5


def score(job: Job, ctx: ProfileContext) -> PrefilterResult:
    notes: list[str] = []
    fit: dict = {}
    text = f"{job.title}\n{job.description}"

    # Hard rejections
    for word in ctx.excluded:
        if contains_phrase(job.title, word):
            return PrefilterResult(0, [f"Title contains excluded keyword '{word}'"], True)
    if job.posted_at:
        posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - posted > timedelta(days=MAX_AGE_DAYS):
            return PrefilterResult(0, [f"Posted over {MAX_AGE_DAYS} days ago"], True)
    if ctx.min_salary and job.salary_max and job.salary_max < ctx.min_salary * 0.85:
        return PrefilterResult(0, [f"Pays up to ${job.salary_max:,.0f}, below your minimum"], True)
    location_ok, location_note = _location_fit(job, ctx)
    if not location_ok:
        return PrefilterResult(0, [location_note], True)
    if location_note:
        notes.append(location_note)
    fit["fresh"] = experience.is_fresh(job)
    if ctx.person is not None:
        allowed = eligibility.check(job, ctx.person)
        if allowed.facts:
            fit["asks"] = allowed.facts
        if allowed.veto:
            return PrefilterResult(0, [allowed.veto], True, fit=fit, ruled_out=_wanted(job, ctx))
        notes.extend(allowed.notes)

    # Level and years asked: a long shot is ruled out; a stretch is scored down
    level_points = 0.0
    job_lvl, clear = experience.job_level(job.title or "")
    if job_lvl is not None:
        fit["level"] = experience.LEVEL_NAMES[job_lvl]
        if ctx.levels is not None:
            lo, hi = ctx.levels
            if clear and job_lvl - hi >= 2:
                return PrefilterResult(0, [f"{experience.LEVEL_NAMES[job_lvl].capitalize()} role: a big step up from {experience.LEVEL_NAMES[hi]}"], True, fit=fit,
                                       ruled_out=_wanted(job, ctx))
            sf = experience.seniority_fit(job_lvl, lo, hi)
            level_points += 30 * (1 - sf)
            if job_lvl > hi:
                notes.append(f"A step above {experience.LEVEL_NAMES[hi]}: a stretch, but worth a look")
            elif sf < 1:
                notes.append(f"{experience.LEVEL_NAMES[job_lvl].capitalize()}: below the level you're aiming at")
    required = experience._required_part((job.description or "")[:15000])  # without the "nice to have" section
    asked = experience.years_asked(job.description or "", required=required)
    if asked is not None:
        fit["years"] = {"asks": asked.years, "have": ctx.years, "equivalent": asked.equivalent}
        if ctx.years is not None:
            level_points += 20 * (1 - experience.years_fit(asked, float(ctx.years)))
            if asked.years - float(ctx.years) >= 2:
                have = round(float(ctx.years), 1)
                notes.append(f"Asks for {asked.years}+ years; you have {int(have) if have == int(have) else have}"
                             + (" (or equivalent counts)" if asked.equivalent else ""))  # fmt: skip

    # Soft scoring
    title_fit, same_as = ctx.title_fit(job.title)
    if title_fit >= 0.5 and (field := _other_field(job, ctx)):
        title_fit *= 0.5
        notes.append(f"Looks like a {field} job, a different line of work")
    skill_weight = sum(level for _, level in ctx.skills) or 1
    skill_hits = [(name, level) for name, level in ctx.skills if _skill_in(text, name)]
    skill_fit = min(1.0, sum(level for _, level in skill_hits) / (skill_weight * 0.35))
    kw_hits = [k for k in ctx.keywords if contains_phrase(text, k)]
    kw_fit = min(1.0, len(kw_hits) / max(4, len(ctx.keywords) * 0.3))
    penalty = sum(8 for word in ctx.excluded if contains_phrase(job.description, word))
    plus_penalty, plus_notes = scout.soft_penalty(job, ctx.rules) if ctx.rules else (0, [])

    coverage = _tool_coverage(job, ctx, required)
    coverage_points = 0.0
    if coverage is not None:
        fit["tools"] = coverage
        coverage_points = 12 * len(coverage["missing"]) / len(coverage["asked"])
    fresh_points = 5 * experience.freshness(job)  # apply early: newer postings rise a little
    learned_points, learned_note = ctx.learned.score(job) if ctx.learned is not None else (0, None)
    if learned_points:
        fit["learned"] = learned_points

    base = 100 * (0.5 * title_fit + 0.3 * skill_fit + 0.2 * kw_fit)
    total = max(0.0, round(base - penalty - plus_penalty - level_points - coverage_points + fresh_points + learned_points, 1))
    reason = scout.check(job, ctx.rules) if ctx.rules else None
    if reason:
        return PrefilterResult(total, [reason], True, scout=True, fit=fit)
    if title_fit >= 0.99:
        notes.append("Title matches a target role")
    elif same_as:
        notes.append(f"Same job as {same_as}, by another name")
    if skill_hits:
        notes.append("Mentions your skills: " + ", ".join(n for n, _ in skill_hits[:6]))
    if coverage is not None:
        missing = coverage["missing"]
        if missing:
            notes.append(f"You have {len(coverage['have'])} of the {len(coverage['asked'])} tools it asks for. Missing: "
                         + ", ".join(missing[:3]) + (f" and {len(missing) - 3} more" if len(missing) > 3 else ""))  # fmt: skip
        else:
            notes.append(f"You have all {len(coverage['asked'])} tools it asks for")
    if learned_note:
        notes.append(learned_note)
    if fit.get("fresh"):
        notes.append("New: posted in the last 3 days")
    return PrefilterResult(total, notes + plus_notes, False, fit=fit)


def _skill_in(text: str, skill: str) -> bool:
    """'Intune / SCCM/MECM' or 'Oracle APEX (low-code)' match if any alternative appears."""
    alternatives = [a.strip() for a in re.split(r"[/,()]| or ", skill) if len(a.strip()) >= 2]
    return any(contains_phrase(text, a) for a in alternatives or [skill])


def _location_fit(job: Job, ctx: ProfileContext) -> tuple[bool, str]:
    remote_ok = "remote" in ctx.work_modes
    onsite_ok = bool({"onsite", "hybrid"} & set(ctx.work_modes))
    loc = (job.location or "").lower()

    if job.remote:
        if not remote_ok:
            return True, "Remote role (you prefer on-site/hybrid)"
        if not loc or any(word in loc for word in OPEN_LOCATIONS):
            return True, ""
        aliases = COUNTRY_ALIASES.get(ctx.country, (ctx.country,))
        if any(contains_phrase(loc, a) for a in aliases):
            return True, ""
        if ctx.country == "united states" and eligibility.state_in(job.location or ""):  # "Remote, Austin, TX": a US job
            return True, ""
        return False, f"Remote, but restricted to: {job.location}"

    if job.remote is False and not onsite_ok:
        return False, "On-site role (you want remote)"
    if onsite_ok and ctx.locations and loc:
        if any(_place_match(loc, place) for place in ctx.locations):
            return True, "In one of your preferred locations"
        if ctx.willing_to_relocate:
            return True, "Would require relocation"
        if job.remote is False:
            return False, f"Located in {job.location}"
    return True, ""


US_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california", "co": "colorado",
    "ct": "connecticut", "de": "delaware", "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho",
    "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky", "la": "louisiana",
    "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
    "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york", "nc": "north carolina",
    "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon", "pa": "pennsylvania",
    "ri": "rhode island", "sc": "south carolina", "sd": "south dakota", "tn": "tennessee", "tx": "texas",
    "ut": "utah", "vt": "vermont", "va": "virginia", "wa": "washington", "wv": "west virginia",
    "wi": "wisconsin", "wy": "wyoming", "dc": "district of columbia",
}  # fmt: skip
_STATE_NAMES = {v: k for k, v in US_STATES.items()}


def _place_match(job_location: str, place: str) -> bool:
    """'TX' matches 'Austin, Texas'; 'Raleigh, NC' matches anything in NC. A two-letter state code only matches the
    job's state (its part after the comma, or the full state name), so 'IN' doesn't match 'hybrid in Dallas, TX'."""
    job_state = eligibility.state_in(job_location, loose=True)
    for part in (p.strip() for p in place.lower().split(",")):
        if not part:
            continue
        if part in US_STATES:  # a state code
            if job_state == part.upper():
                return True
            continue
        variants = {part}
        if part in _STATE_NAMES:
            variants.add(_STATE_NAMES[part])
            if job_state == _STATE_NAMES[part].upper():
                return True
        if any(contains_phrase(job_location, v) for v in variants if len(v) > 2):
            return True
    return False
