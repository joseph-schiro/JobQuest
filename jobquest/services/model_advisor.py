"""Which Ollama model should this PC run for JobQuest?

A curated catalog, checked live against Ollama's registry (tags that vanish are hidden, download
sizes come from the real manifests), ranked against the machine's actual memory.

Memory figures are GPU memory in use at JobQuest's 12k-token context, not download size: a
download can include vision/audio parts and embedding tables that never sit in video memory
(gemma4 e4b downloads 6.6 GB but measured 3.1 GB in use). Installed models get measured for real
the first time JobQuest loads them; until then the numbers are estimates and shown with "≈".
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from dataclasses import dataclass

import httpx

from .. import config
from ..hardware import Hardware

REGISTRY = "https://registry.ollama.ai/v2/library"
_REGISTRY_TTL = 12 * 3600
_registry_cache: dict[str, tuple[float, dict | None | bool]] = {}


@dataclass(frozen=True)
class CatalogModel:
    tag: str
    name: str
    quality: float  # 1-10 for JobQuest's work: reading long postings, judging fit, writing letters
    memory_gb: float  # in use at 12k context
    download_gb: float  # fallback when the registry can't be reached
    moe: bool  # mixture-of-experts: few active parameters, so it stays usable when partly on the CPU
    blurb: str
    family: str = ""  # as Ollama reports it (details.family), e.g. "gemma4", "qwen35moe"
    params_b: float = 0  # parameter count Ollama reports, in billions


# Reviewed 2026-12-18 against ollama.com/library and registry manifests. Add newer families here
# as they ship; entries that disappear from the library are hidden automatically.
CATALOG: list[CatalogModel] = [
    CatalogModel("qwen3.6:35b", "Qwen 3.6 · 35B", 10, 23.5, 23.9, True,
                 "Top quality. Only 3B parameters are active at a time, so it stays usable even when it spills out of video memory.", "qwen35moe", 35.5),
    CatalogModel("qwen3.8:27b", "Qwen 3.8 · 27B", 9.5, 18.5, 18.0, False,
                 "The newest Qwen. Excellent reasoning and writing; wants a 24 GB graphics card.", "qwen35", 27.3),
    CatalogModel("gemma4:31b", "Gemma 4 · 31B", 9.5, 21.0, 20.4, False,
                 "Google's largest Gemma 4. Superb writing; needs a 24 GB graphics card.", "gemma4", 30.7),
    CatalogModel("gemma4:26b", "Gemma 4 · 26B", 9, 17.5, 18.7, True,
                 "Near-top quality with only 4B active parameters, so it runs at mid-range speed.", "gemma4", 25.2),
    CatalogModel("gpt-oss:20b", "gpt-oss · 20B", 8, 14.0, 13.8, True,
                 "OpenAI's open model. Strong reasoning, plainer writing.", "gpt-oss", 20.9),
    CatalogModel("gemma4:12b", "Gemma 4 · 12B", 8, 9.0, 8.0, False,
                 "A great all-rounder for 12–16 GB graphics cards: sharp judgment and natural writing.", "gemma4", 11.9),
    CatalogModel("qwen3.5:9b", "Qwen 3.5 · 9B", 7, 7.0, 6.6, False,
                 "Sharp and quick on 8 GB graphics cards.", "qwen35", 9.0),
    CatalogModel("gemma4:e4b", "Gemma 4 · E4B", 6, 3.1, 6.6, False,
                 "Built for low memory: about 3 GB in use. Good quality for its size.", "gemma4", 7.5),
    CatalogModel("qwen3.5:4b", "Qwen 3.5 · 4B", 5, 3.7, 3.3, False,
                 "Small and capable; fine on laptops without a strong graphics card.", "qwen35", 4.2),
    CatalogModel("gemma4:e2b", "Gemma 4 · E2B", 4, 2.2, 4.6, False,
                 "The lightest usable option. Good enough for background screening; letters will be basic.", "gemma4", 4.6),
]  # fmt: skip


# ---------- registry ----------


async def registry_info(tags: list[str]) -> dict[str, dict | None | bool]:
    """tag -> {"download_gb", "digest"} if it exists, False if the library no longer has it,
    None if we couldn't tell (offline)."""
    now = time.monotonic()
    result: dict[str, dict | None | bool] = {}
    missing = []
    for tag in tags:
        cached = _registry_cache.get(tag)
        if cached and now - cached[0] < _REGISTRY_TTL:
            result[tag] = cached[1]
        else:
            missing.append(tag)
    if missing:
        async with httpx.AsyncClient(timeout=8, headers={"User-Agent": config.USER_AGENT}) as client:
            fetched = await asyncio.gather(*(_manifest(client, tag) for tag in missing))
        for tag, info in zip(missing, fetched, strict=True):
            result[tag] = info
            if info is not None:  # don't cache "offline"
                _registry_cache[tag] = (now, info)
    return result


