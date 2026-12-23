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

Two things were tried here, confirmed live, in order:

1. subprocess.CREATE_NO_WINDOW — fixed the original "two console
   windows stay open" bug, but a very fast flash remained on every
   Ollama/git call. Likely cause: CREATE_NO_WINDOW still goes through
   the normal console-subsystem process creation path, which on
   Windows 11 (when Windows Terminal is the "Default Terminal
   Application", the out-of-the-box setting) gets intercepted by the
   terminal host before the flag is fully honored — a known rough edge
   in that feature, not something unique to this app.

2. CREATE_NO_WINDOW + an explicit hidden STARTUPINFO (STARTF_USESHOWWINDOW
   / SW_HIDE) — tried to close that gap, but confirmed live to corrupt
   every captured `ollama run` response into repeated ANSI escape codes
   (Ollama's thinking-spinner sequences, meant to stay invisible
   terminal control codes, leaking into the captured text instead).
   Backed out entirely.

Current approach: subprocess.DETACHED_PROCESS. Unlike CREATE_NO_WINDOW,
it tells Windows up front that this child gets no console association
at all, rather than creating one in the usual way and then hiding it —
which skips the Terminal-host negotiation step that was causing the
flash in the first place, without touching STARTUPINFO (so it doesn't
reintroduce the ANSI-corruption bug from attempt 2). It's a no-op when
the parent already has a console (the CLI case) — the child just
reuses the existing one either way."""

from __future__ import annotations

import platform
import subprocess


def no_new_console_kwargs() -> dict:
    """Extra kwargs for subprocess.run/Popen that stop a console-less
    parent (pythonw) from popping a new (or briefly-flashing) console
    window for a child console app. Empty on every OS other than
    Windows, where there's nothing of the kind to suppress."""
    if platform.system() != "Windows":
        return {}
    return {"creationflags": subprocess.DETACHED_PROCESS}
