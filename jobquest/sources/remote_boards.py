"""Free, keyless remote-job boards: Remotive, Remote OK, Himalayas, Jobicy, Arbeitnow, We Work Remotely."""

from __future__ import annotations

from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import httpx

from .base import JobPosting, JobSource, SearchQuery, html_to_text, parse_date, parse_salary_text, phrases, yearly


_HIMALAYAS_PER_YEAR = {"hourly": 2080, "daily": 260, "weekly": 52, "fortnightly": 26, "biweekly": 26, "monthly": 12, "annual": 1, "yearly": 1}


def himalayas_pay(j: dict) -> tuple[float | None, float | None]:
    """Himalayas says how pay is quoted (salaryPeriod); $400 a week is about $21k a year, not an hourly wage."""
    return yearly(j.get("minSalary"), j.get("maxSalary"), _HIMALAYAS_PER_YEAR.get(str(j.get("salaryPeriod") or "annual").lower(), 1))

class Remotive(JobSource):
    key = "remotive"
    label = "Remotive"
    description = "Curated remote jobs (worldwide)."
    homepage = "https://remotive.com"
    min_interval_minutes = 360  # Remotive asks for a few calls per day at most
    attribution = "Remotive"

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out: list[JobPosting] = []
        for term in phrases(query, 4, self.key):
            resp = await client.get("https://remotive.com/api/remote-jobs", params={"search": term, "limit": 50})
            resp.raise_for_status()
            for j in resp.json().get("jobs", []):
                lo, hi = parse_salary_text(j.get("salary"))
                out.append(
                    JobPosting(
                        source=self.key,
                        external_id=str(j["id"]),
                        url=j["url"],
                        title=j.get("title", ""),
                        company=j.get("company_name", ""),
                        description=html_to_text(j.get("description")),
                        location=j.get("candidate_required_location") or "Remote",
                        remote=True,
                        salary_min=lo,
                        salary_max=hi,
                        salary_text=j.get("salary") or None,
                        employment_type=j.get("job_type"),
                        tags=j.get("tags") or [],
                        posted_at=parse_date(j.get("publication_date")),
                    )
                )
        return out


class RemoteOK(JobSource):
    key = "remoteok"
    label = "Remote OK"
    description = "Large remote-only job board."
    homepage = "https://remoteok.com"
    min_interval_minutes = 360
    attribution = "Remote OK"

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get("https://remoteok.com/api")
        resp.raise_for_status()
        out = []
        for j in resp.json()[1:]:  # first element is the legal notice
            title = j.get("position", "")
            if not query.keeps(title):
                continue
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=str(j["id"]),
                    url=j.get("url") or j.get("apply_url"),
                    apply_url=j.get("apply_url"),
                    title=title,
                    company=j.get("company", ""),
                    description=html_to_text(j.get("description")),
                    location=j.get("location") or "Remote",
                    remote=True,
                    salary_min=j.get("salary_min") or None,
                    salary_max=j.get("salary_max") or None,
                    tags=j.get("tags") or [],
                    posted_at=parse_date(j.get("date")),
                )
            )
        return out


class Himalayas(JobSource):
    key = "himalayas"
    label = "Himalayas"
    description = "Remote jobs with salary data."
    homepage = "https://himalayas.app"
    min_interval_minutes = 60
    attribution = "Himalayas"

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out = []
        for term in phrases(query, 5, self.key):
            for page in (1, 2):
                resp = await client.get("https://himalayas.app/jobs/api/search", params={"q": term, "page": page})
                resp.raise_for_status()
                jobs = resp.json().get("jobs", [])
                for j in jobs:
                    restrictions = j.get("locationRestrictions") or []
                    out.append(
                        JobPosting(
                            source=self.key,
                            external_id=j.get("guid") or j.get("applicationLink"),
                            url=j.get("applicationLink") or j.get("guid"),
                            title=j.get("title", ""),
                            company=j.get("companyName", ""),
                            description=html_to_text(j.get("description")),
                            location=", ".join(restrictions) if restrictions else "Remote (worldwide)",
                            remote=True,
                            salary_min=himalayas_pay(j)[0],
                            salary_max=himalayas_pay(j)[1],
                            employment_type=j.get("employmentType"),
                            tags=j.get("categories") or [],
                            posted_at=parse_date(j.get("pubDate")),
                        )
                    )
                if len(jobs) < 20:
                    break
        return out


