"""Air quality service: WAQI primary, OpenAQ fallback, 15-min TTL cache, and demo fallback."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.core.cache import TTLCache, stable_hash
from app.core.config import DEMO_AQI_PATH, Settings
from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text
from app.models.aqi import AQIData, AQIProviderSource, ForecastDay, ForecastResponse
from app.services.aqi_constants import (
    AQI_PROVIDER_ERRORS,
    FORECAST_AQI_MAX,
    FORECAST_AQI_MIN,
    FORECAST_HIGH_AQI_THRESHOLD,
    FORECAST_OFFSETS,
    FORECAST_PM25_DEFAULT_RATIO,
    FORECAST_PM25_MIN,
    FORECAST_SEVERE_AQI_THRESHOLD,
    INDIA_SCOPED_QUERIES,
    MAX_QUERY_LEN,
    PROVIDER_QUERY_ALIASES,
    AQIDataUnavailableError,
    AQILocationUnresolvableError,
    classify_aqi_band,
    haversine_km,
    pm25_to_cpcb_aqi,
    round_coordinates,
)
from app.services.aqi_providers import fetch_openaq, fetch_waqi
from app.services.aqi_resolver import (
    PinResolution,
    build_aqi_data,
    find_demo_entry_for_query,
    is_non_india_station,
    lookup_demo_entry,
    parse_waqi_aqi,
    resolve_pin_query,
)

logger = get_logger("services.aqi")


class AQIService:
    """Fetches AQI with priority: WAQI -> OpenAQ -> 15-min TTL cache -> demo fallback."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
        demo_path: Path = DEMO_AQI_PATH,
    ) -> None:
        """Initialize AQI service with TTL cache and demo fallback data."""
        self.settings = settings
        self._external_client = http_client
        self._cache: TTLCache[AQIData] = TTLCache(
            ttl_seconds=settings.aqi_cache_ttl_seconds,
            max_entries=settings.aqi_cache_max_entries,
        )
        self._stale_cache: dict[str, AQIData] = {}
        self._demo_data: dict[str, Any] = json.loads(demo_path.read_text(encoding="utf-8"))

    def resolve_pin_query(self, clean_query: str) -> PinResolution | None:
        """Resolve an Indian 6-digit PIN via exact match or regional prefix mapping."""
        return resolve_pin_query(self._demo_data, clean_query)

    def _find_demo_entry_for_query(self, query: str) -> tuple[str, dict[str, Any]] | None:
        """Match a city or area name cleanly against seeded demo snapshots."""
        return find_demo_entry_for_query(self._demo_data, query)

    def _resolve_provider_context(
        self,
        *,
        query: str | None,
        lat: float | None,
        lon: float | None,
    ) -> tuple[
        str | None,
        PinResolution | None,
        str | None,
        float | None,
        float | None,
        str,
    ]:
        """Normalize incoming query/coords and compute the cache key."""
        clean_query = sanitize_user_text(query, max_length=MAX_QUERY_LEN) if query else None
        pin_match = self.resolve_pin_query(clean_query) if clean_query else None
        if pin_match is not None:
            provider_query: str | None = pin_match[1]
        elif clean_query is not None:
            provider_query = PROVIDER_QUERY_ALIASES.get(clean_query.lower(), clean_query)
        else:
            provider_query = None

        grid_lat, grid_lon = (
            round_coordinates(lat, lon, self.settings.location_grid_decimals)
            if lat is not None and lon is not None
            else (None, None)
        )
        cache_key = stable_hash(
            {
                "query": (clean_query or "").lower(),
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
            }
        )
        return clean_query, pin_match, provider_query, grid_lat, grid_lon, cache_key

    async def _try_live_providers(
        self,
        *,
        provider_query: str | None,
        pin_match: PinResolution | None,
        grid_lat: float | None,
        grid_lon: float | None,
        cache_key: str,
    ) -> AQIData | None:
        """Attempt WAQI then OpenAQ, updating caches on success."""
        resolved_pin = pin_match[2] if pin_match else None
        demo_key = pin_match[0] if pin_match else None
        require_india = bool(pin_match) or bool(
            provider_query and provider_query.lower() in INDIA_SCOPED_QUERIES
        )
        try:
            waqi_data = await fetch_waqi(
                settings=self.settings,
                external_client=self._external_client,
                query=provider_query,
                grid_lat=grid_lat,
                grid_lon=grid_lon,
                resolved_pin=resolved_pin,
                require_india=require_india,
            )
            if waqi_data is not None:
                self._cache.set(cache_key, waqi_data)
                self._stale_cache[cache_key] = waqi_data
                log_event(logger, "aqi_fetched", provider="waqi", band=waqi_data.band.value)
                return waqi_data
        except AQI_PROVIDER_ERRORS as exc:
            log_event(logger, "aqi_provider_failed", provider="waqi", error=type(exc).__name__)

        try:
            openaq_data = await fetch_openaq(
                settings=self.settings,
                external_client=self._external_client,
                demo_data=self._demo_data,
                query=provider_query,
                grid_lat=grid_lat,
                grid_lon=grid_lon,
                demo_key=demo_key,
            )
            if openaq_data is not None:
                self._cache.set(cache_key, openaq_data)
                self._stale_cache[cache_key] = openaq_data
                log_event(logger, "aqi_fetched", provider="openaq", band=openaq_data.band.value)
                return openaq_data
        except AQI_PROVIDER_ERRORS as exc:
            log_event(logger, "aqi_provider_failed", provider="openaq", error=type(exc).__name__)
        return None

    async def get_aqi(
        self,
        *,
        query: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        prefer_cache: bool = True,
        allow_demo: bool = True,
    ) -> AQIData:
        """Resolve AQI using WAQI -> OpenAQ -> 15-min TTL cache -> demo fallback."""
        clean_query, pin_match, provider_query, grid_lat, grid_lon, cache_key = (
            self._resolve_provider_context(query=query, lat=lat, lon=lon)
        )

        if prefer_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached.model_copy(
                    update={"source": AQIProviderSource.CACHE, "is_fallback": True}
                )

        live_data = await self._try_live_providers(
            provider_query=provider_query,
            pin_match=pin_match,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
            cache_key=cache_key,
        )
        if live_data is not None:
            return live_data

        if cache_key in self._stale_cache:
            stale = self._stale_cache[cache_key]
            log_event(logger, "aqi_served_stale_cache", band=stale.band.value)
            return stale.model_copy(update={"source": AQIProviderSource.CACHE, "is_fallback": True})

        if not allow_demo:
            raise AQIDataUnavailableError("No live or cached AQI data available for this location.")

        location_label, demo_entry = lookup_demo_entry(
            self._demo_data,
            query=clean_query,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
            pin_match=pin_match,
        )
        demo_aqi = build_aqi_data(
            location_name=location_label,
            aqi=int(demo_entry["aqi"]),
            source=AQIProviderSource.DEMO,
            pm25=float(demo_entry["pm25"]),
            pm10=float(demo_entry["pm10"]),
            dominant_pollutant=str(demo_entry["dominant_pollutant"]),
            is_fallback=True,
            grid_lat=grid_lat or float(demo_entry["grid_lat"]),
            grid_lon=grid_lon or float(demo_entry["grid_lon"]),
        )
        log_event(logger, "aqi_served_demo", band=demo_aqi.band.value)
        return demo_aqi

    async def get_forecast(
        self,
        *,
        location: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
    ) -> ForecastResponse:
        """Build a 7-day modeled dispersion trajectory anchored cleanly to current AQI."""
        current = await self.get_aqi(
            query=location,
            lat=lat,
            lon=lon,
            allow_demo=self.settings.demo_mode,
        )
        today = datetime.now(tz=UTC).date()
        days = [
            _build_forecast_day(current, today, idx, offset)
            for idx, offset in enumerate(FORECAST_OFFSETS)
        ]
        return ForecastResponse(
            location_name=current.location_name,
            source=current.source,
            days=days,
        )


