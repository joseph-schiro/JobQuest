"""Cover letters: draft with the AI, fact-check every claim against the resume, fix what doesn't hold up.

The resume (plus any notes the user typed) is the only source of facts. Every draft gets two
independent checks before the user sees it:
  - figures: any number in the letter must appear in the resume, the notes or the posting;
  - claims:  an AI fact-checker lists statements the resume doesn't support.
If either finds problems, the letter is revised once and checked again. Whatever still doesn't
hold up is shown to the user, never silently kept.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select

from .. import db, llm, prompts
from ..db import session_scope
from ..events import bus
from ..llm import LLMError, LLMProvider
from ..llm.priority import priority
from ..models import CoverLetter, Job, Profile
from ..schemas import CoverLetterDraft, FactCheck, LetterOptions, UnsupportedClaim
from . import game
from .profile import contact_info
from .resume import EMAIL_RE, PHONE_RE

log = logging.getLogger(__name__)

TONES = {
    "warm": "Warm and direct: confident, human and plain-spoken.",
    "formal": "Formal and polished, suited to government or traditional employers.",
    "enthusiastic": "Upbeat and energetic, but specific and grounded in facts.",
    "concise": "Crisp and technical: short sentences, concrete specifics, few adjectives.",
}
# target words, body paragraphs
LENGTHS = {"short": (200, "3"), "standard": (300, "3 or 4"), "detailed": (400, "4 or 5")}
# Local models write roughly a third shorter than asked (gemma4 gave ~190 words for "300"),
# so ask them for more and the letter lands near the target. Claude follows length closely.
LENGTH_BOOST = {"ollama": 1.3}
MAX_RESUME_CHARS = 12_000  # keeps prompt + output inside a local model's context window
MAX_POSTING_CHARS = 5_000
MAX_ISSUES = 8
BUSY = ("generating", "checking")

_tasks: dict[tuple[int, int], asyncio.Task] = {}  # (whose, letter id): ids repeat across people's databases


class LetterBusy(Exception):
    """The letter is being written or checked right now; an edit would be overwritten."""


# ---------- reads and simple writes ----------


def to_dict(letter: CoverLetter) -> dict:
    return {
        "id": letter.id,
        "job_id": letter.job_id,
        "version": letter.version,
        "status": letter.status,
        "progress": letter.progress,
        "error": letter.error,
        "tone": letter.tone,
        "length": letter.length,
        "instructions": letter.instructions,
        "content": letter.content,
        "gaps": letter.gaps or [],
        "fact_check": letter.fact_check,
        "edited": letter.edited,
        "provider": letter.provider,
        "model": letter.model,
        "created_at": letter.created_at,
        "updated_at": letter.updated_at,
        "word_count": word_count(letter.content),
    }


def list_for_job(job_id: int) -> list[dict]:
    with session_scope() as s:
        rows = s.scalars(
            select(CoverLetter).where(CoverLetter.job_id == job_id).order_by(CoverLetter.version.desc())
        )
        return [to_dict(r) for r in rows]


def get(letter_id: int) -> dict:
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            raise LookupError("Cover letter not found")
        return to_dict(letter)


def create(job_id: int, options: LetterOptions) -> int:
    """Add a new version in the 'generating' state and return its id."""
    with session_scope() as s:
        if s.get(Job, job_id) is None:
            raise LookupError("Job not found")
        latest = s.scalar(select(func.max(CoverLetter.version)).where(CoverLetter.job_id == job_id)) or 0
        letter = CoverLetter(
            job_id=job_id,
            version=latest + 1,
            status="generating",
            progress="Sharpening the quill…",
            tone=options.tone,
            length=options.length,
            instructions=options.instructions.strip() or None,
            content="",
        )
        s.add(letter)
        s.flush()
        return letter.id


def start(job_id: int, options: LetterOptions) -> dict:
    """Begin drafting in the background. Must be called from the running event loop."""
    letter_id = create(job_id, options)
    _publish(letter_id)
    _tasks[(db.tenant().id, letter_id)] = asyncio.create_task(generate(letter_id))
    return get(letter_id)


def save_content(letter_id: int, content: str) -> dict:
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            raise LookupError("Cover letter not found")
        if letter.status in BUSY:
            raise LetterBusy("This letter is still being written or checked.")
        if content != letter.content:
            letter.content = content
            letter.edited = True
            if letter.fact_check:
                letter.fact_check = {**letter.fact_check, "stale": True}
    return get(letter_id)


def start_check(letter_id: int) -> dict:
    """Re-run the fact check on the current (possibly edited) text."""
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            raise LookupError("Cover letter not found")
        if letter.status in BUSY:
            raise LetterBusy("This letter is already being checked.")
        letter.status, letter.progress, letter.error = "checking", "Fact-checking your letter…", None
    _publish(letter_id)
    _tasks[(db.tenant().id, letter_id)] = asyncio.create_task(recheck(letter_id))
    return get(letter_id)


def delete(letter_id: int) -> None:
    task = _tasks.pop((db.tenant().id, letter_id), None)
    if task:
        task.cancel()
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            raise LookupError("Cover letter not found")
        s.delete(letter)


def counts_by_job() -> dict[int, int]:
    with session_scope() as s:
        return dict(s.execute(select(CoverLetter.job_id, func.count()).group_by(CoverLetter.job_id)).all())


def recover_interrupted() -> None:
    """Background work doesn't survive a restart; don't leave letters spinning forever."""
    with session_scope() as s:
        for letter in s.scalars(select(CoverLetter).where(CoverLetter.status.in_(BUSY))):
            letter.progress = None
            if letter.content:
                letter.status = "ready"
            else:
                letter.status, letter.error = "error", "Interrupted when JobQuest closed. Try again."


# ---------- the AI pipeline ----------


@dataclass
class _Context:
    job_id: int
    title: str
    company: str
    location: str
    posting: str
    resume: str
    preferences: str
    fit_notes: str
    known_gaps: str
    signature: str
    tone: str
    length: str
    instructions: str
    match_gaps: list[str] = field(default_factory=list)

    @property
    def fact_sources(self) -> str:
        return f"{self.resume}\n{self.instructions}\n{self.posting}"


def _context(letter_id: int) -> _Context:
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            raise LookupError("Cover letter not found")
        job = s.get(Job, letter.job_id)
        profile = s.get(Profile, 1)
        if job is None:
            raise LookupError("Job not found")
        if profile is None or not profile.resume_text:
            raise LLMError("Upload your resume first: it's the only source a letter is allowed to draw on.")
        match = job.match_detail or {}
        gaps = [*(match.get("gaps") or []), *(match.get("blockers") or [])]
        return _Context(
            job_id=job.id,
            title=job.title,
            company=job.company,
            location=job.location or "unspecified",
            posting=(job.description or "")[:MAX_POSTING_CHARS],
            resume=profile.resume_text[:MAX_RESUME_CHARS],
            preferences=_describe_preferences(profile.preferences or {}),
            fit_notes=_bullets(match.get("why_fits")),
            known_gaps=_bullets(gaps),
            signature=contact_info(profile).get("name") or "",
            tone=letter.tone,
            length=letter.length,
            instructions=letter.instructions or "",
            match_gaps=gaps,
        )


async def generate(letter_id: int, provider: LLMProvider | None = None) -> None:
    job_id = None
    try:
        async with priority.interactive():
            provider = provider or llm.get_provider()
            if provider is None:
                raise LLMError("Cover letters need an AI provider. Set one up in Settings → AI oracle.")
            ok, message = await provider.health()
            if not ok:
                raise LLMError(message)
            ctx = _context(letter_id)
            job_id = ctx.job_id

            _progress(letter_id, "Drafting your letter…")
            draft = await _write_draft(provider, ctx)
            content = render_text(draft, ctx)
            gaps = list(draft.gaps)

            _progress(letter_id, "Fact-checking every claim against your resume…", status="checking")
            check = await fact_check(provider, content, ctx)
            fixed = 0
            if check["issues"]:
                fixed = len(check["issues"])
                log.info("Letter %s: first draft had %d unsupported statements: %s", letter_id, fixed,
                         [i["statement"] for i in check["issues"]])  # fmt: skip
                _progress(letter_id, f"Fixing {_plural(fixed, 'statement')} your resume doesn't back up…")
                revised = await provider.complete_json(
                    prompts.system("cover_letter"),
                    _revise_prompt(ctx, content, check["issues"]),
                    CoverLetterDraft,
                    max_tokens=2500,
                )
                content = render_text(revised, ctx)
                gaps += revised.gaps
                _progress(letter_id, "Double-checking the revision…")
                check = await fact_check(provider, content, ctx)
            check["fixed"] = fixed
            _save(
                letter_id,
                status="ready",
                progress=None,
                error=None,
                content=content,
                gaps=(_dedupe(gaps) or ctx.match_gaps)[:8],
                fact_check=check,
                provider=provider.name,
                model=provider.model,
            )
            bus.publish("letter_ready", {"id": letter_id, "job_id": ctx.job_id, "title": ctx.title, "company": ctx.company})
        game.award("letter_written", job_id=job_id)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.exception("Cover letter %s failed", letter_id)
        _save(letter_id, status="error", progress=None, error=str(exc))
    finally:
        _tasks.pop((db.tenant().id, letter_id), None)


MIN_BODY_WORDS = 60


async def _write_draft(provider: LLMProvider, ctx: _Context) -> CoverLetterDraft:
    """Small local models occasionally return an empty or one-line letter; ask once more before giving up."""
    for _attempt in range(2):
        draft = await provider.complete_json(
            prompts.system("cover_letter"), _draft_prompt(ctx, provider.name), CoverLetterDraft, max_tokens=2500
        )
        if word_count(" ".join(draft.paragraphs)) >= MIN_BODY_WORDS:
            return draft
        log.warning("Draft too short (%d words); retrying", word_count(" ".join(draft.paragraphs)))
    raise LLMError("The model returned an almost empty letter twice. Try again, or pick a larger model in Settings.")


async def recheck(letter_id: int, provider: LLMProvider | None = None) -> None:
    try:
        async with priority.interactive():
            provider = provider or llm.get_provider()
            if provider is None:
                raise LLMError("Fact-checking needs an AI provider. Set one up in Settings → AI oracle.")
            ctx = _context(letter_id)
            content = get(letter_id)["content"]
            check = await fact_check(provider, content, ctx)
            _save(letter_id, status="ready", progress=None, fact_check=check)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.exception("Fact check for letter %s failed", letter_id)
        _save(letter_id, status="ready", progress=None, error=f"Fact check failed: {exc}")
    finally:
        _tasks.pop((db.tenant().id, letter_id), None)


async def fact_check(provider: LLMProvider, content: str, ctx: _Context) -> dict:
    issues = number_issues(content, ctx.fact_sources) + placeholder_issues(content)
    ai_checked, verdict = False, ""
    try:
        result = await provider.complete_json(
            prompts.system("fact_check"),
            prompts.render(
                "fact_check", resume=ctx.resume, extra_facts=ctx.instructions or "(none)", letter=content
            ),
            FactCheck,
            max_tokens=1500,
        )
        ai_checked, verdict = True, result.verdict
        for claim in result.unsupported:
            located = _locate(claim.statement, content)
            if located:  # a "quote" that isn't actually in the letter is the checker hallucinating
                issues.append(claim.model_copy(update={"statement": located}))
    except LLMError as exc:
        log.warning("AI fact check failed; only the figure check ran: %s", exc)
    return {
        "issues": [i.model_dump() for i in _dedupe_issues(issues)[:MAX_ISSUES]],
        "verdict": verdict,
        "ai_checked": ai_checked,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "stale": False,
    }


def _draft_prompt(ctx: _Context, provider_name: str = "") -> str:
    target, paragraphs = LENGTHS.get(ctx.length, LENGTHS["standard"])
    words = round(target * LENGTH_BOOST.get(provider_name, 1.0) / 10) * 10
    notes = (
        f'Notes from the candidate (facts stated here are true; follow these requests): "{ctx.instructions}"'
        if ctx.instructions
        else ""
    )
    return prompts.render(
        "cover_letter",
        tone=TONES.get(ctx.tone, TONES["warm"]),
        words=words,
        min_words=int(words * 0.8),
        paragraphs=paragraphs,
        instructions=notes,
        fit_notes=ctx.fit_notes,
        known_gaps=ctx.known_gaps,
        preferences=ctx.preferences,
        resume=ctx.resume,
        title=ctx.title,
        company=ctx.company,
        location=ctx.location,
        description=ctx.posting,
    )


def _revise_prompt(ctx: _Context, letter: str, issues: list[dict]) -> str:
    problems = "\n".join(
        f'- "{i["statement"]}": {i["reason"]}' + (f" Suggested fix: {i['suggestion']}" if i["suggestion"] else "")
        for i in issues
    )
    return prompts.render(
        "revise_letter",
        issues=problems,
        letter=letter,
        resume=ctx.resume,
        extra_facts=ctx.instructions or "(none)",
        title=ctx.title,
        company=ctx.company,
    )


# ---------- deterministic checks ----------

_NUMBER_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|percent\b|[kK]\b|\+)?")
_PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{2,40}\]")


def _normalize_number(raw: str) -> str | None:
    text = raw.strip().lower()
    for token in ("$", ",", "percent", "%", "+"):
        text = text.replace(token, "")
    text = text.strip()
    if len(text) > 1 and text.startswith("0") and "." not in text:
        return text  # "010" is an ID or code fragment, not ten
    multiplier = 1
    if text.endswith("k"):
        text, multiplier = text[:-1].strip(), 1000
    try:
        return f"{float(text) * multiplier:g}"
    except ValueError:
        return None


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


_URL_RE = re.compile(r"https?://\S+|www\.\S+|\b[\w-]+\.(?:com|net|org|io)/\S*")


def _figures(text: str) -> set[str]:
    # Phone numbers, emails and links are not facts: "(555) 010-2233" must not vouch for "10 years".
    text = _URL_RE.sub(" ", EMAIL_RE.sub(" ", PHONE_RE.sub(" ", text)))
    return {n for n in (_normalize_number(m) for m in _NUMBER_RE.findall(text)) if n}


def number_issues(letter: str, sources: str) -> list[UnsupportedClaim]:
    """Any figure in the letter must come from the resume, the user's notes or the posting."""
    known = _figures(sources)
    issues = []
    for sentence in _sentences(letter):
        for raw in _NUMBER_RE.findall(sentence):
            value = _normalize_number(raw)
            if value is None or value in known or value in ("0", "1"):
                continue
            issues.append(
                UnsupportedClaim(
                    statement=sentence,
                    reason=f'The figure "{raw.strip()}" isn\'t in your resume or the job posting.',
                )
            )
            break  # one flag per sentence is enough
    return issues


