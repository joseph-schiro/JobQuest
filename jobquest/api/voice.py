"""Character voices made on this computer (services/voice.py)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import hosting, settings
from ..services.voice import SAMPLE, voices

router = APIRouter(prefix="/api/voice", tags=["voice"])

Character = Literal["wizard", "dragon", "frog", "hound"]


@router.get("")
def status() -> dict:
    return voices.status()


@router.post("/prepare")
def prepare() -> dict:
    """Load the voices in the background (downloading the model the first time)."""
    if hosting.is_guest() and not voices.status()["downloaded"]:
        return voices.status()  # on a shared JobQuest the first download (about 200 MB) is the owner's call
    return voices.prepare()


class SpeakBody(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    character: Character = "wizard"
    voice: str | None = Field(default=None, max_length=80)  # a voice to try out, instead of the chosen one


@router.post("/speak")
def speak(body: SpeakBody) -> Response:
    if body.voice is None and settings.get("voice_engine") == "browser":
        raise HTTPException(409, "Natural voices are turned off (Settings → Voices).")
    try:
        audio = voices.speak(body.text, body.character, body.voice)
    except Exception as exc:
        raise HTTPException(503, f"The voice isn't available: {exc}") from exc
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/sample")
def sample(body: SpeakBody) -> Response:
    """A short line in a character's voice, for trying voices out in Settings."""
    return speak(SpeakBody(text=SAMPLE[body.character], character=body.character, voice=body.voice))