async def _manifest(client: httpx.AsyncClient, tag: str) -> dict | None | bool:
    name, _, version = tag.partition(":")
    try:
        resp = await client.get(
            f"{REGISTRY}/{name}/manifests/{version or 'latest'}",
            headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"},
        )
    except httpx.HTTPError:
        return None
    if resp.status_code == 404:
        return False
    if resp.status_code != 200:
        return None
    try:
        layers = resp.json().get("layers", [])
    except ValueError:
        return None
    return {
        "download_gb": round(sum(layer.get("size", 0) for layer in layers) / 1e9, 1),
        "digest": hashlib.sha256(resp.content).hexdigest(),
    }


# ---------- fitting models to hardware ----------


@dataclass
class Budget:
    gpu_gb: float  # memory a model can use on the graphics card
    ram_gb: float  # extra system RAM a partly-offloaded model may use without starving the PC
    apple: bool = False


def budget_for(hw: Hardware) -> Budget:
    gpu = hw.gpu
    if gpu and gpu.vendor == "apple":
        return Budget(gpu_gb=gpu.vram_gb, ram_gb=0, apple=True)
    if gpu:
        return Budget(gpu_gb=round(gpu.vram_gb * 0.9, 1), ram_gb=round(hw.ram_gb * 0.5, 1))
    return Budget(gpu_gb=0, ram_gb=round(hw.ram_gb * 0.5, 1))


def assess(memory_gb: float, moe: bool, budget: Budget) -> dict:
    """Where a model would run on this PC, and roughly how fast."""
    if budget.gpu_gb and memory_gb <= budget.gpu_gb:
        return {"fit": "gpu", "speed": "fast", "fit_label": "Runs fully on your graphics card"}
    if budget.gpu_gb and memory_gb <= budget.gpu_gb + budget.ram_gb:
        spill = memory_gb - budget.gpu_gb
        return {
            "fit": "split",
            "speed": "medium" if moe else "slow",
            "fit_label": f"Too big for your graphics card alone; about {spill:.0f} GB runs on the processor",
        }
    if not budget.gpu_gb and not budget.apple and memory_gb <= budget.ram_gb:
        return {
            "fit": "cpu",
            "speed": "medium" if (memory_gb <= 4.5 or moe) else "slow",
            "fit_label": "Runs on your processor (no supported graphics card found)",
        }
    return {"fit": "too_big", "speed": None, "fit_label": "Needs more memory than this PC has"}


def background_load(memory_gb: float) -> str:
    return "light" if memory_gb <= 4 else "moderate" if memory_gb <= 10 else "heavy"


def pretty_name(tag: str) -> str:
    """qwen3.6:latest -> "Qwen 3.6"; gemma4:12b -> "Gemma 4 · 12B"."""
    family, _, variant = tag.partition(":")
    family = family.split("/")[-1]
    m = re.match(r"([a-z\-]+?)(\d[\d.]*)$", family)
    if m and m.group(1) in ("qwen", "gemma", "llama", "phi", "mistral", "granite", "deepseek-r"):
        base = f"{m.group(1).title()} {m.group(2)}"
    else:
        base = family
    return base if variant in ("", "latest") else f"{base} · {variant.upper()}"


def _quality_from_params(parameter_size: str) -> float:
    try:
        billions = float(parameter_size.upper().rstrip("B"))
    except (AttributeError, ValueError):
        return 5
    for limit, score in ((1, 2), (3, 3), (5, 5), (9, 6), (15, 7), (25, 8), (40, 9)):
        if billions <= limit:
            return score
    return 10


