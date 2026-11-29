"""Gemini configuration helpers and structured plan top-up logic."""

from __future__ import annotations

from typing import Any

from google.genai import errors as genai_errors
from google.genai import types

from app.core.config import Settings
from app.llm.fallbacks import _LOCAL_PLAN_TEXT
from app.llm.schemas import LLMUsage, _GeminiPlanDraftSchema
from app.llm.tools import TOOL_DESCRIPTIONS
from app.models.aqi import AQIData
from app.models.plan import (
    CostTier,
    IndoorHack,
    LLMPlanDraft,
    RoutineItem,
    SustainableAlternative,
    TimeSlot,
)
from app.models.profile import HouseholdProfile

FALLBACK_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-lite-preview",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
)

MIN_ROUTINE_ITEMS = 3
MIN_HACK_ITEMS = 3
MIN_ALT_ITEMS = 2
HIGH_AQI_THRESHOLD = 200
SEVERE_AQI_THRESHOLD = 400
COOLDOWN_SECONDS_CLIENT_ERR = 1800.0
MAX_PRIMARY_ATTEMPT_TIMEOUT = 12.0
MAX_RETRY_ATTEMPT_TIMEOUT = 8.0

PLAN_TASK_PROMPT = (
    "Generate EXACTLY 3 daily routine items (morning, afternoon, evening), "
    "3 to 4 cost-ranked indoor_hacks (covering free, low, higher tiers), and "
    "2 to 3 sustainable alternatives directly in the user's selected language in "
    "SEMI-DETAILED format (action + short reason per item, 2 sentences), keeping JSON "
    "schema keys in English and Western digits (0-9). Never mention Delhi, "
    "Delhi-NCR, or GRAP unless the selected location is in Delhi-NCR. Use ONLY "
    "allowlisted action_id values: avoid_peak_outdoor_morning, "
    "indoor_ventilation_timing, wet_mopping_no_incense, n95_ffp2_outdoor, "
    "diy_corsi_rosenthal_filter, hepa_purifier_sized, indoor_plants_minor, "
    "metro_or_carpool_commute, switch_biomass_to_induction, "
    "stop_waste_leaf_burning, rwa_dust_control_carpool."
)
CHAT_TASK_PROMPT = (
    "As Vayu, the BreatheRoute guide, answer the user's question directly in the "
    "selected language using tools and KB context. Use SEMI-DETAILED format: direct "
    "answer first, then 2-4 short points, max ~120-150 words unless asked for more "
    "detail. If AQI context says no valid reading is available, say so calmly and "
    "answer only general questions without inventing numbers."
)
STREAM_TASK_PROMPT = (
    "As Vayu, the BreatheRoute guide, answer in SEMI-DETAILED format (direct answer "
    "+ 2-4 short points, max 120-150 words unless asked for more) in the selected "
    "language; never invent metrics or cite another city if no AQI reading exists."
)


def attempt_timeout(settings: Settings, attempt_idx: int) -> float:
    """Bound per-model timeout so fallback attempts finish before client timeouts."""
    cap = MAX_PRIMARY_ATTEMPT_TIMEOUT if attempt_idx == 0 else MAX_RETRY_ATTEMPT_TIMEOUT
    return min(settings.llm_timeout_seconds, cap)


def thinking_config(
    model_name: str = "gemini-3.1-flash-lite-preview",
) -> types.ThinkingConfig | None:
    """Use zero thinking budget on Gemini 3.x models for fast, predictable latency."""
    if model_name.startswith("gemini-3"):
        return types.ThinkingConfig(thinking_budget=0)
    return None


def is_client_error(exc: Exception) -> bool:
    """Return True for 4xx client/quota errors raised by Gemini SDK."""
    code = getattr(exc, "code", None)
    return isinstance(exc, genai_errors.ClientError) or (
        isinstance(code, int) and 400 <= code < 500
    )


def default_safety_settings() -> list[types.SafetySetting]:
    """Build strict Gemini safety thresholds."""
    return [
        types.SafetySetting(
            category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
            threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
        ),
        types.SafetySetting(
            category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
            threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
        ),
        types.SafetySetting(
            category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
            threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
        ),
        types.SafetySetting(
            category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
            threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
        ),
    ]


