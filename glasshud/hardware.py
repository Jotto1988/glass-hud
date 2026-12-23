"""
Hardware detection for Glass HUD.

Keep this file boring on purpose. Its only job is to answer one question
honestly: "what can this machine actually run?" No telemetry, no phoning
home, no guessing dressed up as certainty — if we can't detect something
(most commonly VRAM on an unsupported GPU), we say so and fall back to the
conservative tier rather than pretend.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass


@dataclass
class Hardware:
    platform: str          # "linux", "darwin", "windows", "wsl"
    cpu_model: str
    cpu_cores: int
    ram_gb: float
    gpu_name: str | None
    vram_gb: float | None  # None = could not detect (treated as 0 for tiering)

    def as_dict(self) -> dict:
        return {
            "platform": self.platform,
            "cpu_model": self.cpu_model,
            "cpu_cores": self.cpu_cores,
            "ram_gb": round(self.ram_gb, 1),
            "gpu_name": self.gpu_name,
            "vram_gb": round(self.vram_gb, 1) if self.vram_gb is not None else None,
        }


def _detect_platform() -> str:
    system = platform.system().lower()
    if system == "linux" and "microsoft" in platform.uname().release.lower():
        return "wsl"
    return system  # "linux", "darwin", "windows"


def _cpu_model() -> str:
    system = platform.system().lower()
    try:
        if system == "linux":
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
        elif system == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True, text=True, timeout=3,
            )
            if out.returncode == 0:
                return out.stdout.strip()
        elif system == "windows":
            out = subprocess.run(
                ["wmic", "cpu", "get", "name"],
                capture_output=True, text=True, timeout=5,
            )
            lines = [l.strip() for l in out.stdout.splitlines() if l.strip()]
            if len(lines) >= 2:
                return lines[1]
    except Exception:
        pass
    return platform.processor() or "unknown CPU"


def _ram_gb() -> float:
    try:
        import psutil
        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        pass
    # Fallback without psutil, Linux only.
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(re.findall(r"\d+", line)[0])
                    return kb / (1024 ** 2)
    except Exception:
        pass
    return 0.0


def _nvidia_vram_gb() -> tuple[str | None, float | None]:
    """Try nvidia-smi first — covers the large majority of dedicated GPUs
    people will actually run local models on."""
    if not shutil.which("nvidia-smi"):
        return None, None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None, None
        # First GPU only for v1 — multi-GPU pooling is a real feature, not a v1 one.
        line = out.stdout.strip().splitlines()[0]
        name, mem_mb = [p.strip() for p in line.split(",")]
        return name, float(mem_mb) / 1024
    except Exception:
        return None, None


def _apple_silicon_vram_gb(ram_gb: float) -> tuple[str | None, float | None]:
    """Apple Silicon shares unified memory between CPU and GPU — there's no
    separate VRAM to query. We report the chip name and treat a generous
    slice of system RAM as usable "VRAM" for tiering purposes."""
    try:
        out = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True, text=True, timeout=3,
        )
        chip = out.stdout.strip()
        if "Apple" in chip:
            return chip, round(ram_gb * 0.6, 1)
    except Exception:
        pass
    return None, None


def detect() -> Hardware:
    plat = _detect_platform()
    ram = _ram_gb()
    gpu_name, vram = _nvidia_vram_gb()

    if gpu_name is None and plat == "darwin":
        gpu_name, vram = _apple_silicon_vram_gb(ram)

    return Hardware(
        platform=plat,
        cpu_model=_cpu_model(),
        cpu_cores=_cpu_count(),
        ram_gb=ram,
        gpu_name=gpu_name,
        vram_gb=vram,
    )


def _cpu_count() -> int:
    import os
    return os.cpu_count() or 1
