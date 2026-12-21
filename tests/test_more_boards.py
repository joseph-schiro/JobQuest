import asyncio
import json
from datetime import datetime, timezone

import httpx

from jobquest import settings
from jobquest.sources import ALL_SOURCES, SearchQuery, google_jobs, polite
from jobquest.sources.company_boards import workday_site

QUERY = SearchQuery(terms=["Systems Administrator"], keywords=[], remote_ok=True, onsite_ok=True, locations=["Denver, CO"], country="United States")

SERP_JOB = {
    "title": "Systems Administrator",
    "company_name": "Acme Health",
    "location": "Denver, CO",
    "via": "LinkedIn",
    "share_link": "https://www.google.com/search?ibp=htl;jobs&htidocid=abc",
    "description": "Keep our Windows and Linux servers healthy. " * 20,
    "detected_extensions": {"posted_at": "3 days ago", "salary": "82K–136K a year", "work_from_home": True, "schedule_type": "Full-time"},
    "apply_options": [
        {"title": "BeBee", "link": "https://us.bebee.com/job/1?utm_source=google_jobs_apply"},
        {"title": "LinkedIn", "link": "https://www.linkedin.com/jobs/view/123?utm_campaign=google_jobs_apply&refId=7"},
    ],
    "job_id": "eyJqb2JfdGl0bGUiOiJTeXMifQ==",
}


def test_google_jobs_listing_keeps_the_original_board():
    p = google_jobs.to_posting(SERP_JOB)
    assert p.source == "google_jobs" and p.tags == ["via LinkedIn"]
    assert p.apply_url == "https://www.linkedin.com/jobs/view/123?refId=7"  # the board it came from, tracking stripped
    assert p.salary_min == 82000 and p.salary_max == 136000 and p.remote is True
    assert (datetime.now(timezone.utc) - p.posted_at).days == 3
    assert google_jobs.to_posting({"title": "", "company_name": "x"}) is None


def test_relative_dates():
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    assert google_jobs.posted("an hour ago", now).hour == 23
    assert google_jobs.posted("30+ days ago", now).day == 20 and google_jobs.posted("30+ days ago", now).month == 11
    assert google_jobs.posted("just now", now) is None


def test_google_jobs_stays_inside_the_monthly_allowance(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(dict(request.url.params))
        return httpx.Response(200, json={"jobs_results": [SERP_JOB]})

    monkeypatch.setattr(settings, "get_secret", lambda name: "test-key" if name == "serpapi_api_key" else None)
    settings.update({"google_jobs_used": {"month": google_jobs.month_key(), "count": 248}, "google_jobs_monthly": 250})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await ALL_SOURCES["google_jobs"].fetch(QUERY, client)

    posts = asyncio.run(run())
    assert len(calls) == 2  # 248 + 2 = the limit; the third planned search waits for next month
    assert calls[0]["engine"] == "google_jobs" and calls[0]["location"] == "Denver, CO" and calls[1]["q"].endswith("remote")
    assert len(posts) == 2 and google_jobs.used_this_month() == 250
    settings.update({"google_jobs_used": {}})


BUILTIN_HTML = """<html><body>
<div id="job-card-111" data-id="job-card">
  <a href="/company/acme" data-id="company-title">Acme Corp</a>
  <a href="/job/systems-administrator/111" data-id="job-card-title">Systems Administrator</a>
  <span class="font-barlow text-gray-04">Hybrid</span>
  <span class="font-barlow text-gray-04">Denver, CO, USA</span>
  <span class="font-barlow text-gray-04">90K-120K Annually</span>
  <span class="font-barlow text-gray-04">Mid level</span>
</div></body></html>"""
BUILTIN_JOB = """<html><script type="application/ld&#x2B;json">{"@type":"JobPosting","title":"Systems Administrator",
"description":"<p>Run the servers.</p>","datePosted":"2026-12-14","employmentType":"FULL_TIME"}</script></html>"""


def test_built_in_cards_and_job_pages(monkeypatch):
    monkeypatch.setattr(polite, "DELAY_SCALE", 0)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text=BUILTIN_JOB if "/job/" in request.url.path else BUILTIN_HTML)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await ALL_SOURCES["builtin"].fetch(QUERY, client)

    posts = asyncio.run(run())
    assert len(posts) == 1
    p = posts[0]
    assert (p.title, p.company, p.location, p.salary_min, p.salary_max, p.remote) == ("Systems Administrator", "Acme Corp", "Denver, CO, USA", 90000, 120000, False)
    assert p.description == "Run the servers." and p.employment_type == "Full Time"
    assert any("city=Denver" in u and "state=Colorado" in u for u in seen) and any("/jobs/remote" in u for u in seen)


def test_workday_addresses():
    assert workday_site("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite") == ("nvidia.wd5.myworkdayjobs.com", "nvidia", "NVIDIAExternalCareerSite")
    assert workday_site("acme.wd1.myworkdayjobs.com/Careers/job/US-CO-Denver/x_JR1") == ("acme.wd1.myworkdayjobs.com", "acme", "Careers")
    assert workday_site("https://example.com/careers") is None


