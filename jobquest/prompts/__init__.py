"""Prompt templates live as .md files next to this module. Placeholders use {{name}}."""

from __future__ import annotations

from datetime import date
from functools import cache

from .. import config


@cache
def _load(name: str) -> str:
    return (config.PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def render(name: str, **values: object) -> str:
    """Fill a template. {{today}} is always available: models don't know the date on their own."""
    text = _load(name)
    values.setdefault("today", date.today().strftime("%B %d, %Y"))
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def system(name: str) -> str:
    return _load(f"{name}.system")
