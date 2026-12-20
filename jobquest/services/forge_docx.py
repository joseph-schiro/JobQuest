"""Tailoring that keeps the user's own resume: edit their Word file's lines in place.

The AI may only reword lines that read like summary sentences, bullet points or skills lists. Names,
contact details, headings, job titles, companies, locations, dates and education lines are locked, and
so is anything with fields, tracked changes, links or pictures in it. Each rewrite must stay close to
the original length (so the page layout survives), may not introduce figures, tools or skills the resume
doesn't contain, and the whole document may only grow a little. The new words take the place of the
line's main run, so its font, size, color, bullets, spacing and indentation are untouched; a typed
bullet symbol or a bold "Label:" at the start of the line stays exactly as it was.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import docx
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from .letters import number_issues
from .resume import section_heading
from .timeline import RANGE_RE

_BULLETS = "•·▪◦●○■□➢➤►✓✔–—*-"  # the last few are Symbol-font bullets as PDFs export them
_CONTACT = re.compile(r"@|https?://|www\.|linkedin|github|\(?\b\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b", re.I)
_DATE = re.compile(r"\b(?:19|20)\d{2}\b|(?:[-–—]|\bto)\s*(?:present|current|now)\b", re.I)
_LOCATION = re.compile(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)*,\s*[A-Z]{2}\b(?:\s*\d{5})?\s*$|\b[Rr]emote\s*$")
_BULLET_PREFIX = re.compile(rf"^\s*([{_BULLETS}]\s*)")
_ONLY_BULLET = re.compile(rf"[\s{_BULLETS}]*")
_LABEL = re.compile(r"[^.!?]{2,48}[:–—-]")
_NEW_LABEL = re.compile(r"^([^.!?:–—]{2,48}?\s*[:–—])\s+")
_SCHOOL = re.compile(r"universit|college|academy|bachelor|master'?s|associate'?s|\bdegree\b|\bdiploma\b|\bgpa\b|\bb\.?s\.?\b|\bm\.?s\.?\b|\bb\.?a\.?\b", re.I)
_TERM = re.compile(r"\b(?:[A-Z]{2,}[A-Za-z0-9+#]*|[A-Z][a-z]+[A-Z][A-Za-z]*|[A-Z][A-Za-z]*\d[A-Za-z0-9]*)\b")
_CAPITALIZED = re.compile(r"\b[A-Z][a-z]{2,}\b")
_SENTENCE_START = re.compile(rf"(?:[.!?:;(\"'{_BULLETS}]\s*|^\W*)$")
_WORD = re.compile(r"[A-Za-z][A-Za-z+#'-]*")
_RUN_OK = {"rPr", "t", "tab", "br", "cr", "noBreakHyphen", "softHyphen", "lastRenderedPageBreak", "ptab"}
_HEAVY = {"drawing", "pict", "object", "fldChar", "instrText", "footnoteReference", "endnoteReference", "AlternateContent", "ruby", "sym"}

LENGTH_RANGE = (0.6, 1.25)  # a rewrite must stay within this share of the original line's length
GROWTH_BUDGET = 0.04  # ...and all rewrites together may add at most this share of the document's text


@dataclass
class Line:
    n: int  # position in document order (body paragraphs and table cells)
    text: str
    kind: str  # name, contact, heading, bullet, list, text, empty
    editable: bool
    why_locked: str = ""
    label: str = ""  # a "Label:" prefix kept in its own formatting


# ---------------------------------------------------------------- reading the document


def _paragraphs(doc: DocxDocument) -> list[Paragraph]:
    """Every paragraph in reading order, including ones inside (nested) tables and content controls."""
    out: list[Paragraph] = []

    def walk(parent, element) -> None:
        for child in element.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                out.append(Paragraph(child, parent))
            elif tag == "tbl":
                table = Table(child, parent)
                for row in table.rows:
                    for cell in row.cells:
                        walk(cell, cell._tc)
            elif tag == "sdt":
                content = child.find(qn("w:sdtContent"))
                if content is not None:
                    walk(parent, content)

    walk(doc, doc.element.body)
    seen, unique = set(), []  # merged table cells repeat the same paragraph
    for p in out:
        if id(p._p) not in seen:
            seen.add(id(p._p))
            unique.append(p)
    return unique


def _text_runs(p: Paragraph) -> list[Run]:
    return [r for r in p.runs if r.text]


def _plain(p: Paragraph) -> bool:
    """Only ordinary runs of text: nothing we'd break or duplicate by rewriting it."""
    if p._p.xpath("./w:hyperlink|./w:fldSimple|./w:ins|./w:del|./w:moveTo|./w:moveFrom|./w:smartTag|./w:customXml|./w:sdt"):
        return False
    for r in p.runs:
        for child in r._r.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag in _HEAVY or (r.text and tag not in _RUN_OK):
                return False
            if tag == "br" and child.get(qn("w:type")) in ("page", "column"):
                return False
    all_text = "".join(t.text or "" for t in p._p.xpath(".//w:t[not(ancestor::w:txbxContent)]"))
    return all_text == "".join(t.text or "" for t in p._p.xpath("./w:r/w:t"))


