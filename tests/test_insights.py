from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job, XPEvent
from jobquest.services import insights, tracker

NOW = datetime.now(timezone.utc)


def add(n: str, source: str, score: int, **kw) -> int:
    with session_scope() as s:
        job = Job(source=source, external_id=f"ins-{n}", url="https://example.com", title="Analyst", company=f"Numbers {n}", description="x" * 300,
                  dedupe_key=f"ins-{n}", stage="ready", match_score=score, applied_at=NOW - timedelta(days=20), user_status="applied", **kw)  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


def test_rates_by_source_fit_and_tailoring():
    before = insights.numbers()["applied"]
    a = add("a", "linkedin", 90)
    b = add("b", "linkedin", 75)
    c = add("c", "greenhouse", 88)
    add("d", "greenhouse", 60)
    tracker.add_interview(a, NOW + timedelta(days=2))
    tracker.close(b, "rejected")
    with session_scope() as s:
        s.add(XPEvent(kind="resume_forged", xp=20, job_id=a, day=NOW.date().isoformat()))
        s.add(XPEvent(kind="resume_forged", xp=20, job_id=c, day=NOW.date().isoformat()))
    n = insights.numbers()
    assert n["applied"] == before + 4
    company = next(r for r in n["by_source"] if r["label"] == "Company sites")
    assert company["sent"] >= 2
    great = next(r for r in n["by_fit"] if r["label"].startswith("Great"))
    assert great["count"] >= 1 and great["interviews"] >= 1
    assert n["tailoring"]["tailored"]["sent"] >= 2
    assert n["median_days_to_reply"] is not None and n["median_days_to_reply"] >= 19


def test_numbers_endpoint_is_honest_about_small_samples():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    data = c.get("/api/tracker/numbers").json()
    assert "note" in data and data["early"] == (data["applied"] < insights.EARLY)
