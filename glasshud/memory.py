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
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1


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
        )

    def commit(self, message: str) -> bool:
        """Stage and commit everything under the memory repo. Returns False
        if there was nothing to commit (not an error)."""
        self._git("add", "-A")
        result = self._git("commit", "-m", message)
        return result.returncode == 0
