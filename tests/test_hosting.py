"""A shared JobQuest: everyone signs in, each person's data stays their own, and the owner keeps the controls."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from jobquest import config, db, hosting, settings
from jobquest.app import create_app
from jobquest.events import EventBus
from jobquest.models import Job

SITE = "https://jobquest.example"
OWNER = {"username": "joseph", "password": "correct horse battery", "display_name": "Joseph"}


@pytest.fixture
def shared(monkeypatch):
    monkeypatch.setattr(config, "HOST_MODE", True)
    monkeypatch.setattr(config, "PUBLIC_URLS", [SITE])
    hosting.limiter._hits.clear()
    yield
    hosting.limiter._hits.clear()


def client() -> TestClient:
    return TestClient(create_app(), base_url=SITE)


def owner_client() -> TestClient:
    c = client()
    if not hosting.has_owner():
        code = hosting.setup_code()
        assert c.post("/api/auth/setup", json={**OWNER, "code": code}).status_code == 200
    else:
        assert c.post("/api/auth/login", json={"username": OWNER["username"], "password": OWNER["password"]}).status_code == 200
    return c


def guest_client(owner: TestClient, username: str, name: str = "Alex") -> TestClient:
    link = owner.post("/api/host/invites", json={"note": name}).json()["link"]
    assert link.startswith(f"{SITE}/join/")
    code = link.rsplit("/", 1)[1]
    g = client()
    info = g.get(f"/api/auth/invite/{code}").json()
    assert info["kind"] == "join" and info["from"] == "Joseph"
    r = g.post("/api/auth/join", json={"code": code, "username": username, "password": "guest password 1", "display_name": name})
    assert r.status_code == 200, r.text
    return g


def test_the_desktop_app_needs_no_sign_in():
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    assert c.get("/api/auth/me").json()["host_mode"] is False
    assert c.get("/api/status").status_code == 200


def test_a_shared_host_asks_everyone_to_sign_in(shared):
    c = client()
    r = c.get("/api/status")
    assert r.status_code == 401 and r.json()["signin"] is True
    assert c.get("/api/health").status_code == 200  # the tunnel's health check
    assert c.get("/").status_code == 200  # the page itself loads, to show the sign-in screen
    me = c.get("/api/auth/me").json()
    assert me["host_mode"] is True and me["signed_in"] is False


def test_the_first_owner_needs_the_setup_code(shared):
    if hosting.has_owner():
        pytest.skip("owner made by an earlier test")
    hosting.setup_code()
    c = client()
    r = c.post("/api/auth/setup", json={**OWNER, "code": "WRONG123"})
    assert r.status_code == 400 and "setup code" in r.json()["detail"]
    c = owner_client()
    me = c.get("/api/auth/me").json()
    assert me["signed_in"] and me["role"] == "owner" and me["name"] == "Joseph"
    assert client().post("/api/auth/setup", json={**OWNER, "username": "second", "code": "X"}).status_code == 400  # only one owner


def test_each_person_keeps_their_own_data(shared):
    owner = owner_client()
    guest = guest_client(owner, "alex_data")
    assert guest.get("/api/auth/me").json()["role"] == "member"

    assert guest.put("/api/settings", json={"min_match": 51}).status_code == 200
    assert guest.get("/api/settings").json()["settings"]["min_match"] == 51
    assert owner.get("/api/settings").json()["settings"]["min_match"] != 51

    alex = next(p for p in owner.get("/api/host/people").json()["people"] if p["username"] == "alex_data")
    with db.acting_for(db.tenant_by_id(alex["id"])), db.session_scope() as s:
        s.add(Job(source="manual", external_id="x1", title="Alex's secret job", company="Acme", url="https://acme.example/j/1", dedupe_key="acme|secret"))
    with db.session_scope() as s:  # the owner's database
        assert s.query(Job).filter(Job.title == "Alex's secret job").count() == 0
    assert (config.DATA_DIR / "people" / str(alex["id"]) / "jobquest.db").is_file()


def test_guests_get_the_owners_ai_and_leave_its_controls_alone(shared, monkeypatch):
    owner = owner_client()
    guest = guest_client(owner, "alex_controls")
    assert owner.put("/api/settings", json={"ollama_model": "gemma4:12b"}).status_code == 200
    try:
        assert guest.get("/api/settings").json()["settings"]["ollama_model"] == "gemma4:12b"
    finally:
        settings.update({"ollama_model": ""})  # other tests expect no AI set up

    assert guest.put("/api/settings", json={"ollama_model": "tiny"}).status_code == 403
    assert guest.put("/api/settings", json={"squire_autopilot": True}).status_code == 403
    assert guest.put("/api/settings/secret", json={"name": "claude_api_key", "value": "sk-x"}).status_code == 403
    for path in ("/api/ollama/status", "/api/updates", "/api/host/people", "/api/squire", "/api/desktop"):
        assert guest.get(path).status_code == 403, path
    assert guest.put("/api/power", json={"mode": "full"}).status_code == 403
    assert guest.get("/api/power").status_code == 200  # may see whether the host computer is busy
    monkeypatch.setattr("jobquest.services.power.fullscreen_app", lambda: "SecretGame.exe")
    assert guest.get("/api/power").json()["app"] == ""  # but not what the owner is playing


def test_a_guests_keys_stay_in_their_own_folder(shared):
    owner = owner_client()
    guest_client(owner, "alex_keys")
    alex = next(p for p in hosting.people() if p["username"] == "alex_keys")
    who = db.tenant_by_id(alex["id"])
    with db.acting_for(who):
        settings.set_secret("serpapi_api_key", "guest-key")
        assert settings.get_secret("serpapi_api_key") == "guest-key"
        assert settings.secrets_status()["serpapi_api_key"] is True
    from jobquest.models import Setting

    with db.session_scope() as s:  # nothing in the owner's database
        assert s.get(Setting, "secret:serpapi_api_key") is None


def test_other_sites_cant_act_for_a_signed_in_person(shared):
    owner = owner_client()
    r = owner.put("/api/settings", json={"min_match": 70}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert owner.put("/api/settings", json={"min_match": 70}, headers={"Origin": SITE}).status_code == 200


def test_invites_work_once(shared):
    owner = owner_client()
    code = owner.post("/api/host/invites", json={"note": "Sam"}).json()["link"].rsplit("/", 1)[1]
    body = {"code": code, "username": "sam_once", "password": "sam password 1", "display_name": "Sam"}
    assert client().post("/api/auth/join", json=body).status_code == 200
    again = client().post("/api/auth/join", json={**body, "username": "sam_twice"})
    assert again.status_code == 400 and "expired or was already used" in again.json()["detail"]
    assert client().get(f"/api/auth/invite/{code}").status_code == 404


def test_wrong_passwords_are_slowed_down(shared):
    owner_client()
    hosting.limiter._hits.clear()  # the owner's own sign-in above counts too
    c = client()
    codes = [c.post("/api/auth/login", json={"username": "joseph", "password": "nope nope"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_signing_out_and_pausing_someone(shared):
    owner = owner_client()
    guest = guest_client(owner, "alex_pause")
    alex = next(p for p in owner.get("/api/host/people").json()["people"] if p["username"] == "alex_pause")
    assert owner.put(f"/api/host/people/{alex['id']}", json={"disabled": True}).status_code == 200
    assert guest.get("/api/status").status_code == 401  # signed out at once
    assert client().post("/api/auth/login", json={"username": "alex_pause", "password": "guest password 1"}).status_code == 401
    assert owner.put(f"/api/host/people/{alex['id']}", json={"disabled": False}).status_code == 200
    g2 = client()
    assert g2.post("/api/auth/login", json={"username": "alex_pause", "password": "guest password 1"}).status_code == 200
    assert g2.post("/api/auth/logout").status_code == 200
    assert g2.get("/api/status").status_code == 401


def test_a_reset_link_sets_a_new_password(shared):
    owner = owner_client()
    guest_client(owner, "alex_reset")
    alex = next(p for p in hosting.people() if p["username"] == "alex_reset")
    link = owner.post(f"/api/host/people/{alex['id']}/reset").json()["link"]
    code = link.rsplit("/", 1)[1]
    c = client()
    assert c.get(f"/api/auth/invite/{code}").json()["username"] == "alex_reset"
    assert c.post("/api/auth/reset", json={"code": code, "password": "brand new pass"}).status_code == 200
    assert c.get("/api/auth/me").json()["username"] == "alex_reset"


def test_removing_someone_deletes_everything_they_kept(shared):
    owner = owner_client()
    guest_client(owner, "alex_gone")
    alex = next(p for p in hosting.people() if p["username"] == "alex_gone")
    folder = config.DATA_DIR / "people" / str(alex["id"])
    assert folder.is_dir()
    assert owner.delete(f"/api/host/people/{alex['id']}").status_code == 200
    assert not folder.exists()
    assert all(p["username"] != "alex_gone" for p in hosting.people())


def test_the_owner_cant_be_removed(shared):
    owner = owner_client()
    me = next(p for p in hosting.people() if p["role"] == "owner")
    assert owner.delete(f"/api/host/people/{me['id']}").status_code == 400


def test_live_updates_go_only_to_the_person_they_are_about():
    async def run() -> tuple[list[str], list[str]]:
        bus = EventBus()
        bus.bind_loop(asyncio.get_running_loop())
        mine, theirs = bus.subscribe(0), bus.subscribe(42)
        with db.acting_for(db.Tenant(42, config.DATA_DIR, db.engine, db.SessionLocal)):
            bus.publish("job_found", {"line": "a great job"})
        await asyncio.sleep(0)
        drain = lambda q: [q.get_nowait() for _ in range(q.qsize())]  # noqa: E731
        return drain(mine), drain(theirs)

    mine, theirs = asyncio.run(run())
    assert mine == [] and json.loads(theirs[0])["data"]["line"] == "a great job"


def test_guests_searches_are_spaced_out(shared):
    from datetime import datetime, timezone

    from jobquest.services.scanner import Scanner

    owner = owner_client()
    guest_client(owner, "alex_scans")
    alex = next(p for p in hosting.people() if p["username"] == "alex_scans")
    with db.acting_for(db.tenant_by_id(alex["id"])):
        settings.update({"scan_interval_minutes": 15})
        s = Scanner()
        s.last_scan_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        assert (s.next_scan_at() - s.last_scan_at).total_seconds() == hosting.MEMBER_SCAN_FLOOR * 60


def test_switching_sharing_on_from_the_desktop_app(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "HOST_FILE", tmp_path / "host.json")
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    state = c.get("/api/host/share").json()
    assert state["running"] is False and state["enabled"] is False
    bad = c.put("/api/host/share", json={"enabled": True, "public_urls": ["http://plain.example"]})
    assert bad.status_code == 400
    body = {"enabled": True, "public_urls": ["https://jobquest.example.ts.net/"]}
    if not hosting.has_owner():
        body["owner"] = OWNER
    state = c.put("/api/host/share", json=body).json()
    assert state["enabled"] and state["restart_needed"] and state["public_urls"] == ["https://jobquest.example.ts.net"]
    assert json.loads((tmp_path / "host.json").read_text())["enabled"] is True


def test_guests_cant_point_jobquest_at_the_home_network(shared, monkeypatch):
    from jobquest import netguard
    from jobquest.services import manual

    for host in ("127.0.0.1", "localhost", "10.0.0.8", "192.168.1.1", "172.20.0.2", "100.101.102.103", "169.254.169.254", "[::1]"):
        assert not netguard.public_host(host), host
    assert netguard.public_host("8.8.8.8")

    owner = owner_client()
    guest_client(owner, "alex_net")
    alex = next(p for p in hosting.people() if p["username"] == "alex_net")
    with db.acting_for(db.tenant_by_id(alex["id"])):
        assert netguard.guarded()
        with pytest.raises(manual.FetchRefused, match="private network"):
            asyncio.run(manual.fetch_posting("http://127.0.0.1:11434/api/tags"))
    assert not netguard.guarded()  # the owner's own requests are left alone, as on the desktop app


def test_resume_files_are_kept_per_person(shared):
    from jobquest.services import forge

    owner = owner_client()
    guest_client(owner, "alex_files")
    alex = next(p for p in hosting.people() if p["username"] == "alex_files")
    with db.acting_for(db.tenant_by_id(alex["id"])):
        assert forge.resume_dir() == config.DATA_DIR / "people" / str(alex["id"]) / "resume"
    assert forge.resume_dir() == config.DATA_DIR / "resume"


def test_restart_answers_first_then_restarts(monkeypatch):
    import threading

    from jobquest import desktop

    called = threading.Event()
    monkeypatch.setattr(desktop, "restart", called.set)
    c = TestClient(create_app(), base_url="http://127.0.0.1:8765")
    assert c.post("/api/host/restart").json() == {"ok": True}
    assert called.wait(3)


def test_a_guest_cant_hog_the_shared_ai(shared, monkeypatch):
    from jobquest import gate

    monkeypatch.setattr(gate, "GUEST_AI", (3, 600))
    owner = owner_client()
    guest = guest_client(owner, "alex_ai")
    codes = [guest.post("/api/jobs/999999/letters", json={}).status_code for _ in range(4)]
    assert codes[:3] != [429, 429, 429] and codes[3] == 429



def test_one_invite_lets_in_one_person_even_at_the_same_moment(shared):
    from concurrent.futures import ThreadPoolExecutor

    owner = owner_client()
    code = owner.post("/api/host/invites", json={"note": "twins"}).json()["link"].rsplit("/", 1)[1]

    def try_join(name: str) -> str:
        try:
            hosting.join(code, name, "twin password 1", name)
            return "in"
        except hosting.AccountError:
            return "no"

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(try_join, ["twin_a", "twin_b", "twin_c", "twin_d"]))
    assert results.count("in") == 1


def test_everyone_on_a_shared_jobquest_gets_the_tavern_built_in(shared):
    from sqlalchemy import select

    from jobquest import builtin_realm
    from realm.models import Session_, User
    from realm.models import db as realm_db
    from realm.security import token_hash

    owner = owner_client()  # create_app() mounts the realm when shared
    assert client().post("/realm/v1/auth/register", json={"username": "stranger", "password": "x" * 10, "display_name": "S"}).status_code == 404
    assert client().post("/realm/v1/auth/login", json={"username": "stranger", "password": "x" * 10}).status_code == 404
    assert client().get("/realm/v1/health").json()["app"] == "JobQuest Realm"

    guest_client(owner, "alex.tavern", name="Alex T")
    alex = next(p for p in hosting.people() if p["username"] == "alex.tavern")
    with db.acting_for(db.tenant_by_id(alex["id"])):
        assert settings.get("realm_url") == builtin_realm.base_url()
        token = settings.get_secret("realm_token")
        assert token and settings.get("realm_user") == "alex_tavern"
    with realm_db() as s:
        user = s.scalar(select(User).where(User.username == "alex_tavern"))
        assert user is not None and user.display_name == "Alex T"
        assert s.get(Session_, token_hash(token)) is not None  # a working realm sign-in

    # the same JobQuest account gets the same realm account back
    with db.acting_for(db.tenant_by_id(alex["id"])):
        settings.update({"realm_url": ""})
        builtin_realm.connect(alex["id"], "alex.tavern", "Alex T")
        assert settings.get("realm_user") == "alex_tavern"



def test_guests_are_told_who_can_set_up_the_ai(shared):
    owner = owner_client()
    guest = guest_client(owner, "alex_noai")
    settings.update({"ollama_model": "", "llm_provider": "ollama"})
    alex = next(p for p in hosting.people() if p["username"] == "alex_noai")
    with db.acting_for(db.tenant_by_id(alex["id"])), db.session_scope() as s:
        job = Job(source="manual", external_id="noai", title="Analyst", company="Acme", url="https://acme.example/j/2", dedupe_key="acme|analyst")
        s.add(job)
        s.flush()
        job_id = job.id
    r = guest.post(f"/api/jobs/{job_id}/brief")
    assert r.status_code == 409 and "runs this JobQuest" in r.json()["detail"]  # who can fix it, not "Settings"



def test_the_shared_site_sends_browser_protections(shared):
    r = client().get("/")
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"



def test_a_name_that_switches_to_a_private_address_is_still_refused(shared, monkeypatch):
    """DNS rebinding: the name looks public when checked, then connects somewhere private."""
    import httpx

    from jobquest import netguard

    owner = owner_client()
    guest_client(owner, "alex_rebind")
    alex = next(p for p in hosting.people() if p["username"] == "alex_rebind")
    monkeypatch.setattr(netguard, "public_host", lambda host: host != "127.0.0.1")  # "rebind.example" passes the first check

    class Stream:
        def get_extra_info(self, name):
            return ("127.0.0.1", 11434) if name == "server_addr" else None

    def handler(request):
        return httpx.Response(200, text="private stuff", extensions={"network_stream": Stream()})

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), **netguard.client_options()) as c:
            return await c.get("http://rebind.example/")

    with db.acting_for(db.tenant_by_id(alex["id"])):
        with pytest.raises(httpx.ConnectError, match="private network"):
            asyncio.run(fetch())


def test_ids_are_never_reused_after_someone_is_removed(shared):
    owner = owner_client()
    guest_client(owner, "alex_first")
    first = next(p for p in hosting.people() if p["username"] == "alex_first")
    assert owner.delete(f"/api/host/people/{first['id']}").status_code == 200
    guest_client(owner, "alex_second")
    second = next(p for p in hosting.people() if p["username"] == "alex_second")
    assert second["id"] > first["id"]  # a newcomer never gets the removed person's id, folder or realm account
    assert hosting.meta(f"realm:{first['id']}") is None


def test_a_new_password_signs_out_everywhere_else(shared):
    owner = owner_client()
    guest_client(owner, "alex_pw")
    a, b = client(), client()
    for c in (a, b):
        assert c.post("/api/auth/login", json={"username": "alex_pw", "password": "guest password 1"}).status_code == 200
    assert a.post("/api/auth/password", json={"old": "guest password 1", "new": "a newer password"}).status_code == 200
    assert a.get("/api/status").status_code == 200  # the device that changed it stays in
    assert b.get("/api/status").status_code == 401  # every other sign-in ends


def test_a_reset_link_cant_undo_a_pause(shared):
    owner = owner_client()
    guest_client(owner, "alex_resetpause")
    alex = next(p for p in hosting.people() if p["username"] == "alex_resetpause")
    code = owner.post(f"/api/host/people/{alex['id']}/reset").json()["link"].rsplit("/", 1)[1]
    owner.put(f"/api/host/people/{alex['id']}", json={"disabled": True})
    assert client().post("/api/auth/reset", json={"code": code, "password": "sneaky password"}).status_code == 400
    assert next(p for p in hosting.people() if p["username"] == "alex_resetpause")["disabled"]


def test_the_visitor_address_is_the_one_the_tunnel_added():
    headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.9", "cf-connecting-ip": "1.2.3.4"}
    assert hosting.client_ip("127.0.0.1", headers) == "203.0.113.9"  # not the visitor-supplied entries
    assert hosting.client_ip("8.8.4.4", headers) == "8.8.4.4"  # straight from the internet: headers ignored


def test_a_broken_cookie_from_another_site_doesnt_sign_anyone_out():
    from jobquest import gate

    assert gate._cookie('prefs={"a":[1]}; bad name=1; jq_session=tok123') == "tok123"


def test_the_rate_limiter_forgets_old_keys():
    limiter = hosting.RateLimiter()
    limiter.MAX_KEYS = 10
    for i in range(30):
        assert limiter.allow(f"k{i}", 5, 60)
    assert len(limiter._hits) <= 31
    import time

    limiter._next_prune = 0
    for v in limiter._hits.values():
        v[-1] = time.monotonic() - 7200  # long ago
    limiter.allow("fresh", 5, 60)
    assert len(limiter._hits) <= 2


def test_sharing_switched_on_by_the_environment_doesnt_ask_for_a_restart(shared, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "HOST_FILE", tmp_path / "host.json")  # no file: a container, set up by environment
    monkeypatch.setenv("JOBQUEST_HOST_MODE", "1")
    state = owner_client().get("/api/host/share").json()
    assert state["running"] and state["enabled"] and state["forced"] and not state["restart_needed"]



def test_everyone_can_download_their_own_data_and_only_theirs(shared):
    import io
    import zipfile

    owner = owner_client()
    guest = guest_client(owner, "alex_export")
    alex = next(p for p in hosting.people() if p["username"] == "alex_export")
    with db.acting_for(db.tenant_by_id(alex["id"])), db.session_scope() as s:
        s.add(Job(source="manual", external_id="exp1", title="Alex's applied job", company="Acme", url="https://acme.example/j/9",
                  dedupe_key="acme|exp", user_status="applied", notes="talked to Pat"))  # fmt: skip
    r = guest.get("/api/profile/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "README.txt" in z.namelist()
    apps = json.loads(z.read("applications.json"))
    assert [a["title"] for a in apps] == ["Alex's applied job"] and apps[0]["notes"] == "talked to Pat"
    owner_apps = json.loads(zipfile.ZipFile(io.BytesIO(owner.get("/api/profile/export").content)).read("applications.json"))
    assert all(a["title"] != "Alex's applied job" for a in owner_apps)


def test_a_lost_tavern_sign_in_comes_back_by_itself(shared):
    from jobquest import builtin_realm

    owner = owner_client()
    guest = guest_client(owner, "alex_relink")
    alex = next(p for p in hosting.people() if p["username"] == "alex_relink")
    with db.acting_for(db.tenant_by_id(alex["id"])):
        settings.set_secret("realm_token", None)  # e.g. the realm session expired; the address still points here
        assert settings.get("realm_url") == builtin_realm.base_url()
    status = guest.get("/api/realm/status").json()
    assert status["connected"] and status["builtin"]


def test_the_owner_can_name_the_house(shared):
    owner = owner_client()
    assert owner.put("/api/host/house", json={"name": "  The   Rivera house "}).json()["house"] == "The Rivera house"
    assert client().get("/api/auth/me").json()["house"] == "The Rivera house"  # shown before anyone signs in
    guest = guest_client(owner, "alex_house")
    assert guest.put("/api/host/house", json={"name": "Mine now"}).status_code == 403
    assert "backups" in owner.get("/api/host/people").json()
    owner.put("/api/host/house", json={"name": ""})


def test_the_sign_in_cookie_is_secure_on_the_public_address_even_behind_a_plain_tunnel(shared):
    owner_client()  # make sure the owner exists
    behind = TestClient(create_app(), base_url="http://jobquest.example")  # the tunnel didn't pass on that it was HTTPS
    r = behind.post("/api/auth/login", json={"username": OWNER["username"], "password": OWNER["password"]})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie


def test_the_owner_hears_when_an_invite_is_used(shared, monkeypatch):
    from jobquest.api import auth

    heard = []
    monkeypatch.setattr(auth.bus, "publish", lambda kind, data=None: heard.append((kind, data, db.tenant().id)))
    owner = owner_client()
    guest_client(owner, "sam_joined", "Sam")
    assert any(kind == "notify" and tenant == 0 and data["title"].startswith("Sam joined") for kind, data, tenant in heard)
