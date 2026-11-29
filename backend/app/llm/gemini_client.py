"""Google Gemini client using google-genai SDK with structured output, tools, and caching."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from google import genai
from google.genai import types

from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.llm.gemini_chat import run_model_tool_loop, stream_chat_with_gemini
from app.llm.gemini_helpers import (
    CHAT_TASK_PROMPT,
    COOLDOWN_SECONDS_CLIENT_ERR,
    FALLBACK_GEMINI_MODELS,
    PLAN_TASK_PROMPT,
    STREAM_TASK_PROMPT,
    attempt_timeout,
    default_safety_settings,
    extract_usage,
    is_client_error,
    thinking_config,
    top_up_gemini_draft,
)
from app.llm.gemini_media import (
    analyze_image_with_gemini,
    generate_card_image_with_imagen,
    synthesize_speech_with_gemini,
    transcribe_audio_with_gemini,
)
from app.llm.prompts import build_static_system_context, format_delimited_user_prompt
from app.llm.schemas import (
    LLM_PROVIDER_ERRORS,
    LLMUsage,
    _GeminiPlanDraftSchema,
    sanitize_error_details,
    validate_semi_detailed_draft,
)
from app.models.aqi import AQIData
from app.models.chat import CitationItem
from app.models.plan import LLMPlanDraft
from app.models.profile import HouseholdProfile, Language
from app.models.vision import VisionAnalysisResponse

if TYPE_CHECKING:
    from app.llm.tools import ToolDispatcher

logger = get_logger("llm.gemini_client")

_COOLDOWN_SECONDS_OTHER_ERR = 300.0
_CACHE_EXPIRY_SAFETY_MARGIN = 30.0


class GeminiLLMClient:
    """Google Gemini client using google-genai SDK with structured output, tools, and caching."""

    def __init__(self, settings: Settings, kb_context: str) -> None:
        """Initialize Gemini client and static context cache metadata."""
        self.settings = settings
        api_key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
        self._client = genai.Client(api_key=api_key)
        self._static_system_prompt = build_static_system_context(kb_context)
        self._concise_system_prompt = build_static_system_context(
            "(Use the location-scoped RETRIEVED KB CONTEXT provided in the user prompt.)"
        )
        self._cached_content_name: str | None = None
        self._cache_expires_at: float = 0.0
        self._grounding_disabled_until: float = 0.0
        self._tts_disabled_until: float = 0.0

    def _candidate_models(self) -> list[str]:
        """Return primary model followed by ordered unique fallback models."""
        candidates = [self.settings.gemini_model, *FALLBACK_GEMINI_MODELS]
        return list(dict.fromkeys(candidates))

    @staticmethod
    def _thinking_config(
        model_name: str = "gemini-3.1-flash-lite-preview",
    ) -> types.ThinkingConfig | None:
        """Delegate thinking budget configuration for backwards compatibility."""
        return thinking_config(model_name)

    @staticmethod
    def _top_up_gemini_draft(
        raw_draft: _GeminiPlanDraftSchema,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> LLMPlanDraft:
        """Preserve valid Gemini output and top up minor list shortfalls cleanly."""
        return top_up_gemini_draft(raw_draft, aqi_data=aqi_data, profile=profile)

    async def _get_or_create_context_cache(self) -> str | None:
        """Create or reuse Gemini explicit context cache for static system + KB prompt."""
        if not self.settings.enable_context_caching:
            return None
        now = time.monotonic()
        if now < self._cache_expires_at:
            return self._cached_content_name
        try:
            cache = await self._client.aio.caches.create(
                model=self.settings.gemini_model,
                config=types.CreateCachedContentConfig(
                    contents=self._static_system_prompt,
                    ttl=f"{self.settings.context_cache_ttl_seconds}s",
                ),
            )
            if cache.name:
                self._cached_content_name = cache.name
                ttl = self.settings.context_cache_ttl_seconds - _CACHE_EXPIRY_SAFETY_MARGIN
                self._cache_expires_at = now + ttl
                log_event(logger, "context_cache_created")
                return self._cached_content_name
        except LLM_PROVIDER_ERRORS as exc:
            self._cached_content_name = None
            cooldown = (
                COOLDOWN_SECONDS_CLIENT_ERR if is_client_error(exc) else _COOLDOWN_SECONDS_OTHER_ERR
            )
            self._cache_expires_at = now + cooldown
            log_event(logger, "context_cache_skipped", **sanitize_error_details(exc))
        return None

    async def _run_with_tools(
        self,
        *,
        user_prompt: str,
        profile: HouseholdProfile,
        tools: ToolDispatcher,
        max_tokens: int,
        include_web_grounding: bool = False,
    ) -> tuple[str, list[CitationItem], LLMUsage]:
        """Run Gemini across ordered candidate models with function calling and Search."""
        cache_name = await self._get_or_create_context_cache()
        use_search = (
            include_web_grounding
            and self.settings.enable_search_grounding
            and time.monotonic() >= self._grounding_disabled_until
        )
        last_err: Exception | None = None
        for idx, model_name in enumerate(self._candidate_models()):
            try:
                return await run_model_tool_loop(
                    self._client,
                    settings=self.settings,
                    concise_system_prompt=self._concise_system_prompt,
                    model_name=model_name,
                    attempt_idx=idx,
                    user_prompt=user_prompt,
                    profile=profile,
                    tools=tools,
                    max_tokens=max_tokens,
                    cache_name=cache_name if idx == 0 else None,
                    use_search=use_search,
                    on_disable_grounding=lambda until: setattr(
                        self, "_grounding_disabled_until", until
                    ),
                )
            except LLM_PROVIDER_ERRORS as exc:
                last_err = exc
                log_event(
                    logger, "chat_model_retry", model=model_name, **sanitize_error_details(exc)
                )
        raise last_err or RuntimeError("All Gemini chat model attempts failed")

    async def generate_structured_plan(
        self,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
        kb_snippets: list[str],
        tools: ToolDispatcher,
    ) -> tuple[LLMPlanDraft, list[dict[str, str]], LLMUsage]:
        """Use slim Gemini JSON schema and Pydantic validation across candidate models."""
        _ = tools
        user_prompt = format_delimited_user_prompt(
            task=PLAN_TASK_PROMPT,
            user_text=f"Plan clean air day for {aqi_data.location_name}",
            aqi_data=aqi_data,
            profile=profile,
            kb_snippets=kb_snippets,
            selected_location=aqi_data.location_name,
        )
        cache_name = await self._get_or_create_context_cache()
        models = self._candidate_models()
        attempts: list[tuple[str, str | None]] = (
            [(models[0], cache_name)] if cache_name else []
        ) + [(m, None) for m in models]

        last_err: Exception | None = None
        for idx, (model_name, cur_cache) in enumerate(attempts):
            try:
                return await self._try_plan_attempt(
                    model_name=model_name,
                    cur_cache=cur_cache,
                    attempt_idx=idx,
                    user_prompt=user_prompt,
                    aqi_data=aqi_data,
                    profile=profile,
                )
            except LLM_PROVIDER_ERRORS as exc:
                last_err = exc
                log_event(
                    logger, "structured_plan_retry", model=model_name, **sanitize_error_details(exc)
                )
        raise last_err or RuntimeError("Failed to generate valid structured plan")

    async def _try_plan_attempt(
        self,
        *,
        model_name: str,
        cur_cache: str | None,
        attempt_idx: int,
        user_prompt: str,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> tuple[LLMPlanDraft, list[dict[str, str]], LLMUsage]:
        """Run one Gemini structured plan decoding attempt and validate item bounds."""
        config = types.GenerateContentConfig(
            system_instruction=None if cur_cache else self._concise_system_prompt,
            cached_content=cur_cache,
            max_output_tokens=self.settings.max_output_tokens,
            temperature=0.2,
            thinking_config=thinking_config(model_name),
            response_mime_type="application/json",
            response_schema=_GeminiPlanDraftSchema,
            safety_settings=default_safety_settings(),
        )
        response = await asyncio.wait_for(
            self._client.aio.models.generate_content(
                model=model_name, contents=user_prompt, config=config
            ),
            timeout=attempt_timeout(self.settings, attempt_idx),
        )
        raw_draft = _GeminiPlanDraftSchema.model_validate_json(response.text or "{}")
        draft = self._top_up_gemini_draft(raw_draft, aqi_data=aqi_data, profile=profile)
        if not validate_semi_detailed_draft(draft):
            raise ValueError("LLM draft violated SEMI-DETAILED item length bounds")
        return draft, [], extract_usage(response)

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
        """Answer follow-up directly in selected language as Vayu in SEMI-DETAILED format."""
        prompt = format_delimited_user_prompt(
            task=CHAT_TASK_PROMPT,
            user_text=question,
            aqi_data=aqi_data,
            profile=profile,
            kb_snippets=[f"[{c.source_id}] {c.excerpt}" for c in kb_citations],
            current_step=current_step,
            selected_location=location,
        )
        return await self._run_with_tools(
            user_prompt=prompt,
            profile=profile,
            tools=tools,
            max_tokens=self.settings.max_chat_tokens,
            include_web_grounding=include_web_grounding,
        )

    async def stream_chat_reply(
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
        """Stream Gemini response chunks directly in the selected language as Vayu."""
        _ = tools
        prompt = format_delimited_user_prompt(
            task=STREAM_TASK_PROMPT,
            user_text=question,
            aqi_data=aqi_data,
            profile=profile,
            kb_snippets=[f"[{c.source_id}] {c.excerpt}" for c in kb_citations],
            current_step=current_step,
            selected_location=location,
        )
        cache_name = await self._get_or_create_context_cache()
        use_grounding = (
            include_web_grounding
            and self.settings.enable_search_grounding
            and time.monotonic() >= self._grounding_disabled_until
        )
        models = self._candidate_models()
        attempts: list[tuple[str, str | None, bool]] = (
            [(models[0], cache_name, use_grounding)] if (cache_name or use_grounding) else []
        ) + [(m, None, False) for m in models]

        async for chunk_text in stream_chat_with_gemini(
            self._client,
            settings=self.settings,
            concise_system_prompt=self._concise_system_prompt,
            attempts=attempts,
            prompt=prompt,
            on_disable_grounding=lambda until: setattr(self, "_grounding_disabled_until", until),
        ):
            yield chunk_text

    async def analyze_image(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        note: str,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> tuple[VisionAnalysisResponse, LLMUsage]:
        """Inspect EXIF-stripped photo and respond in SEMI-DETAILED style."""
        return await analyze_image_with_gemini(
            self._client,
            settings=self.settings,
            system_prompt=self._concise_system_prompt,
            candidates=self._candidate_models(),
            image_bytes=image_bytes,
            mime_type=mime_type,
            note=note,
            aqi_data=aqi_data,
            profile=profile,
        )

    async def generate_card_image(self, *, prompt: str) -> tuple[bytes | None, str]:
        """Generate an original Clean Air Plan infographic via Imagen if permitted."""
        return await generate_card_image_with_imagen(
            self._client, settings=self.settings, prompt=prompt
        )

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
    ) -> tuple[str, str, str]:
        """Transcribe voice audio in any supported language using Gemini multimodal input."""
        return await transcribe_audio_with_gemini(
            self._client,
            settings=self.settings,
            candidates=self._candidate_models(),
            audio_bytes=audio_bytes,
            mime_type=mime_type,
            language_hint=language_hint,
        )

    async def synthesize_speech(
        self,
        *,
        text: str,
        language: Language,
    ) -> tuple[bytes | None, str, str]:
        """Synthesize spoken audio when a TTS-capable Gemini model is configured."""
        if time.monotonic() < self._tts_disabled_until:
            return None, "audio/wav", "gemini_tts_unavailable"
        return await synthesize_speech_with_gemini(
            self._client,
            settings=self.settings,
            text=text,
            language=language,
            mark_disabled=lambda until: setattr(self, "_tts_disabled_until", until),
        )

    async def judge_eval(self, *, rubric_prompt: str) -> dict[str, Any]:
        """Execute LLM-as-judge evaluation using Gemini JSON output."""
        response = await asyncio.wait_for(
            self._client.aio.models.generate_content(
                model=self.settings.gemini_judge_model,
                contents=rubric_prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    max_output_tokens=300,
                    temperature=0.0,
                ),
            ),
            timeout=self.settings.llm_timeout_seconds,
        )
        parsed = json.loads(response.text or "{}")
        return dict(parsed) if isinstance(parsed, dict) else {"score": 1}
