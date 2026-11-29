"""Location, Indian PIN, station-scoping, and demo snapshot resolution helpers."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.core.security import sanitize_user_text
from app.models.aqi import AQIData, AQIProviderSource
from app.services.aqi_constants import (
    BAND_LABELS_MULTILINGUAL,
    CITY_NAME_ALIASES,
    DEMO_COORD_RADIUS_KM,
    FOREIGN_PLACE_MARKERS,
    INDIA_LAT_MAX,
    INDIA_LAT_MIN,
    INDIA_LON_MAX,
    INDIA_LON_MIN,
    MAX_AQI_VALUE,
    MAX_LOCATION_NAME_LEN,
    MAX_POLLUTANT_LEN,
    MAX_QUERY_LEN,
    PIN_PREFIX_RESOLUTION,
    AQILocationUnresolvableError,
    classify_aqi_band,
    haversine_km,
)

_PIN_SIX_DIGIT_RE = re.compile(r"^\d{6}$")
_NUMERIC_PIN_INPUT_RE = re.compile(r"^[\d\s-]+$")

PinResolution = tuple[str | None, str, str, bool]


def parse_waqi_aqi(value: Any) -> int | None:
    """Extract a valid non-negative integer AQI from a WAQI numeric or string field."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def parse_waqi_geo(geo: Any) -> tuple[float | None, float | None]:
    """Safely extract numeric (lat, lon) coordinates from a WAQI geo list."""
    if (
        isinstance(geo, (list, tuple))
        and len(geo) == 2
        and isinstance(geo[0], (int, float))
        and isinstance(geo[1], (int, float))
        and not isinstance(geo[0], bool)
        and not isinstance(geo[1], bool)
    ):
        return float(geo[0]), float(geo[1])
    return None, None


def is_non_india_station(name: str, geo: Any = None) -> bool:
    """Return True when a station sits outside India bounds or carries foreign labels."""
    lat, lon = parse_waqi_geo(geo)
    if lat is not None and lon is not None:
        return not (INDIA_LAT_MIN <= lat <= INDIA_LAT_MAX and INDIA_LON_MIN <= lon <= INDIA_LON_MAX)
    lower = name.lower()
    if re.search(r"\bindia\b", lower):
        return False
    return any(
        re.search(rf"(?:^|[,\s]){re.escape(marker)}(?:$|[,\s])", lower)
        for marker in FOREIGN_PLACE_MARKERS
    )


def format_waqi_station_name(
    raw_name: str,
    *,
    resolved_pin: str | None = None,
    nearby_for: str | None = None,
) -> str:
    """Format a WAQI station name with optional nearby-city and Indian PIN context."""
    name = raw_name.strip() or "Current Area"
    if nearby_for and nearby_for.lower() not in name.lower():
        display_nearby = nearby_for.title() if nearby_for.islower() else nearby_for
        name = f"{name} (near {display_nearby})"
    if resolved_pin and resolved_pin not in name:
        name = f"{name} (PIN {resolved_pin})"
    return name


def extract_nested_float(mapping: dict[str, Any], key: str, subkey: str) -> float | None:
    """Safely extract a numeric value from nested WAQI iaqi dictionary."""
    node = mapping.get(key)
    if isinstance(node, dict):
        val = node.get(subkey)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    return None


def build_aqi_data(
    *,
    location_name: str,
    aqi: int,
    source: AQIProviderSource,
    pm25: float | None = None,
    pm10: float | None = None,
    dominant_pollutant: str = "PM2.5",
    observed_at: str | None = None,
    is_fallback: bool = False,
    grid_lat: float | None = None,
    grid_lon: float | None = None,
) -> AQIData:
    """Construct a normalized AQIData model with CPCB classification."""
    band, label_en, label_hi, summary = classify_aqi_band(aqi)
    return AQIData(
        location_name=location_name[:MAX_LOCATION_NAME_LEN],
        aqi=max(0, min(MAX_AQI_VALUE, aqi)),
        band=band,
        band_label_en=label_en,
        band_label_hi=label_hi,
        band_labels=BAND_LABELS_MULTILINGUAL[band],
        pm25=round(pm25, 1) if pm25 is not None else None,
        pm10=round(pm10, 1) if pm10 is not None else None,
        dominant_pollutant=dominant_pollutant[:MAX_POLLUTANT_LEN],
        source=source,
        observed_at=observed_at or datetime.now(tz=UTC).isoformat(),
        is_fallback=is_fallback,
        advisory_summary=summary,
        grid_lat=grid_lat,
        grid_lon=grid_lon,
    )


