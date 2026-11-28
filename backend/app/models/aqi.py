"""Air quality observation, CPCB banding, and forecast schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class AQIBand(StrEnum):
    """Indian National Air Quality Index (CPCB) categories."""

    GOOD = "good"
    SATISFACTORY = "satisfactory"
    MODERATE = "moderate"
    POOR = "poor"
    VERY_POOR = "very_poor"
    SEVERE = "severe"


class AQIProviderSource(StrEnum):
    """Data provenance for AQI readings."""

    WAQI = "waqi"
    OPENAQ = "openaq"
    CACHE = "cache"
    DEMO = "demo"


class LocationQuery(BaseModel):
    """Validated location lookup parameters."""

    query: str | None = Field(default=None, min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)


class AQIData(BaseModel):
    """Normalized AQI reading returned to clients and LLM tools."""

    location_name: str = Field(..., max_length=120)
    aqi: int = Field(..., ge=0, le=999)
    band: AQIBand
    band_label_en: str
    band_label_hi: str
    band_labels: dict[str, str] = Field(default_factory=dict)
    pm25: float | None = Field(default=None, ge=0.0, le=2000.0)
    pm10: float | None = Field(default=None, ge=0.0, le=3000.0)
    dominant_pollutant: str = Field(default="PM2.5", max_length=32)
    source: AQIProviderSource
    observed_at: str
    is_fallback: bool = False
    advisory_summary: str
    grid_lat: float | None = None
    grid_lon: float | None = None


class ForecastDay(BaseModel):
    """Single day air quality outlook used by the weekly planner."""

    date: str
    day_label: str
    expected_aqi: int = Field(..., ge=0, le=999)
    band: AQIBand
    expected_pm25: float = Field(..., ge=0.0, le=2000.0)
    best_ventilation_window: str
    notes: str


class ForecastResponse(BaseModel):
    """Multi-day AQI forecast response."""

    location_name: str
    source: AQIProviderSource
    days: list[ForecastDay] = Field(default_factory=list, max_length=7)
