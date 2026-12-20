"""Mid-conversation requests ask a local thinking model to skip its hidden reasoning."""

import asyncio

import httpx

from jobquest.llm import ollama


class _Reply:
    def __init__(self, status: int) -> None:
        self.status_code = status
        self.is_success = status < 400

    def json(self) -> dict:
        return {"message": {"content": '{"ok": true}'}}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad", request=None, response=None)  # type: ignore[arg-type]


def _fake_client(sent: list[dict], reject_think: bool):
    class Client:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc) -> bool:
            return False

        async def post(self, url: str, json: dict) -> _Reply:
            sent.append(dict(json))
            return _Reply(400 if reject_think and "think" in json else 200)

        async def get(self, *args, **kwargs):
            raise httpx.HTTPError("no memory stats in tests")

    return Client


def test_quick_requests_turn_thinking_off_and_fall_back_when_a_model_refuses(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(ollama.httpx, "AsyncClient", _fake_client(sent, reject_think=False))
    provider = ollama.OllamaProvider("http://localhost:11434", "gemma4:12b")
    asyncio.run(provider.complete("system", "prompt", quick=True))
    asyncio.run(provider.complete("system", "prompt"))
    assert sent[0]["think"] is False and "think" not in sent[1]

    sent.clear()
    monkeypatch.setattr(ollama.httpx, "AsyncClient", _fake_client(sent, reject_think=True))
    assert asyncio.run(provider.complete("system", "prompt", quick=True)) == '{"ok": true}'
    assert "think" in sent[0] and "think" not in sent[1]  # asked again without the flag
