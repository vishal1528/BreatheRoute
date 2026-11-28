"""Daily and weekly Clean Air Plan endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_advice_service, get_card_service
from app.models.plan import (
    DailyPlanRequest,
    DailyPlanResponse,
    PlanCardRequest,
    PlanCardResponse,
    WeeklyPlanResponse,
)
from app.services.advice import AdviceService
from app.services.aqi import AQIDataUnavailableError, AQILocationUnresolvableError
from app.services.card import CardService

router = APIRouter(tags=["plan"])


@router.post("/plan", response_model=DailyPlanResponse)
async def create_daily_plan(
    payload: DailyPlanRequest,
    advice_service: AdviceService = Depends(get_advice_service),
) -> DailyPlanResponse:
    """Generate personalized daily routine, ranked hacks, alternatives, and impact metrics."""
    try:
        return await advice_service.generate_daily_plan(payload)
    except AQILocationUnresolvableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AQIDataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/plan/weekly", response_model=WeeklyPlanResponse)
async def create_weekly_plan(
    payload: DailyPlanRequest,
    advice_service: AdviceService = Depends(get_advice_service),
) -> WeeklyPlanResponse:
    """Run multi-step agentic planner to produce a 7-day family clean-air schedule."""
    try:
        return await advice_service.generate_weekly_plan(payload)
    except AQILocationUnresolvableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AQIDataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/plan/card", response_model=PlanCardResponse)
async def create_plan_card(
    payload: PlanCardRequest,
    card_service: CardService = Depends(get_card_service),
) -> PlanCardResponse:
    """Render a branded shareable Clean Air Plan card image carrying the tagline."""
    return await card_service.generate_card(payload)
