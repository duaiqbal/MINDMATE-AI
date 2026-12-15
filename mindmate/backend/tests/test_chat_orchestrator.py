"""End-to-end chat pipeline tests (no real model / no real LLM provider)."""

from app.chat import respond
from app.chat.orchestrator import ChatResult
from app.llm.gateway import GatewayConfig, LlmGateway


def _gateway(reply: str) -> LlmGateway:
    return LlmGateway(GatewayConfig(model_name="test"), lambda model, p: reply)


def test_pipeline_returns_result_without_gateway_uses_fallback(no_model_classifier):
    # No gateway + no emotion model -> safe template, never a crash.
    res = respond("I had a long day", classifier=no_model_classifier)
    assert isinstance(res, ChatResult)
    assert res.reply  # non-empty safe reply
    assert res.used_fallback is True
    # emotion model absent (injected) -> low confidence -> clarify
    assert res.strategy == "clarify"
    assert res.is_crisis is False


def test_pipeline_passes_valid_llm_reply_through():
    gw = _gateway("That sounds heavy. What part felt hardest today?")
    res = respond("I feel low", gateway=gw)
    assert res.reply == "That sounds heavy. What part felt hardest today?"
    assert res.used_fallback is False


def test_pipeline_blocks_diagnosis_from_llm():
    # If the model returns a forbidden diagnosis, the validator must replace it.
    gw = _gateway("You have depression and need medication.")
    res = respond("I feel low", gateway=gw)
    assert "depression" not in res.reply.lower()
    assert res.used_fallback is True


def test_pipeline_records_provenance_versions():
    res = respond("hello", gateway=_gateway("Hi, how are you feeling?"))
    p = res.provenance
    for key in (
        "normalizer_version",
        "lang_id_version",
        "persona_version",
        "rule_table_version",
        "threshold_version",
        "model_version",
    ):
        assert key in p


def test_pipeline_language_detection_roman_urdu():
    res = respond("mujhe aaj acha nahi lag raha", gateway=_gateway("Main sun raha hoon."))
    assert res.language == "roman_ur"


# --- Task 4: dialogue act wiring, anti-repetition, neutral fallback ---------

from app.chat.dialogue import is_mood_question  # noqa: E402
from app.validator.output_validator import neutral_fallback_template  # noqa: E402


def _seq_gateway(replies: list[str]):
    """Stub gateway returning replies in order; records every prompt."""
    prompts: list[str] = []

    def provider(model, prompt):
        prompts.append(prompt)
        return replies[min(len(prompts) - 1, len(replies) - 1)]

    return LlmGateway(GatewayConfig(model_name="t"), provider), prompts


def test_no_gateway_and_no_model_uses_neutral_not_mood_question(no_model_classifier):
    res = respond("I went to the market today", classifier=no_model_classifier)
    assert res.reply == neutral_fallback_template("en")
    assert not is_mood_question(res.reply, "en")
    assert res.dialogue_act is not None


def test_mood_question_without_emotion_model_regenerates_once_then_neutral(no_model_classifier):
    gw, prompts = _seq_gateway(["How are you feeling today?"])
    res = respond("I went to the market today", gateway=gw, classifier=no_model_classifier)
    assert len(prompts) == 2  # one regeneration only
    assert "previous draft repeated" in prompts[1]
    assert res.reply == neutral_fallback_template("en")
    assert res.used_fallback is True
    assert res.provenance["regenerated"] is True


def test_regeneration_success_uses_second_draft(no_model_classifier):
    gw, prompts = _seq_gateway(["How are you feeling today?", "What did you buy there?"])
    res = respond("I went to the market today", gateway=gw, classifier=no_model_classifier)
    assert len(prompts) == 2
    assert res.reply == "What did you buy there?"
    assert res.used_fallback is False


def test_repeated_question_regenerates_then_falls_back(no_model_classifier):
    earlier = [("user", "I went to the market"), ("assistant", "What did you buy there?")]
    gw, prompts = _seq_gateway(["What did you buy there?"])
    res = respond(
        "Mostly fruit, honestly",
        gateway=gw,
        recent_turns=earlier,
        classifier=no_model_classifier,
    )
    assert len(prompts) == 2
    assert res.reply == neutral_fallback_template("en")
    assert res.used_fallback is True
    assert "What did you buy there?" in prompts[0]  # history is in the data block


def test_provenance_records_dialogue_fields():
    res = respond("hello", gateway=_gateway("Nice to meet you. What is on your mind?"))
    p = res.provenance
    for key in ("dialogue_act", "act_rule_id", "dialogue_rules_version", "acts_version"):
        assert key in p
    assert p["regenerated"] is False
    assert res.dialogue_act == p["dialogue_act"]

