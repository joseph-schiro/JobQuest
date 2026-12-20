"""Get Ollama ready: detect it, install or update it (only with the user's go-ahead), start it,
and download models.

Installs and downloads are long, so they run as background tasks that stream progress to the
browser over the event bus. The installer is only fetched from Ollama's official GitHub release,
and it is deleted unrun unless Windows confirms a valid digital signature from Ollama Inc.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from .. import config, settings
from ..events import bus
from ..hardware import NO_WINDOW
from ..llm.ollama import record_measurement

log = logging.getLogger(__name__)

DOWNLOAD_PAGE = "https://ollama.com/download"
RELEASES_API = "https://api.github.com/repos/ollama/ollama/releases/latest"
OFFICIAL_ASSET_PREFIX = "https://github.com/ollama/ollama/releases/download/"
FALLBACK_INSTALLER = "https://ollama.com/download/OllamaSetup.exe"
SIGNER = "CN=Ollama Inc."
INSTALL_FLAGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CLOSEAPPLICATIONS"]  # Inno Setup
MODEL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._\-]*(?:/[a-z0-9][a-z0-9._\-]*)?(?::[\w.\-]+)?$")

_release_cache: tuple[float, dict | None] | None = None


class SetupError(Exception):
    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint  # e.g. "update_ollama": the UI offers the fix


# ---------- detection ----------


def find_install() -> Path | None:
    candidates: list[Path] = []
    if found := shutil.which("ollama"):
        candidates.append(Path(found))
    if sys.platform == "win32":
        for root in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles")):
            if root:
                candidates += [Path(root) / "Programs" / "Ollama" / "ollama.exe", Path(root) / "Ollama" / "ollama.exe"]
    elif sys.platform == "darwin":
        candidates += [Path("/Applications/Ollama.app/Contents/Resources/ollama"), Path("/usr/local/bin/ollama")]
    else:
        candidates += [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
    return next((c for c in candidates if c.is_file()), None)


def _base_url() -> str:
    return str(settings.get("ollama_url")).rstrip("/")


async def server_version() -> str | None:
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{_base_url()}/api/version")
            return resp.json().get("version") if resp.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


async def installed_models() -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{_base_url()}/api/tags")
            return resp.json().get("models", []) if resp.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return []


async def record_loaded() -> None:
    """Note the real memory use of whatever Ollama has loaded right now."""
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            loaded = (await client.get(f"{_base_url()}/api/ps")).json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return
    for model in loaded:
        record_measurement(model.get("name", ""), model.get("size", 0), model.get("size_vram", 0))


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version)[:3])


async def latest_release() -> dict | None:
    """Latest Ollama for Windows from GitHub: {"version", "size_mb", "size_bytes", "url"}. None if offline."""
    global _release_cache
    if _release_cache:
        age, info = time.monotonic() - _release_cache[0], _release_cache[1]
        if age < (6 * 3600 if info else 600):
            return info
    info = None
    try:
        headers = {"User-Agent": config.USER_AGENT, "Accept": "application/vnd.github+json"}
        async with httpx.AsyncClient(timeout=8, headers=headers) as client:
            resp = await client.get(RELEASES_API)
        if resp.status_code == 200:
            data = resp.json()
            asset = next((a for a in data.get("assets", []) if a.get("name") == "OllamaSetup.exe"), None)
            url = asset.get("browser_download_url", "") if asset else ""
            info = {
                "version": str(data.get("tag_name", "")).lstrip("v"),
                "size_bytes": asset.get("size") if asset else None,
                "size_mb": round(asset["size"] / 1e6) if asset else None,
                "url": url if url.startswith(OFFICIAL_ASSET_PREFIX) else FALLBACK_INSTALLER,
            }
    except (httpx.HTTPError, ValueError, KeyError):
        info = None
    _release_cache = (time.monotonic(), info)
    return info


async def status() -> dict:
    version = await server_version()
    exe = find_install()
    release = await latest_release()
    return {
        "url": _base_url(),
        "running": version is not None,
        "version": version,
        "installed": version is not None or exe is not None,
        "path": str(exe) if exe else None,
        "can_install": sys.platform == "win32",
        "latest_version": release["version"] if release else None,
        "installer_mb": release["size_mb"] if release else None,
        "update_available": bool(
            version and release and release["version"] and _version_tuple(release["version"]) > _version_tuple(version)
        ),
        "download_page": DOWNLOAD_PAGE,
        "tasks": tasks.snapshot(),
    }


# ---------- starting ----------


def _launch(exe: Path) -> None:
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        app = exe.with_name("ollama app.exe")  # the tray app, which runs the server
        cmd = [str(app)] if app.exists() else [str(exe), "serve"]
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, creationflags=flags, close_fds=True, **quiet)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-a", "Ollama"], **quiet)
    else:
        subprocess.Popen([str(exe), "serve"], start_new_session=True, **quiet)


async def wait_until_running(seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if await server_version():
            return True
        await asyncio.sleep(1)
    return False


async def start() -> dict:
    if not await server_version():
        exe = find_install()
        if exe is None:
            raise SetupError("Ollama isn't installed yet.")
        _launch(exe)
        if not await wait_until_running(45):
            raise SetupError("Ollama didn't start. Try opening it from the Start menu, then check again.")
    return await status()


# ---------- background tasks ----------


@dataclass
class Task:
    kind: str  # install | pull
    status: str = "idle"  # idle | running | done | error | cancelled
    stage: str = ""  # download | verify | install | start | pull
    message: str = ""
    model: str | None = None
    use_for: str | None = None  # main | background: what to switch to once a pull finishes
    item: int = 0  # which download of a multi-model request (1-based)
    items: int = 0
    done_bytes: int = 0
    total_bytes: int = 0
    rate_bps: float = 0.0
    error: str | None = None
    hint: str | None = None


class OllamaTasks:
    def __init__(self) -> None:
        self.install = Task("install")
        self.pull = Task("pull")
        self._runners: dict[str, asyncio.Task] = {}
        self._last_publish: dict[str, float] = {}

    def snapshot(self) -> dict:
        return {"install": asdict(self.install), "pull": asdict(self.pull)}

    def publish(self, task: Task, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_publish.get(task.kind, 0) < 0.3:
            return
        self._last_publish[task.kind] = now
        bus.publish("ollama_task", asdict(task))

    def busy(self, kind: str) -> bool:
        runner = self._runners.get(kind)
        return runner is not None and not runner.done()

    def start_install(self) -> None:
        if sys.platform != "win32":
            raise SetupError("Automatic install is available on Windows. Download Ollama from ollama.com instead.")
        if self.busy("install"):
            return
        self.install = Task("install", status="running", stage="download", message="Finding the latest Ollama…")
        self._spawn(self.install, _install(self.install, self))

    def start_pull(self, items: list[tuple[str, str | None]]) -> None:
        """Download one or more models in order: [(model, use_for), …]. Runs on even if the UI closes."""
        if self.busy("pull"):
            raise SetupError("A model is already downloading. Wait for it to finish or cancel it.")
        self.pull = Task("pull", status="running", stage="pull", items=len(items), message="Starting the download…")
        self._spawn(self.pull, _pull_all(self.pull, self, items))

    def cancel(self, kind: str) -> None:
        runner = self._runners.get(kind)
        if runner and not runner.done():
            runner.cancel()

    def _spawn(self, task: Task, work) -> None:  # type: ignore[no-untyped-def]
        self.publish(task, force=True)
        self._runners[task.kind] = asyncio.create_task(self._run(task, work))

    async def _run(self, task: Task, work) -> None:  # type: ignore[no-untyped-def]
        try:
            await work
            task.status = "done"
        except asyncio.CancelledError:
            task.status, task.message = "cancelled", "Cancelled. Starting again picks up where it stopped."
        except SetupError as exc:
            task.status, task.error, task.hint = "error", str(exc), exc.hint
        except Exception as exc:
            log.exception("Ollama %s task failed", task.kind)
            task.status, task.error = "error", f"Something went wrong: {exc}"
        finally:
            self.publish(task, force=True)


tasks = OllamaTasks()


# ---------- install / update ----------


async def _install(task: Task, owner: OllamaTasks) -> None:
    release = await latest_release()
    url = release["url"] if release else FALLBACK_INSTALLER
    folder = Path(tempfile.gettempdir()) / "JobQuest"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / "OllamaSetup.exe"
    needed = (release or {}).get("size_bytes") or 2_500_000_000
    if shutil.disk_usage(folder).free < needed + 500_000_000:
        raise SetupError(f"Not enough free disk space to download Ollama (needs about {needed / 1e9:.1f} GB).")

    task.message = f"Downloading Ollama {release['version'] if release else ''}…".replace("  ", " ")
    await _download(url, dest, task, owner, (release or {}).get("size_bytes"))

    task.stage, task.message = "verify", "Checking the installer's digital signature…"
    owner.publish(task, force=True)
    ok, detail = await asyncio.to_thread(verify_signature, dest)
    if not ok:
        dest.unlink(missing_ok=True)
        raise SetupError(
            f"The download isn't signed by Ollama Inc. ({detail}), so it was deleted without running. "
            "Please install Ollama from ollama.com instead."
        )

    task.stage, task.message = "install", "Installing Ollama. This takes about a minute…"
    owner.publish(task, force=True)
    code = await asyncio.to_thread(_run_installer, dest)
    dest.unlink(missing_ok=True)
    if code != 0:
        raise SetupError(f"The Ollama installer stopped with code {code}. Try installing it from ollama.com.")

    task.stage, task.message = "start", "Starting Ollama…"
    owner.publish(task, force=True)
    if not await wait_until_running(20):
        exe = find_install()
        if exe is None:
            raise SetupError("Ollama was installed but can't be found yet. Restart your PC, then open JobQuest again.")
        _launch(exe)
        if not await wait_until_running(45):
            raise SetupError("Ollama was installed but didn't start. Open it from the Start menu, then check again.")
    task.message = f"Ollama {await server_version()} is installed and running."


async def _download(url: str, dest: Path, task: Task, owner: OllamaTasks, expected: int | None) -> None:
    headers = {"User-Agent": config.USER_AGENT}
    timeout = httpx.Timeout(60, connect=15)
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout, headers=headers) as client:
        async with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                raise SetupError(f"Couldn't download Ollama (HTTP {resp.status_code}). Check your connection.")
            task.total_bytes = int(resp.headers.get("content-length") or expected or 0)
            started = time.monotonic()
            with open(dest, "wb") as fh:
                async for chunk in resp.aiter_bytes(1 << 20):
                    fh.write(chunk)
                    task.done_bytes += len(chunk)
                    task.rate_bps = task.done_bytes / max(0.001, time.monotonic() - started)
                    owner.publish(task)
    if task.total_bytes and task.done_bytes < task.total_bytes:
        raise SetupError("The download was cut short. Check your connection and try again.")


def verify_signature(path: Path) -> tuple[bool, str]:
    """Authenticode check via PowerShell: valid signature from Ollama Inc. or no deal."""
    if sys.platform != "win32":
        return False, "signature checks need Windows"
    script = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:JOBQUEST_VERIFY_PATH; "
        "@{status = $s.Status.ToString(); subject = [string]$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=90, creationflags=NO_WINDOW,
            env={**os.environ, "JOBQUEST_VERIFY_PATH": str(path)},  # passed out-of-band: no quoting games
        )  # fmt: skip
        data = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False, "couldn't read the signature"
    status, subject = data.get("status"), data.get("subject") or ""
    if status == "Valid" and (subject == SIGNER or subject.startswith(SIGNER + ",")):
        return True, subject
    return False, f"signature {status or 'missing'}, signer {subject or 'unknown'}"


def _run_installer(path: Path) -> int:
    try:
        return subprocess.run([str(path), *INSTALL_FLAGS], timeout=900, creationflags=NO_WINDOW).returncode
    except subprocess.TimeoutExpired:
        return -1


# ---------- model downloads ----------


async def _pull_all(task: Task, owner: OllamaTasks, items: list[tuple[str, str | None]]) -> None:
    for index, (model, use_for) in enumerate(items, start=1):
        task.item, task.model, task.use_for = index, model, use_for
        task.done_bytes = task.total_bytes = 0
        task.rate_bps = 0.0
        await _pull(task, owner)
    task.message = "All downloads finished."


async def _pull(task: Task, owner: OllamaTasks) -> None:
    assert task.model
    layers: dict[str, tuple[int, int]] = {}
    started, first_done = time.monotonic(), None
    async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
        async with client.stream("POST", f"{_base_url()}/api/pull", json={"model": task.model, "stream": True}) as resp:
            if resp.status_code >= 400:
                raise _pull_error((await resp.aread()).decode(errors="replace"), task.model)
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("error"):
                    raise _pull_error(str(data["error"]), task.model)
                status = str(data.get("status", ""))
                if data.get("total"):
                    layers[str(data.get("digest") or status)] = (int(data.get("completed") or 0), int(data["total"]))
                    task.done_bytes = sum(done for done, _ in layers.values())
                    task.total_bytes = sum(total for _, total in layers.values())
                    first_done = task.done_bytes if first_done is None else first_done  # resumed downloads
                    task.rate_bps = (task.done_bytes - first_done) / max(0.001, time.monotonic() - started)
                    task.message = f"Downloading {task.model}…"
                elif status == "success":
                    task.message = f"{task.model} is downloaded."
                else:
                    task.message = _friendly_status(status, task.model)
                owner.publish(task)
    if task.use_for == "main":
        settings.update({"llm_provider": "ollama", "ollama_model": task.model})
    elif task.use_for == "background":
        settings.update({"ollama_background_model": task.model})


def _friendly_status(status: str, model: str) -> str:
    if status.startswith("pulling manifest"):
        return f"Looking up {model}…"
    if status.startswith("verifying"):
        return "Verifying the download…"
    if status.startswith(("writing", "removing")):
        return "Finishing up…"
    return status[:1].upper() + status[1:] if status else f"Downloading {model}…"


def _pull_error(message: str, model: str) -> SetupError:
    text = message
    try:
        text = json.loads(message).get("error", message)
    except (ValueError, AttributeError):
        pass
    low = text.lower()
    if "newer version" in low or ("requires" in low and "version" in low):
        return SetupError(f"{model} needs a newer version of Ollama. Update Ollama, then try again.", hint="update_ollama")
    if "file does not exist" in low or "not found" in low:
        return SetupError(f"Ollama's library doesn't have {model}.")
    if "no space" in low or "disk" in low:
        return SetupError("Not enough disk space for this model. Free some space or pick a smaller one.")
    return SetupError(f"The download failed: {text}")
