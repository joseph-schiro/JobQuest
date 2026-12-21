"""Jobs the user brings in themselves: a pasted posting, a recruiter's message, or a link.

This is how JobQuest covers sites it doesn't scan: the user copies what they're looking at, and
JobQuest runs the same fit, legitimacy and brief checks on it. Links to LinkedIn, Dice and
ClearanceJobs job pages are read directly once the user has opted in to the big boards.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from .. import config, netguard, prompts, settings
from ..llm import LLMProvider
from ..models import Job
from ..schemas import StrList, Text
from ..sources.base import html_to_text, looks_remote, parse_salary_text
from ..sources.polite import BROWSER_HEADERS, Blocked, check, jsonld_job

# Sites whose terms forbid automated fetching (or that need a login): the user pastes the text instead.
NO_FETCH = ("linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "dice.com", "clearancejobs.com", "monster.com", "simplyhired.com")
# ...except these job pages, which JobQuest can read once the user opts in to the big boards.
BIG_BOARD_PAGES = ("linkedin.com", "dice.com", "clearancejobs.com")
MAX_PAGE_BYTES = 2_000_000


class ManualBasics(BaseModel):
    title: Text = Field(default="", description="The job title, as written")
    company: Text = Field(default="", description="Hiring company (not the recruiting agency, unless that's all there is)")
    location: Text = Field(default="", description="City/region/country, or 'Remote'")
    remote: bool | None = Field(default=None, description="true if fully remote, false if on-site/hybrid, null if unclear")
    salary_text: Text = Field(default="", description="Pay as written, or empty")
    employment_type: Text = Field(default="", description="Full-time, Part-time, Contract, …")
    company_website: Text = Field(default="", description="The company's own website if the text names one, else empty")
    is_job: bool = Field(default=True, description="false if the text clearly isn't a job posting or recruiter message")
    notes: StrList = Field(default_factory=list, description="Anything odd about how this was sent (e.g. asks to move to chat apps)")


class FetchRefused(Exception):
    pass


def _on(url: str, domains: tuple[str, ...]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in domains)


def blocked(url: str) -> bool:
    return _on(url, NO_FETCH)


async def fetch_posting(url: str) -> str:
    """Read one posting page the user pointed us at (never a crawl)."""
    if urlparse(url).scheme not in ("http", "https"):
        raise FetchRefused("Links must start with http:// or https://")
    if blocked(url):
        if _on(url, BIG_BOARD_PAGES) and settings.get("scrapers_ok"):
            return await _big_board_page(url)
        if _on(url, BIG_BOARD_PAGES):
            raise FetchRefused("Turn on the big job boards in Settings to read these links, or paste the posting text instead.")
        raise FetchRefused("That site doesn't allow apps to read its pages. Copy the posting text and paste it instead.")
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": config.USER_AGENT}, **netguard.client_options()) as client:
        try:
            resp = await client.get(url)
        except httpx.ConnectError as exc:
            if "private network" in str(exc):
                raise FetchRefused("That link points at a private network, which JobQuest won't open. Paste the posting text instead.") from exc
            raise
    if resp.status_code != 200:
        raise FetchRefused(f"The page answered with {resp.status_code}. Paste the posting text instead.")
    raw = resp.text[:MAX_PAGE_BYTES]
    raw = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", raw)
    text = html_to_text(raw)
    if len(text) < 200:
        raise FetchRefused("Couldn't find the posting on that page (it may need JavaScript). Paste the text instead.")
    return text[:20000]


async def _big_board_page(url: str) -> str:
    """One LinkedIn, Dice or ClearanceJobs job page, as 'title / company / place / pay' plus the posting."""
    if _on(url, ("linkedin.com",)):
        m = re.search(r"(?:/jobs/view/(?:[^/?]*-)?|currentJobId=)(\d{6,})", url)
        if not m:
            raise FetchRefused("That LinkedIn link doesn't point at a single job. Open the job and copy its link.")
        url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}"
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        resp = await client.get(url, headers=BROWSER_HEADERS)
    try:
        check(resp, urlparse(url).hostname or "The site")
    except Blocked as exc:
        raise FetchRefused(f"{exc} Paste the posting text instead.") from exc
    page = resp.text[:MAX_PAGE_BYTES]
    ld = jsonld_job(page)
    if ld:
        org = ld.get("hiringOrganization") or {}
        places = ld.get("jobLocation") or []
        address = ((places[0] if isinstance(places, list) and places else places) or {}).get("address") or {}
        pay = ld.get("baseSalary") or {}
        lines = [re.sub(r"\s+Jobs$", "", ld.get("title") or ""), org.get("name") if isinstance(org, dict) else "",
                 ", ".join(x for x in (address.get("addressLocality"), address.get("addressRegion")) if x),
                 f"${pay['minValue']:,} - ${pay.get('maxValue', pay['minValue']):,}" if isinstance(pay, dict) and pay.get("minValue") else ""]  # fmt: skip
        text = "\n".join(x for x in lines if x) + "\n\n" + html_to_text(ld.get("description"))
    else:
        page = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer)[^>]*>.*?</\1>", " ", page)
        text = html_to_text(page)
    if len(text) < 200:
        raise FetchRefused("Couldn't find the posting on that page. Paste the text instead.")
    return text[:20000]


def guess_basics(text: str) -> ManualBasics:
    """No AI: the first short line is usually the title; 'at X' or 'Company: X' names the employer."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = next((ln for ln in lines[:6] if 2 <= len(ln.split()) <= 10 and not ln.endswith(".")), lines[0][:80] if lines else "")
    company = ""
    m = re.search(r"(?:company|employer|organization)\s*[:\-]\s*(.+)", text, re.I) or re.search(r"\bat\s+([A-Z][\w&.,' -]{1,40}?)(?:[.,\n]| is | are |$)", text)
    if m:
        company = m.group(1).strip()
    lo, _ = parse_salary_text(text)
    salary = re.search(r"[$£€]\s?\d[\d,]*(?:\.\d+)?\s?[kK]?(?:\s?(?:-|–|to)\s?[$£€]?\s?\d[\d,]*(?:\.\d+)?\s?[kK]?)?(?:\s?(?:/|per)\s?(?:hr|hour|year|yr))?", text)
    return ManualBasics(title=title[:200], company=company[:120], remote=looks_remote(text), salary_text=salary.group(0) if salary and lo else "")


