import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from jobquest import settings
from jobquest.app import create_app
from jobquest.services import realm_sync as sync_module
from realm.app import create_app as create_realm

HEADERS = {"origin": "http://127.0.0.1:8765"}


@pytest.fixture(scope="module")
def realm_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    db = Path(tempfile.mkdtemp(prefix="realm-client-")) / "realm.db"
    server = uvicorn.Server(uvicorn.Config(create_realm(f"sqlite:///{db}"), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture()
def fake_keyring(monkeypatch):
    store: dict[str, str] = {}
    monkeypatch.setattr(settings, "get_secret", lambda name: store.get(name))
    monkeypatch.setattr(settings, "set_secret", lambda name, value: store.__setitem__(name, value) if value else store.pop(name, None))
    return store


def test_connect_sign_up_and_play_through_the_proxy(realm_url, fake_keyring):
    client = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    assert client.post("/api/realm/probe", json={"url": "http://example.com"}, headers=HEADERS).status_code == 422  # http on the internet
    assert client.post("/api/realm/probe", json={"url": realm_url + "/"}, headers=HEADERS).json()["ok"] is True

    r = client.post("/api/realm/auth/register", json={"url": realm_url, "username": "Hero_1", "password": "long password", "display_name": "Hero"}, headers=HEADERS)
    assert r.status_code == 200, r.text
    assert "token" not in r.json()  # the browser never sees the token
    assert fake_keyring["realm_token"]
    status = client.get("/api/realm/status").json()
    assert status["connected"] and status["user"] == "hero_1" and status["url"] == realm_url

    summary = client.get("/api/game").json()  # (also awards today's check-in, so sync again after)
    assert client.post("/api/realm/sync", headers=HEADERS).json()["ok"] is True
    me = client.get("/api/realm/v1/me").json()
    assert me["username"] == "hero_1" and me["level"] == summary["level"] and me["xp"] == summary["xp"]

    party = client.post("/api/realm/v1/parties", json={"name": "Desk Crew"}, headers=HEADERS).json()["party"]
    assert party["name"] == "Desk Crew"
    assert client.get("/api/realm/v1/../secret").status_code in (400, 404)
    bad = client.post("/api/realm/v1/parties", json={"name": ""}, headers=HEADERS)
    assert bad.status_code == 422 and isinstance(bad.json()["detail"], str)

    dupe = client.post("/api/realm/auth/register", json={"url": realm_url, "username": "hero_1", "password": "long password"}, headers=HEADERS)
    assert dupe.status_code == 409

    client.post("/api/realm/logout", headers=HEADERS)
    assert client.get("/api/realm/status").json()["connected"] is False
    assert client.get("/api/realm/v1/me").status_code == 401


def test_payload_shares_no_job_details_by_default():
    payload, keep = sync_module.build_payload({"last_event_id": 0, "achievements": [], "level": 1}, share_details=False)
    assert set(payload) >= {"level", "title", "xp", "week", "events"}
    assert all("(" not in e["text"] for e in payload["events"] if e["kind"] in ("applied", "interview", "offer"))
    assert keep["level"] == payload["level"]
    first, _ = sync_module.build_payload({}, share_details=False)  # first sync: no flood of old milestones
    assert not any(e["kind"] in ("applied", "achievement") for e in first["events"])


def test_social_rewards_pay_out_once_per_week():
    from jobquest.db import session_scope
    from jobquest.models import XPEvent

    def count(kind):
        with session_scope() as s:
            return s.query(XPEvent).filter(XPEvent.kind == kind).count()

    before_party, before_chest = count("party_goal"), count("guild_chest")
    rewards = {"week": "2026-W51", "party": {"name": "Crew", "goal_reached": True}, "guild": {"name": "G", "chests": 2}}
    kept = sync_module.RealmSync._claim_rewards(rewards, {})
    assert count("party_goal") == before_party + 1 and count("guild_chest") == before_chest + 2
    again = sync_module.RealmSync._claim_rewards({**rewards, "guild": {"chests": 3}}, kept)  # one more chest, same week
    assert count("party_goal") == before_party + 1 and count("guild_chest") == before_chest + 3
    assert again["guild_chests"] == 3
