"""Schemas for daily/weekly clean-air plans, indoor hacks, and impact metrics."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.aqi import AQIBand, AQIData
from app.models.profile import HouseholdProfile, Language


class CostTier(StrEnum):
    """Affordability ranking for indoor air hacks."""

    FREE = "free"
    LOW = "low"
    HIGHER = "higher"


class TimeSlot(StrEnum):
    """Daily routine time blocks."""

    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"


class ImpactMetric(BaseModel):
    """Deterministic impact calculation returned strictly by code config."""

    action_id: str = Field(..., max_length=64)
    exposure_reduction_pct: float = Field(..., ge=0.0, le=100.0)
    co2_saved_kg_per_week: float = Field(..., ge=0.0, le=500.0)
    pm25_saved_grams_per_week: float = Field(..., ge=0.0, le=5000.0)
    assumption: str = Field(..., max_length=300)
    source_reference: str = Field(..., max_length=200)
    summary_line: str = Field(..., max_length=350)


class RoutineItem(BaseModel):
    """One time-slot action in the family's daily routine."""

    slot: TimeSlot
    time_window: str = Field(..., max_length=60)
    title: str = Field(..., max_length=140)
    guidance: str = Field(..., max_length=500)
    action_id: str = Field(..., max_length=64)
    priority_for_vulnerable: bool = False
    impact: ImpactMetric | None = None


class IndoorHack(BaseModel):
    """Cost-ranked indoor air protection measure."""

    title: str = Field(..., max_length=140)
    cost_tier: CostTier
    estimated_cost_inr: str = Field(..., max_length=60)
    steps: str = Field(..., max_length=500)
    action_id: str = Field(..., max_length=64)
    note: str | None = Field(default=None, max_length=240)
    impact: ImpactMetric | None = None


class SustainableAlternative(BaseModel):
    """Lower-emission household or community action."""

    category: str = Field(..., max_length=60)
    title: str = Field(..., max_length=140)
    description: str = Field(..., max_length=500)
    community_level: bool = False
    action_id: str = Field(..., max_length=64)
    impact: ImpactMetric | None = None


class PurifierRecommendation(BaseModel):
    """Room-area HEPA CADR sizing calculation."""

    room_area_sqft: float = Field(..., ge=40.0, le=2000.0)
    recommended_cadr_m3_per_hr: int = Field(..., ge=50, le=3000)
    min_ach: float = Field(..., ge=2.0, le=8.0)
    guidance: str = Field(..., max_length=300)


class LLMPlanDraft(BaseModel):
    """Structured output schema produced by the LLM before impact enrichment."""

    headline: str = Field(..., max_length=200)
    vulnerable_alert: str | None = Field(default=None, max_length=320)
    routine: list[RoutineItem] = Field(..., min_length=3, max_length=6)
    indoor_hacks: list[IndoorHack] = Field(..., min_length=3, max_length=8)
    alternatives: list[SustainableAlternative] = Field(..., min_length=2, max_length=6)


class DailyPlanRequest(BaseModel):
    """Request payload for generating a personalized daily Clean Air Plan."""

    location: str = Field(default="Delhi-NCR", min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    profile: HouseholdProfile = Field(default_factory=HouseholdProfile)


class DailyPlanResponse(BaseModel):
    """Complete verified Clean Air Plan delivered to the frontend."""

    tagline: str
    aqi_data: AQIData
    headline: str
    vulnerable_alert: str | None = None
    routine: list[RoutineItem]
    indoor_hacks: list[IndoorHack]
    alternatives: list[SustainableAlternative]
    purifier_sizing: PurifierRecommendation
    total_estimated_exposure_reduction_pct: float = Field(..., ge=0.0, le=100.0)
    total_co2_saved_kg_per_week: float = Field(..., ge=0.0)
    citations: list[str] = Field(default_factory=list)
    search_advisories: list[dict[str, str]] = Field(default_factory=list)
    whatsapp_summary: str
    medical_disclaimer: str
    generation_mode: str
    cache_hit: bool = False


class WeeklyDayPlan(BaseModel):
    """Single day in the 7-day agentic Clean Air Plan."""

    day_label: str
    date: str
    expected_aqi: int
    band: AQIBand
    key_focus: str
    commute_plan: str
    indoor_window: str
    impact_summary: str


class WeeklyPlanResponse(BaseModel):
    """Multi-step agentic weekly plan merged across forecast, routine, and commute."""

    tagline: str
    location_name: str
    days: list[WeeklyDayPlan]
    weekly_co2_saved_kg: float
    weekly_exposure_reduction_pct: float
    planner_steps: list[str]
    medical_disclaimer: str
    generation_mode: str


class PlanCardRequest(BaseModel):
    """Request to render a shareable Clean Air Plan card."""

    location: str = Field(default="Delhi-NCR", min_length=1, max_length=100)
    aqi: int = Field(default=320, ge=0, le=500)
    headline: str = Field(..., min_length=3, max_length=200)
    top_actions: list[str] = Field(..., min_length=1, max_length=5)
    impact_summary: str = Field(..., min_length=3, max_length=220)
    language: Language = Language.EN


class PlanCardResponse(BaseModel):
    """Shareable card image payload (SVG/PNG data URL + generation mode)."""

    tagline: str
    mime_type: str
    image_base64: str
    generation_mode: str
