"""The big-board readers (Indeed, LinkedIn, Dice, ClearanceJobs) against canned pages, plus back-off."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from jobquest.db import session_scope
from jobquest.models import ScanLog
from jobquest.sources import SearchQuery, polite
from jobquest.sources.big_boards import ClearanceJobs, Dice, Indeed, LinkedIn, searches
from jobquest.sources.polite import Blocked

polite.DELAY_SCALE = 0  # no politeness pauses in tests

QUERY = SearchQuery(terms=["Systems Administrator"], keywords=[], remote_ok=True, onsite_ok=True,
                    locations=["Denver, CO"], country="United States")  # fmt: skip


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_searches_cover_places_and_remote():
    assert searches(QUERY) == [("Systems Administrator", "Denver, CO"), ("Systems Administrator", None)]
    remote_only = SearchQuery(terms=["A", "B"], keywords=[], remote_ok=True, onsite_ok=False, locations=["X"], country="US")
    assert searches(remote_only) == [("A", None), ("B", None)]


@pytest.mark.asyncio
async def test_indeed_maps_pay_remote_and_company_links():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "apis.indeed.com"
        body = json.loads(request.content)["query"]
        remote = "DSQF7" in body
        job = {
            "key": "abc123" if not remote else "rem456",
            "title": "Systems Administrator",
            "sourceEmployerName": "Acme",
            "dateOnIndeed": 1766100000000,
            "description": {"html": "<p>Manage Windows servers.</p><ul><li>Active Directory</li></ul>"},
            "location": {"city": "Denver", "admin1Code": "CO", "formatted": {"long": "Denver, CO"}},
            "compensation": {"baseSalary": {"unitOfWork": "HOUR", "range": {"min": 40, "max": 50}}},
            "attributes": [{"key": "DSQF7", "label": "Remote"}] if remote else [{"key": "CF3CP", "label": "Full-time"}],
            "employer": {"name": "Acme Corp"},
            "recruit": {"viewJobUrl": "https://boards.greenhouse.io/acme/jobs/1" if not remote else "https://www.indeed.com/applystart?jk=1"},
        }
        return httpx.Response(200, json={"data": {"jobSearch": {"results": [{"job": job}]}}})

    async with client_for(handler) as client:
        posts = {p.external_id: p for p in await Indeed().fetch(QUERY, client)}
    onsite, remote = posts["abc123"], posts["rem456"]
    assert onsite.salary_min == 40 * 2080 and onsite.salary_text == "$40 – $50 /hr"
    assert onsite.apply_url == "https://boards.greenhouse.io/acme/jobs/1"  # company page kept
    assert remote.apply_url is None  # applying on Indeed itself: nothing to link
    assert remote.remote is True and onsite.employment_type == "Full-time"
    assert "Active Directory" in onsite.description and onsite.url.endswith("viewjob?jk=abc123")


LI_SEARCH = """<li><div class="base-card base-search-card job-search-card" data-entity-urn="urn:li:jobPosting:4100">
<h3 class="base-search-card__title"> Systems Administrator </h3>
<h4 class="base-search-card__subtitle"><a href="#">Globex</a></h4>
<span class="job-search-card__location">Denver, CO</span>
<span class="job-search-card__salary-info">$90,000.00 - $110,000.00</span>
<time datetime="2026-12-15">4 days ago</time></div></li>"""
LI_DETAIL = """<html><div class="show-more-less-html__markup"><p>Keep the servers humming.</p></div>
<h3 class="description__job-criteria-subheader">Employment type</h3><span class="description__job-criteria-text">Full-time</span>
<code id="applyUrl" style="display: none"><!--"https://www.linkedin.com/jobs/view/externalApply/4100?url=https%3A%2F%2Fjobs%2Elever%2Eco%2Fglobex%2F1&amp;urlHash=x"--></code></html>"""


@pytest.mark.asyncio
async def test_linkedin_reads_cards_and_job_pages():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if "seeMoreJobPostings" in request.url.path:
            return httpx.Response(200, text=LI_SEARCH)
        return httpx.Response(200, text=LI_DETAIL)

    async with client_for(handler) as client:
        posts = await LinkedIn().fetch(QUERY, client)
    assert len(posts) == 1  # same job from both searches counted once
    p = posts[0]
    assert (p.title, p.company, p.salary_min) == ("Systems Administrator", "Globex", 90000)
    assert p.description == "Keep the servers humming." and p.employment_type == "Full-time"
    assert p.apply_url == "https://jobs.lever.co/globex/1"
    assert sum("jobPosting/" in c for c in calls) == 1


def _flight(obj) -> str:
    payload = 'a:["$","$L1",null,{"jobList":' + json.dumps(obj) + "}]"
    return f'<script>self.__next_f.push([1,{json.dumps(payload)}])</script>'


@pytest.mark.asyncio
async def test_dice_reads_flight_data_and_job_page():
    job = {"guid": "1111-2222", "title": "Systems Administrator", "companyName": "Initech", "summary": "Short.",
           "detailsPageUrl": "https://www.dice.com/job-detail/1111-2222", "salary": "45 - 55",
           "jobLocation": {"displayName": "Denver, Colorado, USA"}, "workplaceTypes": ["On-Site"],
           "employmentType": "Contract", "postedDate": "2026-12-17T00:00:00Z", "easyApply": True}  # fmt: skip
    ld = {"@type": "JobPosting", "title": "Systems Administrator", "description": "<p>Full text here.</p>"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs":
            return httpx.Response(200, text="<html>" + _flight({"data": [job], "meta": {}}) + "</html>")
        return httpx.Response(200, text=f'<script type="application/ld+json">{json.dumps(ld)}</script>')

    async with client_for(handler) as client:
        posts = await Dice().fetch(QUERY, client)
    p = posts[0]
    assert p.description == "Full text here."
    assert p.salary_min == 45 * 2080 and p.salary_text == "$45 – $55 /hr"  # bare small numbers are hourly
    assert p.remote is False and "Easy Apply" in p.tags


@pytest.mark.asyncio
async def test_clearancejobs_reads_page_context_and_keeps_only_remote_for_remote_search():
    def page(rows):
        ctx = {"data": {"data": {"data": rows, "meta": {}}}}
        return f'<script id="vike_pageContext" type="application/json">{json.dumps(ctx)}</script>'

    onsite = {"id": 1, "jobName": "Systems Administrator", "companyName": "SAIC", "jobUrl": "https://www.clearancejobs.com/jobs/1/x",
              "locations": [{"location": "Aurora,  CO"}], "workplaceType": {"value": "On-site"},
              "clearance": "Top Secret/SCI", "polygraph": "None", "salaryMin": 90000, "salaryMax": 120000, "previewText": "Short"}
    hybrid = {**onsite, "id": 2, "workplaceType": {"value": "Hybrid"}}
    remote = {**onsite, "id": 3, "workplaceType": {"value": "Remote"}}
    detail = {"data": {"data": {"description": "<p>All the details.</p>", "clearance": {"id": 4, "value": "Top Secret/SCI"},
                                "polygraph": {"id": "n", "value": "None"}, "jobType": {"value": "Full-time"}}}}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs":
            rows = [onsite] if request.url.params.get("loc") == "6" else [hybrid, remote]
            return httpx.Response(200, text=page(rows))
        return httpx.Response(200, text=f'<script id="vike_pageContext" type="application/json">{json.dumps(detail)}</script>')

    async with client_for(handler) as client:
        posts = {p.external_id: p for p in await ClearanceJobs().fetch(QUERY, client)}
    assert set(posts) == {"1", "3"}  # the hybrid job from the remote search is dropped
    assert posts["1"].location == "Aurora, CO" and posts["1"].tags == ["Top Secret/SCI"]
    assert posts["1"].description.startswith("Security clearance: Top Secret/SCI\n\nAll the details.")
    assert posts["1"].salary_text == "$90,000 – $120,000 /yr" and posts["1"].employment_type == "Full-time"


@pytest.mark.asyncio
async def test_pushback_raises_blocked_and_bot_checks_are_detected():
    async with client_for(lambda r: httpx.Response(429, text="slow down")) as client:
        with pytest.raises(Blocked):
            await LinkedIn().fetch(QUERY, client)
    challenge = httpx.Response(200, text="<title>Just a moment...</title>", request=httpx.Request("GET", "https://www.dice.com/jobs"))
    with pytest.raises(Blocked):
        polite.check(challenge, "Dice")


def test_blocked_sources_back_off_longer_when_it_repeats():
    from jobquest.services.scanner import blocked_until

    now = datetime.now(timezone.utc)
    with session_scope() as s:
        s.add(ScanLog(source="dice", started_at=now - timedelta(hours=1), error="Blocked: Dice is limiting requests"))
    first = blocked_until("dice")
    assert first is not None and timedelta(hours=4) < first - now <= timedelta(hours=6)
    with session_scope() as s:
        s.add(ScanLog(source="dice", started_at=now, error="Blocked: again"))
    assert blocked_until("dice") - now > timedelta(hours=20)  # twice in a row: a full day
    with session_scope() as s:
        s.add(ScanLog(source="dice", started_at=now, fetched=5))
    assert blocked_until("dice") is None  # a good run clears it


@pytest.mark.asyncio
async def test_unofficial_sources_wait_for_opt_in(monkeypatch):
    from jobquest import settings
    from jobquest.services import scanner as scanner_mod

    ran = []

    async def fake_fetch(self, query, client):
        ran.append(self.key)
        return []

    monkeypatch.setattr(Indeed, "fetch", fake_fetch)
    monkeypatch.setattr(scanner_mod, "_profile_data", lambda: ({}, {"target_roles": ["Systems Administrator"]}))
    only_indeed = {k: k == "indeed" for k in settings.DEFAULTS["sources"]}
    settings.update({"sources": only_indeed, "scrapers_ok": False})
    await scanner_mod.scanner._scan(forced=True)
    assert ran == []
    settings.update({"scrapers_ok": True})
    await scanner_mod.scanner._scan(forced=True)
    assert ran == ["indeed"]
    settings.update({"scrapers_ok": False, "sources": settings.DEFAULTS["sources"]})



def test_more_roles_than_a_scan_holds_take_turns():
    from jobquest.sources import SearchQuery

    q = SearchQuery(terms=["A", "B", "C", "D", "E"], keywords=[], remote_ok=True, onsite_ok=False, locations=[], country="United States", watchlist={})
    seen = set()
    for turn in range(4):
        phrases = [t for t, _ in searches(q, turn)]
        assert phrases[0] == "A" and len(phrases) == 3  # the role they want most, every time
        seen |= set(phrases)
    assert seen == {"A", "B", "C", "D", "E"}  # and every other role gets its turn
