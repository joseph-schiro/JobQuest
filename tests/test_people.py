import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import people


def client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1:8765")


def test_people_show_up_on_jobs_at_their_company():
    c = client()
    sam = c.post("/api/people", json={"name": "Sam Ortiz", "company": "Brightwave Analytics, Inc.", "how": "coworker", "notes": "We ran the help desk at Lakeside together"}).json()
    with session_scope() as s:
        job = Job(source="test", external_id="ppl-1", url="https://example.com", title="Support Analyst", company="Brightwave Analytics",
                  description="x" * 300, dedupe_key="ppl-1", stage="ready")  # fmt: skip
        s.add(job)
        s.flush()
        job_id = job.id
    detail = c.get(f"/api/jobs/{job_id}").json()
    assert [p["name"] for p in detail["people"]] == ["Sam Ortiz"]
    assert people.company_key("The Brightwave Analytics Inc.") == people.company_key("brightwave analytics")
    res = c.post(f"/api/people/{sam['id']}/contacted", json={"check_back_days": 7}).json()
    assert res["person"]["last_contact"] and res["reward"]["xp_gained"] == 15
    assert res["person"]["next_contact"]


def test_check_ins_that_are_due_reach_the_agenda():
    c = client()
    due = datetime.now(timezone.utc) - timedelta(hours=1)
    p = c.post("/api/people", json={"name": "Riley Chen", "how": "friend", "next_contact": due.isoformat()}).json()
    agenda = c.get("/api/tracker/agenda").json()
    assert any(x["id"] == p["id"] for x in agenda["people"])
    c.post(f"/api/people/{p['id']}/contacted", json={})
    agenda = c.get("/api/tracker/agenda").json()
    assert not any(x["id"] == p["id"] for x in agenda["people"])


def test_referral_draft_without_ai_names_the_job():
    p = people.save({"name": "Dana Reyes", "company": "Orchard Health", "how": "school"})
    with session_scope() as s:
        job = Job(source="test", external_id="ppl-2", url="https://example.com", title="Data Analyst", company="Orchard Health",
                  description="x" * 300, dedupe_key="ppl-2", stage="ready")  # fmt: skip
        s.add(job)
        s.flush()
        job_id = job.id
    msg = asyncio.run(people.draft(None, p["id"], "referral", job_id))
    assert msg["body"].startswith("Hi Dana,") and "Data Analyst role at Orchard Health" in msg["body"] and not msg["ai"]


def test_ai_draft_gets_the_notes(monkeypatch):
    p = people.save({"name": "Lee Park", "how": "recruiter", "notes": "Met at the March career fair"})
    seen = {}

    class Fake:
        supports_web = False

        async def complete_json(self, system, prompt, model, **kw):
            seen["prompt"] = prompt
            return model(subject="Hello", body="Hi Lee, great meeting you at the March career fair.")

    msg = asyncio.run(people.draft(Fake(), p["id"], "checkin"))
    assert "March career fair" in seen["prompt"] and msg["ai"]


def test_edit_and_delete():
    c = client()
    p = c.post("/api/people", json={"name": "Temp Person"}).json()
    assert c.put(f"/api/people/{p['id']}", json={"name": "Temp Person", "role": "Hiring manager", "how": "met"}).json()["role"] == "Hiring manager"
    c.delete(f"/api/people/{p['id']}")
    assert not any(x["id"] == p["id"] for x in c.get("/api/people").json())
