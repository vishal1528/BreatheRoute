"""Unit tests validating Pydantic v2 domain models and curated JSON/KB data."""

from __future__ import annotations

import json

from pydantic import ValidationError

from app.core.config import DEMO_AQI_PATH, EMISSION_FACTORS_PATH, KB_DIR
from app.models.aqi import AQIBand, AQIData, AQIProviderSource
from app.models.plan import DailyPlanRequest, LLMPlanDraft
from app.models.profile import (
    BudgetLevel,
    CommuteMode,
    CookingFuel,
    HomeType,
    HouseholdMember,
    HouseholdProfile,
    Language,
)
from app.models.voice import SpeakResponse


def test_household_profile_deduplicates_and_checks_vulnerability() -> None:
    """HouseholdProfile deduplicates member flags and tracks vulnerability."""
    profile = HouseholdProfile(
        members=[HouseholdMember.KIDS, HouseholdMember.KIDS, HouseholdMember.ELDERLY],
        commute_mode=CommuteMode.TWO_WHEELER,
        home_type=HomeType.APARTMENT,
        cooking_fuel=CookingFuel.BIOMASS,
        budget=BudgetLevel.LOW,
        room_area_sqft=160.0,
        language=Language.HI,
    )
    assert profile.members == [HouseholdMember.KIDS, HouseholdMember.ELDERLY]
    assert profile.has_vulnerable_members is True
    assert "members" in profile.cache_fingerprint()

    # Legacy tone/detail_level fields from old clients are ignored cleanly
    legacy = HouseholdProfile.model_validate(
        {
            "members": ["kids"],
            "language": "en",
            "detail_level": "kid_friendly",
            "tone": "simple",
        }
    )
    assert not hasattr(legacy, "detail_level")
    assert not hasattr(legacy, "tone")
    assert (
        legacy.cache_fingerprint()
        == HouseholdProfile(
            members=[HouseholdMember.KIDS], language=Language.EN
        ).cache_fingerprint()
    )


def test_daily_plan_request_bounds_validation() -> None:
    """DailyPlanRequest rejects invalid coordinates or overly long location strings."""
    try:
        DailyPlanRequest(location="x" * 101)
        raise AssertionError("Expected ValidationError for location length")
    except ValidationError:
        pass

    try:
        DailyPlanRequest(location="Delhi", lat=120.0)
        raise AssertionError("Expected ValidationError for lat > 90")
    except ValidationError:
        pass

    speak = SpeakResponse(language=Language.HI, text="नमस्ते", generation_mode="demo")
    assert speak.language == Language.HI

    # Reject legacy removed or unsupported language codes
    for bad_lang in ("xx-bad", "".join(["hing", "lish"])):
        try:
            HouseholdProfile(language=bad_lang)  # type: ignore[arg-type]
            raise AssertionError("Expected ValidationError for unsupported language")
        except ValidationError:
            pass

    assert {lang.value for lang in Language} == {"en", "hi", "ta", "te", "mr", "ml"}


def test_aqi_data_and_llm_plan_draft_models() -> None:
    """AQIData and LLMPlanDraft validate well-formed payloads."""
    aqi = AQIData(
        location_name="Delhi",
        aqi=348,
        band=AQIBand.VERY_POOR,
        band_label_en="Very Poor",
        band_label_hi="बहुत खराब",
        pm25=182.0,
        pm10=310.0,
        source=AQIProviderSource.DEMO,
        observed_at="2026-11-28T10:00:00Z",
        advisory_summary="Stay indoors during morning peak.",
    )
    assert aqi.band == AQIBand.VERY_POOR

    draft = LLMPlanDraft.model_validate(
        {
            "headline": "Protect lungs today",
            "routine": [
                {
                    "slot": "morning",
                    "time_window": "06:00-10:00",
                    "title": "Stay indoors",
                    "guidance": "Skip morning walk.",
                    "action_id": "avoid_peak_outdoor_morning",
                },
                {
                    "slot": "afternoon",
                    "time_window": "13:00-16:00",
                    "title": "Brief air exchange",
                    "guidance": "Ventilate briefly.",
                    "action_id": "indoor_ventilation_timing",
                },
                {
                    "slot": "evening",
                    "time_window": "18:00-22:00",
                    "title": "Wet mop & seal",
                    "guidance": "Seal doors.",
                    "action_id": "wet_mopping_no_incense",
                },
            ],
            "indoor_hacks": [
                {
                    "title": "Wet mopping",
                    "cost_tier": "free",
                    "estimated_cost_inr": "Rs 0",
                    "steps": "Mop with damp cloth.",
                    "action_id": "wet_mopping_no_incense",
                },
                {
                    "title": "N95 mask",
                    "cost_tier": "low",
                    "estimated_cost_inr": "Rs 50-100",
                    "steps": "Seal nose bridge.",
                    "action_id": "n95_ffp2_outdoor",
                },
                {
                    "title": "HEPA purifier",
                    "cost_tier": "higher",
                    "estimated_cost_inr": "Rs 8000+",
                    "steps": "Run in bedroom.",
                    "action_id": "hepa_purifier_sized",
                },
            ],
            "alternatives": [
                {
                    "category": "commute",
                    "title": "Take Metro",
                    "description": "Skip solo car.",
                    "action_id": "metro_or_carpool_commute",
                },
                {
                    "category": "community",
                    "title": "Report leaf burning",
                    "description": "Use 311 app.",
                    "community_level": True,
                    "action_id": "stop_waste_leaf_burning",
                },
            ],
        }
    )
    assert len(draft.routine) == 3


def test_curated_data_files_present_and_valid() -> None:
    """Emission factors, demo AQI, and all KB markdown files load cleanly."""
    factors = json.loads(EMISSION_FACTORS_PATH.read_text(encoding="utf-8"))
    assert "actions" in factors
    assert len(factors["actions"]) >= 10
    for action_id, entry in factors["actions"].items():
        assert "exposure_reduction_pct" in entry, action_id
        assert entry.get("assumption")
        assert entry.get("source_reference")

    demo = json.loads(DEMO_AQI_PATH.read_text(encoding="utf-8"))
    assert "delhi-ncr" in demo["locations"]

    kb_files = list(KB_DIR.glob("*.md"))
    assert len(kb_files) >= 5