def _is_list_paragraph(p: Paragraph) -> bool:
    ppr = p._p.pPr
    if ppr is not None and ppr.numPr is not None:
        return True
    try:
        style = p.style
        while style is not None:
            name = (style.name or "").lower()
            spr = style.element.pPr
            if "list" in name or "bullet" in name or (spr is not None and spr.numPr is not None):
                return True
            style = style.base_style
    except Exception:  # odd or missing styles part
        return False
    return False


def _style_name(p: Paragraph) -> str:
    try:
        return (p.style.name or "").lower() if p.style is not None else ""
    except Exception:  # odd or missing styles part
        return ""


def _is_heading_style(p: Paragraph) -> bool:
    return _style_name(p).startswith(("heading", "title", "subtitle"))


def _looks_like_heading(text: str) -> bool:
    words = text.split()
    if not words or len(words) > 4 or text.rstrip().endswith((".", ";", ",")):
        return False
    return text.isupper() or all(w[:1].isupper() for w in words if w[:1].isalpha())


def _signature(r: Run) -> tuple:
    f = r.font
    try:
        color = str(f.color.rgb) if f.color is not None and f.color.type is not None else None
    except Exception:
        color = None
    try:
        style = r.style.style_id if r.style is not None else None
    except Exception:
        style = None
    return (bool(r.bold), bool(r.italic), bool(r.underline), f.name, f.size, color, bool(f.all_caps), bool(f.small_caps), bool(f.strike),
            bool(f.superscript), bool(f.subscript), style)  # fmt: skip


def _layout(p: Paragraph) -> tuple[list[Run], list[Run], list[Run]]:
    """Split a line's runs into (bullet-symbol runs, "Label:" runs, body runs)."""
    runs = _text_runs(p)
    lead = []
    for r in runs:
        if not _ONLY_BULLET.fullmatch(r.text):
            break
        lead.append(r)
    rest = runs[len(lead) :]
    label: list[Run] = []
    if len(rest) >= 2:
        sigs = [_signature(r) for r in rest]
        k = 1
        while k < len(rest) and sigs[k] == sigs[0]:
            k += 1
        text = "".join(r.text for r in rest[:k]).strip()
        if k < len(rest) and _LABEL.fullmatch(text) and len(text.split()) <= 6:
            label = rest[:k]
    return lead, label, rest[len(label) :]


_ALIASES = {
    "microsoft365": ["m365", "office365", "o365"], "m365": ["microsoft365", "office365", "o365"], "office365": ["microsoft365", "m365", "o365"],
    "activedirectory": ["entraid"], "entraid": ["activedirectory"], "googlecloud": ["gcp"], "gcp": ["googlecloud"],
    "amazonwebservices": ["aws"], "aws": ["amazonwebservices"], "kubernetes": ["k8s"], "k8s": ["kubernetes"], "javascript": ["js"],
    "sccm": ["mecm", "configmgr"], "mecm": ["sccm", "configmgr"], "powerbi": ["microsoftpowerbi"],
}  # fmt: skip
_FILLER = {"and", "the", "with", "for", "skills", "experience", "management", "administration", "support", "tools"}


