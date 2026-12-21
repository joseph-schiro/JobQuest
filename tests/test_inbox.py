import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from jobquest import llm
from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import inbox, tracker

REJECTION = """Hi Morgan,

Thank you for your interest in the Help Desk Technician position at Lakeside Credit Union and for taking the time to apply.
After careful consideration, we have decided to move forward with other candidates whose experience more closely matches our needs.
We wish you the best in your search.

Lakeside Credit Union Talent Team"""
INVITE = """Hello Morgan, thanks for applying to the IT Support Specialist role at Brightwave Analytics! We'd love to schedule a
30-minute phone screen. Could you send me your availability for next week? Best, Priya (Recruiter, Brightwave)"""
RECEIVED = "Thank you for applying to Orchard Health! We have received your application for Data Analyst and will be in touch."


def add(company: str, title: str, status: str = "applied") -> int:
    with session_scope() as s:
        job = Job(source="test", external_id=f"in-{company}", url="https://example.com", title=title, company=company,
                  description="x" * 300, dedupe_key=f"in-{company}", stage="ready", user_status=status)  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


def test_rules_read_the_common_kinds():
    assert inbox.guess_kind(REJECTION) == "rejection"
    assert inbox.guess_kind(INVITE) == "interview"
    assert inbox.guess_kind(RECEIVED) == "received"
    assert inbox.guess_kind("We are pleased to extend an offer for the role.") == "offer"
    assert inbox.guess_kind("Please complete the coding assessment within 5 days.") == "next_step"


def test_matching_finds_the_company_even_with_other_jobs_tracked(monkeypatch):
    monkeypatch.setattr(llm, "get_provider", lambda purpose="interactive": None)
    lakeside = add("Lakeside Credit Union", "Help Desk Technician")
    add("Brightwave Analytics", "IT Support Specialist")
    add("Orchard Health", "Data Analyst", "saved")
    read = asyncio.run(inbox.read(REJECTION))
    assert read["kind"] == "rejection" and read["job_id"] == lakeside and not read["ai"]
    assert read["job"]["company"] == "Lakeside Credit Union"


def test_an_invite_without_a_time_moves_to_interviewing_with_a_reply_reminder():
    job_id = add("Brightwave Two", "IT Support Specialist")
    res = inbox.apply(job_id, "interview", "They'd like a phone screen", to_do="Send your availability")
    assert res["moved"]
    events = tracker.events_for(job_id)
    assert any(e["kind"] == "followup" and e["title"] == "Send your availability" and not e["done"] for e in events)
    assert any(e["kind"] == "heard_back" for e in events)


def test_an_invite_with_a_time_puts_it_on_the_calendar():
    job_id = add("Brightwave Three", "IT Support Specialist")
    at = datetime.now(timezone.utc) + timedelta(days=4)
    res = inbox.apply(job_id, "interview", "Phone screen Tuesday", interview_at=at, interview_kind="phone", with_whom="Priya")
    assert res["event"]["title"] == "Phone call with Priya"


def test_confirmation_marks_a_saved_job_applied():
    job_id = add("Orchard Two", "Data Analyst", "saved")
    inbox.apply(job_id, "received", "They got your application")
    with session_scope() as s:
        assert s.get(Job, job_id).user_status == "applied"


def test_ai_reading_is_limited_to_tracked_jobs(monkeypatch):
    job_id = add("Northwind Traders", "Support Analyst")

    class Fake:
        supports_web = False

        async def complete_json(self, system, prompt, model, **kw):
            assert "Northwind Traders" in prompt and "Today is" in prompt
            return model(kind="interview", job_id=999999, summary="They want to talk Tuesday at 3.", interview_at="2031-03-04T15:00",
                         interview_kind="video", with_whom="Sam (hiring manager)")  # fmt: skip

    monkeypatch.setattr(llm, "get_provider", lambda purpose="interactive": Fake())
    read = asyncio.run(inbox.read("Hi! Northwind Traders here about the Support Analyst role. Can we meet on video Tuesday at 3pm?"))
    assert read["ai"] and read["kind"] == "interview"
    assert read["job_id"] == job_id  # the made-up id was ignored; the code match stands
    assert read["interview_at"].year == 2031 and read["with_whom"].startswith("Sam")