class Jobicy(JobSource):
    key = "jobicy"
    label = "Jobicy"
    description = "Remote jobs, filterable by region."
    homepage = "https://jobicy.com"
    min_interval_minutes = 360  # Jobicy asks for infrequent polling
    attribution = "Jobicy"

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out = []
        for term in phrases(query, 3, self.key):
            resp = await client.get("https://jobicy.com/api/jobs", params={"count": 50, "tag": term})
            resp.raise_for_status()
            for j in resp.json().get("jobs", []):
                lo = j.get("salaryMin") or j.get("annualSalaryMin")
                hi = j.get("salaryMax") or j.get("annualSalaryMax")
                out.append(
                    JobPosting(
                        source=self.key,
                        external_id=str(j["id"]),
                        url=j["url"],
                        title=j.get("jobTitle", ""),
                        company=j.get("companyName", ""),
                        description=html_to_text(j.get("jobDescription")),
                        location=j.get("jobGeo") or "Remote",
                        remote=True,
                        salary_min=float(lo) if lo else None,
                        salary_max=float(hi) if hi else None,
                        employment_type=", ".join(j.get("jobType") or []) or None,
                        tags=j.get("jobIndustry") or [],
                        posted_at=parse_date(j.get("pubDate")),
                    )
                )
        return out


class Arbeitnow(JobSource):
    key = "arbeitnow"
    label = "Arbeitnow"
    description = "Europe-focused jobs (many in Germany)."
    homepage = "https://www.arbeitnow.com"
    min_interval_minutes = 180

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        out = []
        for page in (1, 2, 3):
            resp = await client.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
            resp.raise_for_status()
            for j in resp.json().get("data", []):
                if not query.keeps(j.get("title", "")):
                    continue
                out.append(
                    JobPosting(
                        source=self.key,
                        external_id=j["slug"],
                        url=j["url"],
                        title=j.get("title", ""),
                        company=j.get("company_name", ""),
                        description=html_to_text(j.get("description")),
                        location=j.get("location"),
                        remote=bool(j.get("remote")),
                        employment_type=", ".join(j.get("job_types") or []) or None,
                        tags=j.get("tags") or [],
                        posted_at=parse_date(j.get("created_at")),
                    )
                )
        return out


class WeWorkRemotely(JobSource):
    key = "weworkremotely"
    label = "We Work Remotely"
    description = "One of the largest remote-only boards (its public RSS feed)."
    homepage = "https://weworkremotely.com"
    min_interval_minutes = 240
    attribution = "We Work Remotely"

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        resp = await client.get("https://weworkremotely.com/remote-jobs.rss")
        resp.raise_for_status()
        out = []
        for item in ElementTree.fromstring(resp.content).iter("item"):
            raw_title = item.findtext("title") or ""
            company, _, title = raw_title.partition(": ")
            if not title:
                company, title = "", raw_title
            if not query.keeps(title):
                continue
            link = item.findtext("link") or item.findtext("guid") or ""
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=item.findtext("guid") or link,
                    url=link,
                    title=title.strip(),
                    company=company.strip(),
                    description=html_to_text(item.findtext("description")),
                    location=item.findtext("region") or "Remote",
                    remote=True,
                    employment_type=item.findtext("type") or None,
                    tags=[s.strip() for s in (item.findtext("skills") or "").replace(" and ", ", ").split(",") if s.strip()][:8],
                    posted_at=_rss_date(item.findtext("pubDate")),
                )
            )
        return out


def _rss_date(value: str | None):
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