def skill_in(skill: str, lowered: str, compact: str) -> bool:
    """Does this text (given lowercased, and squashed to letters and digits) list this skill? Exact text, a known
    alias ("M365" = "Microsoft 365"), or every meaningful word of a descriptive skill ("Windows 11 troubleshooting")."""
    core = re.sub(r"\s*\(.*?\)", "", skill).strip().lower()
    squashed = re.sub(r"[^a-z0-9+#]", "", core)
    if not squashed:
        return False
    if core in lowered or squashed in compact or any(alias in compact for alias in _ALIASES.get(squashed, [])):
        return True
    words = [w for w in re.findall(r"[a-z0-9+#]{3,}", core) if w not in _FILLER]
    return bool(words) and all((w if len(w) <= 6 else w[:6]) in lowered for w in words)  # crude stem: troubleshoot(ing)


def _listed(skill: str, text: str) -> bool:
    lowered = text.lower()
    return skill_in(skill, lowered, re.sub(r"[^a-z0-9+#]", "", lowered))


def _list_items(text: str) -> list[str]:
    """Split a skills list on , | • · ; (but not inside brackets: "Office 365 (Word, Excel)" is one item)."""
    items, current, depth = [], [], 0
    for ch in text:
        depth += (ch == "(") - (ch == ")" and depth > 0)
        if depth == 0 and ch in ",|•·;":
            items.append("".join(current))
            current = []
        else:
            current.append(ch)
    items.append("".join(current))
    return [i.strip() for i in items if i.strip()]


def _separator(text: str) -> str:
    depth = 0
    for ch in text:
        depth += (ch == "(") - (ch == ")" and depth > 0)
        if depth == 0 and ch in ",|•·;":
            return {",": ", ", ";": "; "}.get(ch, f" {ch} ")
    return ", "


def _is_skills_list(text: str) -> bool:
    items = _list_items(text)
    return len(items) >= 4 and sum(len(i.split()) for i in items) / len(items) <= 4


def read_lines(data: bytes) -> list[Line]:
    doc = docx.Document(io.BytesIO(data))
    paragraphs = _paragraphs(doc)
    texts = [p.text.strip() for p in paragraphs]
    lines: list[Line] = []
    seen_text = 0
    in_header = True  # the name and contact block, until the first section heading (or a few lines in)
    for n, p in enumerate(paragraphs):
        text = texts[n]
        neighbours = [t for t in texts[max(0, n - 2) : n] + texts[n + 1 : n + 3] if t]
        is_list = _is_list_paragraph(p) or bool(_BULLET_PREFIX.match(text))
        words = len(text.split())
        found = section_heading(text) if text else None
        section = bool(text) and ((_style_name(p).startswith("heading") and words <= 6) or (found is not None and found[0] in ("known", "extra")))
        if section or seen_text >= 6:
            in_header = False
        kind, why = "text", ""
        if not text:
            kind, why = "empty", "empty"
        elif seen_text == 0:
            kind, why = "name", "your name"
        elif _CONTACT.search(text) or p._p.xpath(".//w:hyperlink"):
            kind, why = "contact", "contact details or links"
        elif in_header and words < 25 and not is_list and not _DATE.search(text):
            kind, why = "contact", "name and contact block"
        elif _DATE.search(text):
            kind, why = "role", "dates (job, school or certification line)"
        elif section or _is_heading_style(p) or (not is_list and _looks_like_heading(text)):
            kind, why = "heading", "heading or title"
        elif _SCHOOL.search(text) and not is_list:
            kind, why = "meta", "education"
        elif not _plain(p):
            why = "has links, fields or tracked changes JobQuest won't risk breaking"
        elif is_list:
            kind = "bullet"
            if words < 4:
                why = "too short to tailor"
        elif _is_skills_list(text):
            kind = "list"
        elif _LOCATION.search(text):
            kind, why = "meta", "company or location"
        elif words < 10 and any(_DATE.search(t) for t in neighbours):
            kind, why = "meta", "job title or company"
        elif words < 12:
            why = "not a summary, bullet or skills line"
        label = ""
        if not why:
            _lead, label_runs, body = _layout(p)
            if not body:
                why = "no text to tailor"
            label = "".join(r.text for r in label_runs).strip()
        if text:
            seen_text += 1
        lines.append(Line(n, text, kind, not why, why, label))
    return lines


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def word_limit(text: str) -> int:
    """Words a rewrite of this line may use (models count words far better than characters)."""
    words = len(text.split())
    return max(words + 1, int(words * 1.15))