async def ai_basics(provider: LLMProvider, text: str) -> ManualBasics:
    prompt = prompts.render("manual_job", text=text[:8000])
    return await provider.complete_json(prompts.system("manual_job"), prompt, ManualBasics, max_tokens=900)


def build_job(text: str, url: str | None, basics: ManualBasics, title: str | None = None, company: str | None = None) -> Job:
    digest = hashlib.sha256(text.encode()).hexdigest()[:20]
    final_title = (title or basics.title or "Untitled job").strip()[:500]
    final_company = (company or basics.company or "Unknown company").strip()[:255]
    lo, hi = parse_salary_text(basics.salary_text)
    website = basics.company_website.strip()
    if website and not website.startswith("http"):
        website = "https://" + website
    return Job(
        source="manual",
        external_id=digest,
        url=url or f"manual:{digest}",
        apply_url=url,
        title=final_title,
        company=final_company,
        company_url=website or None,
        location=basics.location or None,
        remote=basics.remote,
        salary_min=lo,
        salary_max=hi,
        salary_text=basics.salary_text or None,
        employment_type=basics.employment_type or None,
        description=text,
        dedupe_key=f"manual|{digest}",
        stage="queued_match",
        prefilter_score=1000,  # the user is waiting on this one: jump the queue
        prefilter_notes=["Added by you"],
        user_status="saved",
        seen=True,
    )
