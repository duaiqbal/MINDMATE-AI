"""Pure conversation-quality metrics (CI8), built on existing helpers.

Nothing here reimplements detection logic: mood-question and question-starter
rules come from ``app/chat/dialogue.py`` (``config/dialogue_rules.yaml``),
overlap comes from ``app/chat/repetition.py``, language from the existing
identifier. Message text is never logged or stored.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.chat.dialogue import DEFAULT_RULES_PATH, _load_yaml, _words, is_mood_question
from app.chat.repetition import trigram_overlap
from app.language.identifier import identify
from app.language.normalizer import normalize

__all__ = [
    "is_mood_question",
    "language_matches",
    "question_count",
    "repetition_overlap",
]

# Sentences end after . ! ? followed by whitespace, or at a newline.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def question_count(text: str, language: str = "en") -> int:
    """Number of questions in ``text``.

    Counts every "?" plus each sentence without a "?" that starts with a
    configured question starter word ("Why. How?" counts 2).
    """
    rules = _load_yaml(str(DEFAULT_RULES_PATH))
    starters = _words(rules, "question_starters", language)
    count = text.count("?")
    for sentence in _SENTENCE_SPLIT.split(text):
        if "?" in sentence:
            continue
        words = normalize(sentence).split()
        if words and words[0] in starters:
            count += 1
    return count


def repetition_overlap(draft: str, previous_turns: Sequence[str]) -> float:
    """Max word-3-gram containment of ``draft`` in one earlier turn (0.0 to 1.0)."""
    return trigram_overlap(draft, previous_turns)


def language_matches(reply: str, language: str) -> bool:
    """True if the identifier labels ``reply`` as ``language``.

    Heuristic: the identifier's accuracy has not been measured.
    """
    return identify(reply).language == language
