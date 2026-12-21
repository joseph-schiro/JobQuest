"""The Forge: a resume tailored to one job, built only from the user's real resume.

When the user's resume is a Word file, the Forge edits THAT document in place (see forge_docx.py): only
summary, bullet and skills lines are reworded, and everything else (name, contact details, headings,
dates, fonts, layout) stays exactly as they made it. The user can switch each change off.

Otherwise (a PDF or pasted text) it rebuilds the resume, following the original's own section order
and headings, always under the user's name and contact details, with untailored sections (projects,
volunteering, awards...) copied as written.

Either way the AI rewords; it may not invent. Checks back that up:
  - every figure in the result must appear in the original resume (same check the cover letters use)
  - listed skills must actually appear in the resume text (others are dropped, and the user is told)
  - job titles, companies, dates, schools and certifications must be the resume's own
"""

from __future__ import annotations

import io
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Annotated

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.shared import Inches, Pt, RGBColor
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import config, db, prompts, settings
from ..db import Base, session_scope
from ..llm import LLMProvider
from ..models import Job, Profile, utcnow
from ..schemas import StrList, Text
from . import forge_docx, game
from .letters import number_issues
from .profile import contact_info
from .resume import BULLET_GLYPH, DEFAULT_SECTIONS, extract_contact
from .resume import layout as resume_layout

log = logging.getLogger(__name__)

MAX_RESUME_CHARS = 12000
MIN_OVERLAP = 0.8  # share of the analyzed resume's words the saved Word file must contain
MUTED = RGBColor(0x55, 0x55, 0x55)
LINE_MODES = ("inplace", "lines")  # tailored line by line: their own Word file, or their text resume's own lines
HEADING_COLOR = RGBColor(0x2A, 0x1E, 0x48)


class TailoredResume(Base):
    __tablename__ = "tailored_resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True, index=True)
    data: Mapped[dict] = mapped_column(JSON)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Role(BaseModel):
    title: Text = Field(default="", description="Exactly as written in the resume")
    company: Text = Field(default="", description="Exactly as written in the resume")
    dates: Text = Field(default="", description="Exactly as written in the resume")
    bullets: StrList = Field(default_factory=list, description="As many bullets as the role has in the resume, most relevant to this job first, reworded from its own facts")


class Forged(BaseModel):
    headline: Text = Field(default="", description="One line under the name, aimed at this job, true to the resume")
    summary: Text = Field(default="", description="3-4 sentence professional summary tailored to this job, using only resume facts")
    skills: StrList = Field(default_factory=list, description="Up to 16 skills from the resume, most relevant to this job first")
    experience: list[Role] = Field(default_factory=list, description="Every role from the resume, most recent first")
    education: StrList = Field(default_factory=list, description="Education lines exactly as in the resume")
    certifications: StrList = Field(default_factory=list, description="Certifications/licenses exactly as in the resume")
    matched: StrList = Field(default_factory=list, description="Job requirements this resume now clearly shows")
    missing: StrList = Field(default_factory=list, description="Job requirements the resume can't honestly claim")


def _line_number(value: object) -> int:
    found = re.search(r"\d+", str(value))
    return int(found.group(0)) if found else -1


class LineEdit(BaseModel):
    n: Annotated[int, BeforeValidator(_line_number)] = Field(description="The line number shown in [n]")
    text: Text = Field(default="", description="The reworded line")


class ForgedEdits(BaseModel):
    edits: list[LineEdit] = Field(default_factory=list)
    matched: StrList = Field(default_factory=list, description="Job requirements the resume now clearly shows")
    missing: StrList = Field(default_factory=list, description="Job requirements the resume can't honestly claim")


class EditCheck(BaseModel):
    n: Annotated[int, BeforeValidator(_line_number)] = -1
    adds_claim: bool = False
    claim: Text = Field(default="", description="What the new line claims that the original doesn't, in a few words")
    drops_claim: bool = False
    dropped: Text = Field(default="", description="What the original says that the new line leaves out, in a few words")


class EditChecks(BaseModel):
    checks: list[EditCheck] = Field(default_factory=list)


