from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from jobquest import settings
from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import tracker
from jobquest.services.tracker import JobEvent


def make_job(n: str, **kw) -> int:
    with session_scope() as s:
        job = Job(source="test", external_id=f"tr-{n}", url="https://example.com/j", title="Help Desk Analyst", company=f"Acme {n}",
                  description="Help people. " * 20, dedupe_key=f"tr-{n}", stage="ready", match_score=80, legit_score=90, **kw)  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


def client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1:8765")


def events(job_id: int) -> list[dict]:
    return tracker.events_for(job_id)


def test_applying_records_the_date_and_schedules_one_follow_up():
    job_id = make_job("apply")
    c = client()
    c.post(f"/api/jobs/{job_id}/status", json={"status": "saved"})
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})  # twice: still one reminder
    kinds = [e["kind"] for e in events(job_id)]
    assert kinds.count("applied") == 1 and kinds.count("followup") == 1
    follow = next(e for e in events(job_id) if e["kind"] == "followup")
    assert timedelta(days=6) < follow["at"] - datetime.now(timezone.utc) < timedelta(days=8)
    card = c.get(f"/api/jobs/{job_id}").json()
    assert card["applied_at"] and card["events"]
    board = c.get("/api/jobs", params={"view": "tracker"}).json()
    assert next(j for j in board if j["id"] == job_id)["next_event"]["kind"] == "followup"


def test_following_up_once_schedules_a_second_nudge_then_stops():
    job_id = make_job("nudge")
    c = client()
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})
    first = next(e for e in events(job_id) if e["kind"] == "followup")
    c.patch(f"/api/tracker/events/{first['id']}", json={"done": True})
    pending = [e for e in events(job_id) if e["kind"] == "followup" and not e["done"]]
    assert len(pending) == 1
    c.patch(f"/api/tracker/events/{pending[0]['id']}", json={"done": True})
    assert not [e for e in events(job_id) if e["kind"] == "followup" and not e["done"]]


def test_interview_moves_the_job_and_shows_on_the_agenda():
    job_id = make_job("iv")
    c = client()
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})
    at = datetime.now(timezone.utc) + timedelta(days=2)
    res = c.post(f"/api/tracker/jobs/{job_id}/interview", json={"at": at.isoformat(), "kind": "phone", "with_whom": "Dana"}).json()
    assert res["moved"] and res["event"]["title"] == "Phone call with Dana"
    assert c.get(f"/api/jobs/{job_id}").json()["user_status"] == "interviewing"
    assert not [e for e in events(job_id) if e["kind"] == "followup" and not e["done"]]  # no "follow up" while interviewing
    agenda = c.get("/api/tracker/agenda").json()
    assert any(i["id"] == res["event"]["id"] for i in agenda["items"])
    ics = c.get(f"/api/tracker/events/{res['event']['id']}/calendar")
    assert ics.status_code == 200 and "BEGIN:VEVENT" in ics.text and "Phone call with Dana" in ics.text
    assert "\r\n" in ics.text


def test_after_the_interview_it_asks_how_it_went_then_queues_a_thank_you():
    job_id = make_job("debrief")
    c = client()
    at = datetime.now(timezone.utc) - timedelta(hours=5)
    ev = c.post(f"/api/tracker/jobs/{job_id}/interview", json={"at": at.isoformat()}).json()["event"]
    agenda = c.get("/api/tracker/agenda").json()
    assert any(p["id"] == ev["id"] for p in agenda["past_interviews"])
    res = c.post(f"/api/tracker/events/{ev['id']}/debrief", json={"feeling": "great", "note": "They liked my ticket story"}).json()
    assert res["event"]["done"] and res["event"]["note"].startswith("Went well.")
    thanks = [e for e in events(job_id) if e["kind"] == "thanks"]
    assert len(thanks) == 1 and not thanks[0]["done"]
    agenda = c.get("/api/tracker/agenda").json()
    assert any(i["kind"] == "thanks" and i["job_id"] == job_id for i in agenda["items"])
    assert not any(p["id"] == ev["id"] for p in agenda["past_interviews"])


def test_rejection_is_met_with_kindness_and_xp():
    settings.update({"setback_plan": "Walk the dog, then call my sister"})
    job_id = make_job("no")
    c = client()
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})
    res = c.post(f"/api/tracker/jobs/{job_id}/close", json={"reason": "rejected"}).json()
    assert res["reward"]["xp_gained"] >= 25
    assert res["care"]["plan"] == "Walk the dog, then call my sister" and not res["care"]["ask_plan"]
    assert res["care"]["title"] and res["care"]["reflect"]
    job = c.get(f"/api/jobs/{job_id}").json()
    assert job["user_status"] == "closed" and job["close_reason"] == "rejected"
    assert not [e for e in events(job_id) if e["kind"] in tracker.REMINDER_KINDS]  # reminders cleared
    # closing the same job again can't farm XP
    again = c.post(f"/api/tracker/jobs/{job_id}/close", json={"reason": "rejected"}).json()
    assert again["reward"].get("xp_gained", 0) == 0
    c.post(f"/api/tracker/jobs/{job_id}/reflect", json={"text": "I'd tell a friend they did fine."})
    closing = [e for e in events(job_id) if e["kind"] == "closed"][-1]
    assert "did fine" in closing["note"]
    # reopening clears the reason
    c.post(f"/api/jobs/{job_id}/status", json={"status": None})
    assert c.get(f"/api/jobs/{job_id}").json()["close_reason"] is None
    settings.update({"setback_plan": ""})


