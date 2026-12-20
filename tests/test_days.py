from datetime import timedelta

from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.db import session_scope
from jobquest.models import XPEvent
from jobquest.services import game


def test_recap_is_plain_words_about_effort():
    day = game.today() + timedelta(days=400)  # a day nothing else in the test run touches
    with session_scope() as s:
        for kind in ("hunt_decision", "hunt_decision", "hunt_decision", "job_applied", "rejection_logged", "daily_chest"):
            s.add(XPEvent(kind=kind, xp=1, day=day.isoformat()))
    recap = game.day_recap(day)
    assert recap[:2] == ["sent an application", "faced a rejection"]
    assert "sorted 3 new jobs" in recap
    assert not any("chest" in line for line in recap)


def test_week_days_count_showing_up_and_rest_without_streak_pressure():
    monday = game.today() + timedelta(days=700)
    monday -= timedelta(days=monday.weekday())
    with session_scope() as s:
        s.add(XPEvent(kind="daily_checkin", xp=10, day=monday.isoformat()))
        s.add(XPEvent(kind="rest_day", xp=15, day=(monday + timedelta(days=1)).isoformat()))
    days = game.week_days(monday + timedelta(days=3))
    assert [d["state"] for d in days] == ["active", "rest", "quiet", "quiet", "future", "future", "future"]
    assert days[3]["today"] and len(days) == 7


def test_planning_tomorrow_shows_up_tomorrow():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    plans = c.post("/api/game/plan", json={"text": "Apply to one saved job"}).json()
    assert plans == {"today": None, "tomorrow": "Apply to one saved job"}
    assert game.day_plans(game.today() + timedelta(days=1))["today"] == "Apply to one saved job"
    summary = c.get("/api/game").json()
    assert summary["plans"]["tomorrow"] == "Apply to one saved job" and len(summary["days"]) == 7
    assert all("kind" in q for q in summary["quests"])
    c.post("/api/game/plan", json={"text": ""})
    assert game.day_plans()["tomorrow"] is None
