"""Cheap rule-based screening so only promising jobs reach the (slow or paid) AI checks.

Also serves as the fallback match score when no AI provider is configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..models import Job
from ..sources.textmatch import best_title_match, contains_phrase
from . import scout
from .path import roles_for_search

MAX_AGE_DAYS = 45
OPEN_LOCATIONS = ("worldwide", "anywhere", "global", "remote")
COUNTRY_ALIASES = {
    "united states": ("united states", "usa", "u.s.", "us", "america", "north america", "americas"),
    "canada": ("canada", "north america", "americas"),
    "united kingdom": ("united kingdom", "uk", "u.k.", "great britain", "europe", "emea"),
}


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
        return cls(
            target_roles=roles,
            skills=[(s["name"], int(s.get("level", 5))) for s in sheet.get("skills", [])],
            keywords=list(dict.fromkeys((prefs.get("keywords") or []) + path_keywords + (research.get("keywords") or []))),
            excluded=prefs.get("excluded_keywords") or [],
            work_modes=[m.lower() for m in prefs.get("work_modes") or ["remote"]],
            country=(prefs.get("country") or "United States").lower(),
            locations=prefs.get("locations") or [],
            willing_to_relocate=bool(prefs.get("willing_to_relocate")),
            min_salary=prefs.get("min_salary"),
        )

    def search_terms(self, analysis: dict) -> list[str]:
        """Job-board search phrases, best first, deduplicated."""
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
        return out[:10]


@dataclass
class PrefilterResult:
    score: float
    notes: list[str]
    rejected: bool
    scout: bool = False  # ruled out by something they told Bramble (shown under Screened out, with why)


def score(job: Job, ctx: ProfileContext) -> PrefilterResult:
    notes: list[str] = []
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

    # Soft scoring
    title_fit = best_title_match(job.title, ctx.target_roles)
    skill_weight = sum(level for _, level in ctx.skills) or 1
    skill_hits = [(name, level) for name, level in ctx.skills if _skill_in(text, name)]
    skill_fit = min(1.0, sum(level for _, level in skill_hits) / (skill_weight * 0.35))
    kw_hits = [k for k in ctx.keywords if contains_phrase(text, k)]
    kw_fit = min(1.0, len(kw_hits) / max(4, len(ctx.keywords) * 0.3))
    penalty = sum(8 for word in ctx.excluded if contains_phrase(job.description, word))
    plus_penalty, plus_notes = scout.soft_penalty(job, ctx.rules) if ctx.rules else (0, [])

    total = max(0.0, round(100 * (0.5 * title_fit + 0.3 * skill_fit + 0.2 * kw_fit) - penalty - plus_penalty, 1))
    reason = scout.check(job, ctx.rules) if ctx.rules else None
    if reason:
        return PrefilterResult(total, [reason], True, scout=True)
    if title_fit >= 0.99:
        notes.append("Title matches a target role")
    if skill_hits:
        notes.append("Mentions your skills: " + ", ".join(n for n, _ in skill_hits[:6]))
    return PrefilterResult(total, notes + plus_notes, False)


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
    """'TX' matches 'Austin, Texas'; 'Raleigh, NC' matches anything in NC."""
    for part in (p.strip() for p in place.lower().split(",")):
        if not part:
            continue
        variants = {part}
        if part in US_STATES:
            variants.add(US_STATES[part])
        if part in _STATE_NAMES:
            variants.add(_STATE_NAMES[part])
        if any(contains_phrase(job_location, v) for v in variants):
            return True
    return False
