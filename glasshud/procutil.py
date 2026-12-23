"""
One shared fix for a Windows-only subprocess gotcha, used by both
ollama.py and memory.py: when the *parent* process has no console of
its own (exactly the situation once the desktop UI is launched via
`pythonw`, which is the whole point of pythonw), Windows creates a
brand new visible console window for any console-subsystem child
process (ollama.exe, git.exe, taskkill.exe) unless explicitly told not
to. Confirmed live: launching Glass HUD from its desktop shortcut and
asking it a question, or syncing memory, flashed two empty console
windows that had to be closed by hand.

subprocess.CREATE_NO_WINDOW suppresses that. It's a no-op when the
parent already has a console (the CLI case) — the child just reuses
the existing one either way — so this is safe to apply everywhere,
not just from the UI.
"""

from __future__ import annotations

import platform
import subprocess


def no_new_console_kwargs() -> dict:
    """Extra kwargs for subprocess.run/Popen that stop a console-less
    parent (pythonw) from popping a new console window for a child
    console app. Empty on every OS other than Windows, where there's
    nothing of the kind to suppress."""
    if platform.system() == "Windows":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}
