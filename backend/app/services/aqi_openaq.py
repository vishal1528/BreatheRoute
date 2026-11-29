"""OpenAQ v3 secondary fallback air quality provider adapter."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings
from app.models.aqi import AQIData, AQIProviderSource
from app.services.aqi_constants import (
    INDIAN_CITY_COORDS,
    OPENAQ_DEFAULT_PM10,
    OPENAQ_PM10_TO_PM25_RATIO,
    OPENAQ_SEARCH_LIMIT,
    OPENAQ_SEARCH_RADIUS_M,
    pm25_to_cpcb_aqi,
)
from app.services.aqi_resolver import build_aqi_data, find_demo_entry_for_query
from app.services.aqi_waqi import request_json


def _resolve_openaq_coords(
    demo_data: dict[str, Any],
    *,
    query: str | None,
    grid_lat: float | None,
    grid_lon: float | None,
    demo_key: str | None,
) -> tuple[float, float] | None:
    """Resolve OpenAQ coordinate lookup from explicit coords, demo data, or city table."""
    if grid_lat is not None and grid_lon is not None:
        return grid_lat, grid_lon
    locations: dict[str, dict[str, Any]] = demo_data["locations"]
    entry: dict[str, Any] | None = locations.get(demo_key) if demo_key else None
    if entry is None and query:
        matched = find_demo_entry_for_query(demo_data, query)
        entry = matched[1] if matched else None
    if entry is not None:
        return float(entry["grid_lat"]), float(entry["grid_lon"])
    if query:
        return INDIAN_CITY_COORDS.get(query.lower())
    return None


def _extract_openaq_pm(latest_results: list[Any]) -> tuple[float | None, float | None]:
    """Extract first valid PM2.5 and PM10 readings from OpenAQ /latest payload."""
    pm25_val: float | None = None
    pm10_val: float | None = None
    for item in latest_results:
        if not isinstance(item, dict):
            continue
        val = item.get("value")
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            continue
        param = str(item.get("parameter") or "").lower()
        if "25" in param and pm25_val is None:
            pm25_val = float(val)
        elif "10" in param and pm10_val is None:
            pm10_val = float(val)
    return pm25_val, pm10_val


async def fetch_openaq(
    *,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    demo_data: dict[str, Any],
    query: str | None,
    grid_lat: float | None,
    grid_lon: float | None,
    demo_key: str | None = None,
) -> AQIData | None:
    """Query OpenAQ v3 API as secondary fallback provider."""
    api_key = settings.openaq_api_key.get_secret_value().strip() if settings.openaq_api_key else ""
    if not api_key:
        return None
    coords = _resolve_openaq_coords(
        demo_data, query=query, grid_lat=grid_lat, grid_lon=grid_lon, demo_key=demo_key
    )
    if coords is None:
        return None
    resolved_lat, resolved_lon = coords
    headers = {"X-API-Key": api_key}

    loc_payload = await request_json(
        "https://api.openaq.org/v3/locations",
        settings=settings,
        external_client=external_client,
        params={
            "coordinates": f"{resolved_lat},{resolved_lon}",
            "radius": OPENAQ_SEARCH_RADIUS_M,
            "limit": OPENAQ_SEARCH_LIMIT,
        },
        headers=headers,
    )
    results = loc_payload.get("results")
    first = results[0] if isinstance(results, list) and results else None
    if not isinstance(first, dict):
        return None
    loc_id = first.get("id")
    if loc_id is None:
        return None

    latest = await request_json(
        f"https://api.openaq.org/v3/locations/{loc_id}/latest",
        settings=settings,
        external_client=external_client,
        headers=headers,
    )
    latest_results = latest.get("results")
    if not isinstance(latest_results, list) or not latest_results:
        return None
    pm25_val, pm10_val = _extract_openaq_pm(latest_results)
    if pm25_val is None and pm10_val is None:
        return None

    effective_pm25 = (
        pm25_val
        if pm25_val is not None
        else (pm10_val or OPENAQ_DEFAULT_PM10) * OPENAQ_PM10_TO_PM25_RATIO
    )
    return build_aqi_data(
        location_name=str(first.get("name") or query or "OpenAQ Station"),
        aqi=pm25_to_cpcb_aqi(effective_pm25),
        source=AQIProviderSource.OPENAQ,
        pm25=pm25_val,
        pm10=pm10_val,
        dominant_pollutant="PM2.5" if pm25_val is not None else "PM10",
        is_fallback=True,
        grid_lat=resolved_lat,
        grid_lon=resolved_lon,
    )
