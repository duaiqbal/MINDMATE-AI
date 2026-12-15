"""Chat endpoint: runs the full orchestration pipeline.

The LLM gateway comes from ``get_gateway``. With an OpenRouter API key in the
environment it returns a real gateway; without one it returns None and the
pipeline answers with a safe template. Crisis resources come from the DB once
humans populate it.
"""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HistoryTurn,
    InsightOut,
    OpenerRequest,
    OpenerResponse,
)
from app.chat import respond
from app.chat.opener import choose_opener
from app.config import LlmSettings
from app.emotion.classifier import EmotionClassifier, get_classifier
from app.llm.gateway import GatewayConfig, LlmGateway
from app.llm.openrouter import make_openrouter_provider
from app.longitudinal.patterns import Turn

router = APIRouter(prefix="/v1", tags=["chat"])


def get_gateway() -> LlmGateway | None:
    """Return the configured LLM gateway, or None (=> safe template fallback).

    Settings are read per request, so adding the key to backend/.env takes
    effect without restarting the server.
    """
    settings = LlmSettings()
    key = settings.api_key()
    if key is None:
        return None
    provider = make_openrouter_provider(
        api_key=key,
        base_url=settings.llm_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        fallback_models=settings.fallbacks(),
    )
    return LlmGateway(
        GatewayConfig(
            model_name=settings.llm_model_name,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        ),
        provider,
    )


def split_history(
    turns: Sequence[HistoryTurn],
) -> tuple[list[Turn], list[tuple[str, str]], list[str]]:
    """Split client history into (user turns for pattern detection,
    (role, text) turns for the prompt, acts of earlier assistant replies)."""
    user_turns = [Turn(t.text, t.emotion, t.language) for t in turns if t.role == "user"]
    recent_turns = [(t.role, t.text) for t in turns]
    recent_acts = [t.act for t in turns if t.role == "assistant" and t.act]
    return user_turns, recent_turns, recent_acts


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    gateway: LlmGateway | None = Depends(get_gateway),
    classifier: EmotionClassifier = Depends(get_classifier),
) -> ChatResponse:
    user_turns, recent_turns, recent_acts = split_history(body.history)
    result = respond(
        body.message,
        gateway=gateway,
        classifier=classifier,
        history=user_turns,
        recent_turns=recent_turns,
        recent_acts=recent_acts,
        dismissed_insights=set(body.dismissed_insights),
    )
    return ChatResponse(
        reply=result.reply,
        language=result.language,
        strategy=result.strategy,
        emotion=result.emotion,
        confidence=result.confidence,
        is_crisis=result.is_crisis,
        used_fallback=result.used_fallback,
        nuances=result.nuances,
        insights=[
            InsightOut(key=i.key, question=i.question, evidence=i.evidence)
            for i in result.insights
        ],
        dialogue_act=result.dialogue_act,
    )


@router.post("/chat/opener", response_model=OpenerResponse)
def chat_opener(body: OpenerRequest) -> OpenerResponse:
    """Return a seed conversation opener, or null if the language has none."""
    choice = choose_opener(
        body.language,
        recent_topics=body.recent_topics,
        seed_index=body.seed_index,
    )
    return OpenerResponse(
        opener=choice.text,
        language=body.language,
        seeds_version=choice.version,
        source=choice.source,  # type: ignore[arg-type]
    )
