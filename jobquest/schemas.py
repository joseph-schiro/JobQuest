"""Pydantic models for AI outputs and API payloads.

AI-output models are deliberately lenient (defaults + clamping) so small local models
that are slightly off-spec still produce a usable result instead of failing outright.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator


def _clamp(lo: int, hi: int):  # type: ignore[no-untyped-def]
    def inner(v: Any) -> int:
        try:
            return max(lo, min(hi, int(round(float(v)))))
        except (TypeError, ValueError):
            return lo

    return BeforeValidator(inner)


Score100 = Annotated[int, _clamp(0, 100)]
Level10 = Annotated[int, _clamp(1, 10)]


def _str_list(v: Any) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    return [str(x) for x in v if x is not None and str(x).strip()]


StrList = Annotated[list[str], BeforeValidator(_str_list)]


def _lenient_str(v: Any) -> str:
    """Small local models sometimes send null or a list where a sentence belongs: accept both."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "; ".join(str(x) for x in v if x is not None and str(x).strip())
    return str(v)


Text = Annotated[str, BeforeValidator(_lenient_str)]

# ---------- Resume analysis: the character sheet ----------

ATTRIBUTE_NAMES = [
    "Technical Mastery",
    "Problem Solving",
    "Communication",
    "Leadership",
    "Adaptability",
    "Domain Expertise",
]


class Attribute(BaseModel):
    name: str
    score: Score100 = Field(description="0-100, calibrated: 50 = solid professional, 80+ = rare standout")
    blurb: str = Field(default="", description="One sentence of evidence from the resume")


class Skill(BaseModel):
    name: str
    category: str = Field(default="General", description="e.g. Cloud, Databases, Scripting, Soft Skill")
    level: Level10 = Field(description="1-10 proficiency judged from the evidence")
    years: float | None = None
    evidence: str = ""


class Perk(BaseModel):
    name: str
    description: str = ""
    kind: str = Field(default="trait", description="certification | clearance | education | language | trait")


class CharacterSheet(BaseModel):
    name: str = Field(default="Adventurer", description="Candidate's name from the resume")
    headline: str = Field(default="", description="Punchy one-line professional identity")
    character_class: str = Field(description="Fun RPG-style class grounded in their real work, e.g. 'Endpoint Paladin'")
    class_description: str = ""
    years_experience: float = 0
    relevant_entries: list[int] = Field(default_factory=list, description="Numbers of the TIMELINE entries that are in their main field")
    relevant_years: float | None = Field(default=None, description="Years in their main field (JobQuest fills this in from relevant_entries)")
    seniority: str = Field(default="mid", description="entry | junior | mid | senior | lead | principal")
    attributes: list[Attribute] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    perks: list[Perk] = Field(default_factory=list)
    strengths: StrList = Field(default_factory=list)
    growth_quests: StrList = Field(
        default_factory=list, description="Concrete, encouraging next steps that would raise their market value"
    )
    industries: StrList = Field(default_factory=list)
    education: str = ""
    clearance: str | None = None
    location: str | None = None
    summary: str = Field(default="", description="3-5 sentence honest, encouraging assessment")

    @field_validator("attributes")
    @classmethod
    def _normalize_attributes(cls, attrs: list[Attribute]) -> list[Attribute]:
        by_name = {a.name.strip().lower(): a for a in attrs}
        ordered = []
        for name in ATTRIBUTE_NAMES:
            found = by_name.get(name.lower())
            ordered.append(found.model_copy(update={"name": name}) if found else Attribute(name=name, score=40))
        return ordered


class RoleFit(BaseModel):
    title: str
    fit: Score100
    why: str = ""
    seniority: str = ""
    salary_range: str = Field(default="", description="Typical US base salary range, e.g. '$85k-$110k'")
    demand: str = Field(default="medium", description="low | medium | high")
    remote_friendly: bool = True
    search_terms: StrList = Field(default_factory=list, description="2-4 job-board search phrases for this role")


class RoleResearch(BaseModel):
    roles: list[RoleFit] = Field(default_factory=list)
    market_notes: str = Field(default="", description="Short market context: demand, trends, what to emphasize")
    keywords: StrList = Field(default_factory=list, description="Skills/keywords recruiters search for this person")
    avoid_keywords: StrList = Field(default_factory=list, description="Terms that signal poor-fit jobs")


# ---------- Job evaluation ----------


class MatchResult(BaseModel):
    score: Score100 = Field(description="0-100 overall fit, accounting for blockers")
    verdict: str = Field(default="", description="One sentence summary")
    why_fits: StrList = Field(default_factory=list)
    gaps: StrList = Field(default_factory=list)
    blockers: StrList = Field(default_factory=list, description="Hard dealbreakers only")
    seniority_fit: str = Field(default="", description="under | match | over")
    toward_goal: Score100 | None = Field(default=None, description="0-100: how much this job moves them toward their stated career goal")
    goal_note: str = Field(default="", description="One sentence on how it helps (or doesn't) with the goal")


