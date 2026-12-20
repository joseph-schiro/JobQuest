"""Work history worked out from a resume's own dates, in code.

Language models are unreliable at date arithmetic, and a local model doesn't know today's date: it
reads "March 2025 - Present" as ending whenever its training data did. So JobQuest finds the date
ranges itself, measures them against today, and hands the AI the numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_POINT = rf"(?:{_MONTH}\s*,?\s*(?:19|20)\d{{2}}|\d{{1,2}}\s*/\s*(?:19|20)\d{{2}}|(?:19|20)\d{{2}})"
_NOW = r"(?:present|current(?:ly)?|now|today|ongoing)"
RANGE_RE = re.compile(rf"({_POINT})\s*(?:-|–|—|to|until|through)\s*({_POINT}|{_NOW})", re.IGNORECASE)

_SECTION = re.compile(r"^\s*(?:professional |work |relevant |employment |career )?(experience|employment|work history|history)\s*:?\s*$", re.I | re.M)
_END_SECTION = re.compile(r"^\s*(education|skills|certifications?|projects|awards|volunteer(?:ing)?|references|publications|training)\b.{0,20}$", re.I | re.M)
_SCHOOLISH = re.compile(r"universit|college|school|academy|bachelor|master|degree|b\.?s\.?\b|associate'?s|diploma|gpa", re.I)


@dataclass
class Role:
    start: date
    end: date
    current: bool
    line: str  # the text around the dates (title/company), for the AI

    @property
    def months(self) -> int:
        return max(1, (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1)


def _parse_point(text: str, is_end: bool, today: date) -> date | None:
    t = text.strip().lower().replace(",", " ")
    if re.fullmatch(_NOW, t):
        return today
    m = re.match(rf"({_MONTH})\s*((?:19|20)\d{{2}})", t)
    if m:
        return date(int(m.group(2)), _MONTHS[m.group(1)[:3]], 1)
    m = re.match(r"(\d{1,2})\s*/\s*((?:19|20)\d{2})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1)
    m = re.match(r"((?:19|20)\d{2})", t)
    if m:
        return date(int(m.group(1)), 12 if is_end else 1, 1)  # a bare year: count the whole year
    return None


def experience_section(text: str) -> str:
    """The resume's experience section when it has one, else the whole text."""
    start = _SECTION.search(text)
    if not start:
        return text
    rest = text[start.end():]
    end = _END_SECTION.search(rest)
    return rest[: end.start()] if end else rest


def roles(text: str, today: date | None = None) -> list[Role]:
    today = today or date.today()
    section = experience_section(text)
    lines = section.splitlines()
    out: list[Role] = []
    for i, line in enumerate(lines):
        for m in RANGE_RE.finditer(line):
            start = _parse_point(m.group(1), False, today)
            end = _parse_point(m.group(2), True, today)
            if not start or not end or end < start or start > today:
                continue
            end = min(end, today)
            context = " · ".join(x.strip() for x in lines[max(0, i - 1) : i + 2] if x.strip())[:160]
            if _SCHOOLISH.search(context) and section is text:
                continue  # without a clear Experience heading, skip ranges that look like education
            out.append(Role(start, end, bool(re.fullmatch(_NOW, m.group(2).strip().lower())), context))
    return out


def total_months(found: list[Role]) -> int:
    """Months worked, counting overlapping jobs once."""
    spans = sorted((r.start.year * 12 + r.start.month, r.end.year * 12 + r.end.month) for r in found)
    total, cur_start, cur_end = 0, None, None
    for s, e in spans:
        if cur_end is None or s > cur_end + 1:
            if cur_end is not None:
                total += cur_end - cur_start + 1
            cur_start, cur_end = s, e
        else:
            cur_end = max(cur_end, e)
    if cur_end is not None:
        total += cur_end - cur_start + 1
    return total


def years(months: int) -> float:
    return round(months / 12, 1)


def ordered(found: list[Role]) -> list[Role]:
    return sorted(found, key=lambda r: r.start, reverse=True)


def years_for(text: str, entries: list[int], today: date | None = None) -> float | None:
    """Total years for the numbered TIMELINE entries (1-based, as shown to the AI), overlaps counted once."""
    found = ordered(roles(text, today))
    picked = [found[n - 1] for n in dict.fromkeys(entries) if 1 <= n <= len(found)]
    return years(total_months(picked)) if picked else None


def describe(text: str, today: date | None = None) -> tuple[str, float | None]:
    """A plain-text timeline for prompts, and total professional years (None if no dates were found)."""
    today = today or date.today()
    found = roles(text, today)
    if not found:
        return f"Today's date is {today:%B %d, %Y}. (No date ranges could be read from the resume.)", None
    lines = [f"Today's date is {today:%B %d, %Y}. Work history measured from the resume's dates:"]
    for n, r in enumerate(ordered(found), 1):
        until = "present" if r.current else f"{r.end:%b %Y}"
        lines.append(f"[{n}] {r.start:%b %Y} to {until}: {years(r.months)} years ({r.months} months). {r.line}")
    total = years(total_months(found))
    lines.append(f"Total professional experience (overlaps counted once): {total} years.")
    return "\n".join(lines), total
