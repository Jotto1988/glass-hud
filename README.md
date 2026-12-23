# Glass HUD

**Local AI shell concept.** A local AI assistant that detects your hardware,
runs the biggest open model your machine can actually handle, and keeps its
memory in a plain git repo *you* own — so when you upgrade your hardware (or
just sit down at a different machine) and point it at the same memory repo,
it picks up exactly where it left off, now running on a bigger brain.

It is not trying to out-reason Claude or GPT. It's trying to be the opposite
of a bloated AI app: small, inspectable, and free to run, that gets quietly
more capable as your hardware does.

## The idea in one paragraph

Most "run an LLM locally" tools make you pick a model size yourself and
forget about it. Glass HUD detects what your machine can actually run (CPU,
RAM, VRAM), selects the best-fitting open model tier automatically, and
treats your long-term memory as a portable, git-tracked asset that's
completely decoupled from any specific machine or model size. If a question
is too hard for your current tier, it doesn't bluff — it **parks** the
question in your memory repo. Next time you run Glass HUD on a machine with
a bigger tier (or after a GPU upgrade), it automatically revisits everything
it couldn't fully answer before.

## Architecture

```
glasshud/
  hardware.py   detects CPU, RAM, GPU/VRAM — honestly; undetected VRAM
                 is treated as "none", never guessed
  tiers.py      the hardware -> model tier table, and the selection logic
  memory.py     the git-backed memory schema, plus push/pull/sync to a
                 remote (see below)
  assistant.py  the one place that turns a question into an answer —
                 hardware -> tier -> force CPU-only if the tier calls for
                 it -> ask Ollama. Both the CLI and the desktop UI call
                 this; neither duplicates it.
  ollama.py     thin wrapper around the `ollama` CLI/server. Also where
                 the CPU-forcing lives (env_for_tier, ensure_server_env)
                 — see the comments there if you're touching it, it took
                 three rounds of real-hardware bugs to get right
  cli.py        thin wiring: `glasshud status | init-memory | remember |
                 parked | ask | sync | install-shortcut`
  ui.py         the desktop window (pywebview) — same assistant.py/
                 memory.py underneath, just a glass-morphic chat window
                 instead of a terminal
  webui/        the UI's one HTML/CSS/JS file
  shortcut.py   creates a Desktop .lnk on Windows, for someone who'd
                 rather double-click an icon than open a terminal
```

