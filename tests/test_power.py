"""The power level: what's in force (picked, away, battery, full-screen), threads, rests, and what Ollama is told."""

import asyncio

import pytest

from jobquest import settings
from jobquest.services import power

DEFAULT_POWER = {"power_mode": "balanced", "power_away_full": True, "power_away_minutes": 10, "power_battery_low": True,
                 "power_pause_fullscreen": True, "power_pause_gpu": True, "power_snooze_until": "", "power_explained": False}  # fmt: skip


@pytest.fixture(autouse=True)
def quiet_computer(monkeypatch):
    """Plugged in, someone at the keyboard, nothing full-screen; settings back to defaults afterwards."""
    monkeypatch.setattr(power, "idle_seconds", lambda: 3.0)
    monkeypatch.setattr(power, "battery", lambda: {"plugged": True, "percent": 90})
    monkeypatch.setattr(power, "fullscreen_app", lambda: None)
    power._Watch.gpu_samples = []
    settings.update(DEFAULT_POWER)
    yield
    settings.update(DEFAULT_POWER)


def test_the_level_in_force_follows_the_pick_then_battery_then_being_away(monkeypatch):
    state = power.current()
    assert (state.mode, state.level.key, state.reason, state.paused) == ("balanced", "balanced", "", False)

    monkeypatch.setattr(power, "idle_seconds", lambda: 11 * 60.0)  # stepped away
    assert (power.current().level.key, power.current().reason) == ("full", "away")

    monkeypatch.setattr(power, "battery", lambda: {"plugged": False, "percent": 40})  # ...on battery: gentle wins
    assert (power.current().level.key, power.current().reason) == ("low", "battery")

    settings.update({"power_battery_low": False, "power_away_full": False})
    assert (power.current().level.key, power.current().reason) == ("balanced", "")

    settings.update({"power_mode": "full", "power_away_full": True})
    assert (power.current().level.key, power.current().reason) == ("full", "")  # already full: no special reason


def test_a_full_screen_game_makes_jobquest_quiet(monkeypatch):
    monkeypatch.setattr(power, "fullscreen_app", lambda: "RobloxPlayerBeta.exe")
    state = power.current()
    assert state.paused and state.pause_reason == "game" and state.app == "RobloxPlayerBeta.exe"
    assert not power.searching_allowed(state)  # job searches wait too
    settings.update({"power_pause_fullscreen": False})
    assert not power.current().paused


def test_a_busy_graphics_card_counts_only_when_it_stays_busy():
    power._Watch.gpu_samples = [80]
    assert not power.current().paused  # one busy moment isn't enough
    power._Watch.gpu_samples = [80, 75]
    assert power.current().pause_reason == "gpu"
    power._Watch.gpu_samples = [80, 20]
    assert not power.current().paused
    power._Watch.gpu_samples = [80, 75]
    settings.update({"power_pause_gpu": False})
    assert not power.current().paused


def test_pause_for_a_while_or_until_resumed():
    power.snooze(60)
    state = power.current()
    assert state.pause_reason == "snoozed" and not power.searching_allowed(state)
    assert power.snoozed_until() is not None
    power.snooze(0)
    assert not power.current().paused
    power.snooze(None)
    assert power.current().pause_reason == "snoozed"
    power.snooze(0)


def test_away_only_mode_waits_for_you_to_step_away(monkeypatch):
    settings.update({"power_mode": "away"})
    state = power.current()
    assert state.pause_reason == "waiting" and power.searching_allowed(state)  # searches still queue up work
    monkeypatch.setattr(power, "idle_seconds", lambda: 11 * 60.0)
    state = power.current()
    assert not state.paused and state.level.key == "full"


