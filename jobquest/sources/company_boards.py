"""Companies' own applicant-tracking boards (public APIs): Greenhouse, Lever, Ashby, Workable,
Recruitee, SmartRecruiters and Workday.

These come straight from the employer, so they're the most trustworthy postings available.
The user adds company slugs to their watchlist, e.g. greenhouse.io/<slug>.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

from .base import JobPosting, JobSource, SearchQuery, html_to_text, looks_remote, parse_date, phrases, yearly
from .textmatch import relevant

log = logging.getLogger(__name__)


def _pretty(slug: str) -> str:
    return slug.replace("-", " ").replace("_", " ").title()


_LEVER_PER_YEAR = {"per-year-salary": 1, "per-month-salary": 12, "per-week-salary": 52, "per-day-wage": 260, "per-hour-wage": 2080}


def lever_pay(salary: dict) -> tuple[float | None, float | None]:
    """Lever says how a range is paid; a one-time amount isn't a salary."""
    return yearly(salary.get("min"), salary.get("max"), _LEVER_PER_YEAR.get(salary.get("interval") or "per-year-salary"))

class _BoardSource(JobSource):
    min_interval_minutes = 180

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out: list[JobPosting] = []
        for slug in query.watchlist.get(self.key, []):
            try:
                out.extend(p for p in await self.fetch_board(slug.strip(), client) if relevant(p.title, query.wanted))
            except httpx.HTTPError as exc:
                log.warning("%s board '%s' failed: %s", self.label, slug, exc)
        return out

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        raise NotImplementedError


class Greenhouse(_BoardSource):
    key = "greenhouse"
    label = "Greenhouse boards"
    description = "Company watchlist: jobs straight from employers using Greenhouse."
    homepage = "https://www.greenhouse.com"

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        base = f"https://boards-api.greenhouse.io/v1/boards/{slug}"
        company = _pretty(slug)
        try:
            meta = await client.get(base)
            if meta.is_success:
                company = meta.json().get("name") or company
        except httpx.HTTPError:
            pass
        resp = await client.get(f"{base}/jobs", params={"content": "true"})
        resp.raise_for_status()
        out = []
        for j in resp.json().get("jobs", []):
            location = (j.get("location") or {}).get("name")
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['id']}",
                    url=j["absolute_url"],
                    title=j.get("title", ""),
                    company=company,
                    description=html_to_text(j.get("content")),
                    location=location,
                    remote=looks_remote(location),
                    posted_at=parse_date(j.get("first_published") or j.get("updated_at")),
                )
            )
        return out


class Lever(_BoardSource):
    key = "lever"
    label = "Lever boards"
    description = "Company watchlist: jobs straight from employers using Lever."
    homepage = "https://www.lever.co"

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
        resp.raise_for_status()
        out = []
        for j in resp.json():
            cats = j.get("categories") or {}
            sections = "\n\n".join(
                f"{sec.get('text', '')}\n{html_to_text(sec.get('content'))}" for sec in j.get("lists") or []
            )
            description = "\n\n".join(
                part for part in (j.get("descriptionPlain"), sections, j.get("additionalPlain")) if part
            )
            salary = j.get("salaryRange") or {}
            workplace = (j.get("workplaceType") or "").lower()
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['id']}",
                    url=j["hostedUrl"],
                    apply_url=j.get("applyUrl"),
                    title=j.get("text", ""),
                    company=_pretty(slug),
                    description=description,
                    location=cats.get("location"),
                    remote=True if workplace == "remote" else False if workplace in ("onsite", "hybrid") else None,
                    salary_min=lever_pay(salary)[0],
                    salary_max=lever_pay(salary)[1],
                    employment_type=cats.get("commitment"),
                    posted_at=parse_date(j.get("createdAt")),
                )
            )
        return out


class Ashby(_BoardSource):
    key = "ashby"
    label = "Ashby boards"
    description = "Company watchlist: jobs straight from employers using Ashby."
    homepage = "https://www.ashbyhq.com"

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(
            f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"}
        )
        resp.raise_for_status()
        out = []
        for j in resp.json().get("jobs", []):
            comp = j.get("compensation") or {}
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['id']}",
                    url=j.get("jobUrl") or j.get("applyUrl"),
                    apply_url=j.get("applyUrl"),
                    title=(j.get("title") or "").strip(),
                    company=_pretty(slug),
                    description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml")),
                    location=j.get("location"),
                    remote=bool(j.get("isRemote")) if j.get("isRemote") is not None else looks_remote(j.get("location")),
                    salary_text=comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary"),
                    employment_type=j.get("employmentType"),
                    posted_at=parse_date(j.get("publishedAt")),
                )
            )
        return out


