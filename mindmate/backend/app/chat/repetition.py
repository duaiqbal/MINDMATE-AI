"""Detect a draft reply that repeats earlier assistant turns or questions.

Pure functions; threshold comes from ``config/dialogue_rules.yaml``
(``repetition_overlap_threshold``). Never logs message text.

Metrics:
* ``trigram_overlap``: *containment* of the draft's normalized word 3-grams
  in one earlier turn (|draft ∩ turn| / |draft|), maximised over turns.
  Containment (not Jaccard) so a long draft that re-says a short earlier
  turn still scores high. Drafts under 3 words score 0.0.
* ``repeats_question``: a question sentence in the draft equals, or has word
  Jaccard >= threshold with, an already-asked question.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from app.chat.dialogue import DEFAULT_RULES_PATH, DialogueState, _load_yaml, is_question
from app.language.normalizer import normalize

_DEFAULT_THRESHOLD = 0.6
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def overlap_threshold(rules_path: Path | None = None) -> float:
    rules = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    try:
        return float(rules.get("repetition_overlap_threshold", _DEFAULT_THRESHOLD))
    except (TypeError, ValueError):
        return _DEFAULT_THRESHOLD


def _trigrams(text: str) -> set[tuple[str, str, str]]:
    w = normalize(text).split()
    return {(w[i], w[i + 1], w[i + 2]) for i in range(len(w) - 2)}


def trigram_overlap(draft: str, previous_turns: Sequence[str]) -> float:
    """Max containment of the draft's word 3-grams in any one previous turn."""
    grams = _trigrams(draft)
    if not grams:
        return 0.0
    best = 0.0
    for turn in previous_turns:
        best = max(best, len(grams & _trigrams(turn)) / len(grams))
    return best


def _jaccard(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def repeats_question(
    draft: str,
    asked_questions: Sequence[str],
    language: str = "en",
    *,
    rules_path: Path | None = None,
) -> bool:
    """True if a question in the draft matches an already-asked question."""
    threshold = overlap_threshold(rules_path)
    asked = [normalize(q) for q in asked_questions if q]
    if not asked:
        return False
    for sentence in _SENTENCE_SPLIT.split(draft):
        if not is_question(sentence, language, rules_path=rules_path):
            continue
        norm = normalize(sentence)
        if norm and any(norm == q or _jaccard(norm, q) >= threshold for q in asked):
            return True
    return False


def is_repetitive(
    draft: str,
    state: DialogueState,
    previous_assistant_texts: Sequence[str],
    language: str = "en",
    *,
    rules_path: Path | None = None,
) -> bool:
    """Draft repeats an earlier assistant turn or an already-asked question."""
    if trigram_overlap(draft, previous_assistant_texts) >= overlap_threshold(rules_path):
        return True
    return repeats_question(
        draft, state.assistant_questions, language, rules_path=rules_path
    )
