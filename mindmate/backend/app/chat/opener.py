"""Conversation opener: picks a seed question from ``config/opener_seeds.yaml``.

Seeds come only from the requested language (no fallback to another one).
Seeds that look like mood questions are dropped at load time.
``recent_topics`` is accepted and reserved for later phases; it does not
influence the choice yet. No LLM is called here.
Seed content is PENDING HUMAN REVIEW.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.chat.dialogue import _load_yaml, is_mood_question

DEFAULT_SEEDS_PATH = Path(__file__).resolve().parents[2] / "config" / "opener_seeds.yaml"


@dataclass(frozen=True)
class OpenerChoice:
    text: str | None
    version: str
    source: str  # "seed" | "none"


def load_seeds(language: str, seeds_path: Path | None = None) -> tuple[list[str], str]:
    """Return (non-mood seeds for exactly this language, file version)."""
    doc = _load_yaml(str(seeds_path or DEFAULT_SEEDS_PATH))
    version = str(doc.get("version", "unset")) if doc else "unset"
    table = doc.get("seeds") if doc else None
    raw = table.get(language) if isinstance(table, dict) else None
    seeds = [
        str(s)
        for s in (raw or [])
        if str(s).strip() and not is_mood_question(str(s), language)
    ]
    return seeds, version


def choose_opener(
    language: str,
    *,
    recent_topics: Sequence[str] = (),
    seed_index: int | None = None,
    rng: random.Random | None = None,
    seeds_path: Path | None = None,
) -> OpenerChoice:
    seeds, version = load_seeds(language, seeds_path)
    if not seeds:
        return OpenerChoice(None, version, "none")
    if seed_index is not None:
        text = seeds[seed_index % len(seeds)]
    else:
        text = (rng or random.Random()).choice(seeds)
    return OpenerChoice(text, version, "seed")
