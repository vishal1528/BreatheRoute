"""Async HTTP client and WAQI provider adapter with India-scoped fallback resolution."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text, validate_trusted_outbound_url
from app.models.aqi import AQIData, AQIProviderSource
from app.services.aqi_constants import (
    AQI_PROVIDER_ERRORS,
    INDIAN_CITY_COORDS,
    MAX_WAQI_QUERY_LEN,
    RETRY_BACKOFF_BASE_SECONDS,
    round_coordinates,
)
from app.services.aqi_resolver import (
    build_aqi_data,
    extract_nested_float,
    format_waqi_station_name,
    is_non_india_station,
    parse_waqi_aqi,
    parse_waqi_geo,
)

logger = get_logger("services.aqi.waqi")


async def request_json(
    url: str,
    *,
    settings: Settings,
    external_client: httpx.AsyncClient | None = None,
    params: dict[str, str | float | int] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Perform an async GET with configured timeout and exponential-backoff retries."""
    validate_trusted_outbound_url(url)
    owns_client = external_client is None
    client = external_client or httpx.AsyncClient(timeout=settings.external_timeout_seconds)
    try:
        last_error: Exception | None = None
        for attempt in range(settings.max_retries + 1):
            try:
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, dict):
                    return data
                raise ValueError("Expected JSON object from AQI provider")
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < settings.max_retries:
                    await asyncio.sleep(RETRY_BACKOFF_BASE_SECONDS * (2**attempt))
        if last_error is not None:
            raise last_error
        raise RuntimeError("AQI request failed without exception")
    finally:
        if owns_client:
            await client.aclose()


async def fetch_waqi_feed_payload(
    endpoint: str,
    *,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    token: str,
    fallback_name: str,
    resolved_pin: str | None,
    grid_lat: float | None,
    grid_lon: float | None,
    require_india: bool = False,
    nearby_for: str | None = None,
) -> AQIData | None:
    """Fetch and normalize a single WAQI feed URL."""
    payload = await request_json(
        endpoint,
        settings=settings,
        external_client=external_client,
        params={"token": token},
    )
    if payload.get("status") != "ok":
        return None
    data = payload.get("data", {})
    if not isinstance(data, dict):
        return None
    parsed_aqi = parse_waqi_aqi(data.get("aqi"))
    if parsed_aqi is None:
        return None

    iaqi = data.get("iaqi", {}) if isinstance(data.get("iaqi"), dict) else {}
    city_info = data.get("city", {}) if isinstance(data.get("city"), dict) else {}
    raw_city_name = str(city_info.get("name") or fallback_name or "Current Area")
    city_geo = city_info.get("geo")
    if require_india and is_non_india_station(raw_city_name, city_geo):
        return None

    station_lat, station_lon = parse_waqi_geo(city_geo)
    resolved_lat = grid_lat if grid_lat is not None else station_lat
    resolved_lon = grid_lon if grid_lon is not None else station_lon
    if resolved_lat is not None and resolved_lon is not None:
        resolved_lat, resolved_lon = round_coordinates(
            resolved_lat, resolved_lon, settings.location_grid_decimals
        )

    city_name = format_waqi_station_name(
        raw_city_name, resolved_pin=resolved_pin, nearby_for=nearby_for
    )
    dominant = str(data.get("dominentpol") or "PM2.5").upper()
    raw_time = data.get("time")
    time_info: dict[str, Any] = raw_time if isinstance(raw_time, dict) else {}
    observed = str(time_info.get("iso") or datetime.now(tz=UTC).isoformat())
    return build_aqi_data(
        location_name=city_name,
        aqi=parsed_aqi,
        source=AQIProviderSource.WAQI,
        pm25=extract_nested_float(iaqi, "pm25", "v"),
        pm10=extract_nested_float(iaqi, "pm10", "v"),
        dominant_pollutant=dominant,
        observed_at=observed,
        is_fallback=False,
        grid_lat=resolved_lat,
        grid_lon=resolved_lon,
    )


async def _resolve_waqi_search_item(
    item: dict[str, Any],
    *,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    token: str,
    fallback_query: str,
    resolved_pin: str | None,
    require_india: bool,
    allow_foreign: bool,
    must_match_query: bool,
    nearby_for: str | None,
) -> AQIData | None:
    """Validate and convert a single WAQI search result item to AQIData."""
    parsed_aqi = parse_waqi_aqi(item.get("aqi"))
    if parsed_aqi is None:
        return None
    raw_station = item.get("station")
    station_info: dict[str, Any] = raw_station if isinstance(raw_station, dict) else {}
    station_name = str(station_info.get("name") or fallback_query)
    if not allow_foreign and is_non_india_station(station_name, station_info.get("geo")):
        return None
    query_lower = fallback_query.strip().lower()
    if must_match_query and not re.search(rf"\b{re.escape(query_lower)}\b", station_name.lower()):
        return None

    uid = item.get("uid")
    if uid is not None:
        try:
            return await fetch_waqi_feed_payload(
                f"https://api.waqi.info/feed/@{uid}/",
                settings=settings,
                external_client=external_client,
                token=token,
                fallback_name=station_name,
                resolved_pin=resolved_pin,
                grid_lat=None,
                grid_lon=None,
                require_india=require_india or not allow_foreign,
                nearby_for=nearby_for,
            )
        except AQI_PROVIDER_ERRORS as exc:
            log_event(logger, "aqi_uid_enrich_failed", error=type(exc).__name__)

    raw_time = item.get("time")
    time_info: dict[str, Any] = raw_time if isinstance(raw_time, dict) else {}
    observed = str(time_info.get("stime") or datetime.now(tz=UTC).isoformat())
    return build_aqi_data(
        location_name=format_waqi_station_name(
            station_name, resolved_pin=resolved_pin, nearby_for=nearby_for
        ),
        aqi=parsed_aqi,
        source=AQIProviderSource.WAQI,
        observed_at=observed,
        is_fallback=False,
    )


