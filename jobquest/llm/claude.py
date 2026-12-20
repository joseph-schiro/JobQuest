"""Anthropic Claude provider, with optional server-side web search for research tasks."""

from __future__ import annotations

import logging

import anthropic

from .base import LLMError, LLMProvider

log = logging.getLogger(__name__)

WEB_SEARCH_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 6}


class ClaudeProvider(LLMProvider):
    name = "claude"
    supports_web = True

    def __init__(self, api_key: str, model: str, allow_web: bool = True) -> None:
        self.client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=3, timeout=600)
        self.model = model
        self.allow_web = allow_web

    async def complete(
        self,
        system: str,
        prompt: str,
        *,
        max_tokens: int = 4096,
        json_schema: dict | None = None,
        web_research: bool = False,
        quick: bool = False,  # Claude answers quickly anyway (no extended thinking here)
    ) -> str:
        use_web = web_research and self.allow_web
        messages: list[dict] = [{"role": "user", "content": prompt}]
        kwargs: dict = {"model": self.model, "max_tokens": max_tokens, "system": system}
        if use_web:
            kwargs["tools"] = [WEB_SEARCH_TOOL]
        try:
            text_parts: list[str] = []
            for _ in range(4):  # server tools may pause long turns; resume them
                resp = await self.client.messages.create(messages=messages, **kwargs)
                text_parts = [b.text for b in resp.content if b.type == "text"]
                if resp.stop_reason != "pause_turn":
                    break
                messages = [*messages, {"role": "assistant", "content": resp.content}]
            return "".join(text_parts)
        except anthropic.BadRequestError as exc:
            if use_web:
                log.warning("Claude web search unavailable (%s); retrying without it", exc)
                return await self.complete(system, prompt, max_tokens=max_tokens, json_schema=json_schema)
            raise LLMError(f"Claude rejected the request: {exc}") from exc
        except anthropic.APIError as exc:
            raise LLMError(f"Claude request failed: {exc}") from exc

    async def health(self) -> tuple[bool, str]:
        try:
            await self.client.messages.create(
                model=self.model, max_tokens=5, messages=[{"role": "user", "content": "ping"}]
            )
        except anthropic.AuthenticationError:
            return False, "Claude API key was rejected."
        except anthropic.APIError as exc:
            return False, f"Claude error: {exc}"
        return True, f"Claude · {self.model}"
