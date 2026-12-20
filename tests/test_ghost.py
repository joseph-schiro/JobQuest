from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import ghost

NOW = datetime.now(timezone.utc)


def add(n: str, **kw) -> int:
    fields = dict(source="test", external_id=f"gh-{n}", url="https://example.com/j", title="Support Analyst", company=f"Ghostly {n}",
                  description="Help customers with their accounts. " * 20, dedupe_key=f"ghostly {n}|support analyst", stage="ready",
                  match_score=80, legit_score=90)  # fmt: skip
    fields.update(kw)
    with session_scope() as s:
        job = Job(**fields)
        s.add(job)
        s.flush()
        return job.id


def hint(job_id: int) -> dict | None:
    with session_scope() as s:
        return ghost.assess(s.get(Job, job_id))


def test_fresh_job_has_no_hint():
    assert hint(add("fresh", posted_at=NOW - timedelta(days=3))) is None


def test_a_month_old_posting_alone_is_not_enough():
    assert hint(add("month", posted_at=NOW - timedelta(days=40))) is None


def test_very_old_posting_is_a_maybe():
    h = hint(add("old", posted_at=NOW - timedelta(days=75)))
    assert h and h["level"] == "maybe" and "75 days" in h["reasons"][0]


def test_reposted_across_weeks_and_old_is_likely():
    key = "ghostly repost|support analyst"
    add("repost-a", dedupe_key=key, found_at=NOW - timedelta(days=50), stage="duplicate")
    job_id = add("repost-b", dedupe_key=key, posted_at=NOW - timedelta(days=95), found_at=NOW - timedelta(days=1))
    h = hint(job_id)
    assert h and h["level"] == "likely"
    assert any("first saw this role 50 days ago" in r for r in h["reasons"])


def test_talent_pool_wording():
    h = hint(add("pool", posted_at=NOW - timedelta(days=5), description="Join our talent community for future opportunities. " * 10))
    assert h and any("talent pool" in r for r in h["reasons"])


def test_a_company_that_ghosted_you_before_counts():
    add("past", company="Silent Corp", user_status="closed", close_reason="no_reply", dedupe_key="silent|a")
    add("past2", company="Silent Corp", user_status="closed", close_reason="no_reply", dedupe_key="silent|b")
    job_id = add("now", company="Silent Corp", dedupe_key="silent|c", posted_at=NOW - timedelta(days=65))
    h = hint(job_id)
    assert h and any("never replied to you before (2 times)" in r for r in h["reasons"])


def test_hints_reach_the_cards_and_details():
    job_id = add("api", posted_at=NOW - timedelta(days=120))
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    assert c.get(f"/api/jobs/{job_id}").json()["ghost"]["level"] in ("maybe", "likely")
    feed = c.get("/api/jobs", params={"view": "feed"}).json()
    card = next(j for j in feed if j["id"] == job_id)
    assert card["ghost"]["reasons"]