class Workable(_BoardSource):
    key = "workable"
    label = "Workable boards"
    description = "Company watchlist: jobs straight from employers using Workable."
    homepage = "https://www.workable.com"

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"})
        resp.raise_for_status()
        data = resp.json()
        company = data.get("name") or _pretty(slug)
        out = []
        for j in data.get("jobs") or []:
            place = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['shortcode']}",
                    url=j.get("url") or j.get("shortlink"),
                    apply_url=j.get("application_url"),
                    title=j.get("title", ""),
                    company=company,
                    description=html_to_text(j.get("description")),
                    location=("Remote" if j.get("telecommuting") and not place else place) or None,
                    remote=True if j.get("telecommuting") else looks_remote(place),
                    employment_type=j.get("employment_type") or None,
                    posted_at=parse_date(j.get("published_on") or j.get("created_at")),
                )
            )
        return out


class Recruitee(_BoardSource):
    key = "recruitee"
    label = "Recruitee boards"
    description = "Company watchlist: jobs straight from employers using Recruitee."
    homepage = "https://recruitee.com"

    async def fetch_board(self, slug: str, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get(f"https://{slug}.recruitee.com/api/offers/")
        resp.raise_for_status()
        out = []
        for j in resp.json().get("offers") or []:
            salary = j.get("salary") or {}
            lo, hi = salary.get("min"), salary.get("max")
            yearly = (salary.get("period") or "year") == "year"
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['id']}",
                    url=j.get("careers_url"),
                    apply_url=j.get("careers_apply_url"),
                    title=j.get("title") or j.get("position") or "",
                    company=j.get("company_name") or _pretty(slug),
                    description=html_to_text(f"{j.get('description') or ''}\n{j.get('requirements') or ''}"),
                    location=j.get("location") or None,
                    remote=bool(j.get("remote")) if j.get("remote") is not None else looks_remote(j.get("location")),
                    salary_min=float(lo) if lo and yearly else None,
                    salary_max=float(hi) if hi and yearly else None,
                    employment_type=j.get("employment_type_code"),
                    posted_at=parse_date(j.get("published_at") or j.get("created_at")),
                )
            )
        return out


class SmartRecruiters(_BoardSource):
    key = "smartrecruiters"
    label = "SmartRecruiters boards"
    description = "Company watchlist: jobs straight from employers using SmartRecruiters."
    homepage = "https://www.smartrecruiters.com"
    DETAILS = 15  # the list has no descriptions; open this many relevant postings per company

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out: list[JobPosting] = []
        for slug in query.watchlist.get(self.key, []):
            try:
                out.extend(await self._board(slug.strip(), query, client))
            except httpx.HTTPError as exc:
                log.warning("SmartRecruiters board '%s' failed: %s", slug, exc)
        return out

    async def _board(self, slug: str, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
        rows: dict[str, dict] = {}
        for term in phrases(query, 3, self.key):
            resp = await client.get(base, params={"q": term, "limit": 50})
            resp.raise_for_status()
            for j in resp.json().get("content") or []:
                if relevant(j.get("name", ""), query.wanted):
                    rows.setdefault(j["id"], j)
        out = []
        for j in list(rows.values())[: self.DETAILS]:
            detail = await client.get(f"{base}/{j['id']}")
            if not detail.is_success:
                continue
            d = detail.json()
            sections = (d.get("jobAd") or {}).get("sections") or {}
            text = "\n\n".join(
                f"{s.get('title', '')}\n{html_to_text(s.get('text'))}"
                for key in ("jobDescription", "qualifications", "additionalInformation")
                if (s := sections.get(key)) and s.get("text")
            )
            loc = j.get("location") or {}
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=f"{slug}:{j['id']}",
                    url=d.get("postingUrl") or f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
                    apply_url=d.get("applyUrl"),
                    title=j.get("name", ""),
                    company=(j.get("company") or {}).get("name") or _pretty(slug),
                    description=text,
                    location=loc.get("fullLocation"),
                    remote=True if loc.get("remote") else False if loc.get("hybrid") is False and loc.get("remote") is False else None,
                    employment_type=(j.get("typeOfEmployment") or {}).get("label"),
                    posted_at=parse_date(j.get("releasedDate")),
                )
            )
        return out


