"""AI fit scoring: how well a job suits the user's character sheet and preferences."""

from __future__ import annotations

import json

from .. import prompts
from ..llm import LLMProvider
from ..models import Job
from ..schemas import MatchResult
from . import scout
from .path import prompt_block as path_block

MAX_DESCRIPTION_CHARS = 7000


def compact_profile(analysis: dict) -> str:
    """A token-cheap profile summary reused across every match call."""
    sheet = analysis.get("sheet") or {}
    skills = ", ".join(
        f"{s['name']} ({s.get('level', '?')}/10{', ' + str(s['years']) + 'y' if s.get('years') else ''})"
        for s in sheet.get("skills", [])[:25]
    )
    perks = ", ".join(p["name"] for p in sheet.get("perks", []))
    return (
        f"Headline: {sheet.get('headline', '')}\n"
        f"Seniority: {sheet.get('seniority', '')}, ~{sheet.get('relevant_years') or sheet.get('years_experience', '?')} years in their field "
        f"({sheet.get('years_experience', '?')} total)\n"
        f"Education: {sheet.get('education', '')}\n"
        f"Clearance: {sheet.get('clearance') or 'none listed'}\n"
        f"Credentials/perks: {perks}\n"
        f"Skills: {skills}\n"
        f"Strengths: {'; '.join(sheet.get('strengths', []))}\n"
        f"Summary: {sheet.get('summary', '')}"
    )


def salary_label(job: Job) -> str:
    if job.salary_min or job.salary_max:
        lo = f"${job.salary_min:,.0f}" if job.salary_min else "?"
        hi = f"${job.salary_max:,.0f}" if job.salary_max else "?"
        return f"{lo} – {hi}" if lo != hi else lo
    return job.salary_text or "not listed"


async def score_match(provider: LLMProvider, job: Job, analysis: dict, prefs: dict) -> MatchResult:
    prompt = prompts.render(
        "match_job",
        profile=compact_profile(analysis),
        preferences=json.dumps(
            {k: prefs.get(k) for k in ("work_modes", "country", "locations", "willing_to_relocate",
                                       "min_salary", "employment_types", "seniority", "notes")}  # fmt: skip
            | {"told_the_scout": scout.prompt_lines()}
        ),
        title=job.title,
        company=job.company,
        location=job.location or "unspecified",
        remote={True: "yes", False: "no"}.get(job.remote, "unclear"),  # type: ignore[arg-type]
        salary=salary_label(job),
        employment_type=job.employment_type or "unspecified",
        description=(job.description or "")[:MAX_DESCRIPTION_CHARS],
        goal=path_block(analysis.get("path")),
    )
    return await provider.complete_json(prompts.system("match_job"), prompt, MatchResult, max_tokens=1500)
