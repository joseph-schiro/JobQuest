import sys
from pathlib import Path

import pytest

from jobquest import hardware
from jobquest.services import model_advisor as ma
from jobquest.services import ollama_setup

# Registry state as if every catalog tag exists (no network in tests).
REGISTRY = {m.tag: {"download_gb": m.download_gb, "digest": f"sha-{m.tag}"} for m in ma.CATALOG}


def machine(vram: float | None, ram: float = 32, vendor: str = "nvidia") -> hardware.Hardware:
    gpus = [hardware.GPU("Test GPU", vendor, vram, True)] if vram else []
    return hardware.Hardware("Windows 11", "Test CPU", 16, ram, gpus, "C:/models", 200)


@pytest.mark.parametrize(
    "vram,expected",
    [(12, "gemma4:12b"), (8, "qwen3.5:9b"), (6, "gemma4:e4b"), (24, "gemma4:31b")],
)
def test_recommends_best_model_that_fits_the_graphics_card(vram, expected):
    advice = ma.advise(machine(vram), [], {}, REGISTRY, {})
    assert advice["recommended"]["tag"] == expected
    assert advice["recommended"]["fit"] == "gpu"


def test_no_graphics_card_gets_a_small_model_and_an_honest_warning():
    advice = ma.advise(machine(None, ram=16), [], {}, REGISTRY, {})
    assert advice["recommended"]["memory_gb"] <= 4.5
    assert advice["recommended"]["fit"] == "cpu"
    assert advice["summary"]["level"] == "limited"


def test_lighter_options_are_actually_lighter_and_bigger_are_better():
    advice = ma.advise(machine(12), [], {}, REGISTRY, {})
    rec = advice["recommended"]
    assert advice["lighter"] and all(o["memory_gb"] < rec["memory_gb"] for o in advice["lighter"])
    assert advice["bigger"] and all(o["quality"] > rec["quality"] for o in advice["bigger"])
    assert all(o["background_load"] == "light" for o in advice["lighter"])


def test_models_that_vanish_from_the_library_are_hidden():
    registry = {**REGISTRY, "gemma4:12b": False}
    advice = ma.advise(machine(12), [], {}, registry, {})
    every = [advice["recommended"], *advice["lighter"], *advice["bigger"], *advice["more"]]
    assert "gemma4:12b" not in {o["tag"] for o in every}


def test_installed_models_match_catalog_entries_by_family_and_size():
    # Real data from the dev machine: an older gemma4:latest build (8.0B) is today's e4b (7.5B).
    installed = [
        {"name": "gemma4:latest", "size": 9_608_000_000, "digest": "old", "details": {"family": "gemma4", "parameter_size": "8.0B"}},
        {"name": "qwen3.6:latest", "size": 23_940_000_000, "digest": "old2", "details": {"family": "qwen35moe", "parameter_size": "36.0B"}},
    ]
    assert ma._match_installed(installed, REGISTRY) == {"gemma4:e4b": "gemma4:latest", "qwen3.6:35b": "qwen3.6:latest"}
    advice = ma.advise(machine(12), installed, {}, REGISTRY, {})
    e4b = next(o for o in advice["lighter"] if o["name"] == "Gemma 4 · E4B")
    assert e4b["installed"] and e4b["tag"] == "gemma4:latest" and e4b["memory_gb"] == 3.1
    assert advice["installed"] == []  # no duplicate "already on your PC" cards


def test_measured_memory_beats_estimates():
    installed = [{"name": "mystery:7b", "size": 4_000_000_000, "details": {"family": "x", "parameter_size": "7B"}}]
    advice = ma.advise(machine(12), installed, {"mystery:7b": {"total_gb": 5.2}}, REGISTRY, {})
    mystery = next(o for o in advice["installed"] if o["tag"] == "mystery:7b")
    assert mystery["memory_gb"] == 5.2 and mystery["memory_measured"]


def test_fit_assessment():
    budget = ma.Budget(gpu_gb=10.7, ram_gb=15.7)
    assert ma.assess(9, False, budget)["fit"] == "gpu"
    assert ma.assess(20, True, budget)["fit"] == "split" and ma.assess(20, True, budget)["speed"] == "medium"
    assert ma.assess(20, False, budget)["speed"] == "slow"
    assert ma.assess(40, True, budget)["fit"] == "too_big"


def test_pretty_names():
    assert ma.pretty_name("qwen3.6:latest") == "Qwen 3.6"
    assert ma.pretty_name("gemma4:12b") == "Gemma 4 · 12B"
    assert ma.pretty_name("gpt-oss:20b") == "gpt-oss · 20B"


@pytest.mark.parametrize("name", ["gemma4:12b", "qwen3.5:4b", "library/model:tag-1.0", "llama3.2"])
def test_valid_model_names(name):
    assert ollama_setup.MODEL_NAME_RE.fullmatch(name)


@pytest.mark.parametrize("name", ["../../etc", "gemma4:12b; rm -rf /", "Model With Spaces", "-flag", ""])
def test_rejects_unsafe_model_names(name):
    assert not ollama_setup.MODEL_NAME_RE.fullmatch(name)


def test_pull_errors_are_explained_in_plain_words():
    old = ollama_setup._pull_error('{"error":"pull model manifest: 412: requires a newer version of Ollama"}', "qwen3.8:27b")
    assert old.hint == "update_ollama" and "newer version" in str(old)
    assert "doesn't have" in str(ollama_setup._pull_error("pull model manifest: file does not exist", "x:1b"))
    assert "disk space" in str(ollama_setup._pull_error("write: no space left on device", "x:1b"))


@pytest.mark.skipif(sys.platform != "win32", reason="Authenticode is Windows-only")
def test_signature_check_only_trusts_ollama(tmp_path):
    unsigned = tmp_path / "OllamaSetup.exe"
    unsigned.write_bytes(b"MZ not really an installer")
    assert ollama_setup.verify_signature(unsigned)[0] is False
    # Validly signed, but by someone else: still refused.
    assert ollama_setup.verify_signature(Path(sys.base_prefix) / "python.exe")[0] is False
    real = ollama_setup.find_install()
    if real and real.with_name("ollama app.exe").exists():
        assert ollama_setup.verify_signature(real.with_name("ollama app.exe"))[0] is True


def test_hardware_detection_returns_sane_values():
    hw = hardware.detect(refresh=True)
    assert hw.ram_gb > 0 and hw.cpu_threads >= 1 and hw.os
    assert all(g.vram_gb >= 0 for g in hw.gpus)
