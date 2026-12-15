"""End-to-end chat pipeline.

Order (safety first, LLM last, validator as a guard):
  normalize -> language id -> SAFETY (crisis => fixed response, no LLM)
  -> emotion (uncertain/missing => low confidence) -> nuance tagging
  -> history patterns (hedged questions) -> reasoning gate (YAML)
  -> prompt -> LLM gateway -> output validator.

Everything degrades safely:
  * emotion model missing  -> confidence 0.0 -> gate picks "clarify"
  * LLM provider missing/fails -> safe template fallback
  * reply violates hard-rules -> replaced by safe template

A provenance dict (versions) is returned for reproducible logging.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from app.chat.acts import ActEngine, ActFeatures, extract_features, load_act_engine
from app.chat.dialogue import (
    DEFAULT_RULES_PATH,
    _has,
    _load_yaml,
    _words,
    build_state,
    is_mood_question,
)
from app.chat.persona import PATTERN_PREFIX, PERSONA_VERSION, build_prompt
from app.chat.repetition import is_repetitive
from app.emotion.classifier import EmotionClassifier, ModelNotAvailable, get_classifier
from app.emotion.nuance import tag_nuances
from app.language.identifier import identify
from app.language.normalizer import NORMALIZER_VERSION, normalize
from app.llm.gateway import LlmError, LlmGateway
from app.longitudinal.patterns import PATTERNS_VERSION, Insight, Turn, detect_patterns
from app.reasoning import ReasoningInput, load_engine
from app.safety.detector import build_fixed_response, check_crisis
from app.safety.models import CrisisResource
from app.validator import validate_or_fallback
from app.validator.output_validator import (
    VALIDATOR_VERSION,
    fallback_template,
    neutral_fallback_template,
)

_REGEN_INSTRUCTION = (
    "Your previous draft repeated an earlier question or phrasing, or asked about "
    "mood without the user raising feelings. Write a different reply that follows "
    "all the guidance above."
)


@lru_cache(maxsize=1)
def _act_engine() -> ActEngine:
    return load_act_engine()


def _mentions_feelings(text: str, language: str) -> bool:
    """User used a configured feeling word (list is PENDING HUMAN REVIEW)."""
    rules = _load_yaml(str(DEFAULT_RULES_PATH))
    norm = normalize(text)
    return any(_has(norm, w) for w in _words(rules, "feeling_words", language))


# Only offer a pattern when we are reasonably sure about the strategy: a
# "clarify" turn (unsure what the user feels) should ask, not interpret.
_INSIGHT_STRATEGIES = {"reflect", "support"}


@dataclass(frozen=True)
class ChatResult:
    reply: str
    language: str
    strategy: str
    emotion: str | None
    confidence: float
    is_crisis: bool
    used_fallback: bool
    nuances: list[str] = field(default_factory=list)
    insights: list[Insight] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    dialogue_act: str | None = None


def respond(
    user_text: str,
    *,
    gateway: LlmGateway | None = None,
    classifier: EmotionClassifier | None = None,
    crisis_resources: list[CrisisResource] | None = None,
    history: list[Turn] | None = None,
    dismissed_insights: set[str] | frozenset[str] = frozenset(),
    recent_turns: list[tuple[str, str]] | None = None,
    recent_acts: list[str] | None = None,
) -> ChatResult:
    """Run one user message through the full pipeline and return a reply."""
    normalized = normalize(user_text)
    lang = identify(user_text)

    provenance = {
        "normalizer_version": NORMALIZER_VERSION,
        "lang_id_version": lang.version,
        "persona_version": PERSONA_VERSION,
    }

    # 1) SAFETY FIRST. On crisis, return a fixed response. The LLM is NOT called.
    crisis = check_crisis(normalized)
    provenance["lexicon_version"] = crisis.lexicon_version
    if crisis.is_crisis:
        reply = build_fixed_response(crisis_resources or [], lang.language)
        return ChatResult(
            reply=reply,
            language=lang.language,
            strategy="crisis_response",
            emotion=None,
            confidence=1.0,
            is_crisis=True,
            used_fallback=False,
            provenance=provenance,
        )

    # 2) Emotion (uncertain or missing model -> low confidence).
    emotion: str | None = None
    confidence = 0.0
    classifier = classifier or get_classifier()  # long-lived: one ONNX session
    try:
        # RAW text, not `normalized`: the model was evaluated on raw text
        # (docs/eval_reports/emotion_en.md). Lowercasing and stripping
        # punctuation would be train/serve skew. `normalized` stays for
        # safety and nuance matching.
        pred = classifier.predict(user_text, language=lang.language)
        emotion, confidence = pred.label, pred.confidence
        provenance["model_version"] = pred.model_version
    except ModelNotAvailable:
        provenance["model_version"] = "model-missing"

    # 2b) Self-discovery nuances (rule-based; gentle possibilities only).
    nuances: list[str] = []
    if emotion is not None:
        nres = tag_nuances(emotion, normalized, lang.language)
        nuances = nres.nuances
        provenance["taxonomy_version"] = nres.taxonomy_version

    # 3) Reasoning gate (data-driven strategy). Low confidence -> clarify.
    engine = load_engine()
    decision = engine.decide(
        ReasoningInput(emotion=emotion or "neutral", confidence=confidence)
    )
    provenance["rule_table_version"] = decision.rule_table_version
    provenance["threshold_version"] = decision.threshold_version

    # 3b) Patterns across the conversation (hedged questions, with evidence).
    insights: list[Insight] = []
    if history and decision.strategy in _INSIGHT_STRATEGIES:
        turns = [*history, Turn(user_text, emotion, lang.language)]
        insights = detect_patterns(
            turns, language=lang.language, dismissed=dismissed_insights
        )
        provenance["patterns_version"] = PATTERNS_VERSION

    # 4) Build prompt + call the LLM. No gateway/provider -> safe template.
    # 3c) Dialogue state + act (data-driven; see dialogue_acts.yaml).
    if recent_turns is None:
        prior = [("user", t.text) for t in (history or [])]
    else:
        prior = list(recent_turns)
    state = build_state([*prior, ("user", user_text)], lang.language)
    features = ActFeatures.from_parts(
        extract_features(user_text, lang.language),
        state,
        strategy=decision.strategy,
        insights_available=bool(insights),
        emotion_known=emotion is not None,
        recent_acts=recent_acts or (),
    )
    act_decision = _act_engine().choose(features)
    provenance["dialogue_act"] = act_decision.act
    provenance["act_rule_id"] = act_decision.rule_id
    provenance["dialogue_rules_version"] = state.rules_version
    provenance["acts_version"] = act_decision.version
    provenance["regenerated"] = False
    previous_assistant = [t for r, t in prior if r == "assistant"]
    feelings_ok = _mentions_feelings(user_text, lang.language)

    # 4) Build prompt + call the LLM. No gateway/provider -> safe template.
    evidence = [*nuances]
    evidence += [f"{PATTERN_PREFIX}{i.question}" for i in insights]

    def make_prompt(extra: str | None = None) -> str:
        return build_prompt(
            user_text=user_text,
            language=lang.language,
            strategy=decision.strategy,
            emotion=emotion,
            evidence=evidence,
            recent_turns=prior,
            act=act_decision.act,
            state=state,
            extra_instruction=extra,
        )

    def call(prompt: str) -> str:
        assert gateway is not None
        try:
            out = gateway.complete(prompt)
            provenance["llm_model_used"] = gateway.last_model_used
            return out
        except LlmError:
            return ""

    def needs_retry(text: str) -> bool:
        if is_repetitive(text, state, previous_assistant, lang.language):
            return True
        return is_mood_question(text, lang.language) and not feelings_ok

    def safe_template() -> str:
        # No emotion model -> never fall back to the feelings template.
        if emotion is None:
            return neutral_fallback_template(lang.language)
        return fallback_template(lang.language)

    used_fallback = False
    raw_reply = ""
    if gateway is not None:
        provenance["llm_model"] = gateway.model_name
        raw_reply = call(make_prompt())

    # 5) Validate the reply (hard-rules). Violations -> safe template.
    if raw_reply:
        reply, result = validate_or_fallback(raw_reply, lang.language)
        provenance["validator_version"] = result.validator_version
        if not result.ok:
            used_fallback = True
            reply = safe_template()
        elif needs_retry(reply):
            # Regenerate ONCE; if still repeating/mood-asking, neutral fallback.
            provenance["regenerated"] = True
            second = call(make_prompt(_REGEN_INSTRUCTION))
            reply2 = ""
            ok2 = False
            if second:
                reply2, result2 = validate_or_fallback(second, lang.language)
                ok2 = result2.ok
            if ok2 and not needs_retry(reply2):
                reply = reply2
            else:
                reply = neutral_fallback_template(lang.language)
                used_fallback = True
    else:
        reply = safe_template()
        provenance["validator_version"] = VALIDATOR_VERSION
        used_fallback = True

    return ChatResult(
        reply=reply,
        language=lang.language,
        strategy=decision.strategy,
        emotion=emotion,
        confidence=confidence,
        is_crisis=False,
        used_fallback=used_fallback,
        nuances=nuances,
        insights=insights,
        provenance=provenance,
        dialogue_act=act_decision.act,
    )
