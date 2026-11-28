"""AQI lookup and 7-day air quality forecast endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_aqi_service
from app.models.aqi import AQIData, ForecastResponse
from app.services.aqi import (
    AQIDataUnavailableError,
    AQILocationUnresolvableError,
    AQIService,
)

router = APIRouter(tags=["aqi"])


@router.get("/aqi", response_model=AQIData)
async def get_aqi(
    query: str | None = Query(default=None, min_length=1, max_length=100),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    refresh: bool = Query(default=False),
    allow_demo: bool = Query(default=True),
    aqi_service: AQIService = Depends(get_aqi_service),
) -> AQIData:
    """Fetch AQI using WAQI -> OpenAQ -> 15-min TTL cache -> demo fallback."""
    try:
        return await aqi_service.get_aqi(
            query=query,
            lat=lat,
            lon=lon,
            prefer_cache=not refresh,
            allow_demo=allow_demo,
        )
    except AQILocationUnresolvableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AQIDataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/forecast", response_model=ForecastResponse)
async def get_forecast(
    location: str = Query(default="Delhi-NCR", min_length=1, max_length=100),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    aqi_service: AQIService = Depends(get_aqi_service),
) -> ForecastResponse:
    """Return 7-day winter smog forecast and daily ventilation windows."""
    try:
        return await aqi_service.get_forecast(
            location=location,
            lat=lat,
            lon=lon,
        )
    except AQILocationUnresolvableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AQIDataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