def _num_or_none(v: Any) -> float | None:
    if v in (None, "", "null"):
        return None
    try:
        return float(str(v).replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


OptNum = Annotated[float | None, BeforeValidator(_num_or_none)]


class Pay(BaseModel):
    min: OptNum = Field(default=None, description="Lowest stated pay as a plain number, or null if not stated")
    max: OptNum = Field(default=None, description="Highest stated pay as a plain number, or null")
    currency: Text = Field(default="USD", description="ISO code, e.g. USD")
    period: Text = Field(default="year", description="year | month | hour")
    text: Text = Field(default="", description="Pay exactly as the posting words it, or empty")


class JobBrief(BaseModel):
    summary: Text = Field(default="", description="One plain sentence: what this person actually does all day (max 25 words, no hype)")
    pay: Pay = Field(default_factory=Pay)
    work_mode: Text = Field(default="unclear", description="remote | hybrid | onsite | unclear")
    location: Text = Field(default="", description="Where, if stated: city/region/country, or 'Anywhere in the US'")
    schedule: Text = Field(default="", description="e.g. 'Full-time · Mon-Fri' or 'Contract, 6 months'")
    seniority: Text = Field(default="", description="entry | junior | mid | senior | lead | principal")
    experience: Text = Field(default="", description="Required experience in a few words, e.g. '3+ years IT support'")
    education: Text = Field(default="", description="Required education in a few words, or empty if none stated")
    must_have: StrList = Field(default_factory=list, description="Required qualifications, each 2-8 words, max 8")
    nice_to_have: StrList = Field(default_factory=list, description="Preferred/bonus qualifications, each 2-8 words, max 6")
    responsibilities: StrList = Field(default_factory=list, description="Top 3-5 duties, each under 12 words")
    tools: StrList = Field(default_factory=list, description="Named tools, languages, platforms (single names), max 12")
    benefits: StrList = Field(default_factory=list, description="Concrete benefits/perks, each 1-6 words, max 6")
    extras: StrList = Field(default_factory=list, description="Other hard facts: clearance, citizenship, travel %, on-call, visa")


class LegitReview(BaseModel):
    score: Score100 = Field(description="0-100 likelihood the posting is a real, open job at a real company")
    verdict: str = ""
    company_summary: str = Field(default="", description="What the company is, if known")
    positives: StrList = Field(default_factory=list)
    concerns: StrList = Field(default_factory=list)
    research_notes: StrList = Field(default_factory=list, description="Findings from research, with sources if any")


# ---------- Cover letters ----------


class CoverLetterDraft(BaseModel):
    greeting: str = Field(default="Dear Hiring Team,", description='e.g. "Dear Acme Hiring Team,"')
    paragraphs: StrList = Field(default_factory=list, description="The body paragraphs only, as plain text")
    closing: str = Field(default="Sincerely,", description='Sign-off line only, e.g. "Sincerely,"')
    gaps: StrList = Field(
        default_factory=list,
        description="Job requirements the resume does not support, which the letter deliberately does not claim",
    )


class UnsupportedClaim(BaseModel):
    statement: str = Field(description="The exact sentence or phrase from the letter")
    reason: str = Field(default="", description="What the resume does or doesn't say")
    suggestion: str = Field(default="", description="A truthful rewording the resume supports, or empty to remove it")


class FactCheck(BaseModel):
    verdict: str = Field(default="", description="One sentence")
    unsupported: list[UnsupportedClaim] = Field(default_factory=list)


# ---------- API payloads ----------


class LetterOptions(BaseModel):
    tone: Literal["warm", "formal", "enthusiastic", "concise"] = "warm"
    length: Literal["short", "standard", "detailed"] = "standard"
    instructions: str = Field(default="", max_length=1000)


class Contact(BaseModel):
    name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=60)
    location: str = Field(default="", max_length=200)
    links: StrList = Field(default_factory=list)

    @field_validator("links")
    @classmethod
    def _few_links(cls, links: list[str]) -> list[str]:
        return [link.strip()[:200] for link in links if link.strip()][:4]


class Preferences(BaseModel):
    target_roles: StrList = Field(default_factory=list)
    keywords: StrList = Field(default_factory=list)
    excluded_keywords: StrList = Field(default_factory=list)
    work_modes: StrList = Field(default_factory=lambda: ["remote"])  # remote | hybrid | onsite
    country: str = "United States"
    locations: StrList = Field(default_factory=list)
    willing_to_relocate: bool = False
    min_salary: int | None = None
    employment_types: StrList = Field(default_factory=lambda: ["full_time"])
    seniority: StrList = Field(default_factory=list)
    weekly_goal: int = Field(default=3, ge=1, le=50)
    notes: str = ""
