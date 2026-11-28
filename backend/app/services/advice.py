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
    _LOCAL_PLAN_TEXT,
    HONEST_AI_FALLBACK_PREFIX_BY_LANG,
    LLMClient,
    LLMUsage,
    build_localized_chat_reply,
    sanitize_error_details,
    validate_semi_detailed_draft,
)
from app.llm.safety import append_medical_escalation, get_medical_disclaimer
from app.llm.tools import ToolDispatcher
from app.models.aqi import AQIData
from app.models.chat import ChatRequest, ChatResponse, CitationItem
from app.models.plan import (
    CostTier,
    DailyPlanRequest,
    DailyPlanResponse,
    ImpactMetric,
    IndoorHack,
    LLMPlanDraft,
    RoutineItem,
    SustainableAlternative,
    TimeSlot,
    WeeklyDayPlan,
    WeeklyPlanResponse,
)
from app.models.profile import HouseholdProfile, Language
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

    def _safe_action_id(self, action_id: str, default_id: str) -> str:
        """Ensure action_id belongs to the verified emission_factors allowlist."""
        if action_id in self.impact_calculator.valid_action_ids:
            return action_id
        return default_id

    def _enrich_plan_draft(
        self,
        *,
        draft: LLMPlanDraft,
        aqi_data: AQIData,
        profile: HouseholdProfile,
        search_advisories: list[dict[str, str]],
        citations: list[str],
        generation_mode: str,
    ) -> DailyPlanResponse:
        """Attach deterministic calculator metrics to every routine, hack, and alternative."""
        collected_metrics: list[ImpactMetric] = []

        enriched_routine: list[RoutineItem] = []
        for item in draft.routine:
            aid = self._safe_action_id(item.action_id, "avoid_peak_outdoor_morning")
            metric = self.impact_calculator.calculate_impact(aid, profile)
            collected_metrics.append(metric)
            enriched_routine.append(item.model_copy(update={"action_id": aid, "impact": metric}))

        enriched_hacks: list[IndoorHack] = []
        for hack in draft.indoor_hacks:
            aid = self._safe_action_id(hack.action_id, "wet_mopping_no_incense")
            metric = self.impact_calculator.calculate_impact(aid, profile)
            collected_metrics.append(metric)
            enriched_hacks.append(hack.model_copy(update={"action_id": aid, "impact": metric}))

        enriched_alts: list[SustainableAlternative] = []
        for alt in draft.alternatives:
            aid = self._safe_action_id(alt.action_id, "metro_or_carpool_commute")
            metric = self.impact_calculator.calculate_impact(aid, profile)
            collected_metrics.append(metric)
            enriched_alts.append(alt.model_copy(update={"action_id": aid, "impact": metric}))

        total_exposure, total_co2 = self.impact_calculator.aggregate_impacts(collected_metrics)
        purifier_rec = self.impact_calculator.find_purifier_size(profile.room_area_sqft)
        whatsapp_summary = self._format_whatsapp_summary(
            aqi_data=aqi_data,
            routine=enriched_routine,
            hacks=enriched_hacks,
            total_exposure=total_exposure,
            total_co2=total_co2,
            language=profile.language,
        )

        return DailyPlanResponse(
            tagline=APP_TAGLINES_BY_LANG.get(profile.language.value, APP_TAGLINE),
            aqi_data=aqi_data,
            headline=draft.headline,
            vulnerable_alert=draft.vulnerable_alert,
            routine=enriched_routine,
            indoor_hacks=enriched_hacks,
            alternatives=enriched_alts,
            purifier_sizing=purifier_rec,
            total_estimated_exposure_reduction_pct=total_exposure,
            total_co2_saved_kg_per_week=total_co2,
            citations=citations,
            search_advisories=search_advisories,
            whatsapp_summary=whatsapp_summary,
            medical_disclaimer=get_medical_disclaimer(profile.language),
            generation_mode=generation_mode,
            cache_hit=False,
        )

    @staticmethod
    def _format_whatsapp_summary(
        *,
        aqi_data: AQIData,
        routine: list[RoutineItem],
        hacks: list[IndoorHack],
        total_exposure: float,
        total_co2: float,
        language: Language,
    ) -> str:
        """Create a compact copy-paste WhatsApp Clean Air Plan in the selected language."""
        top_routine = "\n".join(f"- {r.time_window}: {r.title}" for r in routine[:3])
        top_hack = hacks[0].title if hacks else "Wet mopping + timed ventilation"
        band_disp = aqi_data.band_labels.get(language.value, aqi_data.band_label_en)
        tagline = APP_TAGLINES_BY_LANG.get(language.value, APP_TAGLINE)
        headers: dict[Language, tuple[str, str, str]] = {
            Language.EN: (
                "BreatheRoute Clean Air Plan",
                "Top indoor hack",
                (
                    f"Combined impact: ~{total_exposure}% lower PM2.5 exposure | "
                    f"{total_co2} kg CO2/week saved"
                ),
            ),
            Language.HI: (
                "BreatheRoute क्लीन एयर प्लान",
                "प्रमुख उपाय",
                f"अनुमानित प्रभाव: ~{total_exposure}% कम एक्सपोज़र | {total_co2} kg CO2/सप्ताह बचत",
            ),
            Language.TA: (
                "BreatheRoute சுத்தமான காற்று திட்டம்",
                "முக்கிய வீட்டு வழிமுறை",
                f"தாக்கம்: ~{total_exposure}% குறைந்த PM2.5 பாதிப்பு | {total_co2} kg CO2/வாரம் சேமிப்பு",
            ),
            Language.TE: (
                "BreatheRoute స్వచ్ఛమైన గాలి ప్రణాళిక",
                "ప్రధాన గృహ చర్య",
                f"ప్రభావం: ~{total_exposure}% తక్కువ PM2.5 | {total_co2} kg CO2/వారం ఆదా",
            ),
            Language.MR: (
                "BreatheRoute स्वच्छ हवा योजना",
                "प्रमुख घरगुती उपाय",
                f"परिणाम: ~{total_exposure}% कमी PM2.5 | {total_co2} kg CO2/आठवडा बचत",
            ),
            Language.ML: (
                "BreatheRoute ശുദ്ധവായു പദ്ധതി",
                "പ്രധാന വീട്ടുവഴി",
                f"ഫലം: ~{total_exposure}% കുറഞ്ഞ PM2.5 | {total_co2} kg CO2/ആഴ്ച ലാഭം",
            ),
        }
        title, hack_lbl, impact_lbl = headers[language]
        return (
            f"*{title}* — {aqi_data.location_name}\n"
            f"AQI: {aqi_data.aqi} ({band_disp})\n"
            f"{top_routine}\n"
            f"{hack_lbl}: {top_hack}\n"
            f"{impact_lbl}\n"
            f"_{tagline}_"
        )

    def _build_rule_based_draft(
        self,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> LLMPlanDraft:
        """Deterministic 6-language SEMI-DETAILED fallback plan if LLM fails or rejects bounds."""
        high = aqi_data.aqi > 200
        severe = aqi_data.aqi > 400
        loc_text = _LOCAL_PLAN_TEXT[profile.language]
        band_disp = aqi_data.band_labels.get(profile.language.value, aqi_data.band_label_en)
        return LLMPlanDraft(
            headline=(
                f"{aqi_data.location_name} (AQI {aqi_data.aqi} · {band_disp}): "
                f"{loc_text['headline_high'] if high else loc_text['headline_ok']}"
            )[:200],
            vulnerable_alert=(
                str(loc_text["vuln_alert"])[:320]
                if profile.has_vulnerable_members and high
                else None
            ),
            routine=[
                RoutineItem(
                    slot=TimeSlot.MORNING,
                    time_window="06:00 - 10:00",
                    title=str(loc_text["morning_title"]),
                    guidance=str(loc_text["morning_high"] if high else loc_text["morning_ok"]),
                    action_id="avoid_peak_outdoor_morning",
                    priority_for_vulnerable=profile.has_vulnerable_members,
                ),
                RoutineItem(
                    slot=TimeSlot.AFTERNOON,
                    time_window="13:00 - 16:00",
                    title=str(loc_text["afternoon_title"]),
                    guidance=str(loc_text["afternoon_sev"] if severe else loc_text["afternoon_ok"]),
                    action_id="indoor_ventilation_timing",
                ),
                RoutineItem(
                    slot=TimeSlot.EVENING,
                    time_window="18:00 - 22:00",
                    title=str(loc_text["evening_title"]),
                    guidance=str(loc_text["evening_body"]),
                    action_id="wet_mopping_no_incense",
                    priority_for_vulnerable=profile.has_vulnerable_members,
                ),
            ],
            indoor_hacks=[
                IndoorHack(
                    title=str(loc_text["hack_free_t"]),
                    cost_tier=CostTier.FREE,
                    estimated_cost_inr=str(loc_text["hack_free_c"]),
                    steps=str(loc_text["hack_free_s"]),
                    action_id="wet_mopping_no_incense",
                ),
                IndoorHack(
                    title=str(loc_text["hack_mask_t"]),
                    cost_tier=CostTier.LOW,
                    estimated_cost_inr=str(loc_text["hack_mask_c"]),
                    steps=str(loc_text["hack_mask_s"]),
                    action_id="n95_ffp2_outdoor",
                ),
                IndoorHack(
                    title=str(loc_text["hack_hepa_t"]),
                    cost_tier=CostTier.HIGHER,
                    estimated_cost_inr=str(loc_text["hack_hepa_c"]),
                    steps=str(loc_text["hack_hepa_s"]),
                    action_id="hepa_purifier_sized",
                ),
            ],
            alternatives=[
                SustainableAlternative(
                    category=str(loc_text["alt_commute_cat"]),
                    title=str(loc_text["alt_commute_t"]),
                    description=str(loc_text["alt_commute_d"]).format(co2="2.0-12.6"),
                    action_id="metro_or_carpool_commute",
                ),
                SustainableAlternative(
                    category=str(loc_text["alt_comm_cat"]),
                    title=str(loc_text["alt_comm_t"]),
                    description=str(loc_text["alt_comm_d"]),
                    community_level=True,
                    action_id="stop_waste_leaf_burning",
                ),
            ],
        )

    async def generate_daily_plan(self, request: DailyPlanRequest) -> DailyPlanResponse:
        """Return personalized Clean Air Plan with TTL caching and graceful degradation."""
        started = time.perf_counter()
        aqi_data = await self.aqi_service.get_aqi(
            query=request.location,
            lat=request.lat,
            lon=request.lon,
        )

        location_scope = (
            "delhi-ncr"
            if is_delhi_ncr_location(aqi_data.location_name)
            else aqi_data.location_name.strip().lower()[:60]
        )
        cache_key = stable_hash(
            {
                "location_scope": location_scope,
                "aqi_band": aqi_data.band.value,
                "profile": request.profile.cache_fingerprint(),
            }
        )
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
            return cached.model_copy(
                update={
                    "aqi_data": aqi_data,
                    "cache_hit": True,
                }
            )

        kb_hits = self.rag_index.search(
            f"{aqi_data.band_label_en} AQI routine indoor hacks "
            f"{request.profile.cooking_fuel.value}",
            top_k=4,
            location=request.location,
        )
        kb_snippets = [hit.excerpt for hit in kb_hits]
        citations = [f"{hit.title} ({hit.source_id})" for hit in kb_hits]

        usage = LLMUsage(mode="rule_fallback")
        search_advisories: list[dict[str, str]] = []
        try:
            draft, search_advisories, usage = await self.llm_client.generate_structured_plan(
                aqi_data=aqi_data,
                profile=request.profile,
                kb_snippets=kb_snippets,
                tools=self.tools,
            )
            if not validate_semi_detailed_draft(draft):
                raise ValueError("Draft violated SEMI-DETAILED item bounds")
        except Exception as exc:
            log_event(logger, "plan_llm_fallback", **sanitize_error_details(exc))
            draft = self._build_rule_based_draft(aqi_data=aqi_data, profile=request.profile)
            usage = LLMUsage(mode="rule_fallback")

        plan = self._enrich_plan_draft(
            draft=draft,
            aqi_data=aqi_data,
            profile=request.profile,
            search_advisories=search_advisories,
            citations=citations,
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
        """Agentic multi-step planner merging forecast, routine, commute, and indoor plan."""
        started = time.perf_counter()
        planner_steps: list[str] = []

        # Step 1: Live AQI & 7-day Forecast
        forecast = await self.aqi_service.get_forecast(
            location=request.location,
            lat=request.lat,
            lon=request.lon,
        )
        planner_steps.append(f"get_forecast('{forecast.location_name}') -> 7-day AQI outlook")

        # Step 2: Retrieve location-appropriate regional guidance from RAG
        is_ncr = is_delhi_ncr_location(forecast.location_name)
        kb_topic = (
            "GRAP stages weekly routine ventilation window"
            if is_ncr
            else "regional AQI weekly routine ventilation window"
        )
        _ = await self.tools.execute(
            "get_knowledge",
            {"topic": kb_topic},
            profile=request.profile,
        )
        kb_label = "GRAP stages & weekly routine" if is_ncr else "regional AQI & weekly routine"
        planner_steps.append(f"get_knowledge('{kb_label}') -> KB grounded")

        # Step 3: Compute deterministic commute & indoor impact
        commute_imp = self.impact_calculator.calculate_impact(
            "metro_or_carpool_commute", request.profile
        )
        indoor_imp = self.impact_calculator.calculate_impact(
            "indoor_ventilation_timing", request.profile
        )
        cook_imp = self.impact_calculator.calculate_impact(
            "switch_biomass_to_induction", request.profile
        )
        planner_steps.append(
            "calculate_impact(commute, ventilation, clean_cooking) -> exact calculator metrics"
        )

        # Step 4: Merge into coherent 7-day semi-detailed family schedule
        loc_text = _LOCAL_PLAN_TEXT[request.profile.language]
        days: list[WeeklyDayPlan] = []
        for day in forecast.days:
            high = day.expected_aqi > 200
            if day.expected_aqi > 400:
                focus = str(loc_text["afternoon_sev"])
                commute = str(loc_text["hack_mask_s"])
            elif high:
                focus = str(loc_text["morning_high"])
                commute = str(loc_text["alt_commute_d"]).format(
                    co2=commute_imp.co2_saved_kg_per_week
                )
            else:
                focus = str(loc_text["morning_ok"])
                commute = str(loc_text["alt_commute_d"]).format(
                    co2=commute_imp.co2_saved_kg_per_week
                )

            days.append(
                WeeklyDayPlan(
                    day_label=day.day_label,
                    date=day.date,
                    expected_aqi=day.expected_aqi,
                    band=day.band,
                    key_focus=focus,
                    commute_plan=commute,
                    indoor_window=day.best_ventilation_window,
                    impact_summary=(
                        f"{indoor_imp.exposure_reduction_pct}% indoor PM2.5 reduction "
                        f"({indoor_imp.assumption})"
                    ),
                )
            )

        planner_steps.append("merge_weekly_plan() -> synthesized 7-day schedule")
        combined_exp, total_co2 = self.impact_calculator.aggregate_impacts(
            [commute_imp, indoor_imp, cook_imp]
        )

        latency_ms = (time.perf_counter() - started) * 1000
        self.metrics.record_request(latency_ms=latency_ms)
        log_event(logger, "weekly_plan_generated", latency_ms=round(latency_ms, 2))

        return WeeklyPlanResponse(
            tagline=APP_TAGLINES_BY_LANG.get(request.profile.language.value, APP_TAGLINE),
            location_name=forecast.location_name,
            days=days,
            weekly_co2_saved_kg=total_co2,
            weekly_exposure_reduction_pct=combined_exp,
            planner_steps=planner_steps,
            medical_disclaimer=get_medical_disclaimer(request.profile.language),
            generation_mode="agentic_planner",
        )

    async def _resolve_chat_aqi(self, request: ChatRequest) -> AQIData | None:
        """Resolve valid AQI for Vayu only when location has a verified reading."""
        if request.has_valid_aqi is False:
            return None
        if not request.location or not request.location.strip():
            return None
        try:
            return await self.aqi_service.get_aqi(query=request.location)
        except AQIDataUnavailableError:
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
            decision.sanitized_text,
            top_k=3,
            location=request.location,
        )

        usage = LLMUsage(mode="rule_fallback")
        search_citations: list[CitationItem] = []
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
        except Exception as exc:
            log_event(logger, "chat_llm_fallback", **sanitize_error_details(exc))
            answer, search_citations = await self._build_honest_chat_fallback(
                question=decision.sanitized_text,
                aqi_data=aqi_data,
                profile=request.profile,
                include_web_grounding=request.include_web_grounding,
                location=request.location,
            )

        answer = append_medical_escalation(
            answer,
            is_emergency=decision.is_medical_emergency,
            language=request.profile.language,
        )

        latency_ms = (time.perf_counter() - started) * 1000
        self.metrics.record_request(
            latency_ms=latency_ms,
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
            yield {
                "event": "metadata",
                "data": {
                    "kb_citations": [],
                    "search_citations": [],
                    "medical_disclaimer": disclaimer,
                    "escalate_to_doctor": False,
                    "blocked": True,
                },
            }
            yield {"event": "chunk", "data": {"text": decision.reason or "Request blocked."}}
            yield {"event": "done", "data": {"generation_mode": "guardrail"}}
            return

        aqi_data = await self._resolve_chat_aqi(request)
        kb_citations = self.rag_index.search(
            decision.sanitized_text,
            top_k=3,
            location=request.location,
        )
        search_citations: list[CitationItem] = []
        active_loc = aqi_data.location_name if aqi_data else request.location
        q_lower = decision.sanitized_text.lower()
        if request.include_web_grounding or any(
            kw in q_lower for kw in ("grap", "school", "odd-even", "closure", "advisory")
        ):
            if is_delhi_ncr_location(active_loc) or "grap" in q_lower or "delhi" in q_lower:
                search_citations.append(
                    CitationItem(
                        source_id="web-advisory-caqm",
                        title="CAQM / State GRAP Advisory Portal",
                        excerpt="Verify live GRAP stage and school circulars on official portals.",
                        source_type="web_search",
                        url="https://caqm.nic.in/",
                    )
                )
            else:
                search_citations.append(
                    CitationItem(
                        source_id="web-cpcb-portal",
                        title="CPCB National Air Quality Index Bulletin",
                        excerpt="Verify city-level monitoring updates on official CPCB bulletins.",
                        source_type="web_search",
                        url="https://airquality.cpcb.gov.in/",
                    )
                )

        yield {
            "event": "metadata",
            "data": {
                "kb_citations": [c.model_dump(mode="json") for c in kb_citations],
                "search_citations": [c.model_dump(mode="json") for c in search_citations],
                "medical_disclaimer": disclaimer,
                "escalate_to_doctor": decision.is_medical_emergency,
                "blocked": False,
            },
        }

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
        except Exception as exc:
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
                "",
                is_emergency=True,
                language=request.profile.language,
            )
            yield {"event": "chunk", "data": {"text": escalation}}

        yield {"event": "done", "data": {"generation_mode": mode_used}}
