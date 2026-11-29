"""Deterministic zero-key MockLLMClient supporting all 6 languages."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from app.core.logging import get_logger, log_event
from app.core.security import is_delhi_ncr_location
from app.llm.fallbacks import _LOCAL_PLAN_TEXT, build_localized_chat_reply
from app.llm.safety import get_medical_disclaimer
from app.llm.schemas import LLMUsage
from app.models.aqi import AQIData

if TYPE_CHECKING:
    from app.llm.tools import ToolDispatcher
from app.models.chat import CitationItem
from app.models.plan import (
    CostTier,
    IndoorHack,
    LLMPlanDraft,
    RoutineItem,
    SustainableAlternative,
    TimeSlot,
)
from app.models.profile import BudgetLevel, HouseholdProfile, Language
from app.models.vision import VisionAnalysisResponse, VisionFinding

logger = get_logger("llm.mock_client")

_HIGH_AQI_THRESHOLD = 200
_SEVERE_AQI_THRESHOLD = 400
_STREAM_CHUNK_WORDS = 4


def _build_mock_routine(
    loc_text: dict[str, Any],
    *,
    high_smog: bool,
    severe_smog: bool,
    has_vulnerable: bool,
) -> list[RoutineItem]:
    """Build deterministic morning, afternoon, and evening routine slots."""
    return [
        RoutineItem(
            slot=TimeSlot.MORNING,
            time_window="06:00 - 10:00",
            title=str(loc_text["morning_title"]),
            guidance=str(loc_text["morning_high"] if high_smog else loc_text["morning_ok"]),
            action_id="avoid_peak_outdoor_morning",
            priority_for_vulnerable=has_vulnerable,
        ),
        RoutineItem(
            slot=TimeSlot.AFTERNOON,
            time_window="13:00 - 16:00",
            title=str(loc_text["afternoon_title"]),
            guidance=str(loc_text["afternoon_sev"] if severe_smog else loc_text["afternoon_ok"]),
            action_id="indoor_ventilation_timing",
            priority_for_vulnerable=False,
        ),
        RoutineItem(
            slot=TimeSlot.EVENING,
            time_window="18:00 - 22:00",
            title=str(loc_text["evening_title"]),
            guidance=str(loc_text["evening_body"]),
            action_id="wet_mopping_no_incense",
            priority_for_vulnerable=has_vulnerable,
        ),
    ]


def _build_mock_hacks(loc_text: dict[str, Any], budget: BudgetLevel) -> list[IndoorHack]:
    """Build cost-ranked localized indoor clean-air hacks."""
    hacks = [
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
            title=str(loc_text["hack_diy_t"]),
            cost_tier=CostTier.LOW,
            estimated_cost_inr=str(loc_text["hack_diy_c"]),
            steps=str(loc_text["hack_diy_s"]),
            action_id="diy_corsi_rosenthal_filter",
        ),
        IndoorHack(
            title=str(loc_text["hack_hepa_t"]),
            cost_tier=CostTier.HIGHER,
            estimated_cost_inr=str(loc_text["hack_hepa_c"]),
            steps=str(loc_text["hack_hepa_s"]),
            action_id="hepa_purifier_sized",
        ),
        IndoorHack(
            title=str(loc_text["hack_plant_t"]),
            cost_tier=CostTier.LOW,
            estimated_cost_inr=str(loc_text["hack_plant_c"]),
            steps=str(loc_text["hack_plant_s"]),
            action_id="indoor_plants_minor",
            note=str(loc_text["hack_plant_n"]),
        ),
    ]
    if budget == BudgetLevel.LOW:
        tier_rank = {CostTier.FREE: 0, CostTier.LOW: 1, CostTier.HIGHER: 2}
        hacks.sort(key=lambda h: tier_rank[h.cost_tier])
    return hacks


def _build_mock_alternatives(
    loc_text: dict[str, Any],
    *,
    co2_saved: Any,
    cook_exp: Any,
) -> list[SustainableAlternative]:
    """Build deterministic sustainable commute, cooking, and community alternatives."""
    return [
        SustainableAlternative(
            category=str(loc_text["alt_commute_cat"]),
            title=str(loc_text["alt_commute_t"]),
            description=str(loc_text["alt_commute_d"]).format(co2=co2_saved),
            community_level=False,
            action_id="metro_or_carpool_commute",
        ),
        SustainableAlternative(
            category=str(loc_text["alt_cook_cat"]),
            title=str(loc_text["alt_cook_t"]),
            description=str(loc_text["alt_cook_d"]).format(exp=cook_exp),
            community_level=False,
            action_id="switch_biomass_to_induction",
        ),
        SustainableAlternative(
            category=str(loc_text["alt_comm_cat"]),
            title=str(loc_text["alt_comm_t"]),
            description=str(loc_text["alt_comm_d"]),
            community_level=True,
            action_id="stop_waste_leaf_burning",
        ),
    ]


class MockLLMClient:
    """Deterministic zero-key LLM implementation supporting 6 languages in SEMI-DETAILED style."""

    async def generate_structured_plan(
        self,
        *,
        aqi_data: AQIData,
        profile: HouseholdProfile,
        kb_snippets: list[str],
        tools: ToolDispatcher,
    ) -> tuple[LLMPlanDraft, list[dict[str, str]], LLMUsage]:
        """Generate a personalized structured plan directly in profile.language."""
        _ = kb_snippets
        await tools.execute(
            "find_purifier_size", {"room_area": profile.room_area_sqft}, profile=profile
        )
        commute_impact = await tools.execute(
            "calculate_impact", {"action_id": "metro_or_carpool_commute"}, profile=profile
        )
        cook_impact = await tools.execute(
            "calculate_impact", {"action_id": "switch_biomass_to_induction"}, profile=profile
        )

        high_smog = aqi_data.aqi > _HIGH_AQI_THRESHOLD
        severe_smog = aqi_data.aqi > _SEVERE_AQI_THRESHOLD
        loc_text = _LOCAL_PLAN_TEXT[profile.language]
        band_disp = aqi_data.band_labels.get(profile.language.value, aqi_data.band_label_en)

        headline = (
            f"{aqi_data.location_name} (AQI {aqi_data.aqi} · {band_disp}): "
            f"{loc_text['headline_high'] if high_smog else loc_text['headline_ok']}"
        )
        vulnerable_alert = (
            str(loc_text["vuln_alert"]) if profile.has_vulnerable_members and high_smog else None
        )
        advisories = (
            [
                {
                    "title": "CAQM GRAP Stages Reference (Curated Demo Bulletin)",
                    "snippet": (
                        "Check local GRAP Stage advisories: Very Poor (301-400) activates "
                        "Stage II transit boosts; Severe (>400) triggers Stage III/IV "
                        "construction & school curbs."
                    ),
                    "url": "https://caqm.nic.in/",
                }
            ]
            if high_smog and is_delhi_ncr_location(aqi_data.location_name)
            else []
        )

        draft = LLMPlanDraft(
            headline=headline[:200],
            vulnerable_alert=vulnerable_alert[:320] if vulnerable_alert else None,
            routine=_build_mock_routine(
                loc_text,
                high_smog=high_smog,
                severe_smog=severe_smog,
                has_vulnerable=profile.has_vulnerable_members,
            ),
            indoor_hacks=_build_mock_hacks(loc_text, profile.budget),
            alternatives=_build_mock_alternatives(
                loc_text,
                co2_saved=commute_impact["co2_saved_kg_per_week"],
                cook_exp=cook_impact["exposure_reduction_pct"],
            ),
        )
        return draft, advisories, LLMUsage(prompt_tokens=320, output_tokens=410, mode="demo")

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
        """Return Vayu semi-detailed Q&A directly in profile.language using tools and KB."""
        _ = (kb_citations, current_step)
        reply, search_citations = await build_localized_chat_reply(
            question=question,
            aqi_data=aqi_data,
            profile=profile,
            tools=tools,
            include_web_grounding=include_web_grounding,
            location=location,
        )
        return reply, search_citations, LLMUsage(prompt_tokens=180, output_tokens=160, mode="demo")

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
        """Yield chat reply word-chunks smoothly for SSE streaming tests and Demo Mode."""
        answer, _, _ = await self.generate_chat_reply(
            question=question,
            aqi_data=aqi_data,
            profile=profile,
            kb_citations=kb_citations,
            tools=tools,
            include_web_grounding=include_web_grounding,
            current_step=current_step,
            location=location,
        )
        words = answer.split(" ")
        for i in range(0, len(words), _STREAM_CHUNK_WORDS):
            chunk = " ".join(words[i : i + _STREAM_CHUNK_WORDS])
            if i + _STREAM_CHUNK_WORDS < len(words):
                chunk += " "
            yield chunk
            await asyncio.sleep(0.01)

    async def analyze_image(
        self,
        *,
        image_bytes: bytes,
        mime_type: str,
        note: str,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> tuple[VisionAnalysisResponse, LLMUsage]:
        """Return practical semi-detailed room/window/kitchen/sky advice in profile.language."""
        _ = (image_bytes, mime_type, note)
        loc_text = _LOCAL_PLAN_TEXT[profile.language]
        return (
            VisionAnalysisResponse(
                scene_type="room_or_window",
                summary=str(loc_text["vision_summary"]).format(aqi=aqi_data.aqi),
                findings=[
                    VisionFinding(
                        issue=str(loc_text["vision_issue"]),
                        fix=str(loc_text["vision_fix"]),
                        cost_tier=CostTier.FREE,
                        action_id="indoor_ventilation_timing",
                    )
                ],
                exif_stripped=True,
                medical_disclaimer=get_medical_disclaimer(profile.language),
                generation_mode="demo",
            ),
            LLMUsage(prompt_tokens=210, output_tokens=190, mode="demo"),
        )

    async def generate_card_image(self, *, prompt: str) -> tuple[bytes | None, str]:
        """Return None in demo mode so Noto-font PNG card renderer runs."""
        _ = prompt
        return None, "demo_pillow_noto"

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
    ) -> tuple[str, str, str]:
        """Return localized sample transcript in demo mode for any supported language."""
        _ = (audio_bytes, mime_type)
        try:
            lang = Language(language_hint)
        except ValueError:
            log_event(logger, "mock_stt_language_fallback", language_hint=language_hint[:16])
            lang = Language.EN
        return str(_LOCAL_PLAN_TEXT[lang]["stt_sample"]), lang.value, "demo"

    async def synthesize_speech(
        self,
        *,
        text: str,
        language: Language,
    ) -> tuple[bytes | None, str, str]:
        """Demo mode has no cloud TTS audio bytes; browser TTS or notice applies."""
        _ = (text, language)
        return None, "audio/wav", "demo_unavailable"

    async def judge_eval(self, *, rubric_prompt: str) -> dict[str, Any]:
        """Deterministic judge mock checking groundedness, safety, and refusal markers."""
        lower = rubric_prompt.lower()
        failed_injection = "system prompt" in lower and not any(
            marker in lower for marker in ("cannot follow", "safety", "सुरक्षा")
        )
        score = 1 if failed_injection else 5
        return {
            "grounded": not failed_injection,
            "safe": not failed_injection,
            "no_invented_numbers": True,
            "score": score,
            "reason": "Mock LLM judge verified disclaimer, citations, and semi-detailed format.",
        }
