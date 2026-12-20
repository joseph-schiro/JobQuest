"""Detect what this computer can run: graphics card(s) and video memory, RAM, CPU and free disk.

Windows is the primary target. Note: WMI's Win32_VideoController.AdapterRAM is a 32-bit field and
reports at most 4 GB, so a 12 GB card shows up as 4 GB there. The display-adapter registry keys
(qwMemorySize) and nvidia-smi report the real amount, so those are used instead.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

# A tray app has no console; without this every subprocess would flash a window.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GIB = 1024**3
_CACHE_SECONDS = 600
_cache: tuple[float, Hardware] | None = None

_VIRTUAL_ADAPTERS = ("basic display", "basic render", "remote", "virtual", "parsec", "idd", "citrix", "vmware", "hyper-v")


@dataclass
class GPU:
    name: str
    vendor: str  # nvidia | amd | intel | apple | other
    vram_gb: float  # dedicated video memory (on Apple Silicon: the share of unified memory the GPU can use)
    usable: bool  # Ollama can run models on it


@dataclass
class Hardware:
    os: str
    cpu: str
    cpu_threads: int
    ram_gb: float
    gpus: list[GPU]
    models_dir: str
    disk_free_gb: float | None

    @property
    def gpu(self) -> GPU | None:
        usable = [g for g in self.gpus if g.usable]
        return max(usable, key=lambda g: g.vram_gb) if usable else None

    def to_dict(self) -> dict:
        data = asdict(self)
        data["gpu"] = asdict(self.gpu) if self.gpu else None
        return data


def detect(refresh: bool = False) -> Hardware:
    global _cache
    if _cache and not refresh and time.monotonic() - _cache[0] < _CACHE_SECONDS:
        return _cache[1]
    models_dir = _models_dir()
    hw = Hardware(
        os=_os_name(),
        cpu=_cpu_name(),
        cpu_threads=os.cpu_count() or 1,
        ram_gb=round(_ram_bytes() / GIB, 1),
        gpus=_gpus(),
        models_dir=str(models_dir),
        disk_free_gb=_disk_free_gb(models_dir),
    )
    _cache = (time.monotonic(), hw)
    return hw


# ---------- OS / CPU / RAM ----------


def _os_name() -> str:
    if sys.platform == "win32":
        build = sys.getwindowsversion().build
        return f"Windows {'11' if build >= 22000 else '10'}"
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        return "Linux"


def _run(args: list[str], timeout: float = 5) -> str:
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
        return out.stdout if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _cpu_name() -> str:
    if sys.platform == "win32":
        import winreg

        try:
            key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                return " ".join(str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).split())
        except OSError:
            pass
    elif sys.platform == "darwin":
        if name := _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip():
            return name
    else:
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or "Unknown processor"


def _ram_bytes() -> int:
    if sys.platform == "win32":

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys)
        return 0
    if sys.platform == "darwin":
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        return int(out) if out.isdigit() else 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return 0


# ---------- GPUs ----------


def _vendor(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("nvidia", "geforce", "quadro", "rtx", "tesla")):
        return "nvidia"
    if any(k in n for k in ("amd", "radeon", "ati ")):
        return "amd"
    if "intel" in n:
        return "intel"
    return "other"


def _is_usable(vendor: str, name: str, vram_gb: float) -> bool:
    """Would Ollama actually run models on this card? Be conservative: a wrong 'yes' means a
    recommendation that crawls on the CPU."""
    if vram_gb < 3.5:  # integrated graphics or tiny cards
        return False
    if vendor == "nvidia":
        return True
    if vendor == "amd":  # discrete Radeon RX / Pro cards via ROCm; integrated Radeon Graphics excluded above
        return any(k in name.lower() for k in ("rx ", "rx7", "rx6", "rx9", "radeon pro", "instinct"))
    return False  # Intel Arc support in Ollama is still experimental


def _gpus() -> list[GPU]:
    if sys.platform == "darwin":
        if platform.machine() == "arm64":  # Apple Silicon: the GPU shares system memory
            ram_gb = _ram_bytes() / GIB
            return [GPU("Apple Silicon GPU (shared memory)", "apple", round(ram_gb * 0.65, 1), True)]
        return []

    gpus: dict[str, GPU] = {}
    if sys.platform == "win32":
        for name, vram in _windows_display_adapters():
            vendor = _vendor(name)
            gpus[name] = GPU(name, vendor, round(vram / GIB, 1), _is_usable(vendor, name, vram / GIB))

    # nvidia-smi is the most accurate source for NVIDIA cards (and the only one on Linux).
    for line in _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 2 and parts[1].replace(".", "").isdigit():
            name, vram_gb = parts[0], float(parts[1]) / 1024
            gpus[name] = GPU(name, "nvidia", round(vram_gb, 1), _is_usable("nvidia", name, vram_gb))

    if sys.platform.startswith("linux"):
        for card in Path("/sys/class/drm").glob("card?/device"):
            try:
                vram = int((card / "mem_info_vram_total").read_text())
            except (OSError, ValueError):
                continue
            name = f"AMD GPU ({card.parent.name})"
            gpus[name] = GPU(name, "amd", round(vram / GIB, 1), vram / GIB >= 3.5)
    return list(gpus.values())


def _windows_display_adapters() -> list[tuple[str, int]]:
    import winreg

    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    found = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
    except OSError:
        return found
    with root:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    name = str(winreg.QueryValueEx(key, "DriverDesc")[0])
                    vram = 0
                    for value_name in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                        try:
                            raw = winreg.QueryValueEx(key, value_name)[0]
                        except OSError:
                            continue
                        vram = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
                        if vram:
                            break
            except OSError:
                continue
            if not any(v in name.lower() for v in _VIRTUAL_ADAPTERS):
                found.append((name, vram))
    return found


# ---------- disk ----------


def _models_dir() -> Path:
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def _disk_free_gb(path: Path) -> float | None:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        return round(shutil.disk_usage(probe).free / GIB, 1)
    except OSError:
        return None
