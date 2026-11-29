"""Pydantic domain schemas shared across API routes, services, and LLM adapters."""

from __future__ import annotations

from app.models.aqi import AQIBand, AQIData, AQIProviderSource, ForecastDay, ForecastResponse
from app.models.chat import ChatRequest, ChatResponse, CitationItem
from app.models.plan import (
    CostTier,
    DailyPlanRequest,
    DailyPlanResponse,
    ImpactMetric,
    IndoorHack,
    LLMPlanDraft,
    PlanCardRequest,
    PlanCardResponse,
    PurifierRecommendation,
    RoutineItem,
    SustainableAlternative,
    TimeSlot,
    WeeklyDayPlan,
    WeeklyPlanResponse,
)
from app.models.profile import (
    BudgetLevel,
    CommuteMode,
    CookingFuel,
    HomeType,
    HouseholdMember,
    HouseholdProfile,
    Language,
)
from app.models.vision import VisionAnalysisResponse, VisionFinding
from app.models.voice import SpeakRequest, SpeakResponse, TranscribeResponse

__all__ = [
    "AQIBand",
    "AQIData",
    "AQIProviderSource",
    "BudgetLevel",
    "ChatRequest",
    "ChatResponse",
    "CitationItem",
    "CommuteMode",
    "CookingFuel",
    "CostTier",
    "DailyPlanRequest",
    "DailyPlanResponse",
    "ForecastDay",
    "ForecastResponse",
    "HomeType",
    "HouseholdMember",
    "HouseholdProfile",
    "ImpactMetric",
    "IndoorHack",
    "LLMPlanDraft",
    "Language",
    "PlanCardRequest",
    "PlanCardResponse",
    "PurifierRecommendation",
    "RoutineItem",
    "SpeakRequest",
    "SpeakResponse",
    "SustainableAlternative",
    "TimeSlot",
    "TranscribeResponse",
    "VisionAnalysisResponse",
    "VisionFinding",
    "WeeklyDayPlan",
    "WeeklyPlanResponse",
]
