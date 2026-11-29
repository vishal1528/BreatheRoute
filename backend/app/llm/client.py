"""Swappable LLM client facade re-exporting schemas, Gemini, Mock, and fallback helpers."""

from __future__ import annotations

from app.llm.fallbacks import (
    _LOCAL_PLAN_TEXT,
    HONEST_AI_FALLBACK_PREFIX_BY_LANG,
    SPEECH_LOCALE_BY_LANG,
    build_localized_chat_reply,
)
from app.llm.gemini_client import GeminiLLMClient
from app.llm.mock_client import MockLLMClient
from app.llm.schemas import (
    LLMClient,
    LLMUsage,
    _GeminiPlanDraftSchema,
    extract_grounding_citations,
    sanitize_error_details,
    validate_semi_detailed_draft,
)

_extract_grounding_citations = extract_grounding_citations

__all__ = [
    "HONEST_AI_FALLBACK_PREFIX_BY_LANG",
    "SPEECH_LOCALE_BY_LANG",
    "_LOCAL_PLAN_TEXT",
    "GeminiLLMClient",
    "LLMClient",
    "LLMUsage",
    "MockLLMClient",
    "_GeminiPlanDraftSchema",
    "_extract_grounding_citations",
    "build_localized_chat_reply",
    "extract_grounding_citations",
    "sanitize_error_details",
    "validate_semi_detailed_draft",
]