def advise(hw: Hardware, installed: list[dict], measured: dict, registry: dict, current: dict) -> dict:
    """Build the model picker: recommended, lighter, bigger, installed, everything else."""
    budget = budget_for(hw)
    installed_by_name = {m["name"]: m for m in installed}
    installed_digests = {m.get("digest", ""): m["name"] for m in installed}
    options: dict[str, dict] = {}
    equivalents = _match_installed(installed, registry)

    for model in CATALOG:
        info = registry.get(model.tag)
        if info is False and model.tag not in equivalents:
            continue  # gone from the library
        same_as = installed_digests.get(info["digest"]) if isinstance(info, dict) else None
        installed_name = model.tag if model.tag in installed_by_name else same_as or equivalents.get(model.tag)
        memory, exact = _memory(installed_name or model.tag, model.memory_gb, measured)
        options[model.tag] = {
            "tag": installed_name or model.tag,
            "name": model.name,
            "blurb": (f"On your PC as {installed_name}. " if installed_name and installed_name != model.tag else "") + model.blurb,
            "quality": model.quality,
            "memory_gb": memory,
            "memory_measured": exact,
            "download_gb": info["download_gb"] if isinstance(info, dict) else model.download_gb,
            "moe": model.moe,
            "installed": installed_name is not None,
            "catalog": True,
            **assess(memory, model.moe, budget),
            "background_load": background_load(memory),
        }

    shown = {o["tag"] for o in options.values()}
    for name, m in installed_by_name.items():
        if name in shown:
            continue
        details = m.get("details") or {}
        moe = "moe" in (details.get("family") or "").lower() or bool(re.search(r"-a\d+b", name))
        size_gb = m.get("size", 0) / 1e9
        memory, exact = _memory(name, round(size_gb * 1.05 + 0.6, 1), measured)
        options[name] = {
            "tag": name,
            "name": pretty_name(name),
            "blurb": f"Already on your PC ({details.get('parameter_size', '?')} parameters).",
            "quality": _quality_from_params(details.get("parameter_size", "")),
            "memory_gb": memory,
            "memory_measured": exact,
            "download_gb": round(size_gb, 1),
            "moe": moe,
            "installed": True,
            "catalog": False,
            **assess(memory, moe, budget),
            "background_load": background_load(memory),
        }

    runnable = [o for o in options.values() if o["fit"] != "too_big"]
    recommended = _pick_recommended(runnable, budget)
    rec_tag = recommended["tag"] if recommended else None
    light_cap = min(4.5, recommended["memory_gb"] * 0.75) if recommended else 4.5
    lighter = sorted(
        (o for o in runnable if o["tag"] != rec_tag and o["memory_gb"] <= light_cap and o["catalog"]),
        key=lambda o: (-o["quality"], o["memory_gb"]),
    )[:3]
    bigger = sorted(
        (o for o in runnable if recommended and o["quality"] > recommended["quality"] and o["catalog"]),
        key=lambda o: (o["speed"] != "medium", -o["quality"]),  # mixture-of-experts first: they stay usable
    )[:2]
    placed = {rec_tag} | {o["tag"] for o in lighter} | {o["tag"] for o in bigger}
    installed_extra = [o for o in options.values() if o["installed"] and o["tag"] not in placed]
    placed |= {o["tag"] for o in installed_extra}
    more = sorted((o for o in options.values() if o["tag"] not in placed), key=lambda o: -o["quality"])

    return {
        "hardware": hw.to_dict(),
        "budget": {"gpu_gb": budget.gpu_gb, "ram_gb": budget.ram_gb},
        "summary": _summary(hw, budget),
        "recommended": recommended,
        "lighter": lighter,
        "bigger": bigger,
        "installed": installed_extra,
        "more": more,
        "current": current,
    }


def _params(parameter_size: str | None) -> float:
    try:
        return float(str(parameter_size).upper().rstrip("B"))
    except ValueError:
        return 0


def _match_installed(installed: list[dict], registry: dict) -> dict[str, str]:
    """catalog tag -> installed model that is the same model under another tag or build.

    "gemma4:latest" pulled months ago has a different digest from today's gemma4:e4b, but the
    same family and size (8.0B vs 7.5B), and so the same memory needs. Matching on family and
    parameter count (within 15%) keeps the picker from offering a near-duplicate download and
    from guessing memory use off the file size.
    """
    exact = {m["name"] for m in installed}
    digests = {info["digest"] for info in registry.values() if isinstance(info, dict)}
    mapping: dict[str, str] = {}
    for m in installed:
        if m["name"] in {c.tag for c in CATALOG} or m.get("digest") in digests:
            continue  # already an exact catalog match
        details = m.get("details") or {}
        family, params = details.get("family"), _params(details.get("parameter_size"))
        if not family or not params:
            continue
        best: tuple[tuple[float, bool], str] | None = None
        for model in CATALOG:
            if model.family != family or model.tag in exact or model.tag in mapping or not model.params_b:
                continue
            gap = abs(model.params_b - params) / params
            score = (gap, model.tag.split(":")[0] != m["name"].split(":")[0])  # prefer the same name
            if gap <= 0.15 and (best is None or score < best[0]):
                best = (score, model.tag)
        if best:
            mapping[best[1]] = m["name"]
    return mapping


def _memory(name: str, estimate: float, measured: dict) -> tuple[float, bool]:
    m = measured.get(name)
    if isinstance(m, dict) and m.get("total_gb"):
        return round(float(m["total_gb"]), 1), True
    return round(estimate, 1), False


def _pick_recommended(runnable: list[dict], budget: Budget) -> dict | None:
    if not runnable:
        return None
    on_gpu = [o for o in runnable if o["fit"] == "gpu"]
    if on_gpu:
        return max(on_gpu, key=lambda o: (o["quality"], o["installed"], o["memory_gb"]))
    # No graphics card to speak of: something small enough to be pleasant on the processor.
    small = [o for o in runnable if o["memory_gb"] <= 4.5] or runnable
    return max(small, key=lambda o: (o["quality"], o["installed"], -o["memory_gb"]))


def _summary(hw: Hardware, budget: Budget) -> dict:
    gpu = hw.gpu
    if gpu and gpu.vendor == "apple":
        return {"level": "good", "text": f"Apple Silicon with {hw.ram_gb:.0f} GB of shared memory runs local AI well."}
    if gpu and budget.gpu_gb >= 10:
        return {"level": "great", "text": f"Great for local AI: models up to about {budget.gpu_gb:.0f} GB run fully on your {gpu.name}."}
    if gpu:
        return {"level": "good", "text": f"Good for small and mid-size models: up to about {budget.gpu_gb:.0f} GB fits on your {gpu.name}."}
    return {
        "level": "limited",
        "text": "No supported graphics card found, so local AI runs on your processor: it works, but slowly. "
        "Claude (an online AI) is much faster if you have an API key.",
    }