def test_no_plan_yet_asks_for_one():
    job_id = make_job("plan")
    tracker_res = tracker.close(job_id, "rejected")
    assert tracker_res["care"]["ask_plan"]
    c = client()
    assert c.put("/api/tracker/setback-plan", json={"plan": " Go for a run "}).json()["plan"] == "Go for a run"
    assert settings.get("setback_plan") == "Go for a run"
    settings.update({"setback_plan": ""})


def test_quiet_applications_are_offered_a_kind_close():
    job_id = make_job("quiet")
    with session_scope() as s:
        job = s.get(Job, job_id)
        job.user_status = "applied"
        job.applied_at = datetime.now(timezone.utc) - timedelta(days=40)
    c = client()
    agenda = c.get("/api/tracker/agenda").json()
    assert any(q["job_id"] == job_id and q["days"] >= 40 for q in agenda["quiet"])
    c.post(f"/api/tracker/jobs/{job_id}/keep-waiting")
    agenda = c.get("/api/tracker/agenda").json()
    assert not any(q["job_id"] == job_id for q in agenda["quiet"])


def test_reminders_go_out_once(monkeypatch):
    sent = []
    monkeypatch.setattr(tracker.notifier, "notify", lambda title, message: sent.append((title, message)))
    job_id = make_job("remind")
    tracker.add_interview(job_id, datetime.now(timezone.utc) + timedelta(minutes=40), "video", "Sam")
    tracker.add_interview(job_id, datetime.now(timezone.utc) + timedelta(hours=20), "phone")
    tracker.add_reminder(job_id, datetime.now(timezone.utc) - timedelta(minutes=1), "Ping the recruiter")
    tracker.send_reminders()
    tracker.send_reminders()
    sent = [x for x in sent if "Acme remind" in x[1]]
    titles = [t for t, _ in sent]
    assert titles.count("Interview soon") == 1 and titles.count("Interview coming up") == 1 and titles.count("Ping the recruiter") == 1
    assert len(sent) == 3


def test_moving_an_event_reminds_again(monkeypatch):
    sent = []
    monkeypatch.setattr(tracker.notifier, "notify", lambda title, message: "Acme move" in message and sent.append(title))
    job_id = make_job("move")
    ev = tracker.add_interview(job_id, datetime.now(timezone.utc) + timedelta(hours=10))["event"]
    tracker.send_reminders()
    tracker.update_event(ev["id"], {"at": datetime.now(timezone.utc) + timedelta(hours=12)})
    tracker.send_reminders()
    assert sent.count("Interview coming up") == 2


def test_hiding_or_closing_clears_pending_reminders():
    job_id = make_job("hide")
    c = client()
    c.post(f"/api/jobs/{job_id}/status", json={"status": "applied"})
    c.post(f"/api/jobs/{job_id}/status", json={"status": "hidden"})
    with session_scope() as s:
        assert not list(s.scalars(select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.kind == "followup")))


def test_closing_cancels_interviews_that_wont_happen():
    job_id = make_job("cancel")
    future = tracker.add_interview(job_id, datetime.now(timezone.utc) + timedelta(days=3))["event"]
    past = tracker.add_interview(job_id, datetime.now(timezone.utc) - timedelta(days=1))["event"]
    tracker.close(job_id, "rejected")
    left = {e["id"]: e for e in events(job_id)}
    assert future["id"] not in left
    assert left[past["id"]]["done"]


def test_thank_you_note_uses_the_debrief_and_ticks_the_reminder(monkeypatch):
    import asyncio

    from jobquest.services import followup

    job_id = make_job("thanks")
    ev = tracker.add_interview(job_id, datetime.now(timezone.utc) - timedelta(hours=4), "video", "Dana Reyes (team lead)")["event"]
    tracker.add_interview(job_id, datetime.now(timezone.utc) + timedelta(days=6), "onsite", "the director")  # the next round must not be the one thanked
    tracker.update_event(ev["id"], {"done": True, "note": "Went well. We talked about the ticket backlog."})
    seen = {}

    class Fake:
        supports_web = False

        async def complete_json(self, system, prompt, model, **kw):
            seen["prompt"] = prompt
            return model(subject="Thank you", body="Hello Dana, thanks for the chat about the ticket backlog.")

    note = asyncio.run(followup.draft(Fake(), job_id, "thanks"))
    assert "ticket backlog" in seen["prompt"] and "Dana Reyes" in seen["prompt"]
    assert note["body"].startswith("Hello Dana")
    plain = asyncio.run(followup.draft(None, job_id, "thanks"))
    assert plain["body"].startswith("Hello Dana,") and "Help Desk Analyst" in plain["body"]
    c = client()
    c.post(f"/api/jobs/{job_id}/followup/sent", params={"kind": "thanks"})
    assert all(e["done"] for e in events(job_id) if e["kind"] == "thanks")
