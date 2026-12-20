"""The big job boards: Indeed, LinkedIn, Dice, ClearanceJobs and Built In.

None of these offer a public API, and their terms forbid automated access, so they are "unofficial"
sources: off until the user turns them on and accepts that in Settings. They read only public,
logged-out pages, a handful of searches per scan, and back off (see polite.py) the moment a site
pushes back. Indeed's and LinkedIn's request shapes follow the open-source JobSpy project (MIT).
"""

from __future__ import annotations

import json
import logging
import re
from urllib.parse import parse_qs, urlparse

import httpx
from lxml import html as lxml_html

from .base import JobPosting, JobSource, SearchQuery, SourceError, html_to_text, looks_remote, parse_date, parse_salary_text
from .polite import BROWSER_HEADERS, US_STATES, Blocked, check, extract_json_after, json_script, jsonld_job, next_flight_data, pause, us_state
from .textmatch import relevant

log = logging.getLogger(__name__)

TERMS_PER_SCAN = 3  # search phrases per board per scan
PLACES_PER_SCAN = 2  # preferred locations per board per scan (plus one remote search)
DETAILS_PER_SCAN = 12  # job pages opened per board per scan for full descriptions

_PER_UNIT = {"HOUR": 2080, "DAY": 260, "WEEK": 52, "MONTH": 12, "YEAR": 1}
_UNIT_LABEL = {"HOUR": "/hr", "DAY": "/day", "WEEK": "/wk", "MONTH": "/mo", "YEAR": "/yr"}


def searches(query: SearchQuery) -> list[tuple[str, str | None]]:
    """(phrase, place) pairs to run; place None means a remote search."""
    places: list[str | None] = list(query.locations[:PLACES_PER_SCAN]) if query.onsite_ok else []
    if query.remote_ok or not places:
        places.append(None)
    return [(term, place) for term in query.terms[:TERMS_PER_SCAN] for place in places]


def already_seen(source: str, external_ids: list[str]) -> set[str]:
    """IDs JobQuest already has, so it never re-opens a job page it has read before."""
    if not external_ids:
        return set()
    from sqlalchemy import select

    from ..db import session_scope
    from ..models import Job

    with session_scope() as s:
        return set(s.scalars(select(Job.external_id).where(Job.source == source, Job.external_id.in_(external_ids))))


def _money(lo: float | None, hi: float | None, unit: str) -> str | None:
    def fmt(v: float) -> str:
        return f"${v:,.0f}" if v >= 1000 or float(v).is_integer() else f"${v:,.2f}"

    if lo is None and hi is None:
        return None
    span = fmt(lo) if hi in (None, lo) else fmt(hi) if lo is None else f"{fmt(lo)} – {fmt(hi)}"
    return f"{span} {_UNIT_LABEL.get(unit, '')}".strip()