def test_going_quiet_unloads_only_jobquests_models(monkeypatch):
    import httpx

    settings.update({"llm_provider": "ollama", "ollama_model": "gemma4:12b", "ollama_background_model": ""})
    posted = []

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            return httpx.Response(200, json={"models": [{"name": "gemma4:12b"}, {"name": "someone-elses:7b"}]}, request=httpx.Request("GET", url))

        async def post(self, url, json=None):
            posted.append(json)
            return httpx.Response(200, json={}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "AsyncClient", Client)
    try:
        released = asyncio.run(power.release_memory())
        assert released == ["gemma4:12b"] and posted == [{"model": "gemma4:12b", "keep_alive": 0}]
    finally:
        settings.update({"ollama_model": ""})  # other tests expect no AI set up


def test_never_unloads_in_the_middle_of_a_call(monkeypatch):
    from jobquest.llm.priority import priority

    priority.hold(30)
    try:
        assert asyncio.run(power.release_memory()) == []
    finally:
        priority.release()


def test_threads_per_level():
    assert power.num_threads(power.LEVELS["low"], 24) == 6
    assert power.num_threads(power.LEVELS["balanced"], 24) == 12
    assert power.num_threads(power.LEVELS["full"], 24) is None  # Ollama's own default: every core
    assert power.num_threads(power.LEVELS["low"], 4) == 2  # never fewer than two


def test_rests_scale_with_the_work_and_end_early_when_power_goes_up(monkeypatch):
    pacer = power.Pacer()
    settings.update({"power_mode": "low"})
    pacer.done(30)
    assert 85 <= pacer.rest_left() <= 90  # three times as long as the job took
    pacer.done(1)
    assert pacer.rest_left() == 0  # a job that barely used the model doesn't need a rest
    pacer.done(400)
    assert 590 <= pacer.rest_left() <= 600  # capped at ten minutes
    monkeypatch.setattr(power, "idle_seconds", lambda: 11 * 60.0)  # they walk away mid-rest: Full power, no rest
    assert pacer.rest_left() == 0
    settings.update({"power_mode": "full", "power_away_full": False})
    pacer.done(30)
    assert pacer.rest_left() == 0


def test_turn_waits_out_a_full_screen_app(monkeypatch):
    pacer = power.Pacer()
    calls = {"n": 0}

    def busy() -> str | None:
        calls["n"] += 1
        return "game.exe" if calls["n"] < 3 else None  # the game closes after a couple of checks

    naps = []

    async def no_wait(seconds):
        naps.append(seconds)

    monkeypatch.setattr(power, "fullscreen_app", busy)
    monkeypatch.setattr(power.asyncio, "sleep", no_wait)
    asyncio.run(pacer.turn())
    assert naps == [15, 15] and pacer.activity == "working"


def test_ollama_requests_carry_the_power_level(monkeypatch):
    from jobquest.llm import ollama

    sent: list[dict] = []

    class Reply:
        status_code = 200
        is_success = True

        def json(self):
            return {"message": {"content": "{}"}}

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json):
            sent.append(json)
            return Reply()

        async def get(self, *a, **k):
            raise ollama.httpx.HTTPError("no stats")

    monkeypatch.setattr(ollama.httpx, "AsyncClient", Client)
    monkeypatch.setattr(power, "num_threads", lambda level, cpu_threads=None: {"low": 6, "balanced": 12}.get(level.key))
    provider = ollama.OllamaProvider("http://localhost:11434", "gemma4:12b")
    settings.update({"power_mode": "low"})
    asyncio.run(provider.complete("s", "p"))
    settings.update({"power_mode": "full"})
    asyncio.run(provider.complete("s", "p"))
    assert sent[0]["options"]["num_thread"] == 6 and sent[0]["keep_alive"] == "2m"
    assert "num_thread" not in sent[1]["options"] and sent[1]["keep_alive"] == "30m"


def test_the_power_api_reads_and_changes_the_level():
    from jobquest.api import system

    out = asyncio.run(system.put_power(system.PowerBody(mode="low", away_full=False, explained=True)))
    assert out["mode"] == "low" and out["level"] == "low" and out["explained"] and not out["away_full"]
    assert settings.get("power_mode") == "low"
    snap = asyncio.run(system.get_power())
    assert {"activity", "rest_left", "threads", "memory", "levels"} <= set(snap)