def placeholder_issues(letter: str) -> list[UnsupportedClaim]:
    return [
        UnsupportedClaim(statement=s, reason=f"Template placeholder {m.group(0)} needs real text.")
        for s in _sentences(letter)
        if (m := _PLACEHOLDER_RE.search(s))
    ]


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(re.sub(r"[–—]", "-", text).split())


def _locate(statement: str, letter: str) -> str | None:
    """Return the statement as it appears in the letter, or the closest sentence, or None."""
    needle = _norm(statement).strip(' ".')
    if len(needle) < 8:
        return None
    if needle in _norm(letter):
        return statement.strip().strip('"')
    want = set(re.findall(r"[a-z0-9]+", needle))
    best, best_score = None, 0.0
    for sentence in _sentences(letter):
        have = set(re.findall(r"[a-z0-9]+", _norm(sentence)))
        score = len(want & have) / max(1, len(want))
        if score > best_score:
            best, best_score = sentence, score
    return best if best_score >= 0.6 else None


def _dedupe_issues(issues: list[UnsupportedClaim]) -> list[UnsupportedClaim]:
    kept: list[UnsupportedClaim] = []
    for issue in issues:
        key = _norm(issue.statement)
        if not any(key in _norm(k.statement) or _norm(k.statement) in key for k in kept):
            kept.append(issue)
    return kept


