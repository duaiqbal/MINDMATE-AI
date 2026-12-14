"""Request/response models for the v1 API (Pydantic)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.chat.acts import VALID_ACTS
from app.emotion import LABELS, LANGUAGES


# ---- Mood ----
class MoodCreate(BaseModel):
    mood: int = Field(ge=1, le=5, description="1 (very low) .. 5 (very good)")
    note: str | None = Field(default=None, max_length=1000)


class MoodEntry(BaseModel):
    id: str
    mood: int
    note: str | None = None
    created_at: datetime


class TrendPoint(BaseModel):
    day: str  # ISO date (YYYY-MM-DD)
    average_mood: float
    count: int


class MoodTrends(BaseModel):
    window_days: int
    points: list[TrendPoint]


# ---- Memory ----
class MemoryItem(BaseModel):
    id: str
    content: str
    created_at: datetime
    updated_at: datetime


class MemoryUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class MemoryList(BaseModel):
    items: list[MemoryItem]


# ---- Consent ----
class ConsentCreate(BaseModel):
    consent_type: str = Field(min_length=1, max_length=100)


class ConsentRecord(BaseModel):
    id: str
    consent_type: str
    granted_at: datetime
    revoked_at: datetime | None = None

# ---- Chat ----
class HistoryTurn(BaseModel):
    """A past turn (user or assistant) sent back by the client.

    History is untrusted. ``language``, ``emotion`` and ``act`` are coerced to
    allowed values; they only influence wording, never safety.
    """

    role: Literal["user", "assistant"] = "user"
    text: str = Field(min_length=1, max_length=4000)
    emotion: str | None = None
    language: str = "en"
    # Dialogue act the server returned for this assistant reply (cooldown).
    act: str | None = None

    @field_validator("language", mode="before")
    @classmethod
    def _valid_language(cls, v: object) -> str:
        return v if isinstance(v, str) and v in LANGUAGES else "en"

    @field_validator("emotion", mode="before")
    @classmethod
    def _valid_emotion(cls, v: object) -> str | None:
        return v if isinstance(v, str) and v in LABELS else None

    @field_validator("act", mode="before")
    @classmethod
    def _valid_act(cls, v: object) -> str | None:
        return v if isinstance(v, str) and v in VALID_ACTS else None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=200)
    # Insight keys the user said were wrong; they are never shown again.
    dismissed_insights: list[str] = Field(default_factory=list, max_length=100)


class InsightOut(BaseModel):
    """A hedged, correctable observation, with the user's own words as proof."""

    key: str
    question: str
    evidence: list[str]


class ChatResponse(BaseModel):
    reply: str
    language: str
    strategy: str
    emotion: str | None = None
    confidence: float
    is_crisis: bool
    used_fallback: bool
    nuances: list[str] = []
    insights: list[InsightOut] = []
    dialogue_act: str | None = None

# ---- Opener ----
class OpenerRequest(BaseModel):
    language: Literal["en", "roman_ur"]
    recent_topics: list[Annotated[str, StringConstraints(max_length=100)]] = Field(
        default_factory=list, max_length=20
    )
    seed_index: int | None = Field(default=None, ge=0)


class OpenerResponse(BaseModel):
    opener: str | None
    language: str
    seeds_version: str
    source: Literal["seed", "none"]