def resolve_pin_query(demo_data: dict[str, Any], clean_query: str) -> PinResolution | None:
    """Resolve an Indian 6-digit PIN via exact match, then prefix mapping."""
    normalized_num = re.sub(r"^(?:pin|pincode)\s*[:\-]?\s*", "", clean_query, flags=re.I)
    if not _NUMERIC_PIN_INPUT_RE.fullmatch(normalized_num):
        return None

    digits = re.sub(r"[\s-]+", "", normalized_num)
    if not _PIN_SIX_DIGIT_RE.fullmatch(digits):
        raise AQILocationUnresolvableError(
            "Please enter a valid 6-digit Indian PIN code (e.g., 110059) " "or a city or area name."
        )

    pin_aliases: dict[str, str] = demo_data.get("pin_aliases", {})
    if digits in pin_aliases:
        alias_key = pin_aliases[digits]
        city_query = "Delhi" if alias_key == "delhi-ncr" else alias_key.title()
        return alias_key, city_query, digits, True

    for prefix, (demo_key, city_name) in PIN_PREFIX_RESOLUTION:
        if digits.startswith(prefix):
            return demo_key, city_name, digits, False

    raise AQILocationUnresolvableError(
        f"Could not match PIN code '{digits}' to a city. "
        "Please enter a city or area name instead."
    )


def find_demo_entry_for_query(
    demo_data: dict[str, Any],
    query: str,
) -> tuple[str, dict[str, Any]] | None:
    """Match a city or area name cleanly against demo locations without false fallbacks."""
    locations: dict[str, dict[str, Any]] = demo_data["locations"]
    normalized = sanitize_user_text(query, max_length=MAX_QUERY_LEN).lower()
    normalized = CITY_NAME_ALIASES.get(normalized, normalized)

    if normalized in locations:
        return normalized, locations[normalized]

    for key, entry in locations.items():
        if re.search(rf"\b{re.escape(key)}\b", normalized):
            return key, entry
        if len(normalized) >= 3 and re.search(
            rf"\b{re.escape(normalized)}\b",
            str(entry["location_name"]).lower(),
        ):
            return key, entry
    return None


def _match_demo_by_coords(
    locations: dict[str, dict[str, Any]],
    grid_lat: float,
    grid_lon: float,
) -> tuple[str, dict[str, Any]]:
    """Find the closest demo station within the regional radius or fail clearly."""
    nearest = min(
        locations.values(),
        key=lambda item: haversine_km(
            grid_lat, grid_lon, float(item["grid_lat"]), float(item["grid_lon"])
        ),
    )
    dist = haversine_km(grid_lat, grid_lon, float(nearest["grid_lat"]), float(nearest["grid_lon"]))
    if dist <= DEMO_COORD_RADIUS_KM:
        return str(nearest["location_name"]), nearest
    raise AQILocationUnresolvableError(
        "No nearby demo station found for your coordinates. Please enter a city or PIN code."
    )


def lookup_demo_entry(
    demo_data: dict[str, Any],
    *,
    query: str | None,
    grid_lat: float | None,
    grid_lon: float | None,
    pin_match: PinResolution | None = None,
) -> tuple[str, dict[str, Any]]:
    """Resolve matched city/PIN/nearby coordinates from seeded winter smog data."""
    locations: dict[str, dict[str, Any]] = demo_data["locations"]

    if pin_match is not None:
        demo_key, city_name, compact_pin, is_exact_alias = pin_match
        if not demo_key or demo_key not in locations:
            raise AQILocationUnresolvableError(
                f"No demo station data for {city_name} (PIN {compact_pin}). "
                "Please try a Delhi-NCR / major city or configure a WAQI API key."
            )
        entry = locations[demo_key]
        label = (
            f"{entry['location_name']} (PIN {compact_pin})"
            if is_exact_alias
            else f"{city_name} (PIN {compact_pin})"
        )
        return label, entry

    if query:
        matched = find_demo_entry_for_query(demo_data, query)
        if matched is None:
            raise AQILocationUnresolvableError(
                f"No live or regional demo data found for '{query}'. "
                "Please try Delhi-NCR, Rohini, Gurugram, Noida, Mumbai, Bengaluru, "
                "Kolkata, or Lucknow — or configure a WAQI/OpenAQ API key."
            )
        return str(matched[1]["location_name"]), matched[1]

    if grid_lat is not None and grid_lon is not None:
        return _match_demo_by_coords(locations, grid_lat, grid_lon)

    default_key = str(demo_data.get("default_location", "delhi-ncr"))
    entry = locations[default_key]
    return str(entry["location_name"]), entry
