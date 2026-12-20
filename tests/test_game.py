from datetime import date

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import Job, XPEvent
from jobquest.services import game

DAY = date(2026, 12, 19)
HEADERS = {"origin": "http://127.0.0.1:8765"}


def test_quests_follow_energy():
    low = game.daily_quests(DAY, "low")
    assert len(low) == 2 and low[0].key == "show_up"
    assert low[1] in game.GENTLE_POOL
    high = game.daily_quests(DAY, "high")
    assert high[1] in game.BOLD_POOL and len(high) == 3
    assert len({q.kind for q in high[1:]}) == 2  # no two quests of the same kind
    okay = game.daily_quests(DAY, "okay")
    assert all(q.key != "double" for q in okay)
    assert game.daily_quests(DAY, "okay") == okay  # stable for the day


def _job(ext: str) -> int:
    with session_scope() as s:
        job = Job(source="test", external_id=ext, url="https://x", title="Tester", company="Acme", dedupe_key=f"acme|{ext}",
                  stage="ready", match_score=80, legit_score=90)  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


def _xp(kind: str, job_id: int) -> int:
    with session_scope() as s:
        return len(s.query(XPEvent).filter(XPEvent.kind == kind, XPEvent.job_id == job_id).all())


def test_hunt_decisions_reward_once_per_job():
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    job_id = _job("hunt-1")
    first = client.post(f"/api/jobs/{job_id}/decide", json={"action": "claim"}, headers=HEADERS).json()
    assert first["reward"]["xp_gained"] >= 12  # decision + save
    client.post(f"/api/jobs/{job_id}/decide", json={"action": "undo"}, headers=HEADERS)
    again = client.post(f"/api/jobs/{job_id}/decide", json={"action": "claim"}, headers=HEADERS).json()
    assert again["reward"]["xp_gained"] == 0
    assert _xp("hunt_decision", job_id) == 1 and _xp("job_saved", job_id) == 1

    passed = _job("hunt-2")
    client.post(f"/api/jobs/{passed}/decide", json={"action": "pass", "reason": "pay"}, headers=HEADERS)
    with session_scope() as s:
        row = s.get(Job, passed)
        assert row.user_status == "hidden" and row.pass_reason == "pay"
    assert client.get("/api/jobs/hunt/insights").json()["pass_reasons"]["pay"] >= 1


def test_energy_checkin_endpoint():
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    summary = client.post("/api/game/energy", json={"level": "low"}, headers=HEADERS).json()
    assert summary["energy"] == "low" and len(summary["quests"]) == 2
    summary = client.post("/api/game/energy", json={"level": "high"}, headers=HEADERS).json()
    assert summary["energy"] == "high" and len(summary["quests"]) == 3
    assert client.post("/api/game/energy", json={"level": "max"}, headers=HEADERS).status_code == 422


def test_daily_chest_opens_once_a_day():
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    first = client.post("/api/game/chest", headers=HEADERS).json()
    assert not first["already"] and first["xp"] >= 10 and first["rarity"] in {r for r, _, _ in game.CHEST_TABLE} and first["tip"]
    again = client.post("/api/game/chest", headers=HEADERS).json()
    assert again["already"] and again["xp"] == first["xp"] and again["rarity"] == first["rarity"]
    assert client.get("/api/game").json()["chest_opened"] is True


def test_weekly_bounties_rotate_and_pay_once():
    week_a = [b.key for b in game.weekly_bounties(date(2026, 12, 14))]
    assert len(week_a) == 3 and len(set(week_a)) == 3
    assert [b.key for b in game.weekly_bounties(date(2026, 12, 18))] == week_a  # same all week
    bounty = game.weekly_bounties()[0]
    for _ in range(bounty.target):
        game.award(bounty.kind, xp=1)
    statuses = {b["key"]: b for b in game.bounty_status()}
    assert statuses[bounty.key]["done"] is True
    again = game.award(bounty.kind, xp=1)
    assert not any(q.startswith("Bounty") for q in again["quests"])
