"""Provider-agnostic LLM interface with validated JSON output."""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""
    supports_web: bool = False

    @abstractmethod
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
        """`quick`: someone is waiting on this mid-conversation, so skip hidden reasoning where the model allows."""

    @abstractmethod
    async def health(self) -> tuple[bool, str]: ...

    async def warm(self) -> None:
        """Get ready for requests that are about to come (a local model loads into memory). Default: nothing to do."""
        return None

    async def complete_json(
        self,
        system: str,
        prompt: str,
        model: type[T],
        *,
        max_tokens: int = 4096,
        web_research: bool = False,
        quick: bool = False,
    ) -> T:
        schema = model.model_json_schema()
        full_prompt = (
            f"{prompt}\n\n---\nReply with ONLY a single JSON object (no markdown fences, no commentary) "
            f"that matches this JSON schema:\n{json.dumps(schema)}"
        )
        last_error = ""
        for _attempt in range(3):
            text = await self.complete(
                system, full_prompt, max_tokens=max_tokens, json_schema=schema, web_research=web_research, quick=quick
            )
            try:
                return model.model_validate(extract_json(text))
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:600]
                log.warning("Unparseable %s reply (%s): %r", model.__name__, last_error[:200], text[:300])
                if _cut_off(text):
                    quick = True  # a thinking model spent its budget reasoning: the retry skips the reasoning
                full_prompt += (
                    f"\n\nYour previous reply could not be parsed ({last_error}). "
                    "Reply again with ONLY the valid JSON object."
                )
                web_research = False  # research already done; just fix the format
        raise LLMError(f"Model did not return valid JSON: {last_error}")


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _cut_off(text: str) -> bool:
    """A JSON reply that starts but never ends: the output budget ran out mid-answer."""
    body = _THINK_RE.sub("", text).strip()
    return "{" in body and body.count("{") > body.count("}")


def extract_json(text: str) -> dict:
    text = _THINK_RE.sub("", text).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found in reply")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("reply JSON is not an object")
    return data
