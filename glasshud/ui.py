"""
Desktop UI for Glass HUD — a window around the same logic the CLI uses
(see assistant.py), via pywebview. pywebview is the one extra dependency
this needs: on Windows it rides the Edge WebView2 runtime that already
ships with Windows 10/11, so there's no bundled Chromium, no Electron,
nothing multi-hundred-MB — in keeping with the project's whole point.

`webview` is imported lazily, inside main(), not at module load time, so
`Api` (the actual logic, and what the test suite exercises) can be
imported and tested without pywebview installed.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import __version__, assistant, ollama
from .hardware import detect
from .memory import GitMemory
from .tiers import select_tier

MEMORY_ENV_VAR = "GLASSHUD_MEMORY_REPO"
DEFAULT_MEMORY_PATH = Path.home() / ".glasshud" / "memory"
_CONFIG_FILE = Path.home() / ".glasshud" / "ui.json"


def _load_configured_memory_path() -> str | None:
    import json
    if _CONFIG_FILE.exists():
        try:
            return json.loads(_CONFIG_FILE.read_text()).get("memory_path")
        except Exception:
            return None
    return os.environ.get(MEMORY_ENV_VAR)


def _save_configured_memory_path(path: str) -> None:
    import json
    _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps({"memory_path": path}))


class Api:
    """Every method here is callable from the page as
    window.pywebview.api.<name>(...) and returns something JSON-able —
    pywebview handles the marshaling. Keep this thin: real logic belongs
    in assistant.py / memory.py / tiers.py, not here."""

    def __init__(self):
        self._memory_path = _load_configured_memory_path()

    def _memory(self) -> GitMemory | None:
        if not self._memory_path:
            return None
        return GitMemory(self._memory_path)

    def status(self) -> dict:
        hw = detect()
        tier = select_tier(hw)
        mem = self._memory()

        memory_info = {"configured": mem is not None}
        if mem is not None:
            memory_info["fact_count"] = len(mem.all_facts())
            memory_info["has_remote"] = mem.has_remote()

        pending = mem.pending_parked(tier.rank) if mem is not None else []

        return {
            "version": __version__,
            "hw": hw.as_dict(),
            "tier": {"name": tier.name, "model": tier.model, "rank": tier.rank},
            "memory": memory_info,
            "parked": [
                {"id": pq.id, "question": pq.question, "required_rank": pq.required_rank}
                for pq in pending
            ],
            "ollama_installed": ollama.is_installed(),
        }

    def ask(self, question: str) -> dict:
        # A question and its answer aren't themselves a durable fact —
        # only remember() files something in memory, and only when the
        # person (or a future "save this" affordance) explicitly asks.
        result = assistant.ask(question)
        if result.error:
            return {"answer": None, "error": result.error}
        return {"answer": result.answer, "error": None}

    def remember(self, text: str, tags: list[str] | None = None) -> dict:
        mem = self._memory()
        if mem is None:
            return {"error": "No memory repo set up yet — click 'Set up memory repo' first."}
        fact_id = mem.add_fact(text, tags=tags or [])
        mem.commit(f"glasshud: remember {fact_id}")
        return {"error": None, "id": fact_id}

    def setup_memory(self, path: str, remote_url: str | None) -> dict:
        try:
            resolved = str(Path(path).expanduser())
            mem = GitMemory.init(resolved)
            if remote_url:
                mem.set_remote(remote_url)
            self._memory_path = resolved
            _save_configured_memory_path(resolved)
            return {"error": None}
        except Exception as e:
            return {"error": f"Couldn't set up memory repo: {e}"}

    def sync_memory(self) -> dict:
        mem = self._memory()
        if mem is None:
            return {"error": "No memory repo set up yet."}
        ok, reason = mem.sync("glasshud: sync from desktop UI")
        if not ok:
            return {"error": f"Sync failed: {reason}"}
        return {"error": None}


def main() -> int:
    import webview  # lazy: only needed when actually launching the UI

    api = Api()
    html_path = Path(__file__).parent / "webui" / "index.html"
    webview.create_window(
        "Glass HUD", str(html_path), js_api=api,
        width=980, height=680, min_size=(640, 440),
        background_color="#05070b",
    )
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
