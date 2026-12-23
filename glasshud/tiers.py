"""
Hardware -> model tier selection.

The table is a starting point, not gospel — exact tokens/sec and comfortable
context length vary by quantization scheme, exact GPU, and what else is
running on the machine. Treat these as conservative defaults; a contributor
with real hardware and real numbers should open a PR against this file, not
against a vibe.

Sizing rule of thumb used below (4-bit, Q4_K_M-class quantization):
    file_size_gb ~= params_in_billions * 0.6
We leave headroom above that for the KV cache / context window, which is why
the VRAM/RAM thresholds are higher than the raw file size.
"""

from __future__ import annotations

from dataclasses import dataclass

from .hardware import Hardware


@dataclass
class Tier:
    rank: int            # higher rank = more capable; used by the memory
                          # "parked question" reconsideration logic
    name: str
    model: str            # an Ollama model tag — swap freely, this is a default
    params_b: float
    min_vram_gb: float     # 0 = CPU-only tier, no GPU requirement
    min_ram_gb: float
    note: str

    @property
    def uses_gpu(self) -> bool:
        """False for the floor tier. This isn't just a hint — ollama.py
        uses it to actively force CPU-only execution (CUDA_VISIBLE_DEVICES)
        rather than letting Ollama auto-detect and try the GPU anyway,
        which is exactly what crashed on real hardware with an old/
        driver-mismatched card too small for this tier to want in the
        first place."""
        return self.min_vram_gb > 0


TIERS: list[Tier] = [
    Tier(
        rank=0,
        name="floor",
        model="llama3.2:3b",
        params_b=3,
        min_vram_gb=0,
        min_ram_gb=8,
        note="CPU-only. Works on the lowest spec this project targets "
             "(i5 / 16GB RAM / 2GB VRAM) — the 2GB card isn't worth "
             "offloading to at this size, so this runs on CPU.",
    ),
    Tier(
        rank=1,
        name="mid",
        model="llama3.1:8b",
        params_b=8,
        min_vram_gb=6,
        min_ram_gb=16,
        note="Fully GPU-resident on a 6GB+ card. This is where local models "
             "start feeling responsive in real-time chat.",
    ),
    Tier(
        rank=2,
        name="high",
        model="qwen2.5:14b",
        params_b=14,
        min_vram_gb=12,
        min_ram_gb=32,
        note="Noticeably sharper reasoning. Needs a real mid-range GPU "
             "(12GB+) to stay fully resident.",
    ),
    Tier(
        rank=3,
        name="ceiling",
        model="llama3.3:70b",
        params_b=70,
        min_vram_gb=24,
        min_ram_gb=64,
        note="Solid assistant-grade quality on a single high-end consumer "
             "GPU (24GB+, e.g. a 4090-class card). Still below frontier "
             "closed models — that was never the point of this tier.",
    ),
]


def select_tier(hw: Hardware) -> Tier:
    """Pick the highest tier this hardware can comfortably run.

    Deliberately conservative: we require BOTH the VRAM and RAM thresholds,
    and VRAM of None (undetected) is treated as 0 — i.e. CPU-only — rather
    than guessed. Better to undersell a machine than to recommend a model
    that swaps to disk and becomes unusable.
    """
    vram = hw.vram_gb or 0.0
    best = TIERS[0]
    for tier in TIERS:
        if hw.ram_gb >= tier.min_ram_gb and vram >= tier.min_vram_gb:
            if tier.rank > best.rank:
                best = tier
    return best


def tier_by_rank(rank: int) -> Tier | None:
    for tier in TIERS:
        if tier.rank == rank:
            return tier
    return None