async def search_waqi_keyword(
    *,
    keyword: str,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    token: str,
    fallback_query: str,
    resolved_pin: str | None,
    require_india: bool,
    must_match_query: bool = False,
    nearby_for: str | None = None,
) -> AQIData | None:
    """Query WAQI search API and prefer Indian stations over foreign collisions."""
    search_payload = await request_json(
        "https://api.waqi.info/search/",
        settings=settings,
        external_client=external_client,
        params={"keyword": keyword, "token": token},
    )
    if search_payload.get("status") != "ok":
        return None
    matches = search_payload.get("data")
    if not isinstance(matches, list):
        return None

    passes = (False,) if require_india else (False, True)
    for allow_foreign in passes:
        for item in matches:
            if not isinstance(item, dict):
                continue
            resolved = await _resolve_waqi_search_item(
                item,
                settings=settings,
                external_client=external_client,
                token=token,
                fallback_query=fallback_query,
                resolved_pin=resolved_pin,
                require_india=require_india,
                allow_foreign=allow_foreign,
                must_match_query=must_match_query,
                nearby_for=nearby_for,
            )
            if resolved is not None:
                return resolved
    return None


async def _fetch_waqi_india_fallbacks(
    *,
    safe_query: str,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    token: str,
    resolved_pin: str | None,
    nearby_kerala: str | None,
) -> AQIData | None:
    """Retry WAQI with explicit India suffix and Indian city coordinate fallback."""
    india_search = await search_waqi_keyword(
        keyword=f"{safe_query} India",
        settings=settings,
        external_client=external_client,
        token=token,
        fallback_query=safe_query,
        resolved_pin=resolved_pin,
        require_india=True,
        must_match_query=True,
        nearby_for=nearby_kerala,
    )
    if india_search is not None:
        return india_search

    coords = INDIAN_CITY_COORDS.get(safe_query.lower())
    if coords is None:
        return None
    city_lat, city_lon = coords
    return await fetch_waqi_feed_payload(
        f"https://api.waqi.info/feed/geo:{city_lat};{city_lon}/",
        settings=settings,
        external_client=external_client,
        token=token,
        fallback_name=safe_query,
        resolved_pin=resolved_pin,
        grid_lat=city_lat,
        grid_lon=city_lon,
        require_india=True,
        nearby_for=safe_query,
    )


async def fetch_waqi(
    *,
    settings: Settings,
    external_client: httpx.AsyncClient | None,
    query: str | None,
    grid_lat: float | None,
    grid_lon: float | None,
    resolved_pin: str | None = None,
    require_india: bool = False,
) -> AQIData | None:
    """Query WAQI feed by geo/city, falling back to India-scoped search & city coords."""
    token = settings.waqi_api_key.get_secret_value().strip() if settings.waqi_api_key else ""
    if not token:
        return None

    if grid_lat is not None and grid_lon is not None:
        return await fetch_waqi_feed_payload(
            f"https://api.waqi.info/feed/geo:{grid_lat};{grid_lon}/",
            settings=settings,
            external_client=external_client,
            token=token,
            fallback_name=query or "Current Area",
            resolved_pin=resolved_pin,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
        )

    safe_query = sanitize_user_text(query or "delhi", max_length=MAX_WAQI_QUERY_LEN)
    direct = await fetch_waqi_feed_payload(
        f"https://api.waqi.info/feed/{safe_query}/",
        settings=settings,
        external_client=external_client,
        token=token,
        fallback_name=safe_query,
        resolved_pin=resolved_pin,
        grid_lat=None,
        grid_lon=None,
        require_india=require_india,
    )
    if direct is not None:
        return direct

    nearby_kerala = safe_query if safe_query.lower() == "kerala" else None
    matched = await search_waqi_keyword(
        keyword=safe_query,
        settings=settings,
        external_client=external_client,
        token=token,
        fallback_query=safe_query,
        resolved_pin=resolved_pin,
        require_india=require_india,
        nearby_for=nearby_kerala,
    )
    if matched is not None or not require_india:
        return matched

    return await _fetch_waqi_india_fallbacks(
        safe_query=safe_query,
        settings=settings,
        external_client=external_client,
        token=token,
        resolved_pin=resolved_pin,
        nearby_kerala=nearby_kerala,
    )