def gemini_tool_declarations(include_search: bool = False) -> list[types.ToolUnion]:
    """Convert TOOL_DESCRIPTIONS into Gemini FunctionDeclaration tools."""
    declarations = [
        types.FunctionDeclaration(
            name=str(spec["name"]),
            description=str(spec["description"]),
            parameters_json_schema=spec["parameters"],
        )
        for spec in TOOL_DESCRIPTIONS
    ]
    tools_list: list[types.ToolUnion] = [types.Tool(function_declarations=declarations)]
    if include_search:
        tools_list.append(types.Tool(google_search=types.GoogleSearch()))
    return tools_list


def extract_usage(response: Any) -> LLMUsage:
    """Read token counts safely from GenerateContentResponse."""
    meta = getattr(response, "usage_metadata", None)
    return LLMUsage(
        prompt_tokens=int(getattr(meta, "prompt_token_count", 0) or 0),
        output_tokens=int(getattr(meta, "candidates_token_count", 0) or 0),
        cached_tokens=int(getattr(meta, "cached_content_token_count", 0) or 0),
        mode="gemini",
    )


def _fill_missing_routines(
    routines: list[RoutineItem],
    loc_text: dict[str, Any],
    *,
    aqi_val: int,
    has_vulnerable: bool,
) -> list[RoutineItem]:
    """Ensure at least 3 slot-unique routine items exist."""
    high_smog = aqi_val > HIGH_AQI_THRESHOLD
    severe_smog = aqi_val > SEVERE_AQI_THRESHOLD
    defaults = (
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
        ),
        RoutineItem(
            slot=TimeSlot.EVENING,
            time_window="18:00 - 22:00",
            title=str(loc_text["evening_title"]),
            guidance=str(loc_text["evening_body"]),
            action_id="wet_mopping_no_incense",
            priority_for_vulnerable=has_vulnerable,
        ),
    )
    seen = {item.slot for item in routines}
    for candidate in defaults:
        if len(routines) >= MIN_ROUTINE_ITEMS:
            break
        if candidate.slot not in seen:
            routines.append(candidate)
            seen.add(candidate.slot)
    return routines[:6]


def _fill_missing_hacks(hacks: list[IndoorHack], loc_text: dict[str, Any]) -> list[IndoorHack]:
    """Ensure at least 3 cost-diverse indoor hacks exist."""
    defaults = (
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
    )
    seen = {h.action_id for h in hacks}
    for candidate in defaults:
        if len(hacks) >= MIN_HACK_ITEMS:
            break
        if candidate.action_id not in seen:
            hacks.append(candidate)
            seen.add(candidate.action_id)
    while len(hacks) < MIN_HACK_ITEMS:
        hacks.append(defaults[len(hacks) % len(defaults)])
    return hacks[:8]


def _fill_missing_alternatives(
    alts: list[SustainableAlternative],
    loc_text: dict[str, Any],
) -> list[SustainableAlternative]:
    """Ensure at least 2 sustainable alternatives exist."""
    defaults = (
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
    )
    seen = {a.action_id for a in alts}
    for candidate in defaults:
        if len(alts) >= MIN_ALT_ITEMS:
            break
        if candidate.action_id not in seen:
            alts.append(candidate)
            seen.add(candidate.action_id)
    return alts[:6]


def top_up_gemini_draft(
    raw_draft: _GeminiPlanDraftSchema,
    *,
    aqi_data: AQIData,
    profile: HouseholdProfile,
) -> LLMPlanDraft:
    """Preserve valid Gemini output and top up minor list shortfalls cleanly in-language."""
    routines = [RoutineItem.model_validate(item.model_dump()) for item in raw_draft.routine]
    hacks = [IndoorHack.model_validate(item.model_dump()) for item in raw_draft.indoor_hacks]
    alts = [
        SustainableAlternative.model_validate(item.model_dump()) for item in raw_draft.alternatives
    ]
    if not routines or not hacks or not alts:
        raise ValueError("Gemini draft returned empty required sections")

    loc_text = _LOCAL_PLAN_TEXT[profile.language]
    return LLMPlanDraft(
        headline=raw_draft.headline[:200],
        vulnerable_alert=raw_draft.vulnerable_alert[:320] if raw_draft.vulnerable_alert else None,
        routine=_fill_missing_routines(
            routines,
            loc_text,
            aqi_val=aqi_data.aqi,
            has_vulnerable=profile.has_vulnerable_members,
        ),
        indoor_hacks=_fill_missing_hacks(hacks, loc_text),
        alternatives=_fill_missing_alternatives(alts, loc_text),
    )
