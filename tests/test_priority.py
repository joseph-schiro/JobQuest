"""Background AI work waits while the user is busy, including during a held live session."""

import asyncio
import time

from jobquest.llm.priority import _Priority


def test_hold_pauses_background_work_until_it_lapses_or_is_released():
    async def scenario():
        p = _Priority()
        p.hold(0.3)
        assert p.held()
        start = time.monotonic()
        await p.wait_until_idle()  # returns once the hold lapses
        assert time.monotonic() - start >= 0.25
        p.hold(60)
        waiter = asyncio.create_task(p.wait_until_idle())
        await asyncio.sleep(0.05)
        assert not waiter.done()
        p.release()
        await asyncio.wait_for(waiter, timeout=6)
        p.hold(10_000)  # holds are capped, so a forgotten one can't pause the scanner for hours
        assert p._hold_until - time.monotonic() <= 180

    asyncio.run(scenario())


def test_a_call_starting_warms_the_model_once(monkeypatch):
    from jobquest.api import jobs as jobs_api
    from jobquest.llm.priority import priority

    warmed = []

    class Model:
        async def warm(self):
            warmed.append(1)

    monkeypatch.setattr(jobs_api.llm, "get_provider", lambda purpose: Model())
    priority.release()

    async def call():
        hold = jobs_api.interview_call_hold
        assert await hold(jobs_api.CallHoldBody(seconds=120)) == {"held": True}
        await hold(jobs_api.CallHoldBody(seconds=90))  # the page renews the hold while the call goes on
        await asyncio.sleep(0.05)
        assert await hold(jobs_api.CallHoldBody(seconds=0)) == {"held": False}

    asyncio.run(call())
    assert warmed == [1]


def test_the_ai_line_is_counted(monkeypatch):
    import asyncio

    from jobquest.llm import ollama

    monkeypatch.setattr(ollama, "_ollama_lock", asyncio.Lock())  # a lock that waited is tied to this test's event loop

    async def run() -> list[int]:
        seen = []
        release = asyncio.Event()

        async def hold():
            async with ollama._turn():
                await release.wait()

        async def wait_in_line():
            async with ollama._turn():
                pass

        first = asyncio.create_task(hold())
        await asyncio.sleep(0)
        second, third = asyncio.create_task(wait_in_line()), asyncio.create_task(wait_in_line())
        await asyncio.sleep(0)
        seen.append(ollama.queue_depth())  # one running, two waiting
        release.set()
        await asyncio.gather(first, second, third)
        seen.append(ollama.queue_depth())
        return seen

    assert asyncio.run(run()) == [3, 0]


def test_ollama_failures_are_said_plainly(monkeypatch):
    import httpx

    from jobquest import config, hosting
    from jobquest.llm import ollama

    assert "Ollama isn't running" in str(ollama._failed(httpx.ConnectError("All connection attempts failed")))
    assert "took too long" in str(ollama._failed(httpx.ReadTimeout("timed out")))
    monkeypatch.setattr(config, "HOST_MODE", True)
    token = hosting.current.set(hosting.Member(2, "sam", "Sam", "member"))
    try:  # a guest can't start the host's Ollama: they hear who can
        assert "computer that runs this JobQuest" in str(ollama._failed(httpx.ConnectError("refused")))
    finally:
        hosting.current.reset(token)