# ---------------------------------------------------------------- Workday

_WD_POSTED = re.compile(r"(\d+)\+?\s*Days?\s*Ago|(Today)|(Yesterday)", re.IGNORECASE)


def workday_site(entry: str) -> tuple[str, str, str] | None:
    """'https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite' -> (host, tenant, site)."""
    url = entry.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if not host.endswith(".myworkdayjobs.com"):
        return None
    path = [p for p in parts.path.split("/") if p]
    if path and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", path[0]):
        path = path[1:]  # a language prefix like en-US
    if not path or path[0] in ("wday", "job"):
        return None
    return host, host.split(".")[0], path[0]


def _wd_posted(text: str | None) -> datetime | None:
    m = _WD_POSTED.search(text or "")
    if not m:
        return None
    days = 0 if m.group(2) else 1 if m.group(3) else int(m.group(1))
    return datetime.now(timezone.utc) - timedelta(days=days)


class Workday(JobSource):
    """Many large employers run their career site on Workday, which serves its job search as public JSON."""

    key = "workday"
    label = "Workday career sites"
    description = "Company watchlist: big employers' own career sites (the ones at something.myworkdayjobs.com)."
    homepage = "https://www.workday.com"
    min_interval_minutes = 240
    per_company = 20  # newest matches per company per search term
    details = 8  # job pages opened per company per run, for full descriptions

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        from .big_boards import already_seen

        headers = {"accept": "application/json", "content-type": "application/json", "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        out: list[JobPosting] = []
        for entry in query.watchlist.get(self.key, []):
            site = workday_site(entry)
            if site is None:
                log.warning("Not a Workday career site address: %s", entry)
                continue
            host, tenant, board = site
            api = f"https://{host}/wday/cxs/{tenant}/{board}"
            found: dict[str, JobPosting] = {}
            try:
                for term in phrases(query, 3, self.key):
                    resp = await client.post(f"{api}/jobs", json={"appliedFacets": {}, "limit": self.per_company, "offset": 0, "searchText": term}, headers=headers)
                    resp.raise_for_status()
                    for j in resp.json().get("jobPostings") or []:
                        path = j.get("externalPath") or ""
                        if not path or not relevant(j.get("title", ""), query.wanted):
                            continue
                        ext_id = f"{tenant}:{(j.get('bulletFields') or [path])[0]}"
                        found.setdefault(ext_id, JobPosting(
                            source=self.key, external_id=ext_id, url=f"https://{host}/{board}{path}", title=j.get("title", ""),
                            company=_pretty(tenant), location=j.get("locationsText"), remote=looks_remote(j.get("locationsText")),
                            posted_at=_wd_posted(j.get("postedOn")),
                        ))  # fmt: skip
                    await asyncio.sleep(1)
                seen = already_seen(self.key, list(found))
                for ext_id in [k for k in found if k not in seen][: self.details]:
                    posting = found[ext_id]
                    path = posting.url.split(f"/{board}", 1)[1]
                    resp = await client.get(f"{api}{path}", headers=headers)
                    if not resp.is_success:
                        continue
                    data = resp.json()
                    info = data.get("jobPostingInfo") or {}
                    posting.description = html_to_text(info.get("jobDescription"))
                    posting.apply_url = info.get("externalUrl") or posting.url
                    posting.employment_type = info.get("timeType")
                    posting.posted_at = parse_date(info.get("startDate")) or posting.posted_at
                    name = re.sub(r"^(?=\S*\d\S*\d)[A-Z0-9]{2,6}\s+", "", ((data.get("hiringOrganization") or {}).get("name") or "").strip())
                    if name and not name[0].isdigit():  # tenants often prefix a cost-centre code: "2100 NVIDIA USA", "IL00 Mellanox"
                        posting.company = name
                    await asyncio.sleep(1)
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("Workday site %s failed: %s", entry, exc)
            out.extend(found.values())
        return out