# ---------- formatting ----------

_SIGN_OFFS = ("sincerely", "best", "best regards", "regards", "kind regards", "warm regards", "warmly",
              "respectfully", "thank you", "thanks", "cheers", "yours truly", "all the best")  # fmt: skip
_MARKDOWN_RE = re.compile(r"\*\*|__|^#+\s*|^[-•*]\s+", re.MULTILINE)


def _is_sign_off(text: str, signature: str) -> bool:
    t = text.strip().lower().rstrip(",.! ")
    if signature and t == signature.lower():
        return True
    return any(t == s or re.fullmatch(rf"{s},\s*\S+(\s+\S+){{0,3}}", t) for s in _SIGN_OFFS)


_LEGAL_SUFFIX = r",?\s+(?:inc|llc|ltd|corp|corporation|co|plc|gmbh)\.?"
_GREETING_SUFFIX_RE = re.compile(_LEGAL_SUFFIX + r"(?=\s+hiring\b)", re.IGNORECASE)
_TRAILING_SUFFIX_RE = re.compile(_LEGAL_SUFFIX + r"$", re.IGNORECASE)


def display_company(company: str) -> str:
    """How a person would say it: "CACI International Inc" → "CACI International"."""
    return _TRAILING_SUFFIX_RE.sub("", company.strip())


