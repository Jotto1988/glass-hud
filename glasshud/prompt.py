"""
Builds the short context primer sent alongside a user's question.

Deliberately minimal — this is NOT full memory/conversation injection
(that's a separate, bigger feature to design carefully, not bolt on
here). Without this, a fresh model has zero idea what "tier" or
"Glass HUD" even refers to when asked about itself, which is a real
usability bug, not a nice-to-have.
"""

from __future__ import annotations

from .tiers import Tier


def build_prompt(tier: Tier, question: str) -> str:
    primer = (
        "You are the local model currently running inside Glass HUD, a "
        "lightweight local AI shell that auto-selects a model tier based "
        f"on the user's hardware. You are running as the '{tier.name}' "
        f"tier ({tier.model}). Answer the user's question directly and "
        "concisely.\n\n"
    )
    return primer + "Question: " + question