class CannotEditInPlace(Exception):
    """The Word file can't be tailored in place; the message says why (shown with the rebuilt version)."""


class StaleResume(ValueError):
    """The Word file a tailored resume was made from has since been replaced."""


def resume_dir() -> Path:
    return db.tenant().folder / "resume"  # each person's own, on a shared host


def _saved_name(filename: str) -> str:
    """The name an uploaded resume is kept under (see api.squire.save_resume_file)."""
    return "".join(c for c in filename if c not in '<>:"/\\|?*').strip()[-120:]


def _job_text(job: Job) -> str:
    brief = job.brief or {}
    lines = [f"{job.title} at {job.company}"]
    for label, key in (("Must have", "must_have"), ("Nice to have", "nice_to_have"), ("Tools", "tools"), ("Duties", "responsibilities")):
        if brief.get(key):
            lines.append(f"{label}: " + "; ".join(brief[key]))
    lines.append("")
    lines.append((job.description or "")[:6000])
    return "\n".join(lines)


_on_resume = forge_docx.skill_in  # "Is this skill really on the resume?" (aliases and phrases understood)
_MONTH_WORDS = {"january": "jan", "february": "feb", "march": "mar", "april": "apr", "june": "jun", "july": "jul", "august": "aug",
                "september": "sep", "sept": "sep", "october": "oct", "november": "nov", "december": "dec"}  # fmt: skip


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9+#]+", text.lower())
    return {_MONTH_WORDS.get(w, w) for w in words if len(w) > 1 or w.isdigit()}


def _fact_issues(data: dict, resume: str) -> list[dict]:
    """Job titles, companies, dates, schools and certifications are copied from the resume, never improved."""
    source = _tokens(resume)
    issues = []
    for role in data.get("experience", []):
        for key, what in (("title", "job title"), ("company", "company name"), ("dates", "date range")):
            value = (role.get(key) or "").strip()
            if value and not _tokens(value) <= source:
                issues.append({"statement": value, "reason": f"This {what} isn't written that way in your resume"})
    for key, what in (("education", "education line"), ("certifications", "certification")):
        for value in data.get(key, []):
            if value.strip() and not _tokens(value) <= source:
                issues.append({"statement": value, "reason": f"This {what} isn't in your resume as written"})
    return issues


def check(data: dict, resume: str) -> dict:
    """Figures must come from the resume; skills must appear in it; facts must be its own."""
    text = "\n".join([data.get("headline", ""), data.get("summary", "")] + [b for r in data.get("experience", []) for b in r.get("bullets", [])])
    figure_issues = [i.model_dump() for i in number_issues(text, resume)]
    facts = _fact_issues(data, resume)
    lowered = resume.lower()
    compact = re.sub(r"[^a-z0-9+#]", "", lowered)
    kept, dropped = [], []
    for skill in data.get("skills", []):
        (kept if _on_resume(skill, lowered, compact) else dropped).append(skill)
    data["skills"] = kept
    return {"figures": figure_issues, "facts": facts, "dropped_skills": dropped, "ok": not figure_issues and not facts}


# ---------------------------------------------------------------- storage


def to_dict(row: TailoredResume | None) -> dict | None:
    if row is None:
        return None
    return {"id": row.id, "data": row.data, "checks": row.checks, "model": row.model, "created_at": row.created_at}


def _with_preview(out: dict | None) -> dict | None:
    """A rebuilt resume comes with the exact blocks the Word file will have, so the page shows the real thing;
    an in-place one says if its Word file has changed since (then it needs re-forging)."""
    if out and out["data"].get("mode") in LINE_MODES:
        out["stale"] = stale_reason(out["data"]) if out["data"]["mode"] == "inplace" else ""
    elif out:
        out["preview"] = [{"kind": kind, "text": text} for kind, text in _blocks(out["data"], contact_for_export())]
    return out


def get(job_id: int) -> dict | None:
    with session_scope() as s:
        out = to_dict(s.scalar(select(TailoredResume).where(TailoredResume.job_id == job_id)))
    return _with_preview(out)


