"""Job source plug-in interface and shared helpers."""

from __future__ import annotations

import html
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx


from .textmatch import contains_phrase, relevant

@dataclass
class SearchQuery:
    terms: list[str]  # job-title style search phrases, best first
    keywords: list[str]
    remote_ok: bool
    onsite_ok: bool
    locations: list[str]
    country: str
    watchlist: dict[str, list[str]] = field(default_factory=dict)
    also: list[str] = field(default_factory=list)  # other names for the same jobs (services/titles.py), for title filters

    def keeps(self, title: str) -> bool:
        """A posting worth keeping from a board that returns everything: near a search phrase, or naming another name for
        the job outright (word overlap with names they didn't type would let in "Pharmacy Technician" for "IT Technician")."""
        return relevant(title, self.terms) or any(contains_phrase(title, name) for name in self.also)


@dataclass
class JobPosting:
    source: str
    external_id: str
    url: str
    title: str
    company: str
    description: str = ""
    apply_url: str | None = None
    company_url: str | None = None
    location: str | None = None
    remote: bool | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_text: str | None = None
    employment_type: str | None = None
    tags: list[str] = field(default_factory=list)
    posted_at: datetime | None = None

    def __post_init__(self) -> None:
        self.yearly_pay()

    def yearly_pay(self) -> None:
        """Pay is yearly everywhere in JobQuest. No yearly salary is under $500, so a figure that small is an hourly
        wage some board handed over without saying so ($25 would otherwise read as $25 a year, and be screened out as
        "below your minimum"). The same rule parse_salary_text and the Dice reader use. Run again once a job page has
        filled the pay in (scanner._store)."""
        top = self.salary_max or self.salary_min
        if top and 0 < top < 500:
            self.salary_min = self.salary_min * HOURS_A_YEAR if self.salary_min else None
            self.salary_max = self.salary_max * HOURS_A_YEAR if self.salary_max else None


HOURS_A_YEAR = 2080
PER_UNIT = {"HOUR": 2080, "DAY": 260, "WEEK": 52, "MONTH": 12, "YEAR": 1}  # schema.org unitText -> times a year


def jsonld_pay(ld: dict) -> tuple[float | None, float | None]:
    """baseSalary from a job page's JSON-LD, as yearly figures: {value: {minValue, maxValue, unitText}} or flat."""
    pay = ld.get("baseSalary")
    if isinstance(pay, list):
        pay = pay[0] if pay else None
    if not isinstance(pay, dict):
        return None, None
    value = pay.get("value") if isinstance(pay.get("value"), dict) else pay
    lo, hi = value.get("minValue") or value.get("value"), value.get("maxValue")
    unit = str(value.get("unitText") or pay.get("unitText") or "YEAR").upper()
    try:
        return yearly(lo, hi or lo, PER_UNIT.get(unit))
    except (TypeError, ValueError):
        return None, None


def yearly(lo: float | str | None, hi: float | str | None, per_year: float | None) -> tuple[float | None, float | None]:
    """A pay range quoted per hour, day, month... as yearly figures. per_year None means the pay can't be read as a salary."""
    if per_year is None:
        return None, None
    return (float(lo) * per_year if lo else None), (float(hi) * per_year if hi else None)


class SourceError(Exception):
    pass


class JobSource(ABC):
    key: str
    label: str
    description: str
    homepage: str
    min_interval_minutes: int = 60  # be polite: don't hit an API more often than this
    needs_keys: tuple[str, ...] = ()  # secret/setting names required before it can run
    attribution: str | None = None  # some free APIs ask to be credited
    unofficial: bool = False  # reads a site's public pages (no API); runs only after the user opts in

    @abstractmethod
    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]: ...

    def configured(self, cfg: dict, secrets: dict[str, bool]) -> bool:
        return all(secrets.get(k) or cfg.get(k) for k in self.needs_keys)


# ---------- helpers ----------

_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_RE = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr)[^>]*>", re.IGNORECASE)


def html_to_text(raw: str | None) -> str:
    if not raw:
        return ""
    if "&lt;" in raw and "<" not in raw:  # HTML sent entity-escaped (Greenhouse): unescape first, or the tags survive as text
        raw = html.unescape(raw)
    text = _BLOCK_RE.sub("\n", raw)
    text = _TAG_RE.sub("", text)
    text = html.unescape(html.unescape(text))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def parse_date(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            ts = value / 1000 if value > 1e12 else value
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


_MONEY_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?")


def parse_salary_text(text: str | None) -> tuple[float | None, float | None]:
    """Best-effort '$75k - $95k' / '$120,000' / '40/hr' → annual (min, max)."""
    if not text:
        return None, None
    hourly = bool(re.search(r"/\s*h(ou)?r|hourly|per hour", text, re.IGNORECASE))
    found = _MONEY_RE.findall(text)
    shared_k = any(k for _, k in found)  # "$75-95k": the k belongs to both ends
    values = []
    for number, k in found:
        n = float(number.replace(",", ""))
        if k or (shared_k and n < 1000):
            n *= 1000
        if hourly and n < 500:
            n *= 2080
        if n >= 10_000:
            values.append(n)
    if not values:
        return None, None
    return min(values), max(values)


def looks_remote(*texts: str | None) -> bool | None:
    joined = " ".join(t for t in texts if t).lower()
    if not joined:
        return None
    if re.search(r"\b(not|no|non)[ -](a )?(fully )?remote\b|\bremote (work )?(is )?not\b|\bnot (eligible|available) (for|to work) remote", joined):
        return False  # "this position is not remote"
    if re.search(r"\b(remote|work from home|wfh|anywhere)\b", joined):
        return True
    if re.search(r"\b(on-?site|in office|in-office)\b", joined):
        return False
    return None


def matches_any(text: str, terms: list[str]) -> bool:
    lowered = text.lower()
    return any(t.lower() in lowered for t in terms if t)


def take_turns(terms: list[str], n: int, turn: int) -> list[str]:
    """n search phrases for this scan: the first (the role they want most) every time, the rest in turn, so a
    person with more target roles than a polite scan can hold still gets every one of them searched."""
    if len(terms) <= n:
        return list(terms)
    rest, slots = terms[1:], n - 1
    start = (turn * slots) % len(rest)
    return [terms[0], *[rest[(start + i) % len(rest)] for i in range(slots)]]


def scans_done(source: str) -> int:
    """How many times this source has been searched for this person (whose turn it is among the phrases)."""
    from sqlalchemy import func, select

    from ..db import session_scope
    from ..models import ScanLog

    with session_scope() as s:
        return int(s.scalar(select(func.count()).select_from(ScanLog).where(ScanLog.source == source)) or 0)


def phrases(query: "SearchQuery", n: int, source: str) -> list[str]:
    return take_turns(query.terms, n, scans_done(source))
