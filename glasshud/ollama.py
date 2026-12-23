"""
Thin wrapper around the `ollama` CLI. Glass HUD doesn't reimplement an
inference engine — it decides *which* model to run (tiers.py) and makes
sure it's actually present before trying, then gets out of the way.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Callable

InstallUrl = "https://ollama.com"


def _merged_env(overlay: dict[str, str] | None) -> dict[str, str] | None:
    """None means 'inherit the parent process's environment unchanged' —
    subprocess's own default. Only build a copy when there's actually an
    overlay to apply, so the normal (GPU-capable) path is untouched."""
    if not overlay:
        return None
    merged = dict(os.environ)
    merged.update(overlay)
    return merged


def is_installed() -> bool:
    return shutil.which("ollama") is not None


def list_models() -> list[str]:
    """Model tags already pulled locally. Returns an empty list (never
    raises) if ollama isn't installed or the call fails for any reason —
    callers that need to distinguish 'not installed' from 'installed but
    empty' should check is_installed() first."""
    if not is_installed():
        return []
    try:
        out = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=10)
    except Exception:
        return []
    if out.returncode != 0:
        return []
    tags = []
    for line in out.stdout.splitlines()[1:]:  # first line is the header row
        line = line.strip()
        if line:
            tags.append(line.split()[0])
    return tags


def ensure_model(
    model: str,
    on_output: Callable[[str], None] = print,
    env: dict[str, str] | None = None,
) -> bool:
    """True if `model` is ready to run afterwards — either it was already
    pulled, or we just pulled it successfully. Streams pull progress
    through on_output line by line rather than buffering it all, since a
    pull can take a long time and silence looks like a hang.

    `env`, when given, is merged over the current environment for the
    pull subprocess — e.g. {"CUDA_VISIBLE_DEVICES": ""} to keep a CPU-only
    tier from touching a GPU at all, rather than leaving it to Ollama's
    own hardware auto-detection."""
    if not is_installed():
        return False
    if model in list_models():
        return True

    on_output(f"Model '{model}' not found locally — pulling it now (this can take a while)...")
    try:
        proc = subprocess.Popen(
            ["ollama", "pull", model],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            env=_merged_env(env),
        )
        assert proc.stdout is not None
        with proc.stdout:
            for line in proc.stdout:
                on_output(line.rstrip())
        proc.wait()
        return proc.returncode == 0
    except Exception as e:
        on_output(f"Pull failed: {e}")
        return False


def run_query(model: str, question: str, env: dict[str, str] | None = None) -> int:
    """Streams the model's response directly to this process's own
    stdout/stderr (ollama does this itself) and returns ollama's exit
    code unchanged — callers propagate it as their own. See ensure_model
    for what `env` is for."""
    result = subprocess.run(["ollama", "run", model, question], env=_merged_env(env))
    return result.returncode
