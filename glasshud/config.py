"""
The one small bit of persistent state Glass HUD itself keeps outside your
memory repo: which memory repo you're currently using by default, so you
don't have to pass --memory or set an env var on every single command.

Precedence (highest first): --memory flag > GLASSHUD_MEMORY_REPO env var >
this config file. Shared by the CLI and the desktop UI — one file, one
behavior, not two separate "where did I put my memory repo" mechanisms.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MEMORY_ENV_VAR = "GLASSHUD_MEMORY_REPO"
CONFIG_FILE = Path.home() / ".glasshud" / "config.json"


def load_default_memory_path() -> str | None:
    env_path = os.environ.get(MEMORY_ENV_VAR)
    if env_path:
        return env_path
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text()).get("memory_path")
        except Exception:
            pass
    return None


def save_default_memory_path(path: str) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps({"memory_path": path}))
