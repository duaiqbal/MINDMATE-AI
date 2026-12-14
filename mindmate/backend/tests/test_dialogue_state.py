from __future__ import annotations

import copy
from pathlib import Path

from app.chat.dialogue import DialogueState, build_state, is_mood_question, is_question


def test_empty_turns_default_state():
    s = build_state([], "en")
    assert s == DialogueState(rules_version=s.rules_version)
    assert s.turn_count == 0 and s.current_topic is None
    assert not s.last_assistant_asked_question


def test_missing_config_is_safe(tmp_path: Path):
    missing = tmp_path / "nope.yaml"
    s = build_state(
        [("user", "my job is hard"), ("assistant", "how are you feeling?")],
        "en",
        rules_path=missing,
        topics_path=missing,
    )
    assert s.turn_count == 2
    assert s.rules_version == "unset"
    assert s.current_topic is None
    assert s.last_assistant_asked_question  # "?" needs no config
    assert not s.mood_question_asked_recently


def test_question_detection():
    assert is_question("Tell me more?", "en")
    assert is_question("what happened", "en")
    assert is_question("kya hua", "roman_ur")
    assert not is_question("That sounds hard.", "en")


def test_mood_question_both_languages_and_fallback():
    assert is_mood_question("How are you feeling today?", "en")
    assert is_mood_question("Aap kaisa mehsoos kar rahe hain?", "roman_ur")
    assert is_mood_question("Aap kaise hain?", "roman_ur")
    assert not is_mood_question("I wonder how you feel.", "en")  # not a question
    assert not is_mood_question("What happened at work?", "en")
    # unsupported language falls back to en lists
    assert is_mood_question("How do you feel?", "ur")


def test_topic_consecutive_counts():
    turns = [
        ("user", "my boss is annoying"),
        ("assistant", "That sounds tiring."),
        ("user", "the deadline is tomorrow"),
        ("assistant", "I see."),
        ("user", "work never ends"),
    ]
    s = build_state(turns, "en")
    assert s.current_topic == "work"
    assert s.current_topic_turns == 3
    assert s.topic_counts["work"] == 3
    broken = build_state([("user", "boss"), ("user", "hello there"), ("user", "boss")], "en")
    assert broken.current_topic_turns == 1


def test_window_and_question_limits():
    turns = [("assistant", "How are you feeling?")] + [
        ("assistant", f"Statement {i}.") for i in range(4)
    ]
    assert not build_state(turns, "en").mood_question_asked_recently
    turns2 = [("assistant", f"Why number {i}?") for i in range(8)]
    s = build_state(turns2, "en")
    assert len(s.assistant_questions) == 5
    assert s.assistant_questions[-1] == "why number 7"


def test_never_mutates_inputs():
    turns = [("user", "my exam"), ("assistant", "Why?")]
    before = copy.deepcopy(turns)
    build_state(turns, "en")
    assert turns == before
