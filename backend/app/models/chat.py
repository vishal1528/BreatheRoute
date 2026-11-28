"""Chat follow-up, citation separation, and SSE stream schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.profile import HouseholdProfile


class CitationItem(BaseModel):
    """Citation returned to the UI, separating curated KB from web search."""

    source_id: str = Field(..., max_length=80)
    title: str = Field(..., max_length=160)
    excerpt: str = Field(..., max_length=360)
    source_type: Literal["curated_kb", "web_search"]
    url: str | None = Field(default=None, max_length=300)


class ChatRequest(BaseModel):
    """User follow-up question scoped by UI step, optional AQI context, and minimal profile."""

    question: str = Field(..., min_length=1, max_length=500)
    location: str | None = Field(default=None, max_length=100)
    current_aqi: int | None = Field(default=None, ge=0, le=500)
    current_step: str | None = Field(default=None, max_length=40)
    has_valid_aqi: bool | None = Field(default=None)
    profile: HouseholdProfile = Field(default_factory=HouseholdProfile)
    include_web_grounding: bool = False


class ChatResponse(BaseModel):
    """Non-streaming grounded Q&A response."""

    answer: str
    kb_citations: list[CitationItem] = Field(default_factory=list)
    search_citations: list[CitationItem] = Field(default_factory=list)
    medical_disclaimer: str
    escalate_to_doctor: bool = False
    blocked: bool = False
    generation_mode: str
