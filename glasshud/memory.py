"""
Git-backed memory for Glass HUD.

The core idea: a user's long-term memory is a plain git repo they own —
not a database living in this project, not a vendor's server. Glass HUD
reads and writes to it, but the repo is yours: diffable, forkable,
deletable, inspectable with `git log`. This is NOT the Glass HUD codebase
repo — it's a separate, private repo you create yourself and point the
tool at (see README: "Setting up your memory repo").

Schema (deliberately small — see README's "Resist the urge" section
before adding to it):

    memory/
      config.yaml     single JSON-ish doc: schema version, last tier seen
      facts.jsonl     append-only: one durable fact per line
      parked.jsonl     append-only EVENT log: "parked" and "resolved" events

Both .jsonl files are append-only event logs, not mutable tables — that's
what makes them safe to track in git and meaningful to diff. "Resolving" a
parked question appends a new event referencing the original id; it does
not rewrite history. Current state is derived by folding the events.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .procutil import no_new_console_kwargs

SCHEMA_VERSION = 1


class GitMemoryError(Exception):
    """Something about the underlying git repo stopped memory from doing
    what it was asked — surfaced with an actionable message rather than
    failing silently or dumping a raw git/traceback at the person."""


def _git_env() -> dict[str, str]:
    """Every git call that might touch SSH (push/pull/fetch over
    git@github.com, say) needs an environment where a first-ever
    connection to a host doesn't just hang or fail — there's no
    terminal attached to this subprocess for SSH to ask its usual
    "are you sure you want to continue connecting (yes/no)?" on, so
    without this, a brand-new machine's first sync fails outright with
    "Host key verification failed", through no fault of the user's
    actual SSH setup.

    `accept-new` is the conservative middle ground: it trusts a host's
    key the first time (same as answering "yes" once by hand), but — un-
    like disabling host key checking altogether — still fails loudly if
    a known host's key ever *changes*, which is the actual MITM-defense
    point of host key checking. A GIT_SSH_COMMAND the user already has
    set is left alone; this only fills the gap when there is none."""
    env = dict(os.environ)
    if "GIT_SSH_COMMAND" not in env:
        env["GIT_SSH_COMMAND"] = "ssh -o StrictHostKeyChecking=accept-new"
    return env


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> float:
    return time.time()


@dataclass
class ParkedQuestion:
    id: str
    ts: float
    question: str
    context: str
    required_rank: int
    status: str  # "parked" or "resolved"
    answer: str | None = None
    resolved_ts: float | None = None


class GitMemory:
    def __init__(self, repo_path: str | Path):
        self.path = Path(repo_path)
        self.mem_dir = self.path / "memory"

    # -- setup ---------------------------------------------------------

    @classmethod
    def init(cls, repo_path: str | Path) -> "GitMemory":
        """Create a new memory repo at repo_path (git init + schema files +
        first commit). Does nothing destructive if it already exists."""
        mem = cls(repo_path)
        mem.path.mkdir(parents=True, exist_ok=True)
        mem.mem_dir.mkdir(exist_ok=True)

        if not (mem.path / ".git").exists():
            mem._git("init", "-q")

        config_file = mem.mem_dir / "config.yaml"
        if not config_file.exists():
            config_file.write_text(
                f"schema_version: {SCHEMA_VERSION}\n"
                f"last_tier_seen: null\n"
            )

        for name in ("facts.jsonl", "parked.jsonl"):
            f = mem.mem_dir / name
            f.touch(exist_ok=True)

        gitignore = mem.path / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text("__pycache__/\n*.pyc\n.DS_Store\n")

        mem.commit("glasshud: initialize memory schema")
        if not mem._has_any_commit():
            # commit() failing is silent by design (it also covers the
            # routine "nothing changed" case) — but on a BRAND NEW repo,
            # ending up with zero commits at all means the commit itself
            # didn't happen, almost always because git doesn't have an
            # identity configured on this machine yet. Caught live: this
            # left a repo that looked fine (files present, remote set)
            # but silently had nothing to push — `sync` then failed much
            # later with a confusing "src refspec master does not match
            # any", far from the actual cause.
            raise GitMemoryError(
                "Could not create memory's first commit. This almost always "
                "means git doesn't have your name/email configured yet — run:\n"
                '  git config --global user.name "Your Name"\n'
                '  git config --global user.email "you@example.com"\n'
                "then run this again (it's safe to re-run)."
            )
        return mem

    # -- facts -----------------------------------------------------------

    def add_fact(self, text: str, tags: list[str] | None = None) -> str:
        fact_id = _new_id()
        self._append_jsonl("facts.jsonl", {
            "id": fact_id,
            "ts": _now(),
            "text": text,
            "tags": tags or [],
        })
        return fact_id

    def all_facts(self) -> list[dict]:
        return self._read_jsonl("facts.jsonl")

    # -- parked questions --------------------------------------------------

    def log_parked(self, question: str, required_rank: int, context: str = "") -> str:
        q_id = _new_id()
        self._append_jsonl("parked.jsonl", {
            "event": "parked",
            "id": q_id,
            "ts": _now(),
            "question": question,
            "context": context,
            "required_rank": required_rank,
        })
        return q_id

    def resolve_parked(self, question_id: str, answer: str) -> None:
        self._append_jsonl("parked.jsonl", {
            "event": "resolved",
            "id": question_id,
            "ts": _now(),
            "answer": answer,
        })

    def pending_parked(self, current_rank: int) -> list[ParkedQuestion]:
        """Parked questions not yet resolved, that the given tier rank can
        now actually handle. Call this on startup after tier detection —
        this is the 'collects its thoughts later' mechanic."""
        events = self._read_jsonl("parked.jsonl")
        by_id: dict[str, ParkedQuestion] = {}

        for ev in events:
            if ev.get("event") == "parked":
                by_id[ev["id"]] = ParkedQuestion(
                    id=ev["id"], ts=ev["ts"], question=ev["question"],
                    context=ev.get("context", ""),
                    required_rank=ev["required_rank"], status="parked",
                )
            elif ev.get("event") == "resolved" and ev["id"] in by_id:
                pq = by_id[ev["id"]]
                pq.status = "resolved"
                pq.answer = ev.get("answer")
                pq.resolved_ts = ev["ts"]

        return [
            pq for pq in by_id.values()
            if pq.status == "parked" and pq.required_rank <= current_rank
        ]

    # -- plumbing ----------------------------------------------------------

    def _read_jsonl(self, name: str) -> list[dict]:
        f = self.mem_dir / name
        if not f.exists():
            return []
        out = []
        for line in f.read_text().splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def _append_jsonl(self, name: str, obj: dict) -> None:
        f = self.mem_dir / name
        with f.open("a") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True, text=True,
            env=_git_env(),
            **no_new_console_kwargs(),
        )

    def commit(self, message: str) -> bool:
        """Stage and commit everything under the memory repo. Returns False
        if there was nothing to commit (not an error)."""
        self._git("add", "-A")
        result = self._git("commit", "-m", message)
        return result.returncode == 0

    def _has_any_commit(self) -> bool:
        return self._git("rev-parse", "--verify", "-q", "HEAD").returncode == 0

    # -- remote (this is what makes memory survive a machine upgrade) ------

    def has_remote(self, name: str = "origin") -> bool:
        return self._git("remote", "get-url", name).returncode == 0

    def set_remote(self, url: str, name: str = "origin") -> None:
        """Point this memory repo at a GitHub repo you own (create it as
        PRIVATE — this holds your facts, not Glass HUD's code). Safe to
        call again later to change the URL."""
        if self.has_remote(name):
            self._git("remote", "set-url", name, url)
        else:
            self._git("remote", "add", name, url)

    def push(self, name: str = "origin") -> tuple[bool, str]:
        """Push local commits to the remote. (True, '') on success;
        (False, reason) otherwise — including the honest 'no remote
        configured yet' case, which is routine, not a crash."""
        if not self.has_remote(name):
            return False, "no remote configured — see set_remote()"
        branch = self._current_branch()
        result = self._git("push", "-u", name, branch)
        if result.returncode == 0:
            return True, ""
        return False, (result.stderr or result.stdout).strip()

    def pull(self, name: str = "origin") -> tuple[bool, str]:
        """Pull and fast-forward from the remote — this is how memory
        catches up on a NEW machine, or after upgrading hardware, which
        is the entire point of keeping it in git rather than on disk."""
        if not self.has_remote(name):
            return False, "no remote configured — see set_remote()"
        branch = self._current_branch()
        result = self._git("pull", "--ff-only", name, branch)
        if result.returncode == 0:
            return True, ""
        return False, (result.stderr or result.stdout).strip()

    def sync(self, commit_message: str, name: str = "origin") -> tuple[bool, str]:
        """The one call a UI needs after a session: commit anything new,
        pull (fast-forward only — this is personal memory for one person,
        not a multi-writer system, so a real conflict means something
        unusual happened and deserves a human look rather than an
        automatic merge), then push. Stops at the first failure.

        Two pull failures are routine, not errors: no remote is
        configured yet, or the remote exists but is brand new (nothing
        has ever been pushed to it, so there's no branch yet to pull) —
        the push just below is what creates it."""
        self.commit(commit_message)
        ok, reason = self.pull(name)
        if not ok and "no remote configured" not in reason and "couldn't find remote ref" not in reason:
            return False, f"pull failed: {reason}"
        ok, reason = self.push(name)
        if not ok and "no remote configured" not in reason:
            return False, f"push failed: {reason}"
        return True, ""

    def _current_branch(self) -> str:
        result = self._git("branch", "--show-current")
        return result.stdout.strip() or "main"
