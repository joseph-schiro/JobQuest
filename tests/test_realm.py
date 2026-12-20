import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from realm.app import create_app, current_week, guild_tiers
from realm.security import hash_password, limiter, verify_password


@pytest.fixture()
def client():
    db = Path(tempfile.mkdtemp(prefix="realm-test-")) / "realm.db"
    limiter._hits.clear()
    return TestClient(create_app(f"sqlite:///{db}"))


def signup(client, name: str) -> dict:
    r = client.post("/realm/v1/auth/register", json={"username": name, "password": "correct horse", "display_name": name.title()})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def week(xp=0, applications=0, hunts=0, interviews=0, quests=0) -> dict:
    return {"week": current_week(), "xp": xp, "applications": applications, "hunts": hunts, "interviews": interviews, "quests": quests}


def sync(client, auth, **kw):
    body = {"level": 3, "title": "Apprentice Scout", "xp": 400, "streak": 2, "best_streak": 5, "achievements": 4,
            "character_class": "Endpoint Paladin", "week": week(**kw.pop("w", {})), "events": kw.pop("events", [])}  # fmt: skip
    r = client.post("/realm/v1/me/sync", json=body, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_passwords_are_salted_scrypt():
    a, b = hash_password("hunter22!"), hash_password("hunter22!")
    assert a != b and a.startswith("scrypt$")
    assert verify_password("hunter22!", a) and not verify_password("hunter23!", a)
    assert not verify_password("x", "garbage")


def test_accounts_and_sessions(client):
    auth = signup(client, "ada")
    assert client.get("/realm/v1/me", headers=auth).json()["username"] == "ada"
    assert client.post("/realm/v1/auth/register", json={"username": "ADA", "password": "another pw", "display_name": "x"}).status_code == 409
    assert client.post("/realm/v1/auth/register", json={"username": "no spaces", "password": "another pw", "display_name": "x"}).status_code == 422
    assert client.post("/realm/v1/auth/login", json={"username": "ada", "password": "wrong pass"}).status_code == 401
    login = client.post("/realm/v1/auth/login", json={"username": "Ada", "password": "correct horse"})
    assert login.status_code == 200
    assert client.get("/realm/v1/me").status_code == 401
    assert client.get("/realm/v1/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    client.post("/realm/v1/auth/logout", headers=auth)
    assert client.get("/realm/v1/me", headers=auth).status_code == 401


def test_login_is_rate_limited(client):
    signup(client, "bob")
    codes = [client.post("/realm/v1/auth/login", json={"username": "bob", "password": "nope nope"}).status_code for _ in range(12)]
    assert codes[-1] == 429


def test_friends_feed_and_cheers(client):
    ada, bob, eve = signup(client, "ada"), signup(client, "bob"), signup(client, "eve")
    assert [u["username"] for u in client.get("/realm/v1/users/search?q=bo", headers=ada).json()] == ["bob"]
    assert client.post("/realm/v1/friends/request", json={"username": "bob"}, headers=ada).json()["status"] == "pending"
    incoming = client.get("/realm/v1/friends", headers=bob).json()["incoming"]
    assert incoming[0]["username"] == "ada"
    client.post(f"/realm/v1/friends/{incoming[0]['friendship_id']}/accept", headers=bob)
    assert client.get("/realm/v1/friends", headers=ada).json()["friends"][0]["username"] == "bob"

    sync(client, bob, events=[{"id": "ach-1", "kind": "achievement", "text": "unlocked First Strike", "icon": "⚔️"}])
    sync(client, bob, events=[{"id": "ach-1", "kind": "achievement", "text": "unlocked First Strike", "icon": "⚔️"}])  # re-sync: no dupe
    sync(client, eve, events=[{"id": "x", "kind": "applied", "text": "applied to a job"}])
    feed = client.get("/realm/v1/feed", headers=ada).json()
    texts = [a["text"] for a in feed]
    assert texts.count("unlocked First Strike") == 1
    assert "applied to a job" not in texts  # eve isn't in ada's circle
    target = next(a for a in feed if a["text"] == "unlocked First Strike")
    assert client.post(f"/realm/v1/activities/{target['id']}/cheer", headers=ada).json() == {"cheered": True, "cheers": 1}

    client.patch("/realm/v1/me", json={"share_activity": False}, headers=bob)
    assert all(a["user"]["username"] != "bob" for a in client.get("/realm/v1/feed", headers=ada).json())
    client.patch("/realm/v1/me", json={"discoverable": False}, headers=eve)
    assert client.get("/realm/v1/users/search?q=eve", headers=ada).json() == []
    assert client.get("/realm/v1/users/eve", headers=ada).status_code == 404


def test_party_goal_progress_and_chat(client):
    ada, bob = signup(client, "ada"), signup(client, "bob")
    party = client.post("/realm/v1/parties", json={"name": "Night Owls"}, headers=ada).json()["party"]
    assert party["leader"] and len(party["code"]) == 6
    joined = client.post("/realm/v1/parties/join", json={"code": party["code"].lower()}, headers=bob).json()["party"]
    assert len(joined["members"]) == 2
    assert client.patch("/realm/v1/parties/mine", json={"goal_kind": "applications", "goal_target": 5}, headers=bob).status_code == 403
    client.patch("/realm/v1/parties/mine", json={"goal_kind": "applications", "goal_target": 5}, headers=ada)
    sync(client, ada, w={"applications": 2})
    sync(client, bob, w={"applications": 1})
    mine = client.get("/realm/v1/parties/mine", headers=bob).json()["party"]
    assert mine["progress"] == 3 and mine["goal_target"] == 5
    chat = client.post("/realm/v1/parties/mine/chat", json={"text": "  hi team\x00 "}, headers=bob).json()["party"]["messages"]
    assert chat[-1]["text"] == "hi team"
    client.post("/realm/v1/parties/leave", headers=ada)
    assert client.get("/realm/v1/parties/mine", headers=bob).json()["party"]["leader"] is True  # leadership passed on
    client.post("/realm/v1/parties/leave", headers=bob)
    assert client.post("/realm/v1/parties/join", json={"code": party["code"]}, headers=ada).status_code == 404  # empty party gone


def test_guilds_roles_and_leaderboards(client):
    ada, bob, cy = signup(client, "ada"), signup(client, "bob"), signup(client, "cyd")
    g = client.post("/realm/v1/guilds", json={"name": "The Burnout Brigade", "tag": "bb", "emblem": "🔥"}, headers=ada).json()["guild"]
    assert g["tag"] == "BB" and g["role"] == "leader" and g["invite_code"]
    client.post(f"/realm/v1/guilds/{g['id']}/join", json={}, headers=bob)
    assert client.get("/realm/v1/guilds/mine", headers=bob).json()["guild"]["invite_code"] is None  # members don't see it
    assert client.post(f"/realm/v1/guilds/mine/members/{2}/kick", headers=bob).status_code in (403, 404)
    client.post("/realm/v1/guilds/mine/members/2/role", json={"role": "officer"}, headers=ada)
    private = client.post("/realm/v1/guilds", json={"name": "Secret Society", "tag": "SS", "public": False}, headers=cy).json()["guild"]
    assert all(x["name"] != "Secret Society" for x in client.get("/realm/v1/guilds", headers=ada).json())
    assert client.post(f"/realm/v1/guilds/{private['id']}/join", json={}, headers=bob).status_code == 409  # already in one
    sync(client, ada, w={"xp": 120})
    sync(client, bob, w={"xp": 300})
    board = client.get("/realm/v1/leaderboard?scope=guild", headers=ada).json()["rows"]
    assert [r["username"] for r in board] == ["bob", "ada"] and board[1]["you"]
    hall = client.get("/realm/v1/guilds/mine", headers=ada).json()["guild"]
    assert hall["week_xp"] == 420 and hall["tiers"] == guild_tiers(2)
    client.post("/realm/v1/guilds/leave", headers=ada)
    assert client.get("/realm/v1/guilds/mine", headers=bob).json()["guild"]["role"] == "leader"  # officer inherits
    glob = client.get("/realm/v1/leaderboard?scope=global", headers=cy).json()["rows"]
    assert glob[0]["username"] == "bob"


def test_blocking_hides_people_everywhere(client):
    ada, bob = signup(client, "ada"), signup(client, "bob")
    client.post("/realm/v1/friends/request", json={"username": "bob"}, headers=ada)
    fid = client.get("/realm/v1/friends", headers=bob).json()["incoming"][0]["friendship_id"]
    client.post(f"/realm/v1/friends/{fid}/accept", headers=bob)
    party = client.post("/realm/v1/parties", json={"name": "Crew"}, headers=ada).json()["party"]
    client.post("/realm/v1/parties/join", json={"code": party["code"]}, headers=bob)
    client.post("/realm/v1/parties/mine/chat", json={"text": "rude message"}, headers=bob)

    assert client.post("/realm/v1/blocks", json={"username": "bob"}, headers=ada).json()["ok"]
    assert client.get("/realm/v1/friends", headers=ada).json()["friends"] == []  # friendship removed
    assert client.get("/realm/v1/users/search?q=bob", headers=ada).json() == []
    assert client.get("/realm/v1/users/ada", headers=bob).status_code == 404  # works both ways
    assert client.post("/realm/v1/friends/request", json={"username": "ada"}, headers=bob).status_code == 404
    assert all(m["user"]["username"] != "bob" for m in client.get("/realm/v1/parties/mine", headers=ada).json()["party"]["messages"])
    assert all(a["user"]["username"] != "bob" for a in client.get("/realm/v1/feed", headers=ada).json())
    assert [b["username"] for b in client.get("/realm/v1/blocks", headers=ada).json()] == ["bob"]

    msg = client.get("/realm/v1/parties/mine", headers=bob).json()["party"]["messages"][-1]
    assert client.post("/realm/v1/reports", json={"username": "bob", "reason": "harassment", "message_id": msg["id"]}, headers=ada).json()["ok"]
    client.delete("/realm/v1/blocks/bob", headers=ada)
    assert client.get("/realm/v1/users/search?q=bob", headers=ada).json()[0]["username"] == "bob"


def test_sync_reports_party_and_guild_rewards(client):
    ada, bob = signup(client, "ada"), signup(client, "bob")
    party = client.post("/realm/v1/parties", json={"name": "Crew"}, headers=ada).json()["party"]
    client.post("/realm/v1/parties/join", json={"code": party["code"]}, headers=bob)
    client.patch("/realm/v1/parties/mine", json={"goal_kind": "applications", "goal_target": 3}, headers=ada)
    client.post("/realm/v1/guilds", json={"name": "Chest Hunters", "tag": "CH"}, headers=ada)
    first = sync(client, ada, w={"applications": 1, "xp": 100})
    assert first["rewards"]["party"]["goal_reached"] is False and first["rewards"]["guild"]["chests"] == 0
    sync(client, bob, w={"applications": 2})
    done = sync(client, ada, w={"applications": 1, "xp": 900})
    assert done["rewards"]["party"]["goal_reached"] is True and done["rewards"]["guild"]["chests"] == 2  # 300 and 800 for 1 member


def test_sync_reports_new_cheers_and_requests(client):
    from datetime import datetime, timedelta, timezone

    ada, bob, cyd = signup(client, "ada"), signup(client, "bob"), signup(client, "cyd")
    client.post("/realm/v1/friends/request", json={"username": "ada"}, headers=bob)
    fid = client.get("/realm/v1/friends", headers=ada).json()["incoming"][0]["friendship_id"]
    client.post(f"/realm/v1/friends/{fid}/accept", headers=ada)
    sync(client, ada, events=[{"id": "lv", "kind": "level_up", "text": "reached level 3", "icon": "⬆️"}])
    since = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    post = next(a for a in client.get("/realm/v1/feed", headers=bob).json() if a["text"] == "reached level 3")
    client.post(f"/realm/v1/activities/{post['id']}/cheer", headers=bob)
    client.post("/realm/v1/friends/request", json={"username": "ada"}, headers=cyd)
    body = {"level": 3, "title": "x", "xp": 1, "streak": 0, "best_streak": 0, "achievements": 0, "week": week(), "since": since}
    news = client.post("/realm/v1/me/sync", json=body, headers=ada).json()["news"]
    assert news["cheer_count"] == 1 and news["cheers"][0] == {"by": "Bob", "text": "reached level 3"}
    assert news["friend_requests"] == 1
    later = (datetime.now(timezone.utc) + timedelta(seconds=5)).isoformat()
    quiet = client.post("/realm/v1/me/sync", json={**body, "since": later}, headers=ada).json()["news"]
    assert quiet["cheer_count"] == 0 and quiet["friend_requests"] == 0


def test_banned_accounts_are_signed_out_and_kept_out(client):
    from realm.models import Session_, User, db

    eve = signup(client, "eve")
    with db() as s:
        user = s.query(User).filter(User.username == "eve").one()
        user.banned = True
        s.query(Session_).filter(Session_.user_id == user.id).delete()
    assert client.get("/realm/v1/me", headers=eve).status_code == 401
    assert client.post("/realm/v1/auth/login", json={"username": "eve", "password": "correct horse"}).status_code == 403


def test_badges_show_on_profiles(client):
    ada, bob = signup(client, "ada"), signup(client, "bob")
    body = {"level": 4, "title": "x", "xp": 1, "streak": 0, "best_streak": 0, "achievements": 2, "week": week(),
            "badges": [{"icon": "⚔️", "title": "First Strike"}, {"icon": "🔥", "title": "Kindled"}]}  # fmt: skip
    assert client.post("/realm/v1/me/sync", json=body, headers=ada).status_code == 200
    assert [b["title"] for b in client.get("/realm/v1/users/ada", headers=bob).json()["badges"]] == ["First Strike", "Kindled"]
