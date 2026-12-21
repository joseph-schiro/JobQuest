"""Google Jobs, through SerpApi (the user's own key).

Google's job search gathers listings that employers and boards publish for it: LinkedIn, Indeed, Glassdoor,
ZipRecruiter, Monster, CareerBuilder, SimplyHired and companies' own career sites. Most of those boards block
automated reading of their own sites, so this is how JobQuest sees their listings, with each job's apply link
pointing back to the original board. SerpApi's free plan gives 250 searches a month; JobQuest keeps a monthly
count and stays under the limit set in Settings (a search returns up to 10 jobs, each with the full description).
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from .. import settings
from .base import JobPosting, JobSource, SearchQuery, SourceError, looks_remote, parse_salary_text, phrases

ENDPOINT = "https://serpapi.com/search.json"
SEARCHES_PER_RUN = 3
_TRACKING = re.compile(r"^(utm_|gclid|fbclid|mc_)", re.IGNORECASE)
_AGO = re.compile(r"(\d+|an?|one)\+?\s*(minute|hour|day|week|month)s?\s+ago", re.IGNORECASE)


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now()).strftime("%Y-%m")


def used_this_month() -> int:
    used = settings.get("google_jobs_used") or {}
    return int(used.get("count", 0)) if used.get("month") == month_key() else 0


def _count_search() -> None:
    settings.update({"google_jobs_used": {"month": month_key(), "count": used_this_month() + 1}})


def posted(text: str | None, now: datetime | None = None) -> datetime | None:
    """'3 days ago', 'an hour ago', '30+ days ago' -> a date."""
    m = _AGO.search(text or "")
    if not m:
        return None
    n = 1 if m.group(1).lower() in ("a", "an", "one") else int(m.group(1))
    unit = m.group(2).lower()
    delta = {"minute": timedelta(minutes=n), "hour": timedelta(hours=n), "day": timedelta(days=n), "week": timedelta(weeks=n), "month": timedelta(days=30 * n)}[unit]
    return (now or datetime.now(timezone.utc)) - delta


def clean_link(url: str) -> str:
    """Drop Google's tracking parameters (utm_campaign=google_jobs_apply and friends)."""
    parts = urlparse(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k)]
    return urlunparse(parts._replace(query=urlencode(query)))


def _apply_link(job: dict) -> str | None:
    """Prefer the board Google says it came from, then the employer's own site, then anything."""
    options = [o for o in job.get("apply_options") or [] if o.get("link")]
    via = (job.get("via") or "").removeprefix("via ").strip().lower()
    company = re.sub(r"[^a-z0-9]", "", (job.get("company_name") or "").lower())
    for test in (
        lambda o: via and o.get("title", "").strip().lower() == via,
        lambda o: company and company[:8] in re.sub(r"[^a-z0-9]", "", urlparse(o["link"]).netloc.lower()),
        lambda o: True,
    ):
        hit = next((o for o in options if test(o)), None)
        if hit:
            return clean_link(hit["link"])
    return None


def to_posting(job: dict) -> JobPosting | None:
    title, company = (job.get("title") or "").strip(), (job.get("company_name") or "").strip()
    if not title or not company:
        return None
    ext = job.get("detected_extensions") or {}
    via = (job.get("via") or "").removeprefix("via ").strip()
    apply = _apply_link(job)
    salary = ext.get("salary")
    lo, hi = parse_salary_text(salary)
    description = (job.get("description") or "").strip()
    highlights = job.get("job_highlights") or []
    if highlights and len(description) < 600:  # some listings carry their detail only in the highlights
        description += "\n\n" + "\n\n".join(f"{h.get('title', '')}:\n" + "\n".join(f"- {i}" for i in h.get("items") or []) for h in highlights)
    ident = job.get("job_id") or f"{company}|{title}|{job.get('location')}"
    return JobPosting(
        source="google_jobs",
        external_id=hashlib.sha1(ident.encode()).hexdigest()[:24],
        url=apply or job.get("share_link") or "https://www.google.com/search?ibp=htl;jobs",
        apply_url=apply,
        title=title,
        company=company,
        description=description,
        location=job.get("location"),
        remote=True if ext.get("work_from_home") else looks_remote(job.get("location"), title),
        salary_min=lo,
        salary_max=hi,
        salary_text=salary,
        employment_type=ext.get("schedule_type"),
        tags=[f"via {via}"] if via else [],
        posted_at=posted(ext.get("posted_at")),
    )


class GoogleJobs(JobSource):
    key = "google_jobs"
    label = "Google Jobs (LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster and more)"
    description = "Google's job search covers the big boards that block direct reading. Needs a SerpApi key: 250 free searches a month."
    homepage = "https://serpapi.com/users/sign_up"
    min_interval_minutes = 360  # about 4 runs a day x 3 searches: inside the free 250 a month
    needs_keys = ("serpapi_api_key",)

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        key = settings.get_secret("serpapi_api_key")
        if not key:
            raise SourceError("Google Jobs needs a SerpApi key.")
        limit = int(settings.get("google_jobs_monthly") or 250)
        searches: list[tuple[str, str | None]] = []
        for term in phrases(query, 2, self.key):
            if query.onsite_ok and query.locations:
                searches.append((term, query.locations[0]))
            if query.remote_ok:
                searches.append((f"{term} remote", None))
        out: list[JobPosting] = []
        for q, where in searches[:SEARCHES_PER_RUN]:
            if used_this_month() >= limit:
                break  # the month's searches are used up; the count starts over on the 1st
            params = {"engine": "google_jobs", "q": q, "hl": "en", "gl": "us", "api_key": key}
            if where:
                params["location"] = where
            resp = await client.get(ENDPOINT, params=params)
            _count_search()
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            if resp.status_code == 401 or "Invalid API key" in str(data.get("error", "")):
                raise SourceError("SerpApi didn't accept the key. Check it in Settings.")
            if resp.status_code == 429 or "run out of searches" in str(data.get("error", "")).lower():
                raise SourceError("The SerpApi plan has no searches left this month.")
            if data.get("error") and "hasn't returned any results" not in data["error"]:
                raise SourceError(f"SerpApi: {data['error']}")
            resp.raise_for_status()
            out += [p for p in (to_posting(j) for j in data.get("jobs_results") or []) if p is not None]
        return out
