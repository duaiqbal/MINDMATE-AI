"""Dialogue-act engine: pick one act per turn from a first-match YAML table.

Mirrors ``app/reasoning/engine.py``: rules are data
(``config/dialogue_acts.yaml``), validated at load, unknown conditions raise.
Cue lists live in ``config/dialogue_rules.yaml`` (PENDING HUMAN REVIEW).
Pure and deterministic; never logs message text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.chat.dialogue import (
    DEFAULT_RULES_PATH,
    DialogueState,
    _has,
    _load_yaml,
    _words,
    is_question,
)
from app.language.normalizer import normalize

VALID_ACTS = {
    "discuss",
    "reflect",
    "summarize",
    "ask_one_question",
    "offer_guidance",
    "challenge_gently",
    "clarify",
}
VALID_STRATEGIES = {"crisis_response", "clarify", "reflect", "support"}
CONDITIONS = {
    "is_direct_question",
    "asks_for_advice",
    "current_topic_turns_at_least",
    "has_overgeneralisation_cue",
    "no_recent_act",
    "insights_available",
    "strategy_in",
    "last_assistant_asked_question",
    "word_count_at_most",
    "emotion_known",
}

DEFAULT_ACTS_PATH = DEFAULT_RULES_PATH.parent / "dialogue_acts.yaml"


@dataclass(frozen=True)
class MessageFeatures:
    is_direct_question: bool = False
    asks_for_advice: bool = False
    word_count: int = 0
    has_overgeneralisation_cue: bool = False


@dataclass(frozen=True)
class ActFeatures:
    """Everything the table can look at for one turn."""

    is_direct_question: bool = False
    asks_for_advice: bool = False
    word_count: int = 0
    has_overgeneralisation_cue: bool = False
    current_topic_turns: int = 0
    last_assistant_asked_question: bool = False
    strategy: str = "support"
    insights_available: bool = False
    emotion_known: bool = True
    recent_acts: tuple[str, ...] = ()

    @classmethod
    def from_parts(
        cls,
        message: MessageFeatures,
        state: DialogueState,
        *,
        strategy: str,
        insights_available: bool = False,
        emotion_known: bool = True,
        recent_acts: Sequence[str] = (),
    ) -> ActFeatures:
        return cls(
            is_direct_question=message.is_direct_question,
            asks_for_advice=message.asks_for_advice,
            word_count=message.word_count,
            has_overgeneralisation_cue=message.has_overgeneralisation_cue,
            current_topic_turns=state.current_topic_turns,
            last_assistant_asked_question=state.last_assistant_asked_question,
            strategy=strategy,
            insights_available=insights_available,
            emotion_known=emotion_known,
            recent_acts=tuple(recent_acts),
        )


@dataclass(frozen=True)
class ActDecision:
    act: str
    rule_id: str
    version: str


def extract_features(
    text: str, language: str = "en", *, rules_path: Path | None = None
) -> MessageFeatures:
    """Compute message features from raw text using the YAML cue lists.

    An advice request ("what should i do?") is counted as advice, not as a
    plain direct question, so the advice rule stays reachable (a question
    mark or "what" starter would otherwise always win first).
    Unsupported languages fall back to the en lists for matching only.
    """
    rules = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    norm = normalize(text)

    def hit(key: str) -> bool:
        return any(_has(norm, normalize(p)) for p in _words(rules, key, language))

    advice = hit("advice_phrases")
    return MessageFeatures(
        is_direct_question=is_question(text, language, rules_path=rules_path) and not advice,
        asks_for_advice=advice,
        word_count=len(norm.split()),
        has_overgeneralisation_cue=hit("overgeneralisation_cues"),
    )


class ActEngine:
    def __init__(self, doc: dict[str, Any], rules_doc: dict[str, Any]):
        self._version = f"{doc.get('version', 'unknown')}+{rules_doc.get('version', 'unknown')}"
        self._rules_doc = rules_doc
        self._rules = doc.get("rules") or []
        self._default = doc.get("default_act", "discuss")
        self._validate()

    def _threshold(self, ref: Any) -> int:
        if isinstance(ref, int) and not isinstance(ref, bool):
            return ref
        if isinstance(ref, str) and ref.startswith("threshold."):
            val = self._rules_doc.get(ref.split(".", 1)[1])
            if isinstance(val, int) and not isinstance(val, bool):
                return val
            raise KeyError(f"threshold {ref!r} not defined as an integer")
        raise ValueError(f"cannot resolve threshold reference: {ref!r}")

    def _validate(self) -> None:
        if self._default not in VALID_ACTS:
            raise ValueError(f"invalid default_act {self._default!r}")
        seen: set[str] = set()
        for rule in self._rules:
            rid = rule.get("id")
            if not rid or rid in seen:
                raise ValueError(f"missing or duplicate rule id: {rid!r}")
            seen.add(rid)
            if rule.get("act") not in VALID_ACTS:
                raise ValueError(f"rule {rid!r} has invalid act {rule.get('act')!r}")
            for key, val in (rule.get("when") or {}).items():
                if key not in CONDITIONS:
                    raise ValueError(f"unknown rule condition: {key!r}")
                if key in ("current_topic_turns_at_least", "word_count_at_most"):
                    self._threshold(val)
                elif key == "no_recent_act":
                    if val not in VALID_ACTS:
                        raise ValueError(f"rule {rid!r}: invalid act {val!r}")
                    self._threshold("threshold.challenge_cooldown_turns")
                elif key == "strategy_in":
                    if not set(val) <= VALID_STRATEGIES:
                        raise ValueError(f"rule {rid!r}: invalid strategy in {val!r}")

    def _matches(self, when: dict[str, Any], f: ActFeatures) -> bool:
        for key, exp in when.items():
            if key in ("is_direct_question", "asks_for_advice", "has_overgeneralisation_cue",
                       "insights_available", "last_assistant_asked_question", "emotion_known"):
                ok = bool(getattr(f, key)) is bool(exp)
            elif key == "current_topic_turns_at_least":
                ok = f.current_topic_turns >= self._threshold(exp)
            elif key == "word_count_at_most":
                ok = f.word_count <= self._threshold(exp)
            elif key == "strategy_in":
                ok = f.strategy in set(exp)
            elif key == "no_recent_act":
                n = self._threshold("threshold.challenge_cooldown_turns")
                recent = f.recent_acts[-n:] if n > 0 else ()
                ok = exp not in recent
            else:
                raise ValueError(f"unknown rule condition: {key!r}")
            if not ok:
                return False
        return True

    def choose(self, f: ActFeatures) -> ActDecision:
        for rule in self._rules:
            if self._matches(rule.get("when") or {}, f):
                return ActDecision(rule["act"], rule["id"], self._version)
        return ActDecision(self._default, "__default__", self._version)


def load_act_engine(
    path: Path | None = None, rules_path: Path | None = None
) -> ActEngine:
    """Load and validate the act table (defaults to backend/config)."""
    path = path or DEFAULT_ACTS_PATH
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules_doc = _load_yaml(str(rules_path or DEFAULT_RULES_PATH))
    return ActEngine(doc, rules_doc)


def choose_act(
    features: ActFeatures, engine: ActEngine | None = None
) -> ActDecision:
    """Choose the dialogue act for one turn (first matching rule wins)."""
    return (engine or load_act_engine()).choose(features)
