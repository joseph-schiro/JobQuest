"""Ollama setup wizard: status, install/update (with consent), start, model advice, downloads."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import hardware, settings
from ..services import model_advisor, ollama_setup
from ..services.ollama_setup import SetupError, tasks

router = APIRouter(prefix="/api/ollama", tags=["ollama"])


@router.get("/status")
async def get_status() -> dict:
    return await ollama_setup.status()


@router.post("/start")
async def start() -> dict:
    try:
        return await ollama_setup.start()
    except SetupError as exc:
        raise HTTPException(409, str(exc)) from exc


class InstallRequest(BaseModel):
    # Installing software is the user's call: the wizard only sends this after they click
    # "Install" on a screen that says what will be downloaded and from where.
    consent: Literal[True]


@router.post("/install")
async def install(_: InstallRequest) -> dict:
    try:
        tasks.start_install()
    except SetupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return tasks.snapshot()


@router.delete("/install")
def cancel_install() -> dict:
    tasks.cancel("install")
    return tasks.snapshot()


@router.get("/models")
async def models(refresh: bool = False) -> dict:
    """Everything the model picker needs: hardware, recommendation, lighter/bigger options, installed."""
    hw = await asyncio.to_thread(hardware.detect, refresh)
    installed = await ollama_setup.installed_models()
    await ollama_setup.record_loaded()
    registry = await model_advisor.registry_info([m.tag for m in model_advisor.CATALOG])
    cfg = settings.get_all()
    current = {"model": cfg["ollama_model"], "background_model": cfg["ollama_background_model"]}
    return model_advisor.advise(hw, installed, cfg["ollama_measured_gb"], registry, current)


class PullItem(BaseModel):
    model: str = Field(max_length=120, pattern=ollama_setup.MODEL_NAME_RE.pattern)
    use_for: Literal["main", "background"] | None = None


class PullRequest(BaseModel):
    items: list[PullItem] = Field(min_length=1, max_length=2)


@router.post("/pull")
async def pull(body: PullRequest) -> dict:
    hw = await asyncio.to_thread(hardware.detect, True)
    sizes = await model_advisor.registry_info([i.model for i in body.items if ":" in i.model])
    needed = sum(s["download_gb"] for s in sizes.values() if isinstance(s, dict))
    if hw.disk_free_gb is not None and needed and needed + 1 > hw.disk_free_gb:
        raise HTTPException(409, f"Not enough free disk space: this needs {needed:.1f} GB and you have {hw.disk_free_gb:.1f} GB.")
    try:
        tasks.start_pull([(i.model, i.use_for) for i in body.items])
    except SetupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return tasks.snapshot()


@router.delete("/pull")
def cancel_pull() -> dict:
    tasks.cancel("pull")
    return tasks.snapshot()


@router.get("/tasks")
def get_tasks() -> dict:
    return tasks.snapshot()
