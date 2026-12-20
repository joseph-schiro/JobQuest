"""Extract plain text from an uploaded resume (PDF, DOCX, TXT/MD)."""

from __future__ import annotations

import io
import re
import unicodedata
from pathlib import Path

import docx
from pypdf import PdfReader

SUPPORTED = {".pdf", ".docx", ".txt", ".md"}
MAX_CHARS = 30_000


class ResumeError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise ResumeError(f"Unsupported file type '{suffix}'. Use PDF, DOCX, or TXT.")
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif suffix == ".docx":
        document = docx.Document(io.BytesIO(data))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        text = "\n".join(parts)
    else:
        text = data.decode("utf-8", errors="replace")

    text = unicodedata.normalize("NFKC", text)  # PDFs hand back ligatures ("staﬀ"), which keyword matching misses
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 200:
        raise ResumeError(
            "Couldn't read much text from that file. If it's a scanned PDF, export it as DOCX or a text-based PDF."
        )
    return text[:MAX_CHARS]


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?:\+?1[\s.-]?)?\(?\b\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
_LINK_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[\w%-]+|github\.com/[\w-]+)/?", re.IGNORECASE)


def extract_contact(text: str) -> dict:
    """Best-effort contact details for a letter header. Contact info sits at the top of a resume."""
    head = text[:1500]
    email = EMAIL_RE.search(head) or EMAIL_RE.search(text)
    phone = PHONE_RE.search(head)
    links = list(dict.fromkeys(m.rstrip("/") for m in _LINK_RE.findall(text)))[:3]
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")

    def looks_like_name(candidate: str) -> bool:
        return (
            2 <= len(candidate.split()) <= 4
            and not re.search(r"[\d@|:/]", candidate)
            and candidate.upper() not in ("RESUME", "CURRICULUM VITAE")
        )

    # "Jordan Example | jordan@example.com | 303-555-0100": the name is the first piece.
    candidates = [first_line, re.split(r"\s*[|•·,–—]\s*|\s{3,}", first_line)[0].strip()]
    return {
        "name": next((c for c in candidates if looks_like_name(c)), ""),
        "email": email.group(0) if email else "",
        "phone": phone.group(0).strip() if phone else "",
        "links": links,
    }


# ---------------------------------------------------------------- the resume's own layout

_SECTION_STEMS = (
    ("summary", r"summary|profile|objective|about me|overview|introduction|qualification"),
    ("skills", r"skill|competenc|expertise|technolog|proficienc|strengths|tools"),
    ("experience", r"experience|employment|work history|career history|professional history"),
    ("education", r"education|academic"),
    ("certifications", r"certif|licen[cs]e|credential"),
)
_EXTRA_STEMS = (
    r"project|volunteer|communit|award|honou?r|scholarship|achievement|accomplishment|publication|activit|leadership|language|"
    r"interest|hobb|reference|affiliation|membership|organi[sz]ation|coursework|workshop|conference|presentation|patent|research|"
    r"portfolio|military|clearance|additional|development|service"
)
DEFAULT_SECTIONS = [
    {"kind": "known", "keys": [key], "heading": heading, "lines": []}
    for key, heading in (("summary", "Summary"), ("skills", "Skills"), ("experience", "Experience"), ("education", "Education"), ("certifications", "Certifications"))
]  # fmt: skip
BULLET_GLYPH = re.compile(r"^\s*[•●○◦▪■□➢➤►✓✔*\-–]\s*")  # incl. Symbol-font bullets from PDFs
_CONTACTISH = re.compile(r"@|https?://|www\.|linkedin|github|\d{3}\D{0,3}\d{3}\D?\d{4}|\b[A-Z][a-z]+,\s*[A-Z]{2}\b")


def section_heading(line: str) -> tuple[str, list[str]] | None:
    """('known', keys), ('extra', []) or ('unknown', []) when the line is a section heading."""
    text = line.strip().rstrip(":").strip()
    words = text.split()
    if not words or len(words) > 6 or re.search(r"\d|@|[.,;]$", text):
        return None
    if text.count(",") >= 2 or re.search(r",\s*[A-Z]{2}\b", text):
        return None  # "Hudson Valley Community Services, Albany, NY" is an employer, not a section
    caps = text.isupper()
    titled = all(w[:1].isupper() or w.lower() in ("&", "and", "of", "the", "/") for w in words)
    if not (caps or titled):
        return None
    low = text.lower()
    keys = [key for key, stem in _SECTION_STEMS if re.search(rf"\b(?:{stem})", low)]
    extra = re.search(rf"\b(?:{_EXTRA_STEMS})", low)
    if keys and not (extra and keys == ["experience"]):  # "Volunteer Experience" is its own section
        return ("known", keys)
    if extra:
        return ("extra", [])
    return ("unknown", []) if caps and len(words) <= 4 else None


def layout(text: str) -> dict:
    """The resume's sections in its own order, with its own headings, so a rebuilt resume can follow them.

    Sections JobQuest doesn't tailor (projects, volunteering, awards...) keep their lines as written.
    `reliable` is False when too few headings were found to trust; then the default order is used.
    """
    sections: list[dict] = []
    top: list[str] = []
    current: dict | None = None
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        found = section_heading(line)
        if found and found[0] == "unknown" and (current is None or "experience" in current["keys"]):
            found = None  # an all-caps name up top, or an all-caps job title, isn't a section
        if found:
            kind, keys = found
            if kind == "known" and seen.intersection(keys):
                kind, keys = "extra", []  # a second experience section stays as written
            current = {"kind": "known" if kind == "known" else "extra", "keys": keys, "heading": line.rstrip(":").strip(), "lines": []}
            seen.update(keys)
            sections.append(current)
        elif current is None:
            top.append(line)
        else:
            current["lines"].append(line)
    reliable = sum(1 for s in sections if s["kind"] == "known") >= 2
    skills = next((s["lines"] for s in sections if "skills" in s["keys"]), [])
    joined = " ".join(skills)
    if sum(1 for ln in skills if BULLET_GLYPH.match(ln)) >= 3:
        skills_style = "bullets"
    else:
        skills_style = next((sep for mark, sep in (("|", " | "), ("•", " • "), ("·", " · "), (",", ", ")) if mark in joined), " · ")
    for s in sections:
        if s["kind"] == "known":
            s["lines"] = []  # tailored content replaces these; only untailored sections keep their text
    has_title = any(not _CONTACTISH.search(ln) and not re.search(r"\d", ln) for ln in top[1:3])
    return {
        "reliable": reliable,
        "sections": sections if reliable else DEFAULT_SECTIONS,
        "has_title": has_title if reliable else True,
        "skills_style": skills_style,
    }
