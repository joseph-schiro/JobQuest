import hashlib
import io
import wave

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from jobquest import settings
from jobquest.app import create_app
from jobquest.services import updates, voice


class FakeTTS:
    sample_rate = 24000

    def __init__(self):
        self.calls = []

    def synth(self, text, *, voice=None, temperature=None, seed=None, cfg_coef=None):  # the real ptts signature
        self.calls.append((text, voice))
        return np.linspace(-0.5, 0.5, 2400, dtype=np.float32)


def client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1:8765")


def test_each_character_speaks_in_its_own_voice(monkeypatch):
    fake = FakeTTS()
    monkeypatch.setattr(voice.voices, "_tts", fake)
    monkeypatch.setattr(voice.voices, "state", "ready")
    c = client()
    resp = c.post("/api/voice/speak", json={"text": "Tell me about a time you helped a customer.", "character": "dragon"})
    assert resp.status_code == 200 and resp.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(resp.content)) as w:
        assert w.getframerate() == 24000 and w.getnchannels() == 1 and w.getnframes() == 2400
    assert fake.calls[-1][1] == "Vyrmathrax the Ancient"
    c.post("/api/voice/speak", json={"text": "Lovely.", "character": "frog"})
    assert fake.calls[-1][1] == "Spencer"
    settings.update({"voices": {"frog": "Hugh"}})
    c.post("/api/voice/speak", json={"text": "Lovely.", "character": "frog"})
    assert fake.calls[-1][1] == "Hugh"
    c.post("/api/voice/sample", json={"text": "x", "character": "wizard", "voice": "Sir Bramwell"})
    assert fake.calls[-1][1] == "Sir Bramwell" and "dragon's lair" in fake.calls[-1][0]
    status = c.get("/api/voice").json()
    assert status["characters"]["frog"]["voice"] == "Hugh" and status["state"] == "ready"
    settings.update({"voices": {"frog": "Spencer"}})


def test_voice_failure_is_a_clear_error_for_the_page_to_fall_back(monkeypatch):
    monkeypatch.setattr(voice.voices, "state", "error")
    monkeypatch.setattr(voice.voices, "error", "no AVX2")
    monkeypatch.setattr(voice.voices, "prepare", lambda: voice.voices.status())
    resp = client().post("/api/voice/speak", json={"text": "Hello.", "character": "hound"})
    assert resp.status_code == 503 and "no AVX2" in resp.json()["detail"]


@pytest.mark.parametrize("a,b,expected", [("v0.10.1", "0.10.0", True), ("0.10.0", "0.10.0", False), ("v0.9.9", "0.10.0", False),
                                          ("v1.0", "0.10.0", True), ("v0.10.0-beta", "0.9.0", True), ("", "0.1.0", False)])
def test_version_compare(a, b, expected):
    assert updates.newer(a, b) is expected


def release(version: str, payload: bytes, digest: str | None) -> dict:
    asset = {"name": f"JobQuest-Setup-{version}.exe", "browser_download_url": "https://example.invalid/setup.exe", "size": len(payload)}
    if digest:
        asset["digest"] = digest
    return {"tag_name": f"v{version}", "name": f"JobQuest {version}", "body": "What's new", "html_url": "https://github.com/x/y/releases/tag/v1",
            "published_at": "2026-12-21T00:00:00Z", "assets": [{"name": "notes.txt", "browser_download_url": "x"}, asset]}  # fmt: skip


def fake_github(monkeypatch, status: int, data: dict | None, payload: bytes = b""):
    def get(url, headers=None, timeout=None, follow_redirects=None):
        return httpx.Response(status, json=data, headers={"etag": '"abc"'}, request=httpx.Request("GET", url))

    class Stream:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return httpx.Response(200, content=payload, headers={"content-length": str(len(payload))}, request=httpx.Request("GET", "https://x"))

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(updates.httpx, "get", get)
    monkeypatch.setattr(updates.httpx, "stream", Stream)


def test_no_releases_yet_is_not_an_error(monkeypatch):
    fake_github(monkeypatch, 404, {"message": "Not Found"})
    u = updates.Updater()
    status = u.check(force=True)
    assert status["latest"] is None and not status["available"] and status["error"] is None


def test_newer_release_downloads_and_checks_the_fingerprint(monkeypatch):
    payload = b"MZ fake installer bytes" * 100
    good = "sha256:" + hashlib.sha256(payload).hexdigest()
    fake_github(monkeypatch, 200, release("99.0.0", payload, good), payload)
    u = updates.Updater()
    status = u.check(force=True)
    assert status["available"] and status["latest"]["notes"] == "What's new" and status["latest"]["asset"]["sha256"]
    u._download(status["latest"]["asset"])
    assert u.download["state"] == "ready" and u.download["done"] == len(payload)


def test_a_tampered_download_is_thrown_away(monkeypatch):
    payload = b"MZ fake installer bytes"
    fake_github(monkeypatch, 200, release("99.0.0", payload, "sha256:" + "0" * 64), payload)
    u = updates.Updater()
    u._download(u.check(force=True)["latest"]["asset"])
    assert u.download["state"] == "error" and "fingerprint" in u.download["error"]


def test_same_version_is_not_offered(monkeypatch):
    from jobquest import config

    fake_github(monkeypatch, 200, release(config.VERSION, b"x", "sha256:" + "0" * 64))
    u = updates.Updater()
    assert not u.check(force=True)["available"]
    with pytest.raises(ValueError):
        u.start_download()


def test_update_endpoints_and_dismiss(monkeypatch):
    fake_github(monkeypatch, 200, release("99.0.0", b"x", "sha256:" + "0" * 64))
    monkeypatch.setattr(updates, "updater", updates.Updater())
    from jobquest.api import updates as api_updates

    monkeypatch.setattr(api_updates, "updater", updates.updater)
    c = client()
    assert c.post("/api/updates/check").json()["available"]
    assert c.post("/api/updates/dismiss").json()["dismissed"]
    assert c.post("/api/updates/install").status_code == 409  # nothing downloaded
    settings.update({"update_seen": ""})