def set_edit(job_id: int, n: int, on: bool) -> dict | None:
    """Switch one reworded line on or off."""
    with session_scope() as s:
        row = s.scalar(select(TailoredResume).where(TailoredResume.job_id == job_id))
        if row is None or row.data.get("mode") not in LINE_MODES:
            return None
        row.data = {**row.data, "edits": [dict(e, on=on) if e.get("n") == n else e for e in row.data.get("edits", [])]}
        s.flush()
        return to_dict(row)


# ---------------------------------------------------------------- forging


async def forge(provider: LLMProvider, job_id: int) -> dict:
    with session_scope() as s:
        job = s.get(Job, job_id)
        profile = s.get(Profile, 1)
        if job is None:
            raise ValueError("Job not found")
        if profile is None or not profile.resume_text:
            raise ValueError("Upload your resume first (Character page).")
        s.expunge(job)
        full = unicodedata.normalize("NFKC", profile.resume_text)  # resumes read before 0.7 can hold PDF ligatures
        uploaded = profile.resume_filename or ""
        gaps = "; ".join((job.match_detail or {}).get("gaps") or [])
    resume = full[:MAX_RESUME_CHARS]
    data: dict | None = None
    checks: dict = {}
    notice = ""
    original = forge_docx.original_file(resume_dir())
    if original is not None and original.name != _saved_name(uploaded):
        original = None  # their current resume came from a different upload (say, pasted text) than this Word file
    if original is not None:
        try:
            data, checks = await _forge_in_place(provider, original, job, full, gaps)
        except CannotEditInPlace as exc:
            notice = str(exc)
    if data is None:
        try:
            data, checks = await _forge_lines(provider, job, full, gaps, uploaded)
        except CannotEditInPlace as exc:
            notice = notice or str(exc)
    if data is None:  # nothing line-shaped to tailor: rebuild it, in their section order
        data, checks = await _forge_rebuilt(provider, job, resume, gaps)
    if notice:
        data["notice"] = notice
    with session_scope() as s:
        row = s.scalar(select(TailoredResume).where(TailoredResume.job_id == job_id))
        if row is None:
            row = TailoredResume(job_id=job_id, data=data, checks=checks, model=provider.model)
            s.add(row)
        else:
            row.data, row.checks, row.model, row.created_at = data, checks, provider.model, utcnow()
        s.flush()
        out = to_dict(row)
    game.award("resume_forged", job_id=job_id)
    return _with_preview(out)  # type: ignore[return-value]


async def _forge_in_place(provider: LLMProvider, original: Path, job: Job, full: str, gaps: str) -> tuple[dict, dict]:
    raw = original.read_bytes()
    try:
        lines = forge_docx.read_lines(raw)
        text = forge_docx.full_text(raw)
    except Exception as exc:
        log.warning("Couldn't read %s for in-place tailoring: %s", original.name, exc)
        raise CannotEditInPlace("JobQuest couldn't open your Word file, so this copy is built from its text instead.") from exc
    if forge_docx.overlap(full, text) < MIN_OVERLAP:
        raise CannotEditInPlace(
            "Your saved Word file doesn't match the resume JobQuest analyzed, so this copy is built from your resume's text. "
            "Upload your current resume as a Word file to tailor it in place."
        )
    if not any(line.editable for line in lines):
        raise CannotEditInPlace(
            "Your Word file keeps its text where JobQuest can't safely edit it (text boxes, links or fields), so this copy is built from its text instead."
        )
    edits = await _ai_edits(provider, job, lines, full, gaps)
    data = {"mode": "inplace", "source": original.name, "fingerprint": forge_docx.fingerprint(raw), "lines": forge_docx.snapshot(lines)}
    return data | edits["data"], edits["checks"]