def test_email_endpoints():
    job_id = add("Endpoint Co", "Analyst")
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    res = c.post("/api/tracker/email/apply", json={"job_id": job_id, "kind": "offer", "summary": "An offer!"})
    assert res.status_code == 200
    assert c.get(f"/api/jobs/{job_id}").json()["user_status"] == "offer"


def test_shared_title_words_alone_dont_pick_the_job():
    import asyncio

    from jobquest.services import inbox

    jobs = [{"id": 1, "title": "IT Support Specialist", "company": "LifeMD", "status": "applied"}]
    ranked = inbox.match_jobs("Thank you for your interest in the Technical Support Specialist role with Action Labor & Staffing.", jobs)
    assert ranked and ranked[0][1] < 2.5  # on the shortlist, not chosen
    ranked = inbox.match_jobs("Thanks for applying to LifeMD.", jobs)
    assert ranked and ranked[0][1] >= 2.5  # the company named: chosen


def test_whole_words_a_named_company_and_no_pick_on_a_tie(monkeypatch):
    monkeypatch.setattr(llm, "get_provider", lambda *a, **k: None)  # the phrase rules, as without an AI
    ghosts = [{"id": 1, "title": "Data Engineer", "company": "Unity", "status": "applied"},
              {"id": 2, "title": "BI Developer", "company": "Intel", "status": "applied"}]  # fmt: skip
    assert inbox.match_jobs("A great opportunity in Business Intelligence awaits.", ghosts) == []  # not 'Unity' in 'opportunity'
    only_title = [{"id": 3, "title": "Support Specialist", "company": "LifeMD", "status": "applied"}]
    ranked = inbox.match_jobs("Thanks for applying for the Technical Support Specialist role with Action Labor & Staffing.", only_title)
    assert ranked and ranked[0][1] < inbox.SURE  # someone else's title: a shortlist, not a pick
    first, second = add("Tiecorp", "Data Engineer"), add("Tiecorp2", "Data Analyst")
    with session_scope() as s:
        s.get(Job, second).company = "Tiecorp"  # two applications at the company the email names
    read = asyncio.run(inbox.read("Thank you for your interest in Tiecorp. We have decided to move forward with other candidates."))
    assert read["job_id"] is None and {first, second} <= {c["id"] for c in read["candidates"]}


def test_short_and_legal_company_names_are_found():
    att = [{"id": 1, "title": "Network Engineer", "company": "AT&T", "status": "applied"}]
    assert inbox.match_jobs("Thank you for applying to AT&T for the Network Engineer role.", att)[0][1] >= inbox.SURE
    msft = [{"id": 2, "title": "Support Engineer", "company": "Microsoft Corporation", "status": "applied"}]
    assert inbox.match_jobs("Thanks for your interest in Microsoft. We're not moving forward.", msft)[0][1] >= inbox.SURE


def test_stray_letters_and_the_more_specific_company():
    x = [{"id": 1, "title": "Analyst", "company": "X Corp.", "status": "applied"}]
    footer = "Thanks for applying to Northwind. Follow us on LinkedIn | X | Instagram. We chose another candidate."
    assert not inbox.match_jobs(footer, x) or inbox.match_jobs(footer, x)[0][1] < inbox.SURE
    the = [{"id": 2, "title": "Buyer", "company": "The Limited", "status": "applied"}]
    assert not inbox.match_jobs("Thank you for the time you spent with us.", the)
    acme = [{"id": 3, "title": "Data Analyst", "company": "Acme Co", "status": "applied"},
            {"id": 4, "title": "Data Analyst", "company": "Acme Health", "status": "applied"}]  # fmt: skip
    ranked = inbox.match_jobs("Thank you for applying to Acme Health for the Data Analyst role.", acme)
    assert ranked[0][0] == 4 and ranked[0][1] > ranked[1][1]
