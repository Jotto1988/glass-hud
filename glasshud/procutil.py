"""
A Windows-only console-flash problem, used by both ollama.py and
memory.py. Confirmed live, in order, trying to fix it from the *child*
side (telling each ollama/git subprocess call not to make a window):

1. subprocess.CREATE_NO_WINDOW — fixed the original "two console
   windows stay open" bug, but a very fast flash remained on every
   Ollama/git call.
2. CREATE_NO_WINDOW + an explicit hidden STARTUPINFO — closed more of
   it but corrupted every captured `ollama run` response into repeated
   ANSI escape codes instead (Ollama's thinking-spinner sequences
   leaking into the captured text). Backed out entirely.
3. subprocess.DETACHED_PROCESS, then DETACHED_PROCESS | CREATE_NO_WINDOW
   — each a little better, neither fully gone.
4. Switching Windows's own "Default terminal application" setting to
   Windows Console Host (ruling out Windows 11's Terminal-interception
   theory) — the user did this live. Flash still there.

Four attempts at suppressing window creation on our side, all failing
the same way, points at the real cause being on Ollama's side: its
Windows build most likely calls AllocConsole() itself whenever it
doesn't inherit one already (so it has somewhere to print to), and
that call succeeds and briefly shows a window no matter what creation
flags we gave upstream of it — those flags only control whether OUR
child gets a console at the OS level, not what Ollama's own code does
once it's running and finds none.

The fix that actually works for this class of problem: stop trying to
deny children a console, and instead make sure one already exists —
hidden — before anything is ever spawned. AllocConsole() is a no-op
(and ollama's own call to it a no-op too) once a console already
exists for the process tree; a child that inherits an existing console
never needs to create its own. So the parent (the desktop UI, launched
via pythonw with no console of its own) allocates one for itself right
at startup, immediately hides it, and every subprocess call — ollama,
git, taskkill — just inherits that same hidden console like any
ordinary child process. No special creationflags needed anymore; a
plain, unflagged subprocess call reuses whatever console the parent
already has, which is exactly the point."""

from __future__ import annotations

import ctypes
import platform
import subprocess  # noqa: F401 (kept: call sites still import creation-flag constants from here if needed)

_console_ensured = False


def no_new_console_kwargs() -> dict:
    """Deliberately a no-op now (see module docstring) — kept so every
    existing call site doesn't need touching. The real fix is
    ensure_hidden_console(), called once from the UI's own startup."""
    return {}


def ensure_hidden_console() -> None:
    """Call once, as early as possible in a process that might have no
    console of its own (the desktop UI's main(), launched via pythonw)
    and before launching any subprocess. Safe to call from a process
    that already has a real, visible console (e.g. the CLI) — it does
    nothing in that case, so it will never hide a user's own terminal
    window. Idempotent and a no-op on any OS other than Windows."""
    global _console_ensured
    if _console_ensured or platform.system() != "Windows":
        return
    kernel32 = ctypes.windll.kernel32
    if not kernel32.GetConsoleWindow():
        kernel32.AllocConsole()
        hwnd = kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    _console_ensured = True
