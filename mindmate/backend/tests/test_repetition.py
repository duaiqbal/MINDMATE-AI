"""Repetition detection and the neutral fallback template."""

from app.chat.dialogue import DialogueState, is_mood_question
from app.chat.repetition import is_repetitive, repeats_question, trigram_overlap
from app.validator.output_validator import neutral_fallback_template


def test_identical_text_overlaps_fully():
    t = "that sounds like a really long day at work"
    assert trigram_overlap(t, [t]) == 1.0


def test_normalization_ignores_case_and_punctuation():
    assert trigram_overlap("That sounds LIKE a long day!", ["that sounds like a long day"]) == 1.0


def test_unrelated_and_short_text_score_zero():
    assert trigram_overlap("what did you buy there", ["we talked about football"]) == 0.0
    assert trigram_overlap("hi there", ["hi there"]) == 0.0
    assert trigram_overlap("anything at all here", []) == 0.0


def test_repeated_question_detected_and_new_question_not():
    asked = ["what did you buy there"]
    assert repeats_question("Okay. What did you buy there?", asked)
    assert repeats_question("So what did you buy over there?", asked)
    assert not repeats_question("Who did you go with?", asked)
    assert not repeats_question("What did you buy there?", [])


def test_is_repetitive_uses_state_and_previous_turns():
    state = DialogueState(assistant_questions=("what did you buy there",))
    assert is_repetitive("What did you buy there?", state, [])
    prev = ["It sounds like the market was busy and tiring today."]
    assert is_repetitive(prev[0], DialogueState(), prev)
    assert not is_repetitive("Fruit is a good choice.", DialogueState(), prev)


def test_neutral_fallback_is_not_a_mood_question():
    for lang in ("en", "roman_ur"):
        text = neutral_fallback_template(lang)
        assert text and not is_mood_question(text, lang)
    assert neutral_fallback_template("xx") == neutral_fallback_template("en")