def outline(lines: list[Line]) -> str:
    """The resume as the AI sees it: [n] marks a line it may rewrite (with its word limit after it), '-' a locked line."""
    return "\n".join(
        f"[{line.n}] {line.text}   <= {word_limit(line.text)} words" if line.editable else f"  - {line.text}" for line in lines if line.text
    )


def snapshot(lines: list[Line]) -> list[dict]:
    """What the Forge page shows: the document's lines in order (no empty ones)."""
    return [{"n": line.n, "text": line.text, "kind": line.kind} for line in lines if line.text]


def overlap(a: str, b: str) -> float:
    """Share of a's words that b contains (0-1): is the saved Word file still the resume JobQuest analyzed?"""
    wa, wb = ({w.lower() for w in _WORD.findall(t) if len(w) > 2} for t in (a, b))
    return len(wa & wb) / max(1, len(wa))


# ---------------------------------------------------------------- checking the AI's rewrites


def _new_terms(new: str, before: str, resume_text: str) -> list[str]:
    """Tools, acronyms and proper names in a rewrite that the resume never mentions."""
    known = (resume_text + "\n" + before).lower()
    found = set(_TERM.findall(new))
    for m in _CAPITALIZED.finditer(new):  # capitalized mid-sentence ("experience with Tableau") names a thing too
        if not _SENTENCE_START.search(new[: m.start()]):
            found.add(m.group(0))
    return sorted(t for t in found if re.sub(r"'s$", "", t.lower()) not in known)


_STOPWORDS = frozenset(
    "a an the and or but of to for in on at by with from into onto as that this these those your our their my its is are was were be been "
    "will would can could you we they it who which while across over under per via so such than then also".split()
)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _pairs(text: str) -> dict[tuple[str, str], str]:
    """Neighbouring meaningful words ("data definitions"), keyed loosely so "documenting data" matches "document data"."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9+#'-]*", text) if w.lower() not in _STOPWORDS]
    return {(_stem(a.lower()), _stem(b.lower())): f"{a} {b}" for a, b in zip(words, words[1:])}


def _borrowed(new: str, before: str, resume_text: str, job_text: str) -> list[str]:
    """Phrases the rewrite shares with the job posting but the resume never uses: the posting's duties, copied in."""
    if not job_text:
        return []
    known = _pairs(resume_text).keys() | _pairs(before).keys()
    wanted = _pairs(job_text).keys()
    return [phrase for key, phrase in _pairs(new).items() if key in wanted and key not in known]


def _keep_prefixes(new: str, line: Line) -> str:
    """The line keeps its own bullet symbol and "Label:" whatever the AI did with them."""
    body_at = 0
    prefix = _BULLET_PREFIX.match(line.text)
    if prefix:
        theirs = _BULLET_PREFIX.match(new)
        new = prefix.group(1) + (new[theirs.end() :] if theirs else new)
        body_at = len(prefix.group(1))
    if line.label:
        rest = new[body_at:]
        if rest.lower().startswith(line.label.lower()):
            rest = rest[len(line.label) :].lstrip()  # their label, in their own capitalization
        else:
            other = _NEW_LABEL.match(rest)
            if other and len(other.group(1).split()) <= 6:
                rest = rest[other.end() :]
        new = new[:body_at] + f"{line.label} {rest}"
    return new


