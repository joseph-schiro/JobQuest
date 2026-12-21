"""Pick the configured LLM provider."""

from __future__ import annotations

from typing import Literal

from .. import settings
from .base import LLMError, LLMProvider
from .claude import ClaudeProvider
from .ollama import OllamaProvider

__all__ = ["LLMError", "LLMProvider", "get_provider"]


def get_provider(purpose: Literal["interactive", "background"] = "interactive") -> LLMProvider | None:
    """The configured provider, or None if AI isn't set up (rule-based fallback).

    "background" is the job screening that runs on every scan; with Ollama it may use a lighter
    model than the one that writes letters and analyzes the resume.
    """
    cfg = settings.get_all()
    if cfg["llm_provider"] == "none":  # the AI is off: JobQuest's rules do the work
        return None
    if cfg["llm_provider"] == "claude":
        key = settings.get_secret("claude_api_key")
        if not key:
            return None
        return ClaudeProvider(key, cfg["claude_model"], allow_web=cfg["claude_web_research"])
    model = cfg["ollama_model"]
    if purpose == "background" and cfg["ollama_background_model"]:
        model = cfg["ollama_background_model"]
    if not model:
        return None
    return OllamaProvider(cfg["ollama_url"], model, int(cfg["ollama_num_ctx"]))
