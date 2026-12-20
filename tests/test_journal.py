from fastapi.testclient import TestClient

from jobquest.app import create_app
from jobquest.models import XPEvent
from jobquest.db import session_scope
from jobquest.services import journal


def test_series_steps_forward_one_a_day_and_nothing_is_scored():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    with session_scope() as s:
        xp_before = s.query(XPEvent).count()
    today = c.get("/api/journal").json()["today"]
    assert today["series"]["step"] == 1 and today["daily"]
    c.post("/api/journal", json={"text": "It has been a hard month.", "prompt": today["series"]["prompt"], "kind": "series", "step": 1})
    today = c.get("/api/journal").json()["today"]
    assert today["series"] is None and today["series_done"] == 1  # one a day
    with session_scope() as s:
        assert s.query(XPEvent).count() == xp_before
    moment = c.get("/api/journal", params={"moment": "interview"}).json()["today"]["moment"]
    assert "nervous" in moment["prompt"]


def test_edit_and_delete_entries():
    e = journal.write("draft thought", "free", "free")
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    assert c.put(f"/api/journal/{e['id']}", json={"text": "a better thought"}).json()["text"] == "a better thought"
    c.delete(f"/api/journal/{e['id']}")
    assert not any(x["id"] == e["id"] for x in c.get("/api/journal").json()["entries"])
