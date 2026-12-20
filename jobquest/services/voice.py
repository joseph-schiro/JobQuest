"""Character voices: natural-sounding speech made on this computer with Phonon (Gradium's open Phonon 31M model).

The browser's built-in voices sound robotic outside Edge, so JobQuest speaks for itself: each character has a
voice from Phonon's open catalog (Apache-2.0), synthesized on the CPU (no graphics card needed, several times
faster than real time), one sentence at a time so a live call starts talking within a second. The model
(~100-200 MB) downloads into JobQuest's own folder the first time a voice is needed; until then, or if anything
fails, the page falls back to the browser's voices. Nothing is sent anywhere.
"""

from __future__ import annotations

import importlib.util
import io
import logging
import os
import threading
import time
import wave
from typing import Any

from .. import config, settings

log = logging.getLogger(__name__)

CHARACTERS: dict[str, dict[str, Any]] = {
    # character: default voice, and the choices offered in Settings
    "wizard": {"label": "Mumblewick (the wizard)", "voice": "Master Aldric",
               "choices": ["Master Aldric", "Grub the Ogre", "Sir Bramwell", "Spencer"]},
    "dragon": {"label": "The interview dragon", "voice": "Vyrmathrax the Ancient",
               "choices": ["Vyrmathrax the Ancient", "Preston", "Azgorath", "Miles"]},
    "frog": {"label": "Mossworth (the resume frog)", "voice": "Spencer",
             "choices": ["Spencer", "Hugh", "Reuben", "Toby"]},
    "hound": {"label": "Bramble (the job scout)", "voice": "Micah",
              "choices": ["Micah", "Trevor", "Fennick the Young Elf", "Russell"]},
}
SAMPLE = {
    "wizard": "Ah, there you are! I found three jobs that suit you rather nicely, and only one of them is a dragon's lair.",
    "dragon": "Welcome. Tell me about a time a customer was angry with you, and what you did next.",
    "frog": "Lovely. So what did a normal day look like for you? Tell me the way you'd tell a friend.",
    "hound": "Got it! No more jobs that want eight years of experience. I'll keep those away from you!",
}


def model_dir() -> str:
    return str(config.DATA_DIR / "voices")


class Voices:
    """Loads Phonon once, in the background, and makes one sentence of speech at a time."""

    def __init__(self) -> None:
        self._tts: Any = None
        self._lock = threading.Lock()  # one synthesis at a time: it already uses every core
        self._loading: threading.Thread | None = None
        self.state = "idle"  # idle | loading | ready | error | missing
        self.error: str | None = None
        self.last_used = 0.0  # time.monotonic() of the last line spoken

    @staticmethod
    def installed() -> bool:
        return importlib.util.find_spec("ptts") is not None

    def status(self) -> dict:
        if not self.installed():
            self.state = "missing"
        engine = settings.get("voice_engine")
        chosen = settings.get("voices") or {}
        return {
            "engine": engine,
            "state": self.state,
            "error": self.error,
            "downloaded": os.path.isdir(os.path.join(model_dir(), "hub")),
            "characters": {key: {"label": c["label"], "voice": chosen.get(key) or c["voice"], "choices": c["choices"]} for key, c in CHARACTERS.items()},
        }

    def prepare(self) -> dict:
        """Start loading (and, the first time, downloading) the model without blocking."""
        if self.state in ("ready", "loading", "missing") or not self.installed():
            return self.status()
        self.state, self.error = "loading", None
        self._loading = threading.Thread(target=self._load, name="voice-load", daemon=True)
        self._loading.start()
        return self.status()

    def _load(self) -> None:
        try:
            os.environ["HF_HOME"] = model_dir()  # the model lives in JobQuest's folder, removed with it
            import ptts

            ptts.set_num_threads(max(2, min(8, (os.cpu_count() or 4) // 2)))  # leave room for the rest of the PC
            tts = ptts.TTS(lang="en")
            chosen = settings.get("voices") or {}
            for key, c in CHARACTERS.items():  # fetch each character's voice now, not mid-call
                tts.synth("Hello.", voice=chosen.get(key) or c["voice"])
            self._tts = tts
            self.last_used = time.monotonic()
            self.state = "ready"
            log.info("Character voices ready")
        except Exception as exc:  # no internet on first run, an old CPU without AVX2, ...
            log.exception("Couldn't load the character voices")
            self.state, self.error = "error", str(exc)[:300]

    def wait_ready(self, timeout: float = 120) -> bool:
        if self.state != "ready":
            self.prepare()
            if self._loading is not None:
                self._loading.join(timeout)
        return self.state == "ready"

    def voice_for(self, character: str, override: str | None = None) -> str:
        c = CHARACTERS.get(character) or CHARACTERS["wizard"]
        return override or (settings.get("voices") or {}).get(character) or c["voice"]

    def speak(self, text: str, character: str, voice: str | None = None) -> bytes:
        """One sentence (or a short paragraph) as a mono 16-bit WAV."""
        if not self.wait_ready():
            raise RuntimeError(self.error or "The voices aren't ready yet")
        import numpy as np

        name = self.voice_for(character, voice)
        with self._lock:
            pcm = self._tts.synth(text.strip()[:1200], voice=name)
            rate = int(self._tts.sample_rate)
            self.last_used = time.monotonic()
        samples = np.clip(np.asarray(pcm, dtype=np.float32), -1.0, 1.0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((samples * 32767).astype("<i2").tobytes())
        return buf.getvalue()


    IDLE_UNLOAD = 10 * 60  # seconds without speaking before the model leaves memory

    def unload(self) -> None:
        """Put the model away (about 200 MB of memory comes back). It reloads in a few seconds when next needed."""
        if self.state != "ready":
            return
        with self._lock:
            self._tts = None
            self.state = "idle"
        log.info("Character voices put away")

    def unload_if_idle(self) -> None:
        if self.state == "ready" and time.monotonic() - self.last_used > self.IDLE_UNLOAD:
            self.unload()


voices = Voices()
