"""Sources that need a free API key: USAJOBS, Adzuna, Jooble. These cover on-site/hybrid US jobs."""

from __future__ import annotations

import httpx

from .. import settings
from .base import JobPosting, JobSource, SearchQuery, SourceError, html_to_text, looks_remote, parse_date, phrases
from .base import parse_salary_text, yearly


def _where(query: SearchQuery) -> list[str | None]:
    """Locations to search: each preferred location if on-site is OK, else nationwide."""
    if query.onsite_ok and query.locations:
        return list(query.locations[:3])
    return [None]


# USAJOBS' RateIntervalCode: per annum, hour, day, week, two weeks, month, school year. Anything else (fee basis,
# piece work, without compensation) isn't a salary that compares with yours.
_USAJOBS_PER_YEAR = {"PA": 1, "SY": 1, "PH": 2080, "PD": 260, "PW": 52, "BW": 26, "PM": 12}


def usajobs_pay(pay: dict) -> tuple[float | None, float | None]:
    """Federal wage-grade jobs are paid by the hour ("PH"): $25.12 an hour, not $25 a year."""
    return yearly(pay.get("MinimumRange"), pay.get("MaximumRange"), _USAJOBS_PER_YEAR.get(pay.get("RateIntervalCode") or "PA"))

class USAJobs(JobSource):
    key = "usajobs"
    label = "USAJOBS"
    description = "Official US federal government jobs. Free key from developer.usajobs.gov."
    homepage = "https://developer.usajobs.gov/apirequest/"
    min_interval_minutes = 120
    needs_keys = ("usajobs_api_key", "usajobs_email")

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        key, email = settings.get_secret("usajobs_api_key"), settings.get("usajobs_email")
        if not key or not email:
            raise SourceError("USAJOBS needs an API key and the email you registered with.")
        headers = {"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key}
        out = []
        for term in phrases(query, 4, self.key):
            for where in _where(query):
                params: dict = {"Keyword": term, "ResultsPerPage": 50}
                if where:
                    params["LocationName"] = where
                if query.remote_ok and not query.onsite_ok:
                    params["RemoteIndicator"] = "True"
                resp = await client.get("https://data.usajobs.gov/api/search", params=params, headers=headers)
                resp.raise_for_status()
                items = resp.json().get("SearchResult", {}).get("SearchResultItems", [])
                for item in items:
                    d = item.get("MatchedObjectDescriptor", {})
                    pay = (d.get("PositionRemuneration") or [{}])[0]
                    details = (d.get("UserArea") or {}).get("Details") or {}
                    description = "\n\n".join(
                        x for x in (details.get("JobSummary"), d.get("QualificationSummary"),
                                    "\n".join(details.get("MajorDuties") or [])) if x
                    )  # fmt: skip
                    location = d.get("PositionLocationDisplay")
                    out.append(
                        JobPosting(
                            source=self.key,
                            external_id=str(d.get("PositionID") or item.get("MatchedObjectId")),
                            url=d.get("PositionURI"),
                            apply_url=(d.get("ApplyURI") or [None])[0],
                            title=d.get("PositionTitle", ""),
                            company=d.get("OrganizationName") or d.get("DepartmentName", "US Government"),
                            company_url="https://www.usajobs.gov",
                            description=description,
                            location=location,
                            remote=bool(details.get("RemoteIndicator")) or looks_remote(location),
                            salary_min=usajobs_pay(pay)[0],
                            salary_max=usajobs_pay(pay)[1],
                            employment_type=", ".join(s.get("Name", "") for s in d.get("PositionSchedule") or []),
                            posted_at=parse_date(d.get("PublicationStartDate")),
                        )
                    )
        return out


class Adzuna(JobSource):
    key = "adzuna"
    label = "Adzuna"
    description = "Big aggregator incl. on-site jobs. Free key from developer.adzuna.com."
    homepage = "https://developer.adzuna.com/"
    min_interval_minutes = 120
    needs_keys = ("adzuna_app_id", "adzuna_app_key")

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        app_id, app_key = settings.get("adzuna_app_id"), settings.get_secret("adzuna_app_key")
        if not app_id or not app_key:
            raise SourceError("Adzuna needs an app ID and app key.")
        country = settings.get("adzuna_country") or "us"
        out = []
        for term in phrases(query, 4, self.key):
            for where in _where(query):
                params: dict = {
                    "app_id": app_id,
                    "app_key": app_key,
                    "what": term + (" remote" if query.remote_ok and not query.onsite_ok else ""),
                    "results_per_page": 50,
                    "max_days_old": 30,
                    "content-type": "application/json",
                }
                if where:
                    params["where"] = where
                resp = await client.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
                resp.raise_for_status()
                for j in resp.json().get("results", []):
                    location = (j.get("location") or {}).get("display_name")
                    description = html_to_text(j.get("description"))
                    out.append(
                        JobPosting(
                            source=self.key,
                            external_id=str(j["id"]),
                            url=j["redirect_url"],
                            title=html_to_text(j.get("title")),
                            company=(j.get("company") or {}).get("display_name", ""),
                            description=description,  # Adzuna only provides a snippet
                            location=location,
                            remote=looks_remote(j.get("title"), description),
                            salary_min=j.get("salary_min"),
                            salary_max=j.get("salary_max"),
                            employment_type=j.get("contract_time") or j.get("contract_type"),
                            posted_at=parse_date(j.get("created")),
                        )
                    )
        return out


class Jooble(JobSource):
    key = "jooble"
    label = "Jooble"
    description = "Global aggregator. Free key from jooble.org/api/about."
    homepage = "https://jooble.org/api/about"
    min_interval_minutes = 180
    needs_keys = ("jooble_api_key",)

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        key = settings.get_secret("jooble_api_key")
        if not key:
            raise SourceError("Jooble needs an API key.")
        out = []
        for term in phrases(query, 3, self.key):
            for where in _where(query):
                body = {"keywords": term + (" remote" if query.remote_ok and not query.onsite_ok else "")}
                if where:
                    body["location"] = where
                resp = await client.post(f"https://jooble.org/api/{key}", json=body)
                resp.raise_for_status()
                for j in resp.json().get("jobs", []):
                    lo, hi = parse_salary_text(j.get("salary"))
                    description = html_to_text(j.get("snippet"))
                    out.append(
                        JobPosting(
                            source=self.key,
                            external_id=str(j.get("id") or j.get("link")),
                            url=j["link"],
                            title=html_to_text(j.get("title")),
                            company=j.get("company") or "",
                            description=description,
                            location=j.get("location"),
                            remote=looks_remote(j.get("location"), j.get("title"), description),
                            salary_min=lo,
                            salary_max=hi,
                            salary_text=j.get("salary") or None,
                            employment_type=j.get("type"),
                            posted_at=parse_date(j.get("updated")),
                        )
                    )
        return out
