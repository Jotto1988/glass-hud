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

3. subprocess.DETACHED_PROCESS alone — confirmed live to be better (no
   corruption, fewer flashes) but not fully gone: "little blips here
   and there" still happen. Tried combining it with CREATE_NO_WINDOW
   (Microsoft's docs don't list these two as mutually exclusive — only
   CREATE_NEW_CONSOLE conflicts with each of them individually) in case
   the two together close more of the gap than either alone: DETACHED_
   PROCESS skips the console-creation negotiation, CREATE_NO_WINDOW is
   the belt-and-suspenders in case anything still tries to create one.
   Still doesn't touch STARTUPINFO, so it shouldn't reintroduce the
   ANSI-corruption bug from attempt 2.

If this still doesn't fully close it, the remaining cause is very
likely Windows 11's "Default Terminal Application" setting itself
(Windows Terminal, the out-of-the-box default) intercepting console
creation at the OS level — no combination of subprocess creation flags
from inside the child process can fully override that. The complete
fix at that point is a one-time Windows setting, not more code:
Settings → Privacy & security → For developers → Terminal → set it to
"Windows Console Host" instead of "Let Windows decide"."""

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
    return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW}