def _build_forecast_day(
    current: AQIData,
    today: Any,
    idx: int,
    offset: int,
) -> ForecastDay:
    """Build one modeled ForecastDay from current baseline AQI and dispersion offset."""
    day_date = today + timedelta(days=idx)
    expected_aqi = max(FORECAST_AQI_MIN, min(FORECAST_AQI_MAX, current.aqi + offset))
    band, label_en, _, _ = classify_aqi_band(expected_aqi)
    base_pm25 = current.pm25 or expected_aqi * FORECAST_PM25_DEFAULT_RATIO
    expected_pm25 = round(max(FORECAST_PM25_MIN, base_pm25 + offset * 0.5), 1)
    window = (
        "13:00-16:00"
        if expected_aqi <= FORECAST_SEVERE_AQI_THRESHOLD
        else "Keep sealed (filtration only)"
    )
    note = (
        f"{label_en}: prioritize indoor play and afternoon cross-ventilation."
        if expected_aqi > FORECAST_HIGH_AQI_THRESHOLD
        else f"{label_en}: lighter outdoor errands are safer midday."
    )
    return ForecastDay(
        date=day_date.isoformat(),
        day_label="Today" if idx == 0 else day_date.strftime("%a"),
        expected_aqi=expected_aqi,
        band=band,
        expected_pm25=expected_pm25,
        best_ventilation_window=window,
        notes=note,
    )


_haversine_km = haversine_km
_is_non_india_station = is_non_india_station
_parse_waqi_aqi = parse_waqi_aqi

__all__ = [
    "AQIDataUnavailableError",
    "AQILocationUnresolvableError",
    "AQIService",
    "classify_aqi_band",
    "pm25_to_cpcb_aqi",
    "round_coordinates",
]