def _tidy_list(new: str, line: Line, skill_ok: Callable[[str], bool]) -> tuple[str, str]:
    """A skills list may be reordered, nothing else: returns (the line, why it can't be used or "").
    Detail the AI tacked onto a real skill ("Excel (pivot tables)") is trimmed off rather than losing the reorder."""
    def split(text: str, label: str) -> tuple[str, str]:  # (everything before the list, the list)
        if label and label.lower() in text.lower():
            cut = text.lower().find(label.lower()) + len(label)
            return text[:cut] + " ", text[cut:]
        bullet = _BULLET_PREFIX.match(text)
        return (bullet.group(0), text[bullet.end() :]) if bullet else ("", text)

    head, listed = split(new, line.label)
    theirs = split(line.text, line.label)[1]
    # Brackets the original didn't have are the AI's additions: trim them, keep the rest of the rewrite.
    listed = re.sub(r"\s*\([^)]*\)", lambda m: m.group(0) if m.group(0).strip().lower() in theirs.lower() else "", listed)
    items = _list_items(listed)
    if extra := [i for i in items if not skill_ok(i)]:
        return new, f"it added skills your resume doesn't list ({', '.join(extra[:3])})"
    # The same skills, in any order ("M365" for "Microsoft 365" is the same skill).
    if dropped := [i for i in _list_items(theirs) if not _listed(i, " | ".join(items))]:
        return new, f"it dropped skills this line lists ({', '.join(dropped[:3])})"
    if moved := [i for i in items if not _listed(i, theirs)]:
        return new, f"it moved skills in from elsewhere ({', '.join(moved[:3])})"
    return head + _separator(theirs).join(items), ""  # in the original's own separator style


_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?\+?%?")


def _dropped_figures(new: str, before: str) -> list[str]:
    have = {f.replace(",", "") for f in _FIGURE.findall(new)}
    return [f for f in _FIGURE.findall(before) if f.replace(",", "") not in have]


def _problem(new: str, line: Line, resume_text: str, job_text: str) -> str:
    """Why a rewrite can't be used, or ""."""
    if not LENGTH_RANGE[0] <= len(new) / max(1, len(line.text)) <= LENGTH_RANGE[1]:
        return "too different in length (it would shift your layout)"
    if lost := _dropped_figures(new, line.text):
        return f"it dropped {', '.join(lost[:3])} from the line (figures are your strongest evidence)"
    if number_issues(new, resume_text):
        return "it added a figure that isn't in your resume"
    if terms := _new_terms(new, line.text, resume_text):
        return f"it mentions {', '.join(terms[:3])}, which your resume doesn't"
    if len(copied := _borrowed(new, line.text, resume_text, job_text)) >= 2:  # one shared phrase is just the job's vocabulary
        return f"it copies the job posting's duties (“{'”, “'.join(copied[:3])}”) that your resume doesn't show"
    return ""