def _fill_placeholders(text: str, company: str) -> str:
    text = re.sub(r"\[(?:company(?: name)?|organization|employer)\]", company or "your team", text, flags=re.I)
    return re.sub(r"\[(?:hiring manager(?:'s name)?|recipient(?:'s name)?)\]", "Hiring Team", text, flags=re.I)


def render_text(draft: CoverLetterDraft, ctx: _Context) -> str:
    """Assemble the letter as plain text: greeting, body paragraphs, sign-off and name."""
    company = display_company(ctx.company)
    paragraphs: list[str] = []
    for block in draft.paragraphs:
        for chunk in re.split(r"\n\s*\n", block):
            chunk = " ".join(_MARKDOWN_RE.sub("", chunk).split())
            if chunk:
                paragraphs.append(_fill_placeholders(chunk, company))
    # Models sometimes repeat the greeting or the sign-off inside the body.
    if paragraphs and re.match(r"(dear|hello|hi|to whom)\b", paragraphs[0], re.I) and len(paragraphs[0]) < 90:
        paragraphs.pop(0)
    while paragraphs and _is_sign_off(paragraphs[-1], ctx.signature):
        paragraphs.pop()

    fallback_greeting = f"Dear {company} Hiring Team," if company else "Dear Hiring Team,"
    greeting = _GREETING_SUFFIX_RE.sub("", _fill_placeholders(" ".join(draft.greeting.split()), company))
    if not greeting or "[" in greeting:
        greeting = fallback_greeting

    closing = " ".join(draft.closing.split())
    if closing and not _is_sign_off(closing, ""):
        paragraphs.append(closing)  # the model put a closing sentence there; keep it as body text
        closing = ""
    # Keep only the sign-off phrase: models often write "Sincerely, Alex Rivera" and the name is added below.
    phrase = re.match(rf"({'|'.join(sorted(_SIGN_OFFS, key=len, reverse=True))})\b", closing, re.IGNORECASE)
    closing = (phrase.group(1)[0].upper() + phrase.group(1)[1:] if phrase else "Sincerely") + ","
    sign = f"{closing}\n{ctx.signature}" if ctx.signature else closing
    return "\n\n".join([greeting, *paragraphs, sign])


