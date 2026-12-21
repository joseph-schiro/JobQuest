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
AI_GOOD_FIT = 65  # the default "Minimum fit": where an AI's score says "a good fit"
RULES_GOOD_FIT = 60  # where the rules' score lands for those jobs (see rules_fit)


def rules_fit(rules_score: float) -> int:
    """The rules' score (prefilter) on the AI's scale, so "Minimum fit" means the same with the AI off.

    Measured on jobs scored both ways: 88% of the jobs an AI rated 65+ scored 60+ by the rules, and 4 in 5 of the
    jobs at 60+ were ones the AI liked too. So 60 by rules maps to 65, 100 stays 100, and the rest scales in between.
    """
    p = max(0.0, min(100.0, rules_score))
    if p <= RULES_GOOD_FIT:
        return round(p * AI_GOOD_FIT / RULES_GOOD_FIT)
    return round(AI_GOOD_FIT + (p - RULES_GOOD_FIT) * (100 - AI_GOOD_FIT) / (100 - RULES_GOOD_FIT))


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


def checked_facts(job: Job) -> str:
    """What the screening already worked out in code (services/prefilter.py). Small local models miscount years
    and miss tools in long postings; these lines are reliable, so the AI weighs them instead of guessing."""
    fit = job.fit or {}
    lines = []
    years = fit.get("years") or {}
    if years.get("asks") is not None and years.get("have") is not None:
        have = round(float(years["have"]), 1)
        lines.append(f"Experience asked: {years['asks']}+ years{' (or equivalent)' if years.get('equivalent') else ''}; "
                     f"the candidate has about {int(have) if have == int(have) else have}.")  # fmt: skip
    tools = fit.get("tools") or {}
    if tools.get("asked"):
        lines.append(f"Tools the posting asks for: {', '.join(tools['asked'][:10])}. The candidate has: {', '.join(tools.get('have', [])[:10]) or 'none of them'}. "
                     f"Missing: {', '.join(tools.get('missing', [])[:10]) or 'none'}.")  # fmt: skip
    if fit.get("level"):
        lines.append(f"Level, from the title: {fit['level']}.")
    asks = fit.get("asks") or {}
    if asks:
        lines.append("Who may apply: " + "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in list(asks.items())[:6]) + ".")
    return "\n".join(lines) or "Nothing beyond the posting itself."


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
        checked=checked_facts(job),
    )
    return await provider.complete_json(prompts.system("match_job"), prompt, MatchResult, max_tokens=1500)