async def _forge_lines(provider: LLMProvider, job: Job, full: str, gaps: str, uploaded: str) -> tuple[dict, dict]:
    """A text or PDF resume, tailored the same way: its own lines, in its own order, a few of them reworded."""
    lines = forge_docx.read_text_lines(full)
    if not any(line.editable for line in lines):
        raise CannotEditInPlace("JobQuest couldn't find summary, bullet or skills lines in your resume's text, so this is a rebuilt version.")
    edits = await _ai_edits(provider, job, lines, full, gaps)
    data = {"mode": "lines", "source": uploaded, "lines": forge_docx.snapshot(lines)}
    return data | edits["data"], edits["checks"]


async def _ai_edits(provider: LLMProvider, job: Job, lines: list[forge_docx.Line], full: str, gaps: str) -> dict:
    """The AI rewords editable lines; the code checks every rewrite; the AI double-checks what's left."""
    result = await provider.complete_json(
        prompts.system("forge_edits"),
        prompts.render("forge_edits", job=_job_text(job), gaps=gaps or "none listed", outline=forge_docx.outline(lines)[:MAX_RESUME_CHARS]),
        ForgedEdits,
        max_tokens=3500,
    )
    lowered = full.lower()
    compact = re.sub(r"[^a-z0-9+#]", "", lowered)
    kept, rejected = forge_docx.validate(
        [e.model_dump() for e in result.edits], lines, full, skill_ok=lambda s: _on_resume(s, lowered, compact), job_text=_job_text(job)
    )
    lists = {line.n for line in lines if line.kind == "list"}  # skills lists were checked word by word already
    kept, held = await _double_check(provider, kept, skip=lists)
    return {
        "data": {"edits": kept, "matched": result.matched, "missing": result.missing},
        "checks": {"ok": True, "figures": [], "facts": [], "dropped_skills": [], "rejected": rejected + held},
    }


async def _double_check(provider: LLMProvider, kept: list[dict], skip: set[int]) -> tuple[list[dict], list[dict]]:
    """A second look at each reworded line: does it claim more than the original? Those are held back.
    The code's checks catch invented figures, tools and copied duties; this catches the quieter stretches."""
    pairs = [e for e in kept if e["n"] not in skip]
    if not pairs:
        return kept, []
    try:
        result = await provider.complete_json(
            prompts.system("forge_verify"),
            prompts.render("forge_verify", pairs="\n\n".join(f"[{e['n']}]\nBEFORE: {e['before']}\nAFTER: {e['after']}" for e in pairs)),
            EditChecks,
            max_tokens=1500,
        )
    except Exception as exc:  # the line-by-line checks already passed; don't lose the work over a hiccup
        log.warning("Forge double-check failed: %s", exc)
        return kept, []
    flagged: dict[int, str] = {}
    for c in result.checks:
        if c.n in skip or c.n in flagged:
            continue
        if c.adds_claim:
            flagged[c.n] = f"it claims more than your original line ({c.claim or 'something new'})"
        elif c.drops_claim:
            flagged[c.n] = f"it leaves out something your original line says ({c.dropped or 'part of it'})"
    held = [{**{k: e[k] for k in ("n", "before", "after")}, "reason": flagged[e["n"]]} for e in kept if e["n"] in flagged]
    return [e for e in kept if e["n"] not in flagged], held


async def _forge_rebuilt(provider: LLMProvider, job: Job, resume: str, gaps: str) -> tuple[dict, dict]:
    result = await provider.complete_json(
        prompts.system("forge"),
        prompts.render("forge", job=_job_text(job), resume=resume, gaps=gaps or "none listed"),
        Forged,
        max_tokens=4000,
    )
    data = result.model_dump() | {"mode": "rebuilt", "layout": resume_layout(resume)}
    for role in data["experience"]:  # a small model sometimes leaves stray JSON scraps in a list
        role["bullets"] = [b for b in role["bullets"] if len(re.findall(r"[A-Za-z]", b)) >= 3]
    return data, check(data, resume)


# ---------------------------------------------------------------- the finished resume


