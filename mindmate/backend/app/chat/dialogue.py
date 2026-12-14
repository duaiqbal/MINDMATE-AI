"""Deterministic dialogue state derived from recent turns.

Pure functions; the only I/O is a cached YAML load. Missing config gives a
safe default state (no topics, no mood-question detection).
Phrase lists live in ``config/dialogue_rules.yaml`` (PENDING HUMAN REVIEW).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from app.language.normalizer import normalize

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
DEFAULT_RULES_PATH = _CONFIG_DIR / "dialogue_rules.yaml"
DEFAULT_TOPICS_PATH = _CONFIG_DIR / "pattern_topics.yaml"

_DEFAULT_RECENT_WINDOW = 4
_DEFAULT_MAX_QUESTIONS = 5


@dataclass(frozen=True)
class DialogueState:
    turn_count: int = 0
    topic_counts: dict[str, int] = field(default_factory=dict)
    current_topic: str | None = None
    current_topic_turns: int = 0
    assistant_questions: tuple[str, ...] = ()
    last_assistant_asked_question: bool = False
    mood_question_asked_recently: bool = False
    rules_version: str = "unset"


@lru_cache(maxsize=8)
def _load_yaml(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _lang(language: str, table: dict) -> str:
    return language if language in table else "en"


def _words(rules: dict, key: str, language: str) -> list[str]:
    table = rules.get(key) or {}
    if not isinstance(table, dict):
        return []
    return [str(w).lower() for w in (table.get(_lang(language, table)) or [])]


def _has(text: str, marker: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", text) is not None


def is_question(text: str, language: str = "en", *, rules_path: Path | None = None) -> bool:
    """Raw text has "?" or starts with a configured question-starter word."""
    if "?" in text:
        return True
    rules = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    words = normalize(text).split()
    return bool(words) and words[0] in _words(rules, "question_starters", language)


def is_mood_question(
    text: str, language: str = "en", *, rules_path: Path | None = None
) -> bool:
    """A question whose normalized text contains a configured mood phrase."""
    if not is_question(text, language, rules_path=rules_path):
        return False
    rules = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    norm = normalize(text)
    return any(_has(norm, normalize(p)) for p in _words(rules, "mood_phrases", language))


def _topics_in(text: str, topics: dict, language: str) -> list[str]:
    """Topic names matched in text, in YAML order."""
    low = text.lower()
    out: list[str] = []
    for name, node in topics.items():
        markers = ((node or {}).get("markers") or {})
        lang = _lang(language, markers)
        if any(_has(low, str(m).lower()) for m in markers.get(lang) or []):
            out.append(name)
    return out


def build_state(
    turns: Sequence[tuple[str, str]],
    language: str = "en",
    *,
    rules_path: Path | None = None,
    topics_path: Path | None = None,
) -> DialogueState:
    """Build state from ``(role, text)`` pairs. Inputs are never mutated.

    ``current_topic`` is the topic of the most recent user turn matching any
    topic; if several match that turn, the first in YAML order wins.
    """
    rules = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    topics = (_load_yaml(str(topics_path or DEFAULT_TOPICS_PATH)).get("topics")) or {}
    if not rules:
        window, max_q, version = _DEFAULT_RECENT_WINDOW, _DEFAULT_MAX_QUESTIONS, "unset"
    else:
        window = int(rules.get("recent_window", _DEFAULT_RECENT_WINDOW))
        max_q = int(rules.get("max_assistant_questions", _DEFAULT_MAX_QUESTIONS))
        version = str(rules.get("version", "unset"))

    pairs = [(r, t) for r, t in turns]
    user_topics = [_topics_in(t, topics, language) for r, t in pairs if r == "user"]
    counts: dict[str, int] = {}
    for found in user_topics:
        for name in found:
            counts[name] = counts.get(name, 0) + 1

    current, streak = None, 0
    for idx in range(len(user_topics) - 1, -1, -1):
        if user_topics[idx]:
            current = user_topics[idx][0]
            break
    if current:
        for found in reversed(user_topics):
            if current in found:
                streak += 1
            else:
                break

    assistant = [t for r, t in pairs if r == "assistant"]
    questions = [
        normalize(t) for t in assistant if is_question(t, language, rules_path=rules_path)
    ]
    recent = assistant[-window:] if window > 0 else []
    return DialogueState(
        turn_count=len(pairs),
        topic_counts=counts,
        current_topic=current,
        current_topic_turns=streak,
        assistant_questions=tuple(questions[-max_q:]) if max_q > 0 else (),
        last_assistant_asked_question=bool(assistant)
        and is_question(assistant[-1], language, rules_path=rules_path),
        mood_question_asked_recently=any(
            is_mood_question(t, language, rules_path=rules_path) for t in recent
        ),
        rules_version=version,
    )