Model execution itself goes through [Ollama](https://ollama.com) — Glass HUD
doesn't reimplement an inference engine, it decides *which* model to run and
*what it remembers*, and lets Ollama do the actual running.

## Hardware tiers (v1, open to correction)

| Tier | Hardware | Model | Notes |
|---|---|---|---|
| `floor` | i5, 16GB RAM, 2GB VRAM | `llama3.2:3b` | CPU-only — the 2GB card isn't worth offloading to at this size |
| `mid` | 6GB+ VRAM | `llama3.1:8b` | Fully GPU-resident, real-time chat speed |
| `high` | i9, 32GB+ RAM, 12GB+ VRAM | `qwen2.5:14b` | Noticeably sharper reasoning |
| `ceiling` | 64GB+ RAM, 24GB+ VRAM | `llama3.3:70b` | Solid assistant quality — still below frontier closed models, that was never the goal |

These are starting estimates from quantization math, not benchmarked on a
wide range of real hardware yet. **If you've actually run one of these
tiers, open a PR against `tiers.py` with real numbers** — that's exactly the
kind of contribution this project needs most right now.

## Your memory repo (separate from this repo)

This repository is the *tool*. Your memory is a **separate, private git
repo you create yourself** — Glass HUD never bundles or touches anyone's
personal data. Create one with:

```bash
# create an empty PRIVATE repo on GitHub first (it holds your facts, not
# Glass HUD's code), then:
glasshud init-memory ~/my-glasshud-memory --remote git@github.com:you/my-memory.git
glasshud sync   # commit + pull + push, in one step
```

(Leave off `--remote` to start local-only — you can add one later with
`git remote add origin <url>` inside the memory repo, or from the desktop
UI's "Set up memory repo" button.)

This is the part that makes the whole pitch real: point the same memory
repo at Glass HUD on a second machine (or a freshly upgraded one) and
`glasshud sync` pulls every fact and parked question across — your tier
can change, your memory doesn't.

It creates a small, append-only schema:

```
memory/
  config.yaml     schema version, last tier seen
  facts.jsonl      append-only: durable facts, one per line
  parked.jsonl      append-only EVENT log: "parked" and "resolved" events
```

Both `.jsonl` files are **event logs, not tables** — nothing is ever
rewritten in place, which is what makes them meaningful to diff and safe to
track in git. A "resolved" parked question appends a new event; current
state is derived by folding the log, not by mutating a row.

Point any Glass HUD command at it with `--memory ~/my-glasshud-memory` or
`export GLASSHUD_MEMORY_REPO=~/my-glasshud-memory`.

## Quickstart (command line)

```bash
git clone https://github.com/Jotto1988/glass-hud.git
cd glass-hud
pip install -e .

glasshud status                       # detect hardware, show selected tier
glasshud init-memory ~/my-memory      # create your own memory repo, once
export GLASSHUD_MEMORY_REPO=~/my-memory
glasshud remember "I prefer concise answers" --tag preference
glasshud parked                       # anything your tier can now revisit?

# model execution needs Ollama (https://ollama.com):
ollama pull llama3.2:3b
glasshud ask "what tier am I running?"
```

## Desktop UI

For a window instead of a terminal — same logic underneath, nothing
duplicated:

```bash
pip install -e .[ui]     # the one extra dependency: pywebview
glasshud-ui               # opens the glass-morphic chat window
```

On Windows, if you'd rather have a Desktop icon than remember a command:

```bash
glasshud install-shortcut
```

This creates `Glass HUD.lnk` on your Desktop pointing at `pythonw -m
glasshud.ui` (no console window). Double-click it any time.

The window itself shows your detected hardware and tier, lets you ask
questions, and has a "Set up memory repo" button that does the same thing
as `glasshud init-memory --remote` above, plus a "Sync memory" button for
`glasshud sync` — so someone who'd rather never open a terminal still gets
the full memory story.

## Design philosophy — read this before opening a big PR

The entire value of this project is that it stays small enough for one
person to understand end to end. That's not a placeholder state before
"real" features get added — it's the point. The desktop UI (`ui.py`) is
about as far as "a window instead of a terminal" should go: it calls the
exact same `assistant.py`/`memory.py` the CLI does, has no logic of its
own beyond a thin JS bridge, and should stay that way — a second,
independent implementation of the tiering or memory logic living in the
UI layer would be exactly the kind of drift this section exists to head
off. Specifically, resist adding, at least until the core (hardware
detection accuracy + tiering) is genuinely solid across real machines:

- A plugin/extension system
- A dashboard, settings panel, or anything beyond "ask it things, see your
  tier, sync your memory" in the UI
- A vector database / embeddings search layer
- Cloud sync (other than the memory repo itself, which is *your* git
  remote, not a Glass HUD server), telemetry, or any server component
- Multi-user or team features
- Support for every possible inference backend (Ollama is enough for v1)

What **does** help right now:
- Real benchmarked numbers for the tier table, from actual hardware
- Better GPU/VRAM detection (AMD, Intel Arc, multi-GPU — currently NVIDIA
  and Apple Silicon only)
- Windows-native testing (developed primarily on Linux/WSL)
- Tests for edge cases in hardware detection you've actually hit

If in doubt, open an issue describing the problem before the PR — a small
tool stays small by having conversations before it grows, not after.

## Status

Hardware detection, tiering, `ask` (including forcing CPU-only correctly on
a tier that calls for it — confirmed live on a real GTX 750, which is what
flushed out three real bugs: Windows console encoding, a model with no
self-context, and Ollama's own background server ignoring a naive env
override), and memory read/write are all real, tested, and have been run
on actual low-end Windows hardware, not just in CI.

Memory's push/pull/sync is implemented and tested against real local git
repos, but not yet exercised against an actual GitHub remote on a second
machine — if you try the "upgrade hardware, point at the same memory repo"
story for real, open an issue with what happened.

The desktop UI is new and has only been checked in a headless browser
against a simulated backend, not yet in a real pywebview window on
Windows. If you try `glasshud-ui` for real, that's exactly the kind of
report this project needs.

Honest gaps: no GPU detection beyond NVIDIA/Apple Silicon, no streaming
of the model's answer token-by-token (CLI and UI both wait for the full
response), no multi-GPU pooling.

## License

MIT — see [LICENSE](LICENSE). Grab a copy, fork it, use it.
