"""Quality metrics + offline scenario harness (CI8)."""

import importlib.util
import sys
from pathlib import Path

import pytest

from app.chat.quality import (
    is_mood_question,
    language_matches,
    question_count,
    repetition_overlap,
)
from app.validator.output_validator import neutral_fallback_template

_HARNESS = Path(__file__).resolve().parent.parent / "tools" / "dialogue_scenarios.py"


@pytest.fixture(scope="module")
def harness():
    spec = importlib.util.spec_from_file_location("dialogue_scenarios", _HARNESS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dialogue_scenarios"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_question_count_examples():
    assert question_count("") == 0
    assert question_count("What do you think?") == 1
    assert question_count("Tell me more. Why?") == 1
    # "Why." has no "?" but starts with a starter (1); "How?" has "?" (1).
    assert question_count("Why. How?") == 2
    assert question_count("kya aap ne dekha?", "roman_ur") == 1


def test_is_mood_question():
    assert is_mood_question("How are you feeling today?", "en")
    assert not is_mood_question(neutral_fallback_template("en"), "en")


def test_repetition_overlap_hand_computed():
    assert repetition_overlap("the cat sat down", ["the cat sat down"]) == 1.0
    assert repetition_overlap("the cat sat down", ["one two three four"]) == 0.0
    # draft 3-grams: {the cat sat, cat sat down}; turn: {the cat sat, cat sat up}
    assert repetition_overlap("the cat sat down", ["the cat sat up"]) == 0.5
    assert repetition_overlap("the cat sat down", []) == 0.0


def test_language_matches_english():
    text = "I think the weather is nice and we should go outside today."
    assert language_matches(text, "en")
    assert not language_matches(text, "roman_ur")


def test_harness_offline_zero_mood_questions(harness, monkeypatch):
    import app.api.chat as api_chat

    def boom():
        raise AssertionError("stub run must not call get_gateway")

    monkeypatch.setattr(api_chat, "get_gateway", boom)
    scenarios = harness.load_scenarios()
    assert 10 <= len(scenarios) <= 20
    results = harness.run_scenarios(scenarios)

    assert all(m["mood_questions_final"] == 0 for m in results)
    guard = next(m for m in results if m["id"] == "guard_mood_question_en")
    assert guard["stub_drafts_with_mood_questions"] >= 1
    assert guard["regenerations"] >= 1
    assert guard["fallbacks"] >= 1


def test_harness_real_without_key_exits_nonzero(harness, monkeypatch, capsys):
    import app.api.chat as api_chat

    monkeypatch.setattr(api_chat, "get_gateway", lambda: None)
    assert harness.main(["--real"]) == 3
    assert "OPENROUTER_API_KEY" in capsys.readouterr().err


def test_harness_unknown_scenario_exits_2(harness):
    assert harness.main(["--scenario", "no_such_scenario"]) == 2
