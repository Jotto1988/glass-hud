"""
The one place that knows how to turn a question into an answer. Both
the CLI's `ask` command and the desktop UI call this — not each other,
and not ollama.py directly — so the hardware/tier/CUDA-forcing logic
(which took three rounds of real hardware testing to get right; see
ollama.py's env_for_tier and ensure_server_env) exists in exactly one
place.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import ollama
from .hardware import Hardware, detect
from .prompt import build_prompt
from .tiers import Tier, select_tier


@dataclass
class AskResult:
    answer: str | None
    error: str | None
    tier: Tier
    hw: Hardware


def ask(question: str, on_pull_output: Callable[[str], None] | None = None) -> AskResult:
    hw = detect()
    tier = select_tier(hw)

    if not ollama.is_installed():
        return AskResult(
            None,
            f"Ollama isn't installed — install it from {ollama.InstallUrl}, "
            f"then try again. Your detected tier ({tier.name}) would use '{tier.model}'.",
            tier, hw,
        )

    env = ollama.env_for_tier(tier)
    ollama.ensure_server_env(env)

    if not ollama.ensure_model(tier.model, on_output=on_pull_output or (lambda _line: None), env=env):
        return AskResult(None, f"Could not get model '{tier.model}' ready.", tier, hw)

    prompt = build_prompt(tier, question)
    code, text = ollama.query_text(tier.model, prompt, env=env)
    if code != 0:
        return AskResult(None, text or "ollama exited with an error.", tier, hw)
    return AskResult(text, None, tier, hw)