def _inplace_source(data: dict) -> bytes:
    """The Word file an in-place resume was forged from, if it's still exactly that file."""
    path = resume_dir() / data.get("source", "")
    if not data.get("source") or not path.is_file():
        raise StaleResume("Your Word resume is no longer saved in JobQuest (a newer upload replaced it). Re-forge to tailor your current resume.")
    raw = path.read_bytes()
    if forge_docx.fingerprint(raw) != data.get("fingerprint"):
        raise StaleResume("Your resume file changed since this was forged. Re-forge to tailor the new version.")
    return raw


def stale_reason(data: dict) -> str:
    try:
        _inplace_source(data)
    except StaleResume as exc:
        return str(exc)
    return ""


def _inplace_bytes(data: dict) -> bytes:
    return forge_docx.apply(_inplace_source(data), data.get("edits") or [])


def build_docx(data: dict, contact: dict) -> bytes:
    """The tailored resume as a Word file: their own document with the changes, their own lines in a clean
    layout, or (for old and fallback results) the rebuilt layout."""
    if data.get("mode") == "inplace":
        return _inplace_bytes(data)
    if data.get("mode") == "lines":
        return lines_docx(forge_docx.apply_to_lines(data.get("lines") or [], data.get("edits") or []))
    return resume_docx(data, contact)


def build_text(data: dict, contact: dict) -> str:
    if data.get("mode") == "inplace":
        return forge_docx.full_text(_inplace_bytes(data)) + "\n"
    if data.get("mode") == "lines":
        return "\n".join(line["text"] for line in forge_docx.apply_to_lines(data.get("lines") or [], data.get("edits") or [])) + "\n"
    return as_text(data, contact)


def lines_docx(lines: list[dict]) -> bytes:
    """A text resume's own lines, in its own order, as a clean Word file."""
    document = docx.Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(0.7)
    section.left_margin = section.right_margin = Inches(0.8)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(3)
    width = section.page_width - section.left_margin - section.right_margin
    for line in lines:
        kind, text = line.get("kind"), line.get("text", "")
        if kind == "bullet":
            bullet = BULLET_GLYPH.match(text)
            p = document.add_paragraph(text[bullet.end() :] if bullet else text, style="List Bullet")
            p.paragraph_format.space_after = Pt(1)
            continue
        p = document.add_paragraph()
        if kind == "role" and "\t" in text:
            p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)  # dates against the right margin
            title, dates = text.split("\t", 1)
            p.add_run(title).bold = True
            p.add_run("\t" + dates).font.color.rgb = MUTED
        else:
            run = p.add_run(text)
            if kind == "name":
                run.bold, run.font.size = True, Pt(20)
            elif kind == "contact":
                run.font.size, run.font.color.rgb = Pt(9.5), MUTED
            elif kind == "heading":
                run.bold, run.font.size, run.font.color.rgb = True, Pt(10.5), HEADING_COLOR
                p.paragraph_format.space_before = Pt(8)
            elif kind == "role":
                run.bold = True
            elif kind == "meta":
                run.italic = True
        if kind == "role":
            p.paragraph_format.space_before = Pt(4)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _blocks(data: dict, contact: dict) -> list[tuple[str, str]]:
    """A rebuilt resume as (kind, text) blocks, in the original resume's own section order and headings."""
    look = data.get("layout") or {}
    reliable = bool(look.get("reliable"))
    sections = look.get("sections") if reliable else DEFAULT_SECTIONS
    out: list[tuple[str, str]] = []
    if (contact.get("name") or "").strip():
        out.append(("name", contact["name"].strip()))
    details = [contact.get("location"), contact.get("phone"), contact.get("email"), *(contact.get("links") or [])]
    line = "  ·  ".join(d.strip() for d in details if d and d.strip())
    if line:
        out.append(("contact", line))
    if data.get("headline") and (look.get("has_title", True) or not reliable):
        out.append(("headline", data["headline"]))
    done: set[str] = set()

    def body_for(keys: list[str]) -> list[tuple[str, str]]:
        body: list[tuple[str, str]] = []
        for key in keys:
            if key in done:
                continue
            done.add(key)
            if key == "summary" and data.get("summary"):
                body.append(("para", data["summary"]))
            elif key == "skills" and data.get("skills"):
                style = look.get("skills_style") or " · "
                body += [("bullet", s) for s in data["skills"]] if style == "bullets" else [("para", style.join(data["skills"]))]
            elif key == "experience":
                for role in data.get("experience", []):
                    body.append(("role", " | ".join(x for x in (role.get("title"), role.get("company"), role.get("dates")) if x)))
                    body += [("bullet", b) for b in role.get("bullets", [])]
                    body.append(("gap", ""))
            elif key in ("education", "certifications"):
                body += [("line", item) for item in data.get(key, [])]
        return body

    for section in sections or []:
        if section.get("kind") == "extra":
            if section.get("lines"):
                out.append(("heading", section["heading"]))
                for text in section["lines"]:
                    bullet = BULLET_GLYPH.match(text)
                    out.append(("bullet", text[bullet.end() :]) if bullet else ("line", text))
            continue
        body = body_for(section.get("keys") or [])
        if body:
            out.append(("heading", section["heading"] if reliable else section["heading"].upper()))
            out += body
    # Tailored content the original had no section for. (No summary section in their format: none added.)
    for key in ("skills", "experience", "education", "certifications"):
        body = body_for([key])
        if body:
            out.append(("heading", key.upper()))
            out += body
    return [b for i, b in enumerate(out) if b[0] != "gap" or (i + 1 < len(out) and out[i + 1][0] != "heading")]