def test_workday_search_and_details(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert json.loads(request.content)["searchText"] == "Systems Administrator"
            return httpx.Response(200, json={"total": 2, "jobPostings": [
                {"title": "Systems Administrator II", "externalPath": "/job/US-CO-Denver/Sys-Admin_JR1", "locationsText": "US, CO, Denver", "postedOn": "Posted 2 Days Ago", "bulletFields": ["JR1"]},
                {"title": "Pastry Chef", "externalPath": "/job/US-CO-Denver/Chef_JR2", "locationsText": "US, CO, Denver", "postedOn": "Posted Today", "bulletFields": ["JR2"]},
            ]})  # fmt: skip
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "<p>Patch servers.</p>", "externalUrl": "https://acme.wd1.myworkdayjobs.com/Careers/job/x", "timeType": "Full time"},
                                         "hiringOrganization": {"name": "2100 Acme Industries"}})  # fmt: skip

    real_sleep = asyncio.sleep
    monkeypatch.setattr("jobquest.sources.company_boards.asyncio.sleep", lambda s: real_sleep(0))
    q = SearchQuery(terms=["Systems Administrator"], keywords=[], remote_ok=True, onsite_ok=True, locations=[], country="United States",
                    watchlist={"workday": ["https://acme.wd1.myworkdayjobs.com/en-US/Careers"]})  # fmt: skip

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await ALL_SOURCES["workday"].fetch(q, client)

    posts = asyncio.run(run())
    assert [p.title for p in posts] == ["Systems Administrator II"]  # the pastry chef isn't relevant
    p = posts[0]
    assert p.company == "Acme Industries" and p.description == "Patch servers." and p.apply_url.endswith("/Careers/job/x")


def test_hourly_and_monthly_pay_become_yearly():
    from jobquest.sources.base import JobPosting
    from jobquest.sources.company_boards import lever_pay
    from jobquest.sources.keyed_apis import usajobs_pay

    assert usajobs_pay({"MinimumRange": "25.12", "MaximumRange": "29.31", "RateIntervalCode": "PH"}) == (25.12 * 2080, 29.31 * 2080)
    assert usajobs_pay({"MinimumRange": "72553", "MaximumRange": "94317", "RateIntervalCode": "PA"}) == (72553.0, 94317.0)
    assert usajobs_pay({"MinimumRange": "0", "MaximumRange": "0", "RateIntervalCode": "WC"}) == (None, None)  # unpaid
    assert lever_pay({"min": 6000, "max": 7000, "interval": "per-month-salary"}) == (72000.0, 84000.0)
    assert lever_pay({"min": 90000, "max": 110000}) == (90000.0, 110000.0)
    assert lever_pay({"min": 500, "max": 500, "interval": "one-time"}) == (None, None)
    # any board that hands over an hourly wage without saying so
    p = JobPosting(source="t", external_id="1", url="https://example.com", title="Tech", company="Acme", salary_min=22, salary_max=28)
    assert (p.salary_min, p.salary_max) == (22 * 2080, 28 * 2080)
    p = JobPosting(source="t", external_id="2", url="https://example.com", title="Tech", company="Acme", salary_min=65000, salary_max=80000)
    assert (p.salary_min, p.salary_max) == (65000, 80000)


def test_pay_from_job_pages_and_himalayas_honours_its_period():
    from jobquest.sources.base import JobPosting, jsonld_pay
    from jobquest.sources.keyed_apis import usajobs_pay
    from jobquest.sources.remote_boards import himalayas_pay

    hourly = {"baseSalary": {"@type": "MonetaryAmount", "value": {"minValue": 25, "maxValue": 30, "unitText": "HOUR"}}}
    assert jsonld_pay(hourly) == (25 * 2080, 30 * 2080)
    assert jsonld_pay({"baseSalary": {"minValue": 90000, "maxValue": 120000}}) == (90000.0, 120000.0)  # flat, yearly
    assert jsonld_pay({"baseSalary": {"value": {"minValue": 6000, "unitText": "MONTH"}}}) == (72000.0, 72000.0)
    assert jsonld_pay({}) == (None, None)
    assert himalayas_pay({"minSalary": 300, "maxSalary": 450, "salaryPeriod": "weekly"}) == (15600.0, 23400.0)
    assert himalayas_pay({"minSalary": 80000, "maxSalary": 100000, "salaryPeriod": "annual"}) == (80000.0, 100000.0)
    assert usajobs_pay({"MinimumRange": "2.00", "MaximumRange": "3.00", "RateIntervalCode": "PW"}) == (None, None)  # piece work
    late = JobPosting(source="t", external_id="3", url="https://example.com", title="Tech", company="Acme")
    late.salary_min, late.salary_max = 25.0, 30.0  # filled in from the job page after the card was read
    late.yearly_pay()
    assert (late.salary_min, late.salary_max) == (25 * 2080, 30 * 2080)
