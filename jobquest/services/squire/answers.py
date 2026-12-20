"""Deciding what goes in each form field.

Order of trust: the applicant facts the user entered, then answers the user taught the Squire
before, then the AI, which may only restate those facts or the resume, and may draft open-ended
answers ("Why do you want to work here?") that are marked for the user to read. Anything it can't
back up is left blank and highlighted for the user, never guessed.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel, Field

from ... import prompts
from ...llm import LLMProvider
from ...schemas import Text
from .. import timeline
from .store import DECLINE, EEO_KEYS, find_answer

Source = Literal["facts", "saved", "resume", "drafted", "file", "unknown", "consent"]

# label pattern → applicant fact. First match wins, so specific patterns come first.
FACT_RULES: list[tuple[str, str]] = [
    (r"pronunc|pronoun|nickname|phonetic", ""),  # about the name, not the name itself
    (r"\b(first|given|preferred) name\b|^first$", "first_name"),
    (r"\b(last|family|sur) ?name\b|^last$", "last_name"),
    (r"^(full )?(legal )?name\b|^your name\b", "full_name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|cell|telephone", "phone"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"website|portfolio|personal (site|url)|^url\b", "website"),
    # Eligibility questions mention places ("in the United States"), so they're matched before addresses.
    (r"sponsor", "needs_sponsorship"),
    (r"authori[sz]ed to work|legally (able|eligible|permitted) to work|eligib\w* to work|right to work|work authori[sz]ation", "work_authorized"),
    (r"relocat", "willing_to_relocate"),
    (r"(salary|compensation|pay|rate).*(expect|requirement|desired|target)|desired (salary|pay|compensation)|expected (salary|pay|compensation)", "salary_expectation"),
    (r"start date|available to start|when can you (start|begin)|notice period|earliest.*start", "start_date"),
    (r"how did you (hear|find|learn)|where did you (hear|find|see)|referral source|^source\b", "how_heard"),
    (r"\bgender\b|\bsex\b", "gender"),
    (r"hispanic|latin[oa]", "hispanic"),
    (r"\brace\b|ethnic", "race"),
    (r"veteran", "veteran"),
    (r"disabilit", "disability"),
    (r"citizenship|country of citizenship|are you a (u\.?s\.? )?citizen", "citizenship"),
    (r"street|address line|^address\b", "address"),
    (r"^(current )?location\b|where are you (located|based)|city and state|current city", "location"),
    (r"\bcity\b|\btown\b", "city"),
    (r"\bstate\b|province|region", "state"),
    (r"zip|postal", "zip"),
    (r"^country\b|country of residence", "country"),
    (r"current (company|employer)|^company$|^employer$|most recent (company|employer)", "current_company"),
    (r"current (job )?title|^title$|current (role|position)", "current_title"),
]
# Questions the AI should never answer on the user's behalf, required or not.
PERSONAL = re.compile(r"accommodat|adjustment|disabilit|medical|health|pronoun|pronunc|religio|date of birth|\bage\b|social security|ssn|passport|password", re.I)
# Optional open-ended questions worth drafting; other optional questions are left for the user.
WORTH_DRAFTING = re.compile(r"\bwhy\b|interest|motivat|proud|accomplish|project you|tell us about|cover letter|additional information", re.I)
WANTS_LINKS = re.compile(r"\blinks?\b|\burls?\b", re.I)
CONSENT = re.compile(r"\b(i agree|i acknowledge|i certify|i consent|i have read|i understand|i confirm|privacy (policy|notice)|terms)\b", re.I)
RESUME_FILE = re.compile(r"resume|résumé|\bcv\b|curriculum", re.I)
COVER_FILE = re.compile(r"cover[ _-]?letter|motivation", re.I)
AUTOFILL = re.compile(r"autofill|auto-fill|parse|import from", re.I)
DECLINE_OPTION = re.compile(r"decline|not wish|don.?t wish|prefer not|choose not|do not want|rather not|not to (answer|disclose|say|self)", re.I)
YES = re.compile(r"^(yes|y|true)\b", re.I)
NO = re.compile(r"^(no|n|false)\b", re.I)


def fact_for(label: str) -> str | None:
    text = label.lower().strip()
    for pattern, key in FACT_RULES:
        if re.search(pattern, text):
            return key or None
    return None


def fact_value(key: str, facts: dict[str, str]) -> str:
    if key == "full_name":
        return " ".join(x for x in (facts.get("first_name"), facts.get("last_name")) if x)
    if key == "location":
        return ", ".join(x for x in (facts.get("city"), facts.get("state")) if x)
    return str(facts.get(key) or "")


def pick_option(value: str, options: list[str]) -> str | None:
    """The option that best matches an answer ('yes' → 'Yes, I am authorized', 'decline' → 'I don't wish to answer')."""
    if not options or not value:
        return None
    v = value.strip().lower()
    if v == DECLINE:
        return next((o for o in options if DECLINE_OPTION.search(o)), None)
    for o in options:
        if o.strip().lower() == v:
            return o
    if YES.match(v) or NO.match(v):
        want = YES if YES.match(v) else NO
        hit = [o for o in options if want.match(o.strip())]
        if hit:
            return hit[0]
    contains = [o for o in options if v in o.lower() or (len(o) > 2 and o.lower() in v)]
    if len(contains) == 1:
        return contains[0]
    best = max(options, key=lambda o: SequenceMatcher(None, v, o.lower()).ratio())
    return best if SequenceMatcher(None, v, best.lower()).ratio() >= 0.6 else None


class Resolved(BaseModel):
    id: str
    label: str
    kind: str
    required: bool = False
    value: str = ""
    source: Source = "unknown"
    note: str = ""


def resolve_known(fields: list[dict], facts: dict[str, str], files: dict[str, str | None]) -> list[Resolved]:
    """Everything that can be answered without the AI."""
    out: list[Resolved] = []
    for f in fields:
        label, kind = f.get("label") or "", f.get("kind") or "text"
        r = Resolved(id=f["id"], label=label, kind=kind, required=bool(f.get("required")))
        options = f.get("options") or []
        if kind == "file":
            hint = f"{label} {f.get('name') or ''}"
            if AUTOFILL.search(hint):
                pass  # "autofill from resume" widgets re-type the form from their own parse; skip them
            elif COVER_FILE.search(hint):
                if files.get("cover"):
                    r.value, r.source = files["cover"] or "", "file"
            elif RESUME_FILE.search(hint) or (files.get("resume") and not any(x.source == "file" for x in out)):
                r.value, r.source = files.get("resume") or "", "file"
            out.append(r)
            continue
        if kind == "checkbox" and CONSENT.search(label) and r.required:
            r.value, r.source, r.note = "yes", "consent", "A required agreement checkbox; read it before you submit."
            out.append(r)
            continue
        key = fact_for(label)
        if key:
            value = fact_value(key, facts)
            if key in EEO_KEYS and value == DECLINE:
                # Comboboxes only show their choices when opened; the filler picks the "decline" one then.
                choice = pick_option(DECLINE, options) if options else (DECLINE if kind == "combobox" else "")
                if choice:
                    r.value, r.source = choice, "facts"
            elif value:
                r.value = (pick_option(value, options) or "") if options else value
                r.source = "facts" if r.value else "unknown"
                if options and not r.value:
                    r.note = f"Your answer ({value}) doesn't match any choice here."
        if r.source == "unknown" and kind != "checkbox":
            saved = find_answer(label)
            if saved:
                r.value = (pick_option(saved, options) or "") if options else saved
                if r.value:
                    r.source = "saved"
        out.append(r)
    return out


class AIAnswer(BaseModel):
    id: str = Field(description="The field id, copied exactly")
    value: Text = Field(default="", description="The answer to type or the exact option to choose; empty if unknown")
    source: Literal["facts", "saved", "resume", "drafted", "unknown"] = Field(default="unknown")


class AIAnswers(BaseModel):
    answers: list[AIAnswer] = Field(default_factory=list)


def for_ai(resolved: list[Resolved], fields: dict[str, dict]) -> list[Resolved]:
    """The unanswered questions worth an AI attempt: required ones, choices, and optional "why us"-type
    questions. Never accommodation, health or identity questions."""
    out = []
    for r in resolved:
        if r.source != "unknown" or r.kind in ("file", "checkbox") or not r.label or PERSONAL.search(r.label):
            continue
        if r.required or fields.get(r.id, {}).get("options") or WORTH_DRAFTING.search(r.label):
            out.append(r)
    return out


async def ask_ai(provider: LLMProvider, todo: list[Resolved], fields: dict[str, dict], facts: dict[str, str], resume: str, job: dict) -> list[AIAnswer]:
    """One AI call for every question the rules couldn't answer."""
    lines = []
    for r in todo:
        f = fields.get(r.id, {})
        opts = f.get("options") or []
        lines.append(f"- id={r.id} | {r.kind}{' (required)' if r.required else ''} | {r.label}" + (f" | options: {' / '.join(opts[:25])}" if opts else ""))
    known = "\n".join(f"- {k}: {v}" for k, v in facts.items() if v and v != DECLINE and k not in EEO_KEYS)
    prompt = prompts.render(
        "squire_answers",
        questions="\n".join(lines),
        facts=known or "(none)",
        resume=resume[:9000],
        timeline=timeline.describe(resume)[0],
        job_title=job.get("title", ""),
        company=job.get("company", ""),
        job_text=(job.get("description") or "")[:3500],
    )
    result = await provider.complete_json(prompts.system("squire_answers"), prompt, AIAnswers, max_tokens=2500)
    return result.answers


HOW_MANY = re.compile(r"how many|number of years|years of (experience|exp)", re.I)


def merge_ai(resolved: list[Resolved], answers: list[AIAnswer], fields: dict[str, dict]) -> None:
    by_id = {a.id: a for a in answers}
    for r in resolved:
        a = by_id.get(r.id)
        if r.source != "unknown" or a is None or a.source == "unknown" or not a.value.strip():
            continue
        options = fields.get(r.id, {}).get("options") or []
        value = (pick_option(a.value, options) or "") if options else a.value.strip()
        if WANTS_LINKS.search(r.label) and "http" not in value.lower():
            continue  # asked for links, got prose
        if not options and HOW_MANY.search(r.label):
            number = re.fullmatch(r"\s*(\d{1,2}(?:\.\d)?)\+?\s*(years?)?\s*", value, re.I)
            value = number.group(1) if number else ""  # a count, or nothing: never a sentence
        if not value:
            continue
        r.value, r.source = value, a.source
        if a.source == "drafted":
            r.note = "Written by the AI from your resume. Read it before you submit."


def needs_user(resolved: list[Resolved]) -> list[Resolved]:
    """Required questions still unanswered (the Squire never submits these on its own)."""
    return [r for r in resolved if r.required and not r.value and r.kind != "file"] + [
        r for r in resolved if r.required and r.kind == "file" and not r.value
    ]
