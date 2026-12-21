"""Legitimacy check: transparent evidence signals + an AI fraud-analyst review.

The score is a heuristic estimate, never a guarantee. Every point is explained in the breakdown.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from .. import config, netguard, prompts
from ..llm import LLMError, LLMProvider
from ..models import Job
from ..schemas import LegitReview
from .matching import salary_label

log = logging.getLogger(__name__)

BASE_SCORE = 55

ATS_HOSTS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "workday.com", "icims.com",
    "smartrecruiters.com", "workable.com", "bamboohr.com", "jobvite.com", "taleo.net", "successfactors.com",
    "recruitee.com", "breezy.hr", "jazzhr.com", "applytojob.com", "paylocity.com", "ultipro.com",
    "rippling-ats.com", "oraclecloud.com", "usajobs.gov",
)  # fmt: skip
JOB_BOARD_HOSTS = (
    "remotive.com", "remoteok.com", "himalayas.app", "jobicy.com", "arbeitnow.com", "adzuna.com", "jooble.org",
    "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "dice.com", "monster.com",
    "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "google.com", "bit.ly", "t.co",
    "wikipedia.org", "github.com", "medium.com", "notion.site", "apple.com", "microsoft.com",
)  # fmt: skip
FREE_MAIL = ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "proton.me", "protonmail.com",
             "icloud.com", "mail.com", "gmx.com", "yandex.com")  # fmt: skip

RED_FLAGS: list[tuple[str, str]] = [
    (r"telegram|whatsapp|signal app|wickr|google hangouts|teams chat interview", "Asks to talk via a chat app"),
    (r"(purchase|buy|order)\s+(your\s+)?(own\s+)?(equipment|laptop|software|supplies)|equipment (check|reimburse)",
     "Mentions buying your own equipment (classic check-scam setup)"),
    (r"(send|deposit|cash)\s+(a\s+)?(check|cheque|money order)|wire transfer|gift card",
     "Mentions checks, wire transfers or gift cards"),
    (r"(social security|ssn|bank account|routing number|credit card)\b.{0,60}(required|provide|send|upfront)",
     "Requests sensitive financial/ID details up front"),
    (r"(training|starter|registration|application)\s+fee|pay (for|a) (training|kit)", "Asks you to pay a fee"),
    (r"no interview|hired immediately|instant hire|guaranteed (income|job|placement)",
     "Promises hiring without a real process"),
    (r"crypto(currency)? (payment|wallet)|paid in (bitcoin|usdt|crypto)", "Pays in crypto"),
    (r"earn \$?\d[\d,]*\s*(per|a|/)\s*(day|week)\b", "Advertises pay per day/week like a get-rich ad"),
]  # fmt: skip
_EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+\.[\w.-]+)")
_URL_RE = re.compile(r"https?://[^\s\"'<>)]+")
_CORP_SUFFIX = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|gmbh|plc|group|holdings|technologies|the)\b\.?")


@dataclass
class Signal:
    key: str
    label: str
    points: int
    status: str  # good | bad | neutral
    detail: str


def _host(url: str | None) -> str:
    if not url:
        return ""
    host = urlparse(url if "://" in url else f"https://{url}").hostname or ""
    return host.lower().removeprefix("www.")


def _registrable(host: str) -> str:
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "ac", "gov") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _company_tokens(company: str) -> list[str]:
    cleaned = _CORP_SUFFIX.sub(" ", company.lower())
    return [t for t in re.findall(r"[a-z0-9]+", cleaned) if len(t) >= 3]


async def _find_company_site(job: Job, client: httpx.AsyncClient) -> tuple[str | None, str]:
    """Return (homepage url, page snapshot text)."""
    tokens = _company_tokens(job.company)
    candidates: list[str] = []
    if job.company_url and not any(h in _host(job.company_url) for h in JOB_BOARD_HOSTS):
        candidates.append(job.company_url)
    for url in _URL_RE.findall(job.description or ""):
        host = _host(url)
        if host and not any(host.endswith(h) for h in JOB_BOARD_HOSTS + ATS_HOSTS) and any(t in host for t in tokens):
            candidates.append(f"https://{host}")
    guessed = []
    if tokens:
        # "CACI International" → caci.com before caciinternational.com; acronyms are usually the real domain.
        names = [tokens[0], "".join(tokens)] if len(tokens) > 1 else [tokens[0]]
        guessed = [f"https://{name}.{tld}" for tld in ("com", "co", "io") for name in names]

    for url in dict.fromkeys(candidates + guessed):
        is_guess = url in guessed and url not in candidates
        try:
            resp = await client.get(url, timeout=6 if is_guess else 10)
        except httpx.HTTPError:
            continue
        if resp.status_code >= 400 or "html" not in resp.headers.get("content-type", ""):
            continue
        page = resp.text[:200_000]
        title = _title(page).lower()
        if _looks_parked(page, title, _host(str(resp.url))):
            continue
        # A guessed domain only counts if its <title> names the company: global.com ≠ "Global Channel Management".
        # caci.com is titled "CACI" but its footer says "CACI International Inc": accept that too.
        if is_guess and not all(t in title for t in tokens):
            body = re.sub(r"[^a-z0-9]+", " ", page.lower())
            if not (tokens[0] in title and " ".join(tokens) in body):
                continue
        return str(resp.url), _snapshot(page)
    return None, ""


def _title(page: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def _looks_parked(page: str, title: str, host: str) -> bool:
    if host and title.strip() in (host, f"www.{host}"):
        return True
    return bool(re.search(r"domain (is )?for sale|buy this domain|parked (free|domain)|domain parking|"
                          r"this domain (may be|is) for sale|sedoparking|godaddy\.com/domainsearch", page[:50_000], re.I))  # fmt: skip


def _snapshot(page: str) -> str:
    title = _title(page)
    desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', page, re.IGNORECASE)
    careers = bool(re.search(r'href=["\'][^"\']*(career|jobs|join-us|work-with-us)', page, re.IGNORECASE))
    return (
        f"Title: {title[:200] or '?'}\n"
        f"Description: {desc.group(1).strip()[:400] if desc else '?'}\n"
        f"Has careers/jobs link: {'yes' if careers else 'no'}"
    )


async def _domain_age_years(domain: str, client: httpx.AsyncClient) -> float | None:
    try:
        resp = await client.get(f"https://rdap.org/domain/{domain}", timeout=15)
        if resp.status_code != 200:
            return None
        for ev in resp.json().get("events", []):
            if ev.get("eventAction") == "registration":
                created = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
                return (datetime.now(timezone.utc) - created).days / 365.25
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    return None


async def collect_signals(job: Job) -> tuple[list[Signal], str]:
    signals: list[Signal] = []
    text = f"{job.title}\n{job.description or ''}"
    lowered = text.lower()

    # Where the posting lives
    posting_hosts = {_host(job.url), _host(job.apply_url)}
    ats = next((h for h in posting_hosts for a in ATS_HOSTS if h and h.endswith(a)), None)
    if job.source == "usajobs":
        signals.append(Signal("ats", "Official government posting", 25, "good", "Listed on USAJOBS.gov"))
    elif ats or job.source in ("greenhouse", "lever", "ashby"):
        signals.append(Signal("ats", "Hosted on the employer's hiring system", 15, "good", ats or job.source))
    else:
        signals.append(Signal("ats", "Posted via a job board", 0, "neutral", _host(job.url)))

    # Company web presence and domain age
    async with httpx.AsyncClient(
        **netguard.client_options(),
        headers={"User-Agent": config.USER_AGENT}, follow_redirects=True, timeout=15
    ) as client:
        site, snapshot = await _find_company_site(job, client)
        if site:
            signals.append(Signal("site", "Company website found", 10, "good", site))
            if "careers/jobs link: yes" in snapshot:
                signals.append(Signal("careers", "Website has a careers page", 5, "good", "Careers link on homepage"))
            age = await _domain_age_years(_registrable(_host(site)), client)
            if age is None:
                signals.append(Signal("domain_age", "Domain age unknown", 0, "neutral", "RDAP lookup unavailable"))
            elif age < 1:
                signals.append(Signal("domain_age", "Very new domain", -20, "bad", f"Registered {age * 12:.0f} months ago"))
            elif age < 3:
                signals.append(Signal("domain_age", "Domain is 1-3 years old", 3, "neutral", f"{age:.1f} years"))
            else:
                signals.append(Signal("domain_age", "Established domain", 10, "good", f"{age:.0f} years old"))
        elif job.source != "usajobs":
            signals.append(
                Signal("site", "No company website found", -10, "bad",
                       "Couldn't locate a site for this company (could be a staffing firm or confidential posting)")
            )  # fmt: skip

    # Listing quality
    if job.salary_min or job.salary_max or job.salary_text:
        signals.append(Signal("salary", "Salary is listed", 5, "good", salary_label(job)))
    length = len(job.description or "")
    if length < 400 and job.source not in ("adzuna", "jooble"):  # those APIs only return snippets
        signals.append(Signal("vague", "Very short description", -10, "bad", f"Only {length} characters"))
    elif length > 1500:
        signals.append(Signal("detail", "Detailed description", 5, "good", f"{length:,} characters"))

    # Red flags
    for pattern, label in RED_FLAGS:
        m = re.search(pattern, lowered)
        if m:
            signals.append(Signal("red_flag", label, -25, "bad", f"…{text[max(0, m.start() - 40): m.end() + 40]}…"))
    for domain in {d.lower() for d in _EMAIL_RE.findall(text)}:
        if domain in FREE_MAIL:
            signals.append(Signal("free_mail", "Contact uses a personal email", -15, "bad", f"@{domain}"))
    if (job.salary_max or 0) > 250_000 and re.search(r"no experience|entry[- ]level", lowered):
        signals.append(Signal("pay", "Pay far above market for entry level", -20, "bad", salary_label(job)))

    # Freshness and reposting (ghost-job hints)
    if job.posted_at:
        posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=timezone.utc)
        days = (datetime.now(timezone.utc) - posted).days
        if days > 30:
            signals.append(Signal("age", "Posting is getting old", -5, "bad", f"Posted {days} days ago"))
        elif days <= 7:
            signals.append(Signal("age", "Fresh posting", 3, "good", f"Posted {days} days ago"))
    if job.duplicate_count >= 3:
        signals.append(
            Signal("reposts", "Posted many times", -5, "bad", f"Seen {job.duplicate_count + 1}× (possible ghost job)")
        )
    return signals, snapshot


def rule_score(signals: list[Signal]) -> int:
    score = BASE_SCORE + sum(s.points for s in signals)
    if any(s.key == "red_flag" for s in signals):
        score = min(score, 40)
    return max(0, min(100, score))


def label_for(score: int) -> str:
    return "Likely legit" if score >= 80 else "Verify first" if score >= 50 else "Caution"


async def check(job: Job, provider: LLMProvider | None) -> tuple[int, dict]:
    signals, snapshot = await collect_signals(job)
    base = rule_score(signals)
    review: LegitReview | None = None
    review_error = None
    if provider is not None:
        if provider.supports_web:
            research = (
                "Use web search to research the company: does it exist, what does it do, is it reputable, are there "
                "scam reports or warnings about recruiters using its name, and does this role appear on its "
                "official careers page? Cite what you find."
            )
        else:
            research = "You cannot browse; rely on the evidence below and your own knowledge of the company."
        prompt = prompts.render(
            "legit_review",
            research_instructions=research,
            signals="\n".join(f"- [{s.status}] {s.label} ({s.points:+d}): {s.detail}" for s in signals),
            site=snapshot or "Not found",
            title=job.title,
            company=job.company,
            source=job.source,
            url=job.url,
            location=job.location or "unspecified",
            salary=salary_label(job),
            posted=job.posted_at.date().isoformat() if job.posted_at else "unknown",
            description=(job.description or "")[:6000],
        )
        try:
            review = await provider.complete_json(
                prompts.system("legit_review"), prompt, LegitReview, max_tokens=3000, web_research=True
            )
        except LLMError as exc:
            review_error = str(exc)
            log.warning("Legitimacy review failed for job %s: %s", job.id, exc)

    final = round(0.5 * base + 0.5 * review.score) if review else base
    if any(s.key == "red_flag" for s in signals):
        final = min(final, 40)
    detail = {
        "label": label_for(final),
        "rule_score": base,
        "ai_score": review.score if review else None,
        "signals": [asdict(s) for s in signals],
        "review": review.model_dump() if review else None,
        "review_error": review_error,
        "researched_online": bool(provider and provider.supports_web and review),
        "disclaimer": "Heuristic estimate, not a guarantee. Never pay to apply or share bank/SSN details before a verified offer.",
    }
    return final, detail