def as_text(data: dict, contact: dict) -> str:
    lines: list[str] = []
    for kind, text in _blocks(data, contact):
        if kind == "heading":
            lines += ["", text]
        elif kind == "bullet":
            lines.append(f"• {text}")
        else:
            lines.append(text)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def resume_docx(data: dict, contact: dict) -> bytes:
    document = docx.Document()
    for section in document.sections:
        section.top_margin = section.bottom_margin = Inches(0.7)
        section.left_margin = section.right_margin = Inches(0.8)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(3)

    def para(text: str, *, size: float | None = None, bold: bool = False, color: RGBColor | None = None, after: float | None = None,
             before: float | None = None, bullet: bool = False) -> None:  # fmt: skip
        p = document.add_paragraph(style="List Bullet" if bullet else None)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = p.add_run(text)
        run.bold = bold
        if size:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.rgb = color
        if after is not None:
            p.paragraph_format.space_after = Pt(after)
        if before is not None:
            p.paragraph_format.space_before = Pt(before)

    for kind, text in _blocks(data, contact):
        if kind == "name":
            para(text, size=20, bold=True, after=0)
        elif kind == "contact":
            para(text, size=9.5, color=MUTED, after=2)
        elif kind == "headline":
            para(text, size=11.5, bold=True, after=4)
        elif kind == "heading":
            para(text, size=10.5, bold=True, color=HEADING_COLOR, before=8, after=2)
        elif kind == "para":
            para(text, after=4)
        elif kind == "role":
            para(text, bold=True, after=1)
        elif kind == "bullet":
            para(text, bullet=True, after=1)
        elif kind == "line":
            para(text, after=1)
        elif kind == "gap":
            document.add_paragraph().paragraph_format.space_after = Pt(2)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def filename(job: Job, contact: dict) -> str:
    raw = f"{contact.get('name') or 'Resume'} - {job.company} - {job.title}"
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", raw)
    return re.sub(r"\s+", " ", safe)[:120].strip() + ".docx"


def contact_for_export() -> dict:
    """Contact details for a rebuilt resume's header. Never nameless when the resume or the Squire knows the name."""
    with session_scope() as s:
        profile = s.get(Profile, 1)
        contact = dict(contact_info(profile)) if profile else {}
        text = (profile.resume_text or "") if profile else ""
    found = extract_contact(text)
    facts = settings.get("applicant") or {}
    if not (contact.get("name") or "").strip():
        typed = " ".join(str(facts.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
        contact["name"] = typed or found["name"]
    for key in ("email", "phone"):
        if not (contact.get(key) or "").strip():
            contact[key] = found[key] or str(facts.get(key) or "")
    if not contact.get("links"):
        contact["links"] = found["links"]
    return contact