def _gist(text: str) -> list[str]:
    """The meaningful words in order, loosely: dropping "the" or "a" or changing "cleans" to "clean" leaves this alone."""
    return [_stem(w.lower()) for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#'-]*", text) if w.lower() not in _STOPWORDS]


def _match_ending(new: str, before: str) -> str:
    """A rewrite ends the way the original line did: their bullets either all have periods or none do."""
    new, before = new.rstrip(), before.rstrip()
    if before.endswith(".") and not new.endswith((".", "!", "?")):
        return new + "."
    if not before.endswith((".", "!", "?")) and new.endswith(".") and not new.endswith(("etc.", "...")):
        return new[:-1]
    return new


def _content(text: str) -> set[str]:
    return {_stem(w.lower()) for w in re.findall(r"[A-Za-z][A-Za-z0-9+#'-]*", text) if len(w) > 2 and w.lower() not in _STOPWORDS}


def _likeness(a: str, b: str) -> float:
    wa, wb = _content(a), _content(b)
    return len(wa & wb) / max(1, len(wa | wb))


def realign(edits: list[dict], lines: list[Line]) -> list[dict]:
    """Small models sometimes attach a rewrite to the wrong line number. Each rewrite goes to the editable line
    it actually rewords (by shared words) when that's clearly a better match than the line it was labelled with."""
    editable = [line for line in lines if line.editable]
    by_n = {line.n: line for line in lines}
    placed: dict[int, tuple[tuple[bool, float], dict]] = {}
    for e in edits:
        try:
            n = int(e.get("n", -1))
        except (TypeError, ValueError):
            continue
        text = str(e.get("text") or "")
        claimed = by_n.get(n)
        score = _likeness(text, claimed.text) if claimed is not None and claimed.editable else 0.0
        best = max(editable, key=lambda line: _likeness(text, line.text), default=None)
        if best is not None and best.n != n:
            best_score = _likeness(text, best.text)
            if best_score >= 0.3 and best_score >= score + 0.15:
                n, score = best.n, best_score
        # Two rewrites of one line: one that changes something beats a copy, then the closer one wins.
        target = by_n.get(n)
        rank = (target is not None and _gist(text) != _gist(target.text), score)
        if n not in placed or rank > placed[n][0]:
            placed[n] = (rank, {**e, "n": n})
    return [e for _, e in placed.values()]


def validate(
    edits: list[dict], lines: list[Line], resume_text: str, skill_ok: Callable[[str], bool] | None = None, job_text: str = ""
) -> tuple[list[dict], list[dict]]:
    """Keep rewrites of editable lines that stay about the same length and add nothing the resume lacks."""
    by_n = {line.n: line for line in lines}
    kept, rejected = [], []
    seen: set[int] = set()
    for e in realign(edits, lines):
        try:
            n = int(e.get("n", -1))
        except (TypeError, ValueError):
            continue
        line = by_n.get(n)
        if line is None or not line.editable or n in seen:
            continue  # the AI reached for a locked line (a name, date, heading): ignore it quietly
        new = re.sub(r"\s*<=\s*\d+\s*words?\s*$", "", " ".join(str(e.get("text") or "").split()))  # an echoed word limit
        if not new:
            continue
        new = _keep_prefixes(new, line)
        reason = ""
        if line.kind == "list" and skill_ok:
            new, reason = _tidy_list(new, line, skill_ok)
        new = _match_ending(new, line.text)
        if _gist(new) == _gist(line.text):
            continue  # only articles, tense or punctuation changed: not worth showing (or risking)
        reason = reason or _problem(new, line, resume_text, job_text)
        if reason:
            rejected.append({"n": n, "before": line.text, "after": new, "reason": reason})
            continue
        seen.add(n)
        kept.append({"n": n, "before": line.text, "after": new, "on": True})
    # All together, the rewrites may only add a little text, so a one-page resume stays one page.
    budget = max(40, GROWTH_BUDGET * sum(len(line.text) for line in lines))
    while kept and sum(len(e["after"]) - len(e["before"]) for e in kept) > budget:
        worst = max(kept, key=lambda e: len(e["after"]) - len(e["before"]))
        kept.remove(worst)
        rejected.append({"n": worst["n"], "before": worst["before"], "after": worst["after"], "reason": "it would make your resume longer overall"})
    kept.sort(key=lambda e: e["n"])
    return kept, rejected


# ---------------------------------------------------------------- writing the document


def apply(data: bytes, edits: list[dict]) -> bytes:
    """The original document with the switched-on rewrites in place and its formatting untouched."""
    doc = docx.Document(io.BytesIO(data))
    paragraphs = _paragraphs(doc)
    for e in edits:
        n = e.get("n", -1)
        if not e.get("on", True) or not 0 <= n < len(paragraphs):
            continue
        p = paragraphs[n]
        if p.text.strip() != e.get("before"):
            continue  # not the line this edit was made for
        lead, label_runs, body = _layout(p)
        if not body:
            continue
        text = e["after"]
        bullet = "".join(r.text for r in lead).strip()
        if bullet and text.startswith(bullet):
            text = text[len(bullet) :]
        label = "".join(r.text for r in label_runs).strip()
        if label and text.lstrip().lower().startswith(label.lower()):
            text = text.lstrip()[len(label) :]
        if lead or label_runs:
            gap = re.match(r"\s*", "".join(r.text for r in body))
            text = (gap.group(0) if gap else "") + text.lstrip()  # the original spacing after the symbol or label
        # The look that covers most of the line carries the new words (Word splits runs for all sorts of reasons).
        share: dict[tuple, int] = {}
        for r in body:
            share[_signature(r)] = share.get(_signature(r), 0) + len(r.text)
        dominant = max(share, key=lambda sig: share[sig])
        main = next(r for r in body if _signature(r) == dominant)
        main.text = text
        for r in body:
            if r is not main:
                r.text = ""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def full_text(data: bytes) -> str:
    doc = docx.Document(io.BytesIO(data))
    return "\n".join(p.text for p in _paragraphs(doc) if p.text.strip())


def original_file(folder: Path) -> Path | None:
    """The uploaded resume when it's a Word file (the only kind that can be edited in place)."""
    files = sorted((p for p in folder.glob("*.docx") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True) if folder.exists() else []
    return files[0] if files else None


# ---------------------------------------------------------------- resumes without a Word file (text or PDF)

_TEXT_LABEL = re.compile(rf"^(?:[{_BULLETS}]\s*)?([A-Z][^:.!?]{{1,40}}:)\s")


def _merge_wrapped(rows: list[str]) -> list[str]:
    """PDF text breaks long lines; a line that starts in lowercase carries on the one before it (an email address
    or link on its own line doesn't)."""
    out: list[str] = []
    for raw in rows:
        line = raw.strip()
        if not line:
            continue
        if out and line[:1].islower() and section_heading(out[-1]) is None and not _CONTACT.search(line):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return out


def _tab_before_dates(line: str) -> str:
    """"Help Desk Analyst, Acme      Jan 2023 - Present" -> "Help Desk Analyst, Acme<TAB>Jan 2023 - Present"."""
    found = None
    for found in RANGE_RE.finditer(line):
        pass
    if found and not line[found.end() :].strip(" )"):
        head = line[: found.start()].rstrip(" ,|–—-\t(")
        if head:
            return f"{head}\t{line[found.start() :].strip()}"
    return re.sub(r"\s{3,}", "\t", line, count=1)


def read_text_lines(text: str) -> list[Line]:
    """A text or PDF resume, line by line, sorted into the same kinds as a Word file's lines."""
    rows = _merge_wrapped(unicodedata.normalize("NFKC", text).splitlines())
    lines: list[Line] = []
    in_header = True
    in_items = False  # in an experience, projects or volunteering section, where lines are bullet points
    for n, line in enumerate(rows):
        words = len(line.split())
        found = section_heading(line)
        section = found is not None and found[0] in ("known", "extra")
        if section or n >= 6:
            in_header = False
        if section:
            in_items = found[0] == "extra" or "experience" in found[1]
        is_list = bool(_BULLET_PREFIX.match(line))
        neighbours = rows[max(0, n - 2) : n] + rows[n + 1 : n + 3]
        kind, why = "text", ""
        if n == 0:
            kind, why = "name", "your name"
        elif _CONTACT.search(line):
            kind, why = "contact", "contact details or links"
        elif in_header and words < 25 and not is_list and not _DATE.search(line):
            kind, why = "contact", "name and contact block"
        elif found is not None:
            kind, why = "heading", "heading or title"
        elif _DATE.search(line):
            kind, why, line = "role", "dates (job, school or certification line)", _tab_before_dates(line)
        elif _SCHOOL.search(line) and not is_list:
            kind, why = "meta", "education"
        elif is_list:
            kind = "bullet"
            if words < 4:
                why = "too short to tailor"
        elif _is_skills_list(line.split(":", 1)[-1]):
            kind = "list"
        elif _LOCATION.search(line):
            kind, why = "meta", "company or location"
        elif words < 10 and any(_DATE.search(t) for t in neighbours):
            kind, why = "meta", "job title or company"
        elif in_items and words >= 4:
            kind = "bullet"  # PDFs often lose the bullet symbols themselves
        elif words < 12:
            why = "not a summary, bullet or skills line"
        label = ""
        if not why and (m := _TEXT_LABEL.match(line)) and len(m.group(1).split()) <= 5:
            label = m.group(1)
        lines.append(Line(n, line, kind, not why, why, label))
    return lines


def apply_to_lines(lines: list[dict], edits: list[dict]) -> list[dict]:
    """The text resume's lines with the switched-on rewrites in place."""
    changed = {e["n"]: e["after"] for e in edits if e.get("on", True)}
    return [{**line, "text": changed.get(line["n"], line["text"])} for line in lines]
