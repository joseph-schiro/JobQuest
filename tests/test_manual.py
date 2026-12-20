import pytest
from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import manual

HEADERS = {"origin": "http://127.0.0.1:8765"}
POSTING = """Senior Help Desk Analyst
Company: Brightwater Health

We're hiring a help desk analyst to support 900 clinicians across three hospitals. You'll own the
service desk queue, image laptops with Intune, and coach two junior techs. Pay: $62,000 - $74,000 per year.
Requirements: 3+ years of help desk experience, Active Directory, Microsoft 365.
"""


def test_guess_basics_without_ai():
    b = manual.guess_basics(POSTING)
    assert b.title == "Senior Help Desk Analyst"
    assert b.company == "Brightwater Health"
    assert b.salary_text.startswith("$62,000")


def test_blocked_sites_are_never_fetched():
    assert manual.blocked("https://www.linkedin.com/jobs/view/123")
    assert manual.blocked("https://indeed.com/viewjob?jk=1")
    assert not manual.blocked("https://boards.greenhouse.io/acme/jobs/1")


@pytest.mark.asyncio
async def test_big_board_links_need_the_opt_in():
    from jobquest import settings

    settings.update({"scrapers_ok": False})
    with pytest.raises(manual.FetchRefused, match="Turn on the big job boards"):
        await manual.fetch_posting("https://www.dice.com/job-detail/1111")
    with pytest.raises(manual.FetchRefused, match="doesn't allow"):
        await manual.fetch_posting("https://www.indeed.com/viewjob?jk=1")


def test_add_manual_job_lands_in_the_quest_log():
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    r = client.post("/api/jobs/manual", json={"text": POSTING}, headers=HEADERS)
    assert r.status_code == 200, r.text
    job_id = r.json()["id"]
    with session_scope() as s:
        job = s.get(Job, job_id)
        assert job.source == "manual" and job.user_status == "saved" and job.stage == "queued_match"
        assert job.salary_min == 62000 and job.company == "Brightwater Health"
    again = client.post("/api/jobs/manual", json={"text": POSTING}, headers=HEADERS).json()
    assert again == {"id": job_id, "existing": True}
    assert client.post("/api/jobs/manual", json={"text": "too short"}, headers=HEADERS).status_code == 422
    li = client.post("/api/jobs/manual", json={"url": "https://www.linkedin.com/jobs/view/1"}, headers=HEADERS)
    assert li.status_code == 422 and "paste" in li.json()["detail"].lower()
    tracker = client.get("/api/jobs?view=tracker").json()
    assert any(j["id"] == job_id for j in tracker)