class _BigBoard(JobSource):
    unofficial = True
    min_interval_minutes = 240
    full_text_min = 400  # shorter descriptions are search snippets; open the job page for the rest

    async def fetch(self, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        found: dict[str, JobPosting] = {}
        errors: list[str] = []
        first = True
        for term, place in searches(query):
            if not first:
                await pause()
            first = False
            try:
                for p in await self.search(term, place, query, client):
                    found.setdefault(p.external_id, p)
            except Blocked:
                if not found:
                    raise
                log.info("%s pushed back mid-scan; keeping the %d jobs found so far", self.label, len(found))
                break
            except (SourceError, httpx.HTTPError, ValueError, KeyError) as exc:
                errors.append(str(exc))
                log.warning("%s search %r/%r failed: %s", self.label, term, place, exc)
        if not found and errors:
            raise SourceError(errors[0])
        postings = list(found.values())
        try:
            await self.add_details(postings, query, client)
        except Blocked:
            log.info("%s pushed back while reading job pages; keeping search snippets", self.label)
        return postings

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        raise NotImplementedError

    async def add_details(self, postings: list[JobPosting], query: SearchQuery, client: httpx.AsyncClient) -> None:
        """Open job pages for the relevant, never-seen jobs that came back without a full description."""
        todo = [p for p in postings if len(p.description) < self.full_text_min and relevant(p.title, query.terms)]
        seen = already_seen(self.key, [p.external_id for p in todo])
        for p in [p for p in todo if p.external_id not in seen][:DETAILS_PER_SCAN]:
            await pause()
            try:
                await self.detail(p, client)
            except Blocked:
                raise
            except (SourceError, httpx.HTTPError, ValueError, KeyError) as exc:
                log.info("%s job page %s unreadable: %s", self.label, p.external_id, exc)

    async def detail(self, posting: JobPosting, client: httpx.AsyncClient) -> None:
        return None


# ---------------------------------------------------------------- Indeed

_INDEED_SITES = {
    "united states": ("US", "www", "en"), "usa": ("US", "www", "en"), "canada": ("CA", "ca", "en"),
    "united kingdom": ("GB", "uk", "en"), "uk": ("GB", "uk", "en"), "australia": ("AU", "au", "en"),
    "ireland": ("IE", "ie", "en"), "new zealand": ("NZ", "nz", "en"), "india": ("IN", "in", "en"),
    "germany": ("DE", "de", "de"), "netherlands": ("NL", "nl", "nl"), "france": ("FR", "fr", "fr"),
}  # fmt: skip
_INDEED_REMOTE, _INDEED_HYBRID = "DSQF7", "PAXZC"
_INDEED_QUERY = """
query JobQuestSearch {
  jobSearch(%s limit: 50 sort: DATE filters: [%s]) {
    results { job {
      key title sourceEmployerName dateOnIndeed
      description { html }
      location { countryCode admin1Code city formatted { long } }
      compensation {
        baseSalary { unitOfWork range { ... on Range { min max } ... on AtLeast { min } ... on AtMost { max } ... on Exactly { value } } }
        currencyCode
      }
      attributes { key label }
      employer { name dossier { links { corporateWebsite } } }
      recruit { viewJobUrl }
    } }
  }
}
"""


class Indeed(_BigBoard):
    key = "indeed"
    label = "Indeed"
    description = "The biggest job board. Unofficial: reads Indeed's public job search."
    homepage = "https://www.indeed.com"
    min_interval_minutes = 180

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        country, sub, lang = _INDEED_SITES.get(query.country.lower(), ("US", "www", "en"))
        where = f"what: {json.dumps(term)}"
        if place:
            where += f" location: {{where: {json.dumps(place)}, radius: 35, radiusUnit: MILES}}"
        filters = ['{ date: { field: "dateOnIndeed", start: "14d" } }']
        if place is None:
            filters.append(f'{{ keyword: {{ field: "attributes", keys: ["{_INDEED_REMOTE}"] }} }}')
        resp = await client.post(
            "https://apis.indeed.com/graphql",
            json={"query": _INDEED_QUERY % (where, ", ".join(filters))},
            headers={
                "content-type": "application/json",
                "accept": "application/json",
                "accept-language": f"{lang}-{country},{lang};q=0.9",
                # The public key Indeed's own mobile app sends (as JobSpy does); not a user secret.
                "indeed-api-key": "161092c2017b5bbab13edb12461a62d5a833871e7cad6d9d475304573de67ac8",
                "indeed-app-info": "appv=193.1; appid=com.indeed.jobsearch; osv=16.6.1; os=ios; dtype=phone",
                "indeed-co": country,
                "indeed-locale": f"{lang}-{country}",
                "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Indeed App 193.1",
            },
        )
        check(resp, "Indeed", expect_html=False)
        data = resp.json()
        search = (data.get("data") or {}).get("jobSearch")
        if search is None:
            raise SourceError(f"Indeed search failed: {str(data.get('errors'))[:200]}")
        base = f"https://{sub}.indeed.com"
        return [p for r in search.get("results") or [] if (p := self._posting(r.get("job") or {}, base))]

    def _posting(self, j: dict, base: str) -> JobPosting | None:
        if not j.get("key") or not j.get("title"):
            return None
        loc = j.get("location") or {}
        keys = {a.get("key") for a in j.get("attributes") or []}
        labels = [a.get("label") for a in j.get("attributes") or [] if a.get("label")]
        remote = True if _INDEED_REMOTE in keys and _INDEED_HYBRID not in keys else None
        place = (loc.get("formatted") or {}).get("long") or ", ".join(x for x in (loc.get("city"), loc.get("admin1Code")) if x)
        pay = (j.get("compensation") or {}).get("baseSalary") or {}
        unit = pay.get("unitOfWork") or ""
        rng = pay.get("range") or {}
        lo = rng.get("min", rng.get("value"))
        hi = rng.get("max", rng.get("value"))
        factor = _PER_UNIT.get(unit)
        apply_url = (j.get("recruit") or {}).get("viewJobUrl")
        if apply_url and urlparse(apply_url).hostname and urlparse(apply_url).hostname.endswith("indeed.com"):  # type: ignore[union-attr]
            apply_url = None  # applies on Indeed itself; there's no company page to link
        employer = j.get("employer") or {}
        return JobPosting(
            source=self.key,
            external_id=j["key"],
            url=f"{base}/viewjob?jk={j['key']}",
            apply_url=apply_url,
            company_url=((employer.get("dossier") or {}).get("links") or {}).get("corporateWebsite"),
            title=j["title"],
            company=employer.get("name") or j.get("sourceEmployerName") or "",
            description=html_to_text((j.get("description") or {}).get("html")),
            location=("Remote" if remote and not place else place) or None,
            remote=remote if remote is not None else looks_remote(place),
            salary_min=lo * factor if factor and lo else None,
            salary_max=hi * factor if factor and hi else None,
            salary_text=_money(lo, hi, unit) if factor else None,
            employment_type=", ".join(x for x in labels if x in ("Full-time", "Part-time", "Contract", "Temporary", "Internship")) or None,
            tags=[x for x in labels if x not in ("Remote", "Hybrid work")][:8],
            posted_at=parse_date(j.get("dateOnIndeed")),
        )


# ---------------------------------------------------------------- LinkedIn


def _cls(name: str) -> str:
    return f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')"


def _text(node, xpath: str) -> str:
    found = node.xpath(xpath)
    return " ".join(found[0].text_content().split()) if found else ""


class LinkedIn(_BigBoard):
    key = "linkedin"
    label = "LinkedIn"
    description = "LinkedIn's public job listings (no sign-in). Unofficial; LinkedIn limits bursts."
    homepage = "https://www.linkedin.com/jobs"
    min_interval_minutes = 240

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        params = {"keywords": term, "f_TPR": "r1209600", "start": 0}  # posted in the last 14 days
        if place:
            params |= {"location": place, "distance": 35}
        else:
            params |= {"location": query.country or "United States", "f_WT": 2}  # remote
        resp = await client.get("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search", params=params, headers=BROWSER_HEADERS)
        check(resp, "LinkedIn")
        if not resp.text.strip() or "<" not in resp.text:
            return []
        doc = lxml_html.fromstring(resp.text)
        out = []
        for card in doc.xpath("//*[contains(@data-entity-urn, 'jobPosting:')]"):
            job_id = card.get("data-entity-urn", "").rsplit(":", 1)[-1]
            title = _text(card, f".//*[{_cls('base-search-card__title')}]")
            company = _text(card, f".//*[{_cls('base-search-card__subtitle')}]")
            if not job_id.isdigit() or not title:
                continue
            location = _text(card, f".//*[{_cls('job-search-card__location')}]")
            salary = _text(card, f".//*[{_cls('job-search-card__salary-info')}]")
            lo, hi = parse_salary_text(salary)
            posted = card.xpath(".//time/@datetime")
            out.append(
                JobPosting(
                    source=self.key,
                    external_id=job_id,
                    url=f"https://www.linkedin.com/jobs/view/{job_id}",
                    title=title,
                    company=company,
                    location=location or None,
                    remote=True if place is None else looks_remote(title, location),
                    salary_min=lo,
                    salary_max=hi,
                    salary_text=salary or None,
                    posted_at=parse_date(posted[0]) if posted else None,
                )
            )
        return out

    async def detail(self, posting: JobPosting, client: httpx.AsyncClient) -> None:
        resp = await client.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{posting.external_id}", headers=BROWSER_HEADERS)
        check(resp, "LinkedIn")
        doc = lxml_html.fromstring(resp.text)
        body = doc.xpath(f"//*[{_cls('show-more-less-html__markup')}]")
        if body:
            posting.description = html_to_text(lxml_html.tostring(body[0], encoding="unicode"))
        for h in doc.xpath(f"//h3[{_cls('description__job-criteria-subheader')}]"):
            label = " ".join(h.text_content().split())
            value = h.getnext().text_content().strip() if h.getnext() is not None else ""
            if label == "Employment type" and value:
                posting.employment_type = value
            elif label == "Seniority level" and value and value != "Not Applicable":
                posting.tags = [*posting.tags, value]
        if not posting.salary_text:
            pay = _text(doc, f"//*[{_cls('compensation__salary')}]")
            if pay:
                posting.salary_text = pay
                posting.salary_min, posting.salary_max = parse_salary_text(pay)
        # "Apply on company website" jobs carry the employer's link in a commented-out <code> block.
        m = re.search(r'<code id="applyUrl"[^>]*>\s*<!--"(.*?)"-->', resp.text, re.S)
        if m:
            target = parse_qs(urlparse(m.group(1).replace("&amp;", "&")).query).get("url")
            posting.apply_url = target[0] if target else None


# ---------------------------------------------------------------- Dice


class Dice(_BigBoard):
    key = "dice"
    label = "Dice"
    description = "Tech jobs, including many contract and cleared roles. Unofficial."
    homepage = "https://www.dice.com"
    full_text_min = 600  # search results carry a 500-character summary

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        params: dict[str, str | int] = {"q": term, "filters.postedDate": "SEVEN", "page": 1, "pageSize": 30}
        if place:
            params |= {"location": place, "radius": 35, "radiusUnit": "mi"}
        else:
            params["filters.workplaceTypes"] = "Remote"
        resp = await client.get("https://www.dice.com/jobs", params=params, headers=BROWSER_HEADERS)
        check(resp, "Dice")
        job_list = extract_json_after(next_flight_data(resp.text), '"jobList":')
        if not isinstance(job_list, dict):
            raise SourceError("Dice's search page changed shape; JobQuest needs an update to read it")
        return [p for j in job_list.get("data") or [] if (p := self._posting(j))]

    def _posting(self, j: dict) -> JobPosting | None:
        guid, title = j.get("guid"), j.get("title")
        if not guid or not title:
            return None
        loc = j.get("jobLocation") or {}
        modes = [m.lower() for m in j.get("workplaceTypes") or []]
        salary = re.sub(r"\${2,}", "$", (j.get("salary") or "").strip())
        lo, hi = parse_salary_text(salary)
        if lo is None and re.fullmatch(r"\d[\d,]*\s*-\s*\d[\d,]*", salary):
            nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", salary)]
            if nums and nums[0] < 500:  # "45 - 55" on Dice means hourly
                lo, hi = nums[0] * 2080, nums[-1] * 2080
                salary = f"${nums[0]:g} – ${nums[-1]:g} /hr"
        return JobPosting(
            source=self.key,
            external_id=guid,
            url=j.get("detailsPageUrl") or f"https://www.dice.com/job-detail/{guid}",
            title=title,
            company=j.get("companyName") or "",
            description=j.get("summary") or "",
            location=loc.get("displayName") or ("Remote" if j.get("isRemote") else None),
            remote=True if "remote" in modes else False if modes else None,
            salary_min=lo,
            salary_max=hi,
            salary_text=salary or None,
            employment_type=j.get("employmentType"),
            tags=[t for t in ("Easy Apply" if j.get("easyApply") else "", j.get("employerType") or "") if t],
            posted_at=parse_date(j.get("postedDate")),
        )

    async def detail(self, posting: JobPosting, client: httpx.AsyncClient) -> None:
        resp = await client.get(posting.url, headers=BROWSER_HEADERS)
        check(resp, "Dice")
        ld = jsonld_job(resp.text)
        if ld and ld.get("description"):
            posting.description = html_to_text(ld["description"])
            pay = ld.get("baseSalary") or {}
            if posting.salary_min is None and isinstance(pay, dict) and pay.get("minValue"):
                posting.salary_min, posting.salary_max = float(pay["minValue"]), float(pay.get("maxValue") or pay["minValue"])


# ---------------------------------------------------------------- ClearanceJobs

_CJ_STATES = {
    "AL": 1, "AK": 2, "AZ": 3, "AR": 4, "CA": 5, "CO": 6, "CT": 7, "DE": 8, "FL": 9, "GA": 10, "HI": 11, "ID": 12,
    "IL": 13, "IN": 14, "IA": 15, "KS": 16, "KY": 17, "LA": 18, "ME": 19, "MD": 20, "MA": 21, "MI": 22, "MN": 23,
    "MS": 24, "MO": 25, "MT": 26, "NE": 27, "NV": 28, "NH": 29, "NJ": 30, "NM": 31, "NY": 32, "NC": 33, "ND": 34,
    "OH": 35, "OK": 36, "OR": 37, "PA": 38, "RI": 40, "SC": 41, "SD": 42, "TN": 43, "TX": 44, "UT": 45, "VT": 46,
    "VA": 48, "WA": 49, "WV": 50, "WI": 51, "WY": 52, "DC": 53,
}  # fmt: skip  (ClearanceJobs' own state filter IDs)


class ClearanceJobs(_BigBoard):
    key = "clearancejobs"
    label = "ClearanceJobs"
    description = "Jobs that need a US security clearance. Unofficial."
    homepage = "https://www.clearancejobs.com"

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        params: dict[str, str | int] = {"keywords": term, "received": 7, "limit": 20}
        if place:
            state = us_state(place)
            if state not in _CJ_STATES:
                return []
            params["loc"] = _CJ_STATES[state]
        else:
            params["remote"] = 1  # "Remote/Hybrid"; hybrid jobs are dropped below
        resp = await client.get("https://www.clearancejobs.com/jobs", params=params, headers=BROWSER_HEADERS)
        check(resp, "ClearanceJobs")
        ctx = json_script(resp.text, "vike_pageContext")
        try:
            rows = ctx["data"]["data"]["data"]  # type: ignore[index]
        except (TypeError, KeyError):
            raise SourceError("ClearanceJobs' search page changed shape; JobQuest needs an update to read it") from None
        postings = [p for j in rows or [] if (p := self._posting(j))]
        return postings if place else [p for p in postings if p.remote]

    def _posting(self, j: dict) -> JobPosting | None:
        if not j.get("id") or not j.get("jobName"):
            return None
        places = [x.get("location") for x in j.get("locations") or [] if x.get("location")]
        mode = ((j.get("workplaceType") or {}).get("value") or "").lower()
        lo, hi = j.get("salaryMin") or None, j.get("salaryMax") or None
        clearance, poly = _value(j.get("clearance")), _value(j.get("polygraph"))
        tags = [t for t in (clearance, poly if poly and poly.lower() not in ("none", "unspecified") else "") if t]
        return JobPosting(
            source=self.key,
            external_id=str(j["id"]),
            url=j.get("jobUrl") or f"https://www.clearancejobs.com/jobs/{j['id']}",
            title=j["jobName"],
            company=j.get("companyName") or "",
            description=j.get("previewText") or "",
            location=" · ".join(dict.fromkeys(" ".join(p.split()) for p in places)) or None,
            remote=True if mode == "remote" else False if mode in ("on-site", "hybrid") else None,
            salary_min=float(lo) if lo else None,
            salary_max=float(hi) if hi else None,
            salary_text=_money(lo, hi, "YEAR") if lo or hi else None,
            tags=tags,
            posted_at=parse_date(j.get("createdAt")),
        )

    async def detail(self, posting: JobPosting, client: httpx.AsyncClient) -> None:
        resp = await client.get(posting.url, headers=BROWSER_HEADERS)
        check(resp, "ClearanceJobs")
        ctx = json_script(resp.text, "vike_pageContext")
        try:
            job = ctx["data"]["data"]  # type: ignore[index]
        except (TypeError, KeyError):
            return
        text = html_to_text(job.get("description"))
        facts = [("Security clearance", _value(job.get("clearance"))), ("Polygraph", _value(job.get("polygraph"))),
                 ("Travel", _value(job.get("travel")))]  # fmt: skip
        header = "\n".join(f"{label}: {v}" for label, v in facts if v and v.lower() not in ("none", "unspecified", "no"))
        if text:
            posting.description = f"{header}\n\n{text}" if header else text
        if _value(job.get("jobType")):
            posting.employment_type = _value(job.get("jobType"))


def _value(field: object) -> str:
    """ClearanceJobs gives some fields as {"id": .., "value": ".."} and others as plain text."""
    if isinstance(field, dict):
        field = field.get("value")
    return str(field).strip() if field not in (None, "") else ""


# ---------------------------------------------------------------- Built In

_BUILTIN_PAY = re.compile(r"(\d+(?:\.\d+)?)K\s*-\s*(\d+(?:\.\d+)?)K\s*Annually", re.IGNORECASE)


class BuiltIn(_BigBoard):
    key = "builtin"
    label = "Built In"
    description = "Tech and tech-adjacent jobs at US companies, with pay on most listings. Unofficial."
    homepage = "https://builtin.com/jobs"

    async def search(self, term: str, place: str | None, query: SearchQuery, client: httpx.AsyncClient) -> list[JobPosting]:
        params: dict[str, str] = {"search": term}
        url = "https://builtin.com/jobs"
        if place:
            state = us_state(place)
            city = place.split(",")[0].strip()
            if not state or city.upper() == state or city.lower() == US_STATES[state].lower():
                params.update({"state": US_STATES[state], "country": "USA"} if state else {})
            else:
                params.update({"city": city, "state": US_STATES[state], "country": "USA"})
        else:
            url = "https://builtin.com/jobs/remote"
        resp = await client.get(url, params=params, headers=BROWSER_HEADERS)
        check(resp, "Built In")
        tree = lxml_html.fromstring(resp.text)
        out = []
        for card in tree.xpath('//div[@data-id="job-card"]'):
            link = card.xpath('.//a[@data-id="job-card-title"]')
            if not link:
                continue
            href = link[0].get("href") or ""
            job_id = href.rstrip("/").rsplit("/", 1)[-1]
            facts = [" ".join(s.text_content().split()) for s in card.xpath('.//span[contains(@class, "text-gray-04") and contains(@class, "font-barlow")]')]
            company = " ".join((card.xpath('.//a[@data-id="company-title"]') or [link[0]])[0].text_content().split())
            pay = next((f for f in facts if "Annually" in f or "Hourly" in f), None)
            m = _BUILTIN_PAY.search(pay or "")
            location = next((f for f in facts if f.endswith("USA") or f.count(",") >= 1), None)
            mode = next((f for f in facts if f in ("Remote", "Hybrid", "In-Office")), None)
            out.append(JobPosting(
                source=self.key,
                external_id=job_id,
                url=f"https://builtin.com{href}",
                title=" ".join(link[0].text_content().split()),
                company=company,
                location=location or mode,
                remote=True if mode == "Remote" else False if mode in ("Hybrid", "In-Office") else None,
                salary_min=float(m.group(1)) * 1000 if m else None,
                salary_max=float(m.group(2)) * 1000 if m else None,
                salary_text=pay,
                tags=[t for t in [mode] if t],
            ))  # fmt: skip
        return out

    async def detail(self, posting: JobPosting, client: httpx.AsyncClient) -> None:
        resp = await client.get(posting.url, headers=BROWSER_HEADERS)
        check(resp, "Built In")
        ld = jsonld_job(resp.text)
        if not ld:
            return
        if ld.get("description"):
            posting.description = html_to_text(ld["description"])
        posting.posted_at = parse_date(ld.get("datePosted")) or posting.posted_at
        posting.employment_type = (ld.get("employmentType") or "").replace("_", " ").title() or posting.employment_type
        value = ((ld.get("baseSalary") or {}).get("value") or {}) if isinstance(ld.get("baseSalary"), dict) else {}
        if posting.salary_min is None and value.get("minValue"):
            posting.salary_min, posting.salary_max = float(value["minValue"]), float(value.get("maxValue") or value["minValue"])
