"""Plan, chat, and weekly agentic orchestration with caching and graceful fallbacks."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from typing import Any

from app.core.cache import TTLCache, stable_hash
from app.core.config import APP_TAGLINE, APP_TAGLINES_BY_LANG, Settings
from app.core.logging import ObservabilityMetrics, get_logger, log_event
from app.core.security import is_delhi_ncr_location, moderate_user_input
from app.llm.client import (
    HONEST_AI_FALLBACK_PREFIX_BY_LANG,
    LLMClient,
    LLMUsage,
    build_localized_chat_reply,
    sanitize_error_details,
    validate_semi_detailed_draft,
)
from app.llm.safety import append_medical_escalation, get_medical_disclaimer
from app.llm.schemas import LLM_PROVIDER_ERRORS
from app.llm.tools import ToolDispatcher
from app.models.aqi import AQIData
from app.models.chat import ChatRequest, ChatResponse, CitationItem
from app.models.plan import (
    DailyPlanRequest,
    DailyPlanResponse,
    LLMPlanDraft,
    WeeklyPlanResponse,
)
from app.models.profile import HouseholdProfile
from app.services.advice_builders import (
    MAX_LOCATION_SCOPE_CHARS,
    build_rule_based_draft,
    build_weekly_day_plans,
    enrich_plan_draft,
    resolve_chat_search_citations,
    stream_metadata_event,
)
from app.services.aqi import AQIDataUnavailableError, AQIService
from app.services.impact import ImpactCalculator
from app.services.rag import KnowledgeBaseIndex

logger = get_logger("services.advice")


class AdviceService:
    """Coordinates AQI, RAG, LLM generation, deterministic impact, and fallback plans."""

    def __init__(
        self,
        *,
        settings: Settings,
        aqi_service: AQIService,
        impact_calculator: ImpactCalculator,
        rag_index: KnowledgeBaseIndex,
        llm_client: LLMClient,
        metrics: ObservabilityMetrics,
    ) -> None:
        """Wire dependencies via explicit DI for testability and swappability."""
        self.settings = settings
        self.aqi_service = aqi_service
        self.impact_calculator = impact_calculator
        self.rag_index = rag_index
        self.llm_client = llm_client
        self.metrics = metrics
        self.tools = ToolDispatcher(
            aqi_service=aqi_service,
            impact_calculator=impact_calculator,
            rag_index=rag_index,
        )
        self._plan_cache: TTLCache[DailyPlanResponse] = TTLCache(
            ttl_seconds=settings.plan_cache_ttl_seconds,
            max_entries=settings.plan_cache_max_entries,
        )

    @staticmethod
    def _build_plan_cache_key(aqi_data: AQIData, profile: HouseholdProfile) -> str:
        """Build a location-, band-, and profile-isolated cache key."""
        location_scope = (
            "delhi-ncr"
            if is_delhi_ncr_location(aqi_data.location_name)
            else aqi_data.location_name.strip().lower()[:MAX_LOCATION_SCOPE_CHARS]
        )
        return stable_hash(
            {
                "location_scope": location_scope,
                "aqi_band": aqi_data.band.value,
                "profile": profile.cache_fingerprint(),
            }
        )

    async def _generate_or_fallback_draft(
        self,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
        kb_snippets: list[str],
    ) -> tuple[LLMPlanDraft, list[dict[str, str]], LLMUsage]:
        """Request Gemini structured plan draft, falling back cleanly on error."""
        try:
            draft, search_advisories, usage = await self.llm_client.generate_structured_plan(
                aqi_data=aqi_data,
                profile=profile,
                kb_snippets=kb_snippets,
                tools=self.tools,
            )
            if not validate_semi_detailed_draft(draft):
                raise ValueError("Draft violated SEMI-DETAILED item bounds")
            return draft, search_advisories, usage
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "plan_llm_fallback", **sanitize_error_details(exc))
            return (
                build_rule_based_draft(aqi_data=aqi_data, profile=profile),
                [],
                LLMUsage(mode="rule_fallback"),
            )

    async def generate_daily_plan(self, request: DailyPlanRequest) -> DailyPlanResponse:
        """Return personalized Clean Air Plan with TTL caching and graceful degradation."""
        started = time.perf_counter()
        aqi_data = await self.aqi_service.get_aqi(
            query=request.location,
            lat=request.lat,
            lon=request.lon,
        )
        cache_key = self._build_plan_cache_key(aqi_data, request.profile)
        cached = self._plan_cache.get(cache_key)
        if cached is not None:
            latency_ms = (time.perf_counter() - started) * 1000
            self.metrics.record_request(latency_ms=latency_ms, cache_hit=True)
            log_event(
                logger,
                "plan_served_cache",
                band=aqi_data.band.value,
                latency_ms=round(latency_ms, 2),
                cache_hit_rate=self._plan_cache.hit_rate,
            )
            return cached.model_copy(update={"aqi_data": aqi_data, "cache_hit": True})

        kb_hits = self.rag_index.search(
            f"{aqi_data.band_label_en} AQI routine indoor hacks "
            f"{request.profile.cooking_fuel.value}",
            top_k=4,
            location=request.location,
        )
        draft, search_advisories, usage = await self._generate_or_fallback_draft(
            aqi_data=aqi_data,
            profile=request.profile,
            kb_snippets=[hit.excerpt for hit in kb_hits],
        )
        plan = enrich_plan_draft(
            calculator=self.impact_calculator,
            draft=draft,
            aqi_data=aqi_data,
            profile=request.profile,
            search_advisories=search_advisories,
            citations=[f"{hit.title} ({hit.source_id})" for hit in kb_hits],
            generation_mode=usage.mode,
        )
        self._plan_cache.set(cache_key, plan)

        latency_ms = (time.perf_counter() - started) * 1000
        self.metrics.record_request(
            latency_ms=latency_ms,
            prompt_tokens=usage.prompt_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cached_tokens,
            cache_hit=False,
        )
        log_event(
            logger,
            "plan_generated",
            mode=usage.mode,
            band=aqi_data.band.value,
            latency_ms=round(latency_ms, 2),
            prompt_tokens=usage.prompt_tokens,
            output_tokens=usage.output_tokens,
        )
        return plan

    async def generate_weekly_plan(self, request: DailyPlanRequest) -> WeeklyPlanResponse:
        """Run multi-step agentic planner merging forecast, RAG, and impact math."""
        started = time.perf_counter()
        forecast = await self.aqi_service.get_forecast(
            location=request.location,
            lat=request.lat,
            lon=request.lon,
        )
        is_ncr = is_delhi_ncr_location(forecast.location_name)
        kb_topic = (
            "GRAP stages weekly routine ventilation window"
            if is_ncr
            else "regional AQI weekly routine ventilation window"
        )
        await self.tools.execute("get_knowledge", {"topic": kb_topic}, profile=request.profile)

        commute_imp = self.impact_calculator.calculate_impact(
            "metro_or_carpool_commute", request.profile
        )
        indoor_imp = self.impact_calculator.calculate_impact(
            "indoor_ventilation_timing", request.profile
        )
        cook_imp = self.impact_calculator.calculate_impact(
            "switch_biomass_to_induction", request.profile
        )
        days = build_weekly_day_plans(
            forecast.days,
            language=request.profile.language,
            commute_co2=commute_imp.co2_saved_kg_per_week,
            indoor_impact=indoor_imp,
        )
        combined_exp, total_co2 = self.impact_calculator.aggregate_impacts(
            [commute_imp, indoor_imp, cook_imp]
        )

        latency_ms = (time.perf_counter() - started) * 1000
        self.metrics.record_request(latency_ms=latency_ms)
        log_event(logger, "weekly_plan_generated", latency_ms=round(latency_ms, 2))
        kb_label = "GRAP stages & weekly routine" if is_ncr else "regional AQI & weekly routine"
        return WeeklyPlanResponse(
            tagline=APP_TAGLINES_BY_LANG.get(request.profile.language.value, APP_TAGLINE),
            location_name=forecast.location_name,
            days=days,
            weekly_co2_saved_kg=total_co2,
            weekly_exposure_reduction_pct=combined_exp,
            planner_steps=[
                f"get_forecast('{forecast.location_name}') -> 7-day AQI outlook",
                f"get_knowledge('{kb_label}') -> KB grounded",
                "calculate_impact(commute, ventilation, clean_cooking) -> exact calculator metrics",
                "merge_weekly_plan() -> synthesized 7-day schedule",
            ],
            medical_disclaimer=get_medical_disclaimer(request.profile.language),
            generation_mode="agentic_planner",
        )

    async def _resolve_chat_aqi(self, request: ChatRequest) -> AQIData | None:
        """Resolve valid AQI for Vayu only when location has a verified reading."""
        if request.has_valid_aqi is False or not request.location or not request.location.strip():
            return None
        try:
            return await self.aqi_service.get_aqi(query=request.location)
        except AQIDataUnavailableError as exc:
            log_event(logger, "chat_aqi_unavailable", error=type(exc).__name__)
            return None

    async def _build_honest_chat_fallback(
        self,
        *,
        question: str,
        aqi_data: AQIData | None,
        profile: HouseholdProfile,
        include_web_grounding: bool,
        location: str | None,
    ) -> tuple[str, list[CitationItem]]:
        """Build localized 6-language guidance with an honest AI-unavailable notice."""
        body, search_cites = await build_localized_chat_reply(
            question=question,
            aqi_data=aqi_data,
            profile=profile,
            tools=self.tools,
            include_web_grounding=include_web_grounding,
            location=location,
        )
        prefix = HONEST_AI_FALLBACK_PREFIX_BY_LANG[profile.language]
        return f"{prefix}\n\n{body}", search_cites

    async def answer_chat(self, request: ChatRequest) -> ChatResponse:
        """Handle grounded follow-up Q&A with moderation, RAG, tools, and search separation."""
        started = time.perf_counter()
        decision = moderate_user_input(request.question, max_length=self.settings.max_query_chars)
        disclaimer = get_medical_disclaimer(request.profile.language)
        if not decision.allowed:
            return ChatResponse(
                answer=decision.reason or "Request blocked by safety rules.",
                kb_citations=[],
                search_citations=[],
                medical_disclaimer=disclaimer,
                escalate_to_doctor=False,
                blocked=True,
                generation_mode="guardrail",
            )

        aqi_data = await self._resolve_chat_aqi(request)
        kb_citations = self.rag_index.search(
            decision.sanitized_text, top_k=3, location=request.location
        )
        usage = LLMUsage(mode="rule_fallback")
        try:
            answer, search_citations, usage = await self.llm_client.generate_chat_reply(
                question=decision.sanitized_text,
                aqi_data=aqi_data,
                profile=request.profile,
                kb_citations=kb_citations,
                tools=self.tools,
                include_web_grounding=request.include_web_grounding,
                current_step=request.current_step,
                location=request.location,
            )
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "chat_llm_fallback", **sanitize_error_details(exc))
            answer, search_citations = await self._build_honest_chat_fallback(
                question=decision.sanitized_text,
                aqi_data=aqi_data,
                profile=request.profile,
                include_web_grounding=request.include_web_grounding,
                location=request.location,
            )

        answer = append_medical_escalation(
            answer, is_emergency=decision.is_medical_emergency, language=request.profile.language
        )
        self.metrics.record_request(
            latency_ms=(time.perf_counter() - started) * 1000,
            prompt_tokens=usage.prompt_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cached_tokens,
        )
        return ChatResponse(
            answer=answer,
            kb_citations=kb_citations,
            search_citations=search_citations,
            medical_disclaimer=disclaimer,
            escalate_to_doctor=decision.is_medical_emergency,
            blocked=False,
            generation_mode=usage.mode,
        )

    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[dict[str, Any]]:
        """Yield SSE event dictionaries: metadata, token chunks, and completion."""
        decision = moderate_user_input(request.question, max_length=self.settings.max_query_chars)
        disclaimer = get_medical_disclaimer(request.profile.language)
        if not decision.allowed:
            yield stream_metadata_event(disclaimer=disclaimer, blocked=True)
            yield {"event": "chunk", "data": {"text": decision.reason or "Request blocked."}}
            yield {"event": "done", "data": {"generation_mode": "guardrail"}}
            return

        aqi_data = await self._resolve_chat_aqi(request)
        kb_citations = self.rag_index.search(
            decision.sanitized_text, top_k=3, location=request.location
        )
        active_loc = aqi_data.location_name if aqi_data else request.location
        search_citations = resolve_chat_search_citations(
            decision.sanitized_text.lower(),
            active_loc=active_loc,
            include_web_grounding=request.include_web_grounding,
        )
        yield stream_metadata_event(
            disclaimer=disclaimer,
            kb_citations=kb_citations,
            search_citations=search_citations,
            escalate_to_doctor=decision.is_medical_emergency,
        )

        mode_used = "demo" if self.settings.demo_mode else "gemini"
        try:
            async for token in self.llm_client.stream_chat_reply(
                question=decision.sanitized_text,
                aqi_data=aqi_data,
                profile=request.profile,
                kb_citations=kb_citations,
                tools=self.tools,
                include_web_grounding=request.include_web_grounding,
                current_step=request.current_step,
                location=request.location,
            ):
                yield {"event": "chunk", "data": {"text": token}}
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "chat_stream_fallback", **sanitize_error_details(exc))
            mode_used = "rule_fallback"
            fallback_text, _ = await self._build_honest_chat_fallback(
                question=decision.sanitized_text,
                aqi_data=aqi_data,
                profile=request.profile,
                include_web_grounding=request.include_web_grounding,
                location=request.location,
            )
            yield {"event": "chunk", "data": {"text": fallback_text}}

        if decision.is_medical_emergency:
            escalation = append_medical_escalation(
                "", is_emergency=True, language=request.profile.language
            )
            yield {"event": "chunk", "data": {"text": escalation}}
        yield {"event": "done", "data": {"generation_mode": mode_used}}
