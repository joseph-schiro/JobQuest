"""Local models via Ollama's HTTP API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx

from .. import settings
from ..services import power
from .base import LLMError, LLMProvider

# Ollama serves one heavy request at a time on most consumer GPUs; queue ours instead of thrashing it.
_ollama_lock = asyncio.Lock()
_waiting = [0]  # requests in line for it (on a shared JobQuest, from everyone)
THINKING_HEADROOM = 4096


@asynccontextmanager
async def _turn() -> AsyncIterator[None]:
    """Wait in line for the model, counted so people can see how busy it is."""
    _waiting[0] += 1
    try:
        await _ollama_lock.acquire()
    finally:
        _waiting[0] -= 1
    try:
        yield
    finally:
        _ollama_lock.release()


def _failed(exc: httpx.HTTPError) -> LLMError:
    """What to say when Ollama didn't answer: plain words, and on a shared JobQuest, who can fix it."""
    from .. import hosting

    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
        if hosting.is_guest():
            return LLMError("The AI on the computer that runs this JobQuest isn't running right now. Try again later, or let them know.")
        return LLMError("Ollama isn't running, so the AI can't answer. Start Ollama (from the Start menu, or Settings → Your AI), then try again.")
    if isinstance(exc, httpx.ReadTimeout):
        return LLMError("The AI took too long to answer: it may be busy, or short on memory. Try again in a minute.")
    return LLMError(f"Ollama request failed: {exc}")


def queue_depth() -> int:
    """How many AI requests are running or waiting right now (0 when the model is free)."""
    return _waiting[0] + (1 if _ollama_lock.locked() else 0)
_measured_this_run: set[str] = set()


def record_measurement(model: str, size_bytes: int, vram_bytes: int) -> dict | None:
    """Remember how much memory a loaded model really uses: {total_gb, vram_gb, on_gpu, at}."""
    if not model or not size_bytes:
        return None
    entry = {
        "total_gb": round(size_bytes / 2**30, 2),
        "vram_gb": round(vram_bytes / 2**30, 2),
        "on_gpu": round(vram_bytes / size_bytes, 2),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    measured = dict(settings.get("ollama_measured_gb") or {})
    measured[model] = entry
    settings.update({"ollama_measured_gb": measured})
    return entry


class OllamaProvider(LLMProvider):
    name = "ollama"
    supports_web = False

    def __init__(self, base_url: str, model: str, num_ctx: int = 12288) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx

    async def complete(
        self,
        system: str,
        prompt: str,
        *,
        max_tokens: int = 4096,
        json_schema: dict | None = None,
        web_research: bool = False,
        quick: bool = False,
    ) -> str:
        body: dict = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            # Thinking models (qwen3, gemma4…) spend output tokens on hidden reasoning first; leave headroom.
            "options": {"num_ctx": self.num_ctx, "temperature": 0.3, "num_predict": max_tokens + THINKING_HEADROOM},
        }
        if json_schema is not None:
            body["format"] = json_schema
        power_options, keep_alive = power.request_options()  # the power level: threads and how long the model stays loaded
        body["options"].update(power_options)
        body["keep_alive"] = keep_alive
        if quick:
            body["think"] = False  # a conversation can't wait while a thinking model ponders
        async with _turn():
            async with httpx.AsyncClient(timeout=httpx.Timeout(900, connect=10)) as client:
                try:
                    resp = await client.post(f"{self.base_url}/api/chat", json=body)
                    if resp.status_code == 400 and "think" in body:  # some models don't accept the think flag
                        body.pop("think")
                        resp = await client.post(f"{self.base_url}/api/chat", json=body)
                    if resp.status_code >= 400 and json_schema is not None:
                        # Older Ollama / some models reject schema-constrained output; plain JSON mode still works.
                        body["format"] = "json"
                        resp = await client.post(f"{self.base_url}/api/chat", json=body)
                    resp.raise_for_status()
                    content = resp.json().get("message", {}).get("content", "")
                    if not content.strip():
                        # Reasoning ate the whole budget. Ask again without thinking.
                        retry = await client.post(f"{self.base_url}/api/chat", json={**body, "think": False})
                        if retry.is_success:
                            content = retry.json().get("message", {}).get("content", "")
                except httpx.HTTPError as exc:
                    raise _failed(exc) from exc
                if self.model not in _measured_this_run:
                    await self._record_memory(client)
        return content

    async def warm(self) -> None:
        """Load the model now, without generating anything, so the first reply of a call isn't slowed by loading."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5)) as client:
                # Same runner options as real requests (context size, threads), or Ollama loads the model a
                # second time for the first one.
                power_options, _keep = power.request_options()
                await client.post(f"{self.base_url}/api/generate",
                                  json={"model": self.model, "keep_alive": "15m", "options": {"num_ctx": self.num_ctx, **power_options}})  # fmt: skip
        except httpx.HTTPError:
            pass  # the call still works, just a little slower to start

    async def _record_memory(self, client: httpx.AsyncClient) -> dict | None:
        """Real memory use while loaded with JobQuest's settings (feeds the model picker)."""
        try:
            loaded = (await client.get(f"{self.base_url}/api/ps", timeout=3)).json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return None
        for m in loaded:
            if self.model in (m.get("name"), m.get("model")):
                _measured_this_run.add(self.model)
                return record_measurement(self.model, m.get("size", 0), m.get("size_vram", 0))
        return None

    async def benchmark(self) -> dict:
        """One short reply: is it working, how fast, and how much of it sits on the graphics card?"""
        body: dict = {
            "model": self.model,
            "stream": False,
            "think": False,  # measure answering speed, not how long it ponders
            "messages": [{"role": "user", "content": "In one short sentence, say you're ready to help with a job search."}],
            "options": {"num_ctx": self.num_ctx, "num_predict": 80},
        }
        async with _turn():
            async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
                try:
                    resp = await client.post(f"{self.base_url}/api/chat", json=body)
                    if resp.status_code == 400:  # some models don't accept the think flag
                        body.pop("think")
                        resp = await client.post(f"{self.base_url}/api/chat", json=body)
                    resp.raise_for_status()
                    data = resp.json()
                except httpx.HTTPError as exc:
                    raise _failed(exc) from exc
                memory = await self._record_memory(client)
        seconds = data.get("eval_duration", 0) / 1e9
        return {
            "reply": data.get("message", {}).get("content", "").strip(),
            "tokens_per_sec": round(data.get("eval_count", 0) / seconds, 1) if seconds else None,
            "load_seconds": round(data.get("load_duration", 0) / 1e9, 1),
            "memory": memory,
        }

    async def health(self) -> tuple[bool, str]:
        try:
            models = await list_models(self.base_url)
        except httpx.HTTPError:
            return False, f"Ollama isn't reachable at {self.base_url}. Is it running?"
        if not self.model:
            return False, "No Ollama model selected."
        if not any(m["name"] == self.model or m["name"] == f"{self.model}:latest" for m in models):
            return False, f"Model '{self.model}' isn't installed (run: ollama pull {self.model})."
        return True, f"Ollama · {self.model}"


async def list_models(base_url: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=5) as client:
        resp = await client.get(f"{base_url.rstrip('/')}/api/tags")
        resp.raise_for_status()
    return [
        {"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1)}
        for m in resp.json().get("models", [])
    ]
