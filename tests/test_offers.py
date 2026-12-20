import asyncio

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import offers, tracker


def add(n: str) -> int:
    with session_scope() as s:
        job = Job(source="test", external_id=f"off-{n}", url="https://e.com", title="Support Analyst", company=f"Offer {n}", description="x",
                  dedupe_key=f"off-{n}", stage="ready", user_status="offer", match_score=82)  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


def test_offer_details_deadline_and_compare():
    a, b = add("a"), add("b")
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    res = c.put(f"/api/tracker/jobs/{a}/offer", json={"base": 30, "period": "hour", "pto_days": 15, "deadline": "2031-05-02", "ask": 34}).json()
    assert res["yearly"] == 62_400 and res["offer"]["pto_days"] == 15
    assert any(e["kind"] == "followup" and "Decide on the" in e["title"] for e in tracker.events_for(a))
    c.put(f"/api/tracker/jobs/{a}/offer", json={"base": 30, "period": "hour", "deadline": "2031-05-02"})  # same deadline: no second reminder
    assert len([e for e in tracker.events_for(a) if "Decide on the" in e["title"]]) == 1
    c.put(f"/api/tracker/jobs/{b}/offer", json={"base": 70000})
    rows = {r["job_id"]: r for r in c.get("/api/tracker/offers").json()}
    assert rows[a]["yearly"] == 62_400 and rows[b]["yearly"] == 70_000


def test_counter_template_uses_the_ask_and_reasons():
    a = add("c")
    offers.save(a, {"base": 60000, "ask": 66000, "reasons": "my five years of help desk experience"})
    draft = asyncio.run(offers.draft_counter(None, a))
    assert "$66,000" in draft["body"] and "five years" in draft["body"] and not draft["ai"]
