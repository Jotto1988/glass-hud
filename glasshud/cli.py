"""
Glass HUD CLI — the thin wiring layer. Everything here should stay thin;
the real logic lives in hardware.py, tiers.py and memory.py so it's
testable without a terminal in front of it.
"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, ollama
from .hardware import detect
from .memory import GitMemory
from .prompt import build_prompt
from .tiers import select_tier, tier_by_rank

MEMORY_ENV_VAR = "GLASSHUD_MEMORY_REPO"


def _memory_path(args) -> str | None:
    return getattr(args, "memory", None) or os.environ.get(MEMORY_ENV_VAR)


def cmd_status(args) -> int:
    hw = detect()
    tier = select_tier(hw)

    print(f"Glass HUD v{__version__}")
    print()
    print("Hardware detected:")
    for k, v in hw.as_dict().items():
        print(f"  {k:12s} {v}")
    print()
    print(f"Selected tier: {tier.name} (rank {tier.rank}) — {tier.model}")
    print(f"  {tier.note}")

    mem_path = _memory_path(args)
    if mem_path:
        mem = GitMemory(mem_path)
        pending = mem.pending_parked(tier.rank)
        if pending:
            print()
            print(f"{len(pending)} parked question(s) this tier can now revisit:")
            for pq in pending:
                print(f"  [{pq.id}] {pq.question}")
    else:
        print()
        print(f"(no memory repo configured — set --memory or ${MEMORY_ENV_VAR})")

    if not ollama.is_installed():
        print()
        print("Note: 'ollama' was not found on PATH. Hardware/tier detection")
        print("works regardless, but actually running the model needs it —")
        print("see README's Quickstart.")
    return 0


def cmd_init_memory(args) -> int:
    mem = GitMemory.init(args.path)
    print(f"Memory repo ready at {mem.path}")
    print("This is yours — add your own GitHub remote when you're ready:")
    print(f"  cd {mem.path} && git remote add origin <your-private-repo-url>")
    return 0


def cmd_remember(args) -> int:
    mem_path = _memory_path(args)
    if not mem_path:
        print(f"No memory repo configured. Pass --memory or set ${MEMORY_ENV_VAR}.",
              file=sys.stderr)
        return 1
    mem = GitMemory(mem_path)
    fact_id = mem.add_fact(args.text, tags=args.tag or [])
    mem.commit(f"glasshud: remember {fact_id}")
    print(f"Remembered [{fact_id}]: {args.text}")
    return 0


def cmd_parked(args) -> int:
    mem_path = _memory_path(args)
    if not mem_path:
        print(f"No memory repo configured. Pass --memory or set ${MEMORY_ENV_VAR}.",
              file=sys.stderr)
        return 1
    mem = GitMemory(mem_path)
    hw = detect()
    tier = select_tier(hw)
    pending = mem.pending_parked(tier.rank)
    if not pending:
        print("Nothing parked that this tier can now answer.")
        return 0
    for pq in pending:
        print(f"[{pq.id}] (needs rank {pq.required_rank}+) {pq.question}")
    return 0


def cmd_ask(args) -> int:
    hw = detect()
    tier = select_tier(hw)

    if not ollama.is_installed():
        print(
            f"Ollama isn't installed — install it from {ollama.InstallUrl}, "
            f"then run this again. Your detected tier ({tier.name}) would "
            f"use '{tier.model}'.",
            file=sys.stderr,
        )
        return 1

    # Enforce our own tier decision rather than leaving it to Ollama's GPU
    # auto-detection: a tier we picked as CPU-only should actually run
    # CPU-only, not get offered to whatever GPU happens to be installed
    # (including one too old/driver-mismatched to handle it).
    #
    # OLLAMA_LLM_LIBRARY=cpu is the variable that actually does this —
    # it skips loading the CUDA backend at all. CUDA_VISIBLE_DEVICES=""
    # was tried first and confirmed live (same GTX 750) not to be
    # enough on its own: the crash happens while Ollama loads/probes the
    # CUDA backend, before device visibility is even consulted. It's
    # kept alongside as a second line of defense, in case a future
    # Ollama version's CPU-library path still touches CUDA for
    # unrelated reasons (model conversion, say).
    gpu_env = None if tier.uses_gpu else {
        "OLLAMA_LLM_LIBRARY": "cpu",
        "CUDA_VISIBLE_DEVICES": "",
    }

    # A standing Ollama server (the normal case on Windows — tray app or
    # service) won't pick up an env change made on our own subprocess
    # after the fact, so for a CPU-only tier we restart it under the
    # override before touching it at all.
    ollama.ensure_server_env(gpu_env)

    if not ollama.ensure_model(tier.model, env=gpu_env):
        print(f"Could not get model '{tier.model}' ready — see output above.",
              file=sys.stderr)
        return 1

    prompt = build_prompt(tier, args.question)
    return ollama.run_query(tier.model, prompt, env=gpu_env)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="glasshud", description="Glass HUD — local AI shell concept")
    p.add_argument("--memory", help=f"path to your memory repo (or set ${MEMORY_ENV_VAR})")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status", help="detect hardware, show selected tier and pending parked questions")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("init-memory", help="create a new memory repo at PATH")
    s.add_argument("path")
    s.set_defaults(func=cmd_init_memory)

    s = sub.add_parser("remember", help="store a fact in your memory repo")
    s.add_argument("text")
    s.add_argument("--tag", action="append", help="add a tag (repeatable)")
    s.set_defaults(func=cmd_remember)

    s = sub.add_parser("parked", help="list parked questions this tier can now answer")
    s.set_defaults(func=cmd_parked)

    s = sub.add_parser("ask", help="ask the currently-selected model a question (requires ollama)")
    s.add_argument("question")
    s.set_defaults(func=cmd_ask)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
