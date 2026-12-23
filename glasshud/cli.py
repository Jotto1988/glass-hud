"""
Glass HUD CLI — the thin wiring layer. Everything here should stay thin;
the real logic lives in hardware.py, tiers.py and memory.py so it's
testable without a terminal in front of it.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__, assistant, ollama
from .config import MEMORY_ENV_VAR, load_default_memory_path, save_default_memory_path
from .hardware import detect
from .memory import GitMemory, GitMemoryError
from .tiers import select_tier


def _memory_path(args) -> str | None:
    """--memory flag, then $GLASSHUD_MEMORY_REPO, then whatever memory
    repo was last configured (by `init-memory`, or by the desktop UI's
    'Set up memory repo') — so you don't have to pass --memory on every
    single command once you've set one up."""
    return getattr(args, "memory", None) or load_default_memory_path()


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
    try:
        mem = GitMemory.init(args.path)
    except GitMemoryError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Memory repo ready at {mem.path}")
    if args.remote:
        mem.set_remote(args.remote)
        print(f"Remote set to {args.remote} — run `glasshud sync` whenever you want to push.")
    else:
        print("This is yours — add your own GitHub remote when you're ready:")
        print(f"  cd {mem.path} && git remote add origin <your-private-repo-url>")

    save_default_memory_path(str(mem.path))
    print("(set as your default memory repo — later commands won't need --memory)")
    return 0


def cmd_sync(args) -> int:
    mem_path = _memory_path(args)
    if not mem_path:
        print(f"No memory repo configured. Pass --memory or set ${MEMORY_ENV_VAR}.",
              file=sys.stderr)
        return 1
    mem = GitMemory(mem_path)
    ok, reason = mem.sync("glasshud: sync")
    if not ok:
        print(f"Sync failed: {reason}", file=sys.stderr)
        return 1
    print("Memory synced.")
    return 0


def cmd_install_shortcut(args) -> int:
    from .shortcut import ShortcutError, create_windows_desktop_shortcut
    try:
        path = create_windows_desktop_shortcut()
    except ShortcutError as e:
        print(f"Couldn't create a desktop shortcut: {e}", file=sys.stderr)
        return 1
    print(f"Desktop shortcut created: {path}")
    print("Double-click it any time to open Glass HUD's window — no terminal needed.")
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
    # The actual hardware/tier/CUDA-forcing/query logic lives in
    # assistant.ask() — shared with the desktop UI so it exists in one
    # place. See assistant.py and ollama.py's env_for_tier.
    result = assistant.ask(args.question, on_pull_output=print)
    if result.error:
        print(f"Error: {result.error}", file=sys.stderr)
        return 1
    print(result.answer)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="glasshud", description="Glass HUD — local AI shell concept")
    p.add_argument("--memory", help=f"path to your memory repo (or set ${MEMORY_ENV_VAR})")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status", help="detect hardware, show selected tier and pending parked questions")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("init-memory", help="create a new memory repo at PATH")
    s.add_argument("path")
    s.add_argument("--remote", help="git URL of a private repo you've already created, to push to")
    s.set_defaults(func=cmd_init_memory)

    s = sub.add_parser("sync", help="commit, pull and push your memory repo in one step")
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("install-shortcut", help="create a Desktop shortcut that opens Glass HUD's window (Windows only)")
    s.set_defaults(func=cmd_install_shortcut)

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
