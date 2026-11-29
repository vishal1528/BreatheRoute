"""Shared LLM protocol, telemetry dataclasses, Gemini JSON schemas, and sanitizers."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import httpx
from google.genai import errors as genai_errors
from pydantic import BaseModel, Field

from app.models.aqi import AQIData

if TYPE_CHECKING:
    from app.llm.tools import ToolDispatcher
from app.models.chat import CitationItem
from app.models.plan import CostTier, LLMPlanDraft, TimeSlot
from app.models.profile import HouseholdProfile, Language
from app.models.vision import VisionAnalysisResponse

MIN_HEADLINE_CHARS = 10
MIN_ITEM_TEXT_CHARS = 15
MAX_ITEM_TEXT_CHARS = 420
MAX_ERROR_DETAIL_CHARS = 160
MAX_ERROR_STATUS_CHARS = 40
MAX_GROUNDING_CHUNKS = 4

LLM_PROVIDER_ERRORS: tuple[type[Exception], ...] = (
    genai_errors.APIError,
    httpx.HTTPError,
    OSError,
    TimeoutError,
    ValueError,
    RuntimeError,
    LookupError,
)

_KEY_SCRUB_RE = re.compile(
    r"(?:AQ\.Ab[0-9A-Za-z\-_]+|AIza[0-9A-Za-z\-_]+|(?:key|token)=[^\s&\"']+)",
    re.I,
)


@dataclass(frozen=True)
class LLMUsage:
    """Token and execution telemetry captured per LLM invocation."""

    prompt_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    mode: str = "demo"


class LLMClient(Protocol):
    """Protocol enabling seamless swap between Gemini, Mock, or future providers."""

    async def generate_structured_plan(
        self,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
        kb_snippets: list[str],
        tools: ToolDispatcher,
    ) -> tuple[LLMPlanDraft, list[dict[str, str]], LLMUsage]:
        """Return validated structured plan draft, optional search advisories, and usage."""

    async def generate_chat_reply(
        self,
        *,
        question: str,
        aqi_data: AQIData | None,
        profile: HouseholdProfile,
        kb_citations: list[CitationItem],
        tools: ToolDispatcher,
        include_web_grounding: bool = False,
        current_step: str | None = None,
        location: str | None = None,
    ) -> tuple[str, list[CitationItem], LLMUsage]:
        """Generate grounded Q&A reply, optional search citations, and usage."""

    def stream_chat_reply(
        self,
        *,
        question: str,
        aqi_data: AQIData | None,
        profile: HouseholdProfile,
        kb_citations: list[CitationItem],
        tools: ToolDispatcher,
        include_web_grounding: bool = False,
        current_step: str | None = None,
        location: str | None = None,
    ) -> AsyncIterator[str]:
        """Stream answer tokens/chunks incrementally for SSE chat."""

    async def analyze_image(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        note: str,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> tuple[VisionAnalysisResponse, LLMUsage]:
        """Inspect a room/window/kitchen/sky image and return safe structured advice."""

    async def generate_card_image(self, *, prompt: str) -> tuple[bytes | None, str]:
        """Optionally generate an original Clean Air Plan card illustration."""

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
    ) -> tuple[str, str, str]:
        """Transcribe voice audio into text in any supported language."""

    async def synthesize_speech(
        self,
        *,
        text: str,
        language: Language,
    ) -> tuple[bytes | None, str, str]:
        """Synthesize spoken audio via Gemini TTS; return (bytes_or_none, mime_type, mode)."""

    async def judge_eval(self, *, rubric_prompt: str) -> dict[str, Any]:
        """Score an evaluation sample as an LLM-as-judge returning JSON verdict."""


class _GeminiRoutineSchema(BaseModel):
    """Slim Gemini JSON schema for one time-slotted routine recommendation."""

    slot: TimeSlot
    time_window: str
    title: str
    guidance: str
    action_id: str
    priority_for_vulnerable: bool = False


class _GeminiHackSchema(BaseModel):
    """Slim Gemini JSON schema for one indoor mitigation hack."""

    title: str
    cost_tier: CostTier
    estimated_cost_inr: str
    steps: str
    action_id: str
    note: str | None = None


class _GeminiAltSchema(BaseModel):
    """Slim Gemini JSON schema for one sustainable household or community alternative."""

    category: str
    title: str
    description: str
    community_level: bool = False
    action_id: str


class _GeminiPlanDraftSchema(BaseModel):
    """Slim JSON schema for Gemini structured decoding without FSM-bloating bounds."""

    headline: str = Field(description="1-2 warm sentences summarizing clean-air day.")
    vulnerable_alert: str | None = Field(
        default=None,
        description="Priority advice for children, elderly, or asthma when relevant.",
    )
    routine: list[_GeminiRoutineSchema] = Field(
        description="EXACTLY 3 items covering morning, afternoon, and evening slots."
    )
    indoor_hacks: list[_GeminiHackSchema] = Field(
        description="AT LEAST 3 items (3-5) covering free, low, and higher cost tiers."
    )
    alternatives: list[_GeminiAltSchema] = Field(
        description="AT LEAST 2 items (2-3) sustainable household or community actions."
    )


class _GeminiVisionFindingSchema(BaseModel):
    """Slim Gemini JSON schema for a single room/photo inspection finding."""

    issue: str
    fix: str
    cost_tier: CostTier
    action_id: str | None = None


class _GeminiVisionSchema(BaseModel):
    """Slim JSON schema for Gemini multimodal inspection without FSM state bloat."""

    scene_type: str
    summary: str
    findings: list[_GeminiVisionFindingSchema]
    exif_stripped: bool = True
    medical_disclaimer: str
    generation_mode: str


def sanitize_error_details(exc: Exception) -> dict[str, Any]:
    """Return safe, redacted error metadata for logs without user text or API keys."""
    code = getattr(exc, "code", None)
    status = getattr(exc, "status", None)
    msg = _KEY_SCRUB_RE.sub("[REDACTED]", str(exc))
    compact_msg = re.sub(r"\s+", " ", msg).strip()[:MAX_ERROR_DETAIL_CHARS]
    details: dict[str, Any] = {"error_type": type(exc).__name__}
    if code is not None:
        details["status_code"] = code
    if status is not None:
        details["status"] = str(status)[:MAX_ERROR_STATUS_CHARS]
    if compact_msg:
        details["detail"] = compact_msg
    return details


def validate_semi_detailed_draft(draft: LLMPlanDraft) -> bool:
    """Reject empty or excessively long plan items outside SEMI-DETAILED bounds."""
    if len(draft.headline.strip()) < MIN_HEADLINE_CHARS:
        return False
    texts = (
        [item.guidance.strip() for item in draft.routine]
        + [hack.steps.strip() for hack in draft.indoor_hacks]
        + [alt.description.strip() for alt in draft.alternatives]
    )
    return all(MIN_ITEM_TEXT_CHARS <= len(text) <= MAX_ITEM_TEXT_CHARS for text in texts)


def extract_grounding_citations(response: Any) -> list[CitationItem]:
    """Extract Search grounding source links separately from curated KB citations."""
    citations: list[CitationItem] = []
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return citations
    meta = getattr(candidates[0], "grounding_metadata", None)
    chunks = getattr(meta, "grounding_chunks", None) if meta else None
    if not chunks:
        return citations
    for idx, chunk in enumerate(chunks[:MAX_GROUNDING_CHUNKS]):
        web = getattr(chunk, "web", None)
        if not web:
            continue
        title = str(getattr(web, "title", "Web Advisory Source"))[:160]
        uri = str(getattr(web, "uri", ""))[:300]
        if uri:
            citations.append(
                CitationItem(
                    source_id=f"web-{idx + 1}",
                    title=title,
                    excerpt="Live Google Search grounding reference.",
                    source_type="web_search",
                    url=uri,
                )
            )
    return citations
