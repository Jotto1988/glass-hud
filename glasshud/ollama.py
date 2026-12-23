"""
Thin wrapper around the `ollama` CLI. Glass HUD doesn't reimplement an
inference engine — it decides *which* model to run (tiers.py) and makes
sure it's actually present before trying, then gets out of the way.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from typing import Callable

from .procutil import no_new_console_kwargs

InstallUrl = "https://ollama.com"

_BASE_URL = "http://127.0.0.1:11434"

# The env overlay this process last confirmed the server is actually
# running under (see ensure_server_env) — None means "not yet confirmed
# anything this run". Deliberately process-local, not persisted: a
# fresh process has no way to know what a server it didn't start was
# launched with, so it's right to recheck once per process, just not
# once per question.
_confirmed_env: dict[str, str] | None = None


def _merged_env(overlay: dict[str, str] | None) -> dict[str, str] | None:
    """None means 'inherit the parent process's environment unchanged' —
    subprocess's own default. Only build a copy when there's actually an
    overlay to apply, so the normal (GPU-capable) path is untouched."""
    if not overlay:
        return None
    merged = dict(os.environ)
    merged.update(overlay)
    return merged


def _server_responding() -> bool:
    """A real HTTP round-trip, not just a TCP connect — a bare socket
    accept can succeed before the server has finished initializing
    (e.g. loading its model index), which made ensure_model wrongly
    decide a model wasn't present yet right after a restart. Ollama
    answers GET / with 200 and a short banner once it's actually up."""
    try:
        with urllib.request.urlopen(_BASE_URL + "/", timeout=0.5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False


def _stop_running_server() -> None:
    """Best-effort kill of any Ollama server already listening. Used only
    right before we need to start one of our own under a specific env —
    we can't tell what environment an already-running server inherited,
    and restarting is the only way to be sure it actually picks up ours."""
    if platform.system() == "Windows":
        subprocess.run(["taskkill", "/IM", "ollama.exe", "/F"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        **no_new_console_kwargs())
    else:
        subprocess.run(["pkill", "-f", "ollama serve"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        **no_new_console_kwargs())
    for _ in range(20):  # give the OS a moment to free the port
        if not _server_responding():
            return
        time.sleep(0.25)


def ensure_server_env(env: dict[str, str] | None) -> None:
    """Make sure the Ollama server that will actually handle our requests
    is running under `env` — not just our own CLI subprocess.

    This matters because Ollama almost always runs as a standing
    background server (a Windows tray app/service, a systemd unit, a
    launchd agent) that starts once and stays up. Once it's up, setting
    an env var on our own `ollama pull`/`ollama run` subprocess does
    nothing — the long-lived server process does the actual GPU work,
    and it already has whatever environment it was first launched with.
    That's exactly how a CPU-only tier's override can be silently
    ignored and still hit a GPU/driver crash (CUDA error: PTX compiled
    with unsupported toolchain, on an old card like a GTX 750).

    See cli.py's cmd_ask for what actually goes in `env`:
    OLLAMA_LLM_LIBRARY=cpu is the variable that matters (it skips
    loading the CUDA backend entirely) — CUDA_VISIBLE_DEVICES alone was
    tried first and confirmed live, on that same GTX 750, not to be
    enough: it only hides devices from a backend that's already been
    loaded, and the crash happens during that loading, not device
    selection.

    When env is None (a GPU-capable tier), this is a no-op: whatever is
    already running is left alone. When env is given, we can't verify
    what the current server was started with, so the only reliable fix
    is to stop it and start a fresh one under the env we actually need.

    That reliable fix is also an expensive one — a full server restart
    and model reload — so once *this process* has already restarted the
    server under a given env and confirmed it's still responding, it
    doesn't pay that cost again for the same env. Without this, a
    CPU-only tier (every query on this machine) restarted Ollama's
    server from scratch on every single question asked through the
    long-lived desktop UI, which is also what was behind the console
    flash the user kept seeing on "every operation" — confirmed live."""
    global _confirmed_env
    if env is None:
        return
    responding_now = _server_responding()
    if _confirmed_env == env and responding_now:
        return
    if responding_now:
        _stop_running_server()
    subprocess.Popen(
        ["ollama", "serve"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=_merged_env(env),
        start_new_session=(platform.system() != "Windows"),
        **no_new_console_kwargs(),
    )
    for _ in range(40):
        if _server_responding():
            _confirmed_env = env
            return
        time.sleep(0.25)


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
        out = subprocess.run(["ollama", "list"], capture_output=True, text=True, timeout=10,
                              **no_new_console_kwargs())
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
            **no_new_console_kwargs(),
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
    result = subprocess.run(["ollama", "run", model, question], env=_merged_env(env),
                             **no_new_console_kwargs())
    return result.returncode


def query_text(model: str, question: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Like run_query, but captures the answer as text instead of
    streaming it to this process's own stdout — for a caller (the
    desktop UI) that needs the text back rather than printed straight
    to a terminal."""
    result = subprocess.run(
        ["ollama", "run", model, question],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=_merged_env(env),
        **no_new_console_kwargs(),
    )
    text = result.stdout if result.returncode == 0 else (result.stderr or result.stdout)
    return result.returncode, text.strip()


def env_for_tier(tier) -> dict[str, str] | None:
    """The env overlay ensure_model/run_query/query_text and
    ensure_server_env need for a given tier: None for a GPU-capable tier
    (leave whatever's running alone), or the CPU-forcing overlay for one
    that isn't (see ensure_server_env's docstring for why both variables
    are here). Centralized so the CLI and the desktop UI can't drift —
    this exact logic took three rounds of live hardware testing to get
    right, and is not worth re-deriving in two places."""
    if tier.uses_gpu:
        return None
    return {"OLLAMA_LLM_LIBRARY": "cpu", "CUDA_VISIBLE_DEVICES": ""}
