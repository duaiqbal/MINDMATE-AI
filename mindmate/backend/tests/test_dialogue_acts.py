from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.chat.acts import (
    VALID_ACTS,
    ActFeatures,
    choose_act,
    extract_features,
    load_act_engine,
)


def act(**kw) -> str:
    return choose_act(ActFeatures(**kw)).act


def rule(**kw) -> str:
    return choose_act(ActFeatures(**kw)).rule_id


def test_direct_question_discusses():
    assert rule(is_direct_question=True, asks_for_advice=True, word_count=2) == "direct_question"
    assert act(is_direct_question=True) == "discuss"


def test_advice_offers_guidance():
    assert rule(asks_for_advice=True, current_topic_turns=9) == "asks_advice"
    assert act(asks_for_advice=True) == "offer_guidance"


def test_long_topic_summarizes():
    assert rule(current_topic_turns=4, has_overgeneralisation_cue=True) == "long_topic"
    assert rule(current_topic_turns=3, word_count=10) == "__default__"


def test_overgeneralisation_challenges_unless_recent():
    assert act(has_overgeneralisation_cue=True) == "challenge_gently"
    recent = ("challenge_gently", "discuss")
    assert rule(has_overgeneralisation_cue=True, recent_acts=recent, word_count=10) == "__default__"
    old = ("challenge_gently", "discuss", "discuss", "discuss", "discuss")
    assert act(has_overgeneralisation_cue=True, recent_acts=old) == "challenge_gently"


def test_insights_with_reflect_or_support_reflects():
    assert act(insights_available=True, strategy="reflect") == "reflect"
    assert act(insights_available=True, strategy="support", word_count=10) == "reflect"
    assert rule(insights_available=True, strategy="clarify", word_count=10) == "__default__"
    assert rule(insights_available=False, strategy="reflect", word_count=10) == "__default__"


def test_answer_after_assistant_question():
    assert rule(last_assistant_asked_question=True, word_count=1) == "answer_after_question"


def test_very_short_message_asks_one_question():
    assert act(word_count=3) == "ask_one_question"
    assert rule(word_count=4) == "__default__"


def test_default_discuss():
    d = choose_act(ActFeatures(word_count=12))
    assert (d.act, d.rule_id) == ("discuss", "__default__")


def test_version_recorded():
    d = choose_act(ActFeatures())
    assert "dialogue-acts-0.1.0" in d.version and "dialogue-rules-0.1.0" in d.version


def test_unknown_condition_rejected(tmp_path: Path):
    p = tmp_path / "acts.yaml"
    bad = {"id": "r", "when": {"bogus": 1}, "act": "discuss"}
    p.write_text(yaml.safe_dump({"version": "x", "rules": [bad]}), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown rule condition"):
        load_act_engine(p)


def test_invalid_act_rejected(tmp_path: Path):
    p = tmp_path / "acts.yaml"
    p.write_text(
        yaml.safe_dump({"version": "x", "rules": [{"id": "r", "when": {}, "act": "ask_mood"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid act"):
        load_act_engine(p)


def test_no_mood_question_act_exists():
    assert not any("mood" in a or "feel" in a for a in VALID_ACTS)
    doc = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "config" / "dialogue_acts.yaml").read_text("utf-8")
    )
    used = {r["act"] for r in doc["rules"]} | {doc["default_act"]}
    assert used <= VALID_ACTS and "clarify" not in used


@pytest.mark.parametrize("strategy", ["clarify", "reflect", "support"])
@pytest.mark.parametrize("words", [0, 1, 3, 4, 20])
@pytest.mark.parametrize("asked", [True, False])
def test_emotion_unknown_never_clarify_act(strategy, words, asked):
    d = choose_act(
        ActFeatures(
            strategy=strategy,
            emotion_known=False,
            word_count=words,
            last_assistant_asked_question=asked,
        )
    )
    assert d.act in {"discuss", "ask_one_question"}  # topic/conversation acts only
    assert d.act != "clarify"


def test_extract_features_en():
    f = extract_features("What should I do? Everyone hates me", "en")
    assert f.asks_for_advice and not f.is_direct_question
    assert f.has_overgeneralisation_cue and f.word_count == 7
    g = extract_features("Do this first", "en")
    assert not g.is_direct_question
    assert extract_features("Why is it so?", "en").is_direct_question


def test_extract_features_roman_ur_and_fallback():
    f = extract_features("mujhe mashwara chahiye, sab log chale gaye", "roman_ur")
    assert f.asks_for_advice and f.has_overgeneralisation_cue
    assert extract_features("I never win", "ur").has_overgeneralisation_cue
    assert not extract_features("nevertheless fine", "en").has_overgeneralisation_cue