def word_count(content: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][\w'’-]*", content))


# ---------- helpers ----------


def _bullets(items: list[str] | None) -> str:
    return "\n".join(f"- {item}" for item in items or []) or "- (none noted)"


def _describe_preferences(prefs: dict) -> str:
    parts = [f"Work modes: {', '.join(prefs.get('work_modes') or []) or 'not specified'}"]
    if prefs.get("locations"):
        parts.append("Preferred locations: " + ", ".join(prefs["locations"]))
    if prefs.get("willing_to_relocate"):
        parts.append("Willing to relocate")
    if prefs.get("notes"):
        parts.append(f"What matters to them: {prefs['notes']}")
    return "\n".join(parts)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = _norm(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _save(letter_id: int, **fields: object) -> None:
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:  # deleted while we were working
            return
        for key, value in fields.items():
            setattr(letter, key, value)
    _publish(letter_id)


def _progress(letter_id: int, text: str, status: str | None = None) -> None:
    _save(letter_id, progress=text, **({"status": status} if status else {}))


def _publish(letter_id: int) -> None:
    with session_scope() as s:
        letter = s.get(CoverLetter, letter_id)
        if letter is None:
            return
        job = s.get(Job, letter.job_id)
        data = {
            "id": letter.id,
            "job_id": letter.job_id,
            "status": letter.status,
            "progress": letter.progress,
            "title": job.title if job else "",
            "company": job.company if job else "",
        }
    bus.publish("letter", data)
