"""Air quality service: WAQI primary, OpenAQ fallback, 15-min TTL cache, and demo fallback."""

from __future__ import annotations

import asyncio
import json
import math
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.core.cache import TTLCache, stable_hash
from app.core.config import DEMO_AQI_PATH, Settings
from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text
from app.models.aqi import AQIBand, AQIData, AQIProviderSource, ForecastDay, ForecastResponse

logger = get_logger("services.aqi")

_PIN_SIX_DIGIT_RE = re.compile(r"^\d{6}$")
_NUMERIC_PIN_INPUT_RE = re.compile(r"^[\d\s-]+$")

# Ordered most-specific prefix first: maps Indian postal PIN prefixes to (demo_key, city_name).
_PIN_PREFIX_RESOLUTION: tuple[tuple[str, tuple[str | None, str]], ...] = (
    ("2013", ("noida", "Noida")),
    ("2010", ("ghaziabad", "Ghaziabad")),
    ("2012", ("ghaziabad", "Ghaziabad")),
    ("110", ("delhi", "Delhi")),
    ("122", ("gurugram", "Gurugram")),
    ("121", ("faridabad", "Faridabad")),
    ("201", ("noida", "Noida")),
    ("400", ("mumbai", "Mumbai")),
    ("560", ("bengaluru", "Bengaluru")),
    ("700", ("kolkata", "Kolkata")),
    ("226", ("lucknow", "Lucknow")),
    ("600", (None, "Chennai")),
    ("500", (None, "Hyderabad")),
    ("411", (None, "Pune")),
    ("302", (None, "Jaipur")),
    ("380", (None, "Ahmedabad")),
    ("160", (None, "Chandigarh")),
    ("670", (None, "Kannur")),
    ("671", (None, "Kasaragod")),
    ("673", (None, "Kozhikode")),
    ("676", (None, "Malappuram")),
    ("678", (None, "Palakkad")),
    ("680", (None, "Thrissur")),
    ("682", (None, "Kochi")),
    ("683", (None, "Kochi")),
    ("685", (None, "Idukki")),
    ("686", (None, "Kottayam")),
    ("688", (None, "Alappuzha")),
    ("689", (None, "Pathanamthitta")),
    ("691", (None, "Kollam")),
    ("695", (None, "Thiruvananthapuram")),
    ("67", (None, "Kozhikode")),
    ("68", (None, "Kochi")),
    ("69", (None, "Thiruvananthapuram")),
    ("793", (None, "Shillong")),
)

_CITY_NAME_ALIASES: dict[str, str] = {
    "new delhi": "delhi",
    "ncr": "delhi-ncr",
    "gurgaon": "gurugram",
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "cochin": "kochi",
    "trivandrum": "thiruvananthapuram",
    "calicut": "kozhikode",
    "കേരളം": "kerala",
    "കൊച്ചി": "kochi",
    "केरल": "kerala",
    "कोच्चि": "kochi",
}

_PROVIDER_QUERY_ALIASES: dict[str, str] = {
    "delhi-ncr": "delhi",
    "ncr": "delhi",
    "new delhi": "delhi",
    "gurgaon": "gurugram",
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "cochin": "kochi",
    "trivandrum": "thiruvananthapuram",
    "calicut": "kozhikode",
    "കേരളം": "kerala",
    "കൊച്ചി": "kochi",
    "केरल": "kerala",
    "कोच्चि": "kochi",
}

_INDIA_LAT_MIN = 6.0
_INDIA_LAT_MAX = 37.5
_INDIA_LON_MIN = 68.0
_INDIA_LON_MAX = 97.6

_FOREIGN_PLACE_MARKERS: tuple[str, ...] = (
    "japan",
    "prefecture",
    "united states",
    "usa",
    "oregon",
    "massachusetts",
    "china",
    "beijing",
    "shanghai",
    "korea",
    "pakistan",
    "sindh",
    "lahore",
    "karachi",
    "bangladesh",
    "dhaka",
    "united kingdom",
    "israel",
    "jerusalem",
)

_INDIAN_CITY_COORDS: dict[str, tuple[float, float]] = {
    "delhi": (28.61, 77.21),
    "delhi-ncr": (28.61, 77.21),
    "new delhi": (28.61, 77.21),
    "gurugram": (28.46, 77.03),
    "gurgaon": (28.46, 77.03),
    "noida": (28.54, 77.39),
    "ghaziabad": (28.67, 77.45),
    "faridabad": (28.41, 77.32),
    "mumbai": (19.08, 72.88),
    "bengaluru": (12.97, 77.59),
    "bangalore": (12.97, 77.59),
    "kolkata": (22.57, 88.36),
    "lucknow": (26.85, 80.95),
    "chennai": (13.08, 80.27),
    "hyderabad": (17.39, 78.49),
    "pune": (18.52, 73.86),
    "jaipur": (26.91, 75.79),
    "ahmedabad": (23.02, 72.57),
    "chandigarh": (30.73, 76.78),
    "kochi": (9.98, 76.28),
    "cochin": (9.98, 76.28),
    "ernakulam": (9.98, 76.28),
    "kerala": (10.52, 76.21),
    "thiruvananthapuram": (8.52, 76.94),
    "trivandrum": (8.52, 76.94),
    "kozhikode": (11.25, 75.78),
    "calicut": (11.25, 75.78),
    "thrissur": (10.52, 76.21),
    "kannur": (11.87, 75.37),
    "kollam": (8.89, 76.61),
    "kottayam": (9.59, 76.52),
    "alappuzha": (9.49, 76.34),
    "palakkad": (10.79, 76.65),
    "idukki": (9.85, 76.97),
    "wayanad": (11.69, 76.13),
    "malappuram": (11.05, 76.07),
    "kasaragod": (12.50, 74.99),
    "pathanamthitta": (9.26, 76.79),
    "salem": (11.66, 78.15),
    "shillong": (25.58, 91.89),
}

_INDIA_SCOPED_QUERIES: frozenset[str] = frozenset(_INDIAN_CITY_COORDS.keys()) | {
    city.lower() for _, (_, city) in _PIN_PREFIX_RESOLUTION
}

_CPCB_BANDS: tuple[tuple[int, AQIBand, str, str, str], ...] = (
    (
        50,
        AQIBand.GOOD,
        "Good",
        "अच्छा",
        "Air is clean; normal outdoor activities and ventilation are safe.",
    ),
    (
        100,
        AQIBand.SATISFACTORY,
        "Satisfactory",
        "संतोषजनक",
        "Generally acceptable; sensitive individuals should watch for mild symptoms.",
    ),
    (
        200,
        AQIBand.MODERATE,
        "Moderate",
        "मध्यम",
        "People with asthma, kids, and older adults should reduce heavy outdoor exertion.",
    ),
    (
        300,
        AQIBand.POOR,
        "Poor",
        "खराब",
        "Avoid morning/evening roadside exercise; wear N95/FFP2 masks outdoors.",
    ),
    (
        400,
        AQIBand.VERY_POOR,
        "Very Poor",
        "बहुत खराब",
        "Keep kids and elderly indoors during peak smog; use HEPA/DIY box-fan filtration.",
    ),
    (
        9999,
        AQIBand.SEVERE,
        "Severe",
        "गंभीर",
        "Health alert: seal indoor drafts, run clean-air filtration, and skip outdoor play.",
    ),
)


_BAND_LABELS_MULTILINGUAL: dict[AQIBand, dict[str, str]] = {
    AQIBand.GOOD: {
        "en": "Good",
        "hi": "अच्छा (Good)",
        "ta": "நல்லது (Good)",
        "te": "మంచిది (Good)",
        "mr": "चांगली (Good)",
        "ml": "നല്ലത് (Good)",
    },
    AQIBand.SATISFACTORY: {
        "en": "Satisfactory",
        "hi": "संतोषजनक (Satisfactory)",
        "ta": "திருப்திகரமானது (Satisfactory)",
        "te": "సంతృప్తికరంగా ఉంది (Satisfactory)",
        "mr": "समाधानकारक (Satisfactory)",
        "ml": "തൃപ്തികരം (Satisfactory)",
    },
    AQIBand.MODERATE: {
        "en": "Moderate",
        "hi": "मध्यम (Moderate)",
        "ta": "மிதமானது (Moderate)",
        "te": "మధ్యస్థం (Moderate)",
        "mr": "मध्यम (Moderate)",
        "ml": "മിതമായത് (Moderate)",
    },
    AQIBand.POOR: {
        "en": "Poor",
        "hi": "खराब (Poor)",
        "ta": "மோசமானது (Poor)",
        "te": "చెడుగా ఉంది (Poor)",
        "mr": "खराब (Poor)",
        "ml": "മോശം (Poor)",
    },
    AQIBand.VERY_POOR: {
        "en": "Very Poor",
        "hi": "बहुत खराब (Very Poor)",
        "ta": "மிக மோசமானது (Very Poor)",
        "te": "చాలా చెడ్డది (Very Poor)",
        "mr": "अतिशय खराब (Very Poor)",
        "ml": "വളരെ മോശം (Very Poor)",
    },
    AQIBand.SEVERE: {
        "en": "Severe",
        "hi": "गंभीर (Severe)",
        "ta": "கடுமையானது (Severe)",
        "te": "తీవ్రమైనది (Severe)",
        "mr": "गंभीर (Severe)",
        "ml": "അതീവ ഗുരുതരം (Severe)",
    },
}


def classify_aqi_band(aqi: int) -> tuple[AQIBand, str, str, str]:
    """Map numeric AQI to CPCB band enum, English/Hindi labels, and advisory text."""
    bounded = max(0, aqi)
    for upper, band, label_en, label_hi, summary in _CPCB_BANDS:
        if bounded <= upper:
            return band, label_en, label_hi, summary
    return _CPCB_BANDS[-1][1:]


def pm25_to_cpcb_aqi(pm25: float) -> int:
    """Convert 24h-equivalent PM2.5 (ug/m3) to India CPCB NAQI sub-index."""
    c = max(0.0, pm25)
    breakpoints = (
        (0.0, 30.0, 0, 50),
        (30.0, 60.0, 51, 100),
        (60.0, 90.0, 101, 200),
        (90.0, 120.0, 201, 300),
        (120.0, 250.0, 301, 400),
        (250.0, 500.0, 401, 500),
    )
    for c_low, c_high, i_low, i_high in breakpoints:
        if c <= c_high:
            ratio = (c - c_low) / (c_high - c_low)
            return round(i_low + ratio * (i_high - i_low))
    return 500


def round_coordinates(lat: float, lon: float, decimals: int = 2) -> tuple[float, float]:
    """Coarsen GPS coordinates to a ~1.1 km grid before sending to third-party APIs."""
    return round(lat, decimals), round(lon, decimals)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute approximate great-circle distance in km between two points."""
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


class AQIDataUnavailableError(RuntimeError):
    """Raised when no live, cached, or demo AQI reading is available."""


class AQILocationUnresolvableError(AQIDataUnavailableError):
    """Raised when a PIN code is malformed or cannot be mapped to a location."""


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

    async def _request_json(
        self,
        url: str,
        *,
        params: dict[str, str | float | int] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Perform an async GET with configured timeout and exponential-backoff retries."""
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(
            timeout=self.settings.external_timeout_seconds
        )
        try:
            last_error: Exception | None = None
            for attempt in range(self.settings.max_retries + 1):
                try:
                    resp = await client.get(url, params=params, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                    if isinstance(data, dict):
                        return data
                    raise ValueError("Expected JSON object from AQI provider")
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc
                    if attempt < self.settings.max_retries:
                        await asyncio.sleep(0.25 * (2**attempt))
            if last_error is not None:
                raise last_error
            raise RuntimeError("AQI request failed without exception")
        finally:
            if owns_client:
                await client.aclose()

    def _build_aqi_data(
        self,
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
            location_name=location_name[:120],
            aqi=max(0, min(999, aqi)),
            band=band,
            band_label_en=label_en,
            band_label_hi=label_hi,
            band_labels=_BAND_LABELS_MULTILINGUAL[band],
            pm25=round(pm25, 1) if pm25 is not None else None,
            pm10=round(pm10, 1) if pm10 is not None else None,
            dominant_pollutant=dominant_pollutant[:32],
            source=source,
            observed_at=observed_at or datetime.now(tz=UTC).isoformat(),
            is_fallback=is_fallback,
            advisory_summary=summary,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
        )

    def resolve_pin_query(self, clean_query: str) -> tuple[str | None, str, str, bool] | None:
        """Resolve an Indian 6-digit PIN via exact match, then prefix mapping.

        Returns ``(demo_key, city_name, digits, is_exact_alias)`` or ``None`` if the input is
        a city/area name rather than a numeric PIN. Raises ``AQILocationUnresolvableError`` for
        malformed numeric PINs or unmapped PIN prefixes.
        """
        normalized_num = re.sub(r"^(?:pin|pincode)\s*[:\-]?\s*", "", clean_query, flags=re.I)
        if not _NUMERIC_PIN_INPUT_RE.fullmatch(normalized_num):
            return None

        digits = re.sub(r"[\s-]+", "", normalized_num)
        if not _PIN_SIX_DIGIT_RE.fullmatch(digits):
            raise AQILocationUnresolvableError(
                "Please enter a valid 6-digit Indian PIN code (e.g., 110059) "
                "or a city or area name."
            )

        pin_aliases: dict[str, str] = self._demo_data.get("pin_aliases", {})
        if digits in pin_aliases:
            alias_key = pin_aliases[digits]
            city_query = "Delhi" if alias_key == "delhi-ncr" else alias_key.title()
            return alias_key, city_query, digits, True

        for prefix, (demo_key, city_name) in _PIN_PREFIX_RESOLUTION:
            if digits.startswith(prefix):
                return demo_key, city_name, digits, False

        raise AQILocationUnresolvableError(
            f"Could not match PIN code '{digits}' to a city. "
            "Please enter a city or area name instead."
        )

    def _find_demo_entry_for_query(self, query: str) -> tuple[str, dict[str, Any]] | None:
        """Match a city or area name cleanly against demo locations without false falls."""
        locations: dict[str, dict[str, Any]] = self._demo_data["locations"]
        normalized = sanitize_user_text(query, max_length=100).lower()
        normalized = _CITY_NAME_ALIASES.get(normalized, normalized)

        if normalized in locations:
            return normalized, locations[normalized]

        for key, entry in locations.items():
            if re.search(rf"\b{re.escape(key)}\b", normalized):
                return key, entry
            if len(normalized) >= 3 and re.search(
                rf"\b{re.escape(normalized)}\b", str(entry["location_name"]).lower()
            ):
                return key, entry
        return None

    async def _fetch_waqi_feed_payload(
        self,
        endpoint: str,
        *,
        token: str,
        fallback_name: str,
        resolved_pin: str | None,
        grid_lat: float | None,
        grid_lon: float | None,
        require_india: bool = False,
        nearby_for: str | None = None,
    ) -> AQIData | None:
        """Fetch and normalize a single WAQI feed URL."""
        payload = await self._request_json(endpoint, params={"token": token})
        if payload.get("status") != "ok":
            return None

        data = payload.get("data", {})
        if not isinstance(data, dict):
            return None
        parsed_aqi = _parse_waqi_aqi(data.get("aqi"))
        if parsed_aqi is None:
            return None

        iaqi = data.get("iaqi", {}) if isinstance(data.get("iaqi"), dict) else {}
        pm25 = _extract_nested_float(iaqi, "pm25", "v")
        pm10 = _extract_nested_float(iaqi, "pm10", "v")
        city_info = data.get("city", {}) if isinstance(data.get("city"), dict) else {}
        raw_city_name = str(city_info.get("name") or fallback_name or "Current Area")
        city_geo = city_info.get("geo")
        if require_india and _is_non_india_station(raw_city_name, city_geo):
            return None

        station_lat, station_lon = _parse_waqi_geo(city_geo)
        resolved_lat = grid_lat if grid_lat is not None else station_lat
        resolved_lon = grid_lon if grid_lon is not None else station_lon
        if resolved_lat is not None and resolved_lon is not None:
            resolved_lat, resolved_lon = round_coordinates(
                resolved_lat, resolved_lon, self.settings.location_grid_decimals
            )

        city_name = _format_waqi_station_name(
            raw_city_name,
            resolved_pin=resolved_pin,
            nearby_for=nearby_for,
        )
        dominant = str(data.get("dominentpol") or "PM2.5").upper()
        observed = str((data.get("time") or {}).get("iso") or datetime.now(tz=UTC).isoformat())

        return self._build_aqi_data(
            location_name=city_name,
            aqi=parsed_aqi,
            source=AQIProviderSource.WAQI,
            pm25=pm25,
            pm10=pm10,
            dominant_pollutant=dominant,
            observed_at=observed,
            is_fallback=False,
            grid_lat=resolved_lat,
            grid_lon=resolved_lon,
        )

    async def _search_waqi_keyword(
        self,
        *,
        keyword: str,
        token: str,
        fallback_query: str,
        resolved_pin: str | None,
        require_india: bool,
        must_match_query: bool = False,
        nearby_for: str | None = None,
    ) -> AQIData | None:
        """Query WAQI search API and prefer Indian stations over foreign collisions."""
        search_payload = await self._request_json(
            "https://api.waqi.info/search/",
            params={"keyword": keyword, "token": token},
        )
        if search_payload.get("status") != "ok":
            return None
        matches = search_payload.get("data")
        if not isinstance(matches, list):
            return None

        passes = (False,) if require_india else (False, True)
        query_lower = fallback_query.strip().lower()
        for allow_foreign in passes:
            for item in matches:
                if not isinstance(item, dict):
                    continue
                parsed_aqi = _parse_waqi_aqi(item.get("aqi"))
                if parsed_aqi is None:
                    continue
                uid = item.get("uid")
                raw_station = item.get("station")
                station_info: dict[str, Any] = raw_station if isinstance(raw_station, dict) else {}
                station_name = str(station_info.get("name") or fallback_query)
                station_geo = station_info.get("geo")
                if not allow_foreign and _is_non_india_station(station_name, station_geo):
                    continue
                if must_match_query and not re.search(
                    rf"\b{re.escape(query_lower)}\b", station_name.lower()
                ):
                    continue

                if uid is not None:
                    try:
                        uid_result = await self._fetch_waqi_feed_payload(
                            f"https://api.waqi.info/feed/@{uid}/",
                            token=token,
                            fallback_name=station_name,
                            resolved_pin=resolved_pin,
                            grid_lat=None,
                            grid_lon=None,
                            require_india=require_india or not allow_foreign,
                            nearby_for=nearby_for,
                        )
                        if uid_result is not None:
                            return uid_result
                        continue
                    except Exception as exc:
                        log_event(logger, "aqi_uid_enrich_failed", error=type(exc).__name__)

                formatted_name = _format_waqi_station_name(
                    station_name,
                    resolved_pin=resolved_pin,
                    nearby_for=nearby_for,
                )
                raw_time = item.get("time")
                time_info: dict[str, Any] = raw_time if isinstance(raw_time, dict) else {}
                observed = str(time_info.get("stime") or datetime.now(tz=UTC).isoformat())
                return self._build_aqi_data(
                    location_name=formatted_name,
                    aqi=parsed_aqi,
                    source=AQIProviderSource.WAQI,
                    observed_at=observed,
                    is_fallback=False,
                )
        return None

    async def _fetch_waqi(
        self,
        *,
        query: str | None,
        grid_lat: float | None,
        grid_lon: float | None,
        resolved_pin: str | None = None,
        require_india: bool = False,
    ) -> AQIData | None:
        """Query WAQI feed by geo/city, falling back to India-scoped search & city coords."""
        token = (
            self.settings.waqi_api_key.get_secret_value().strip()
            if self.settings.waqi_api_key
            else ""
        )
        if not token:
            return None

        if grid_lat is not None and grid_lon is not None:
            return await self._fetch_waqi_feed_payload(
                f"https://api.waqi.info/feed/geo:{grid_lat};{grid_lon}/",
                token=token,
                fallback_name=query or "Current Area",
                resolved_pin=resolved_pin,
                grid_lat=grid_lat,
                grid_lon=grid_lon,
            )

        safe_query = sanitize_user_text(query or "delhi", max_length=64)
        direct = await self._fetch_waqi_feed_payload(
            f"https://api.waqi.info/feed/{safe_query}/",
            token=token,
            fallback_name=safe_query,
            resolved_pin=resolved_pin,
            grid_lat=None,
            grid_lon=None,
            require_india=require_india,
        )
        if direct is not None:
            return direct

        # Fallback: WAQI keyword search (prefer Indian stations; reject foreign collisions)
        matched = await self._search_waqi_keyword(
            keyword=safe_query,
            token=token,
            fallback_query=safe_query,
            resolved_pin=resolved_pin,
            require_india=require_india,
            nearby_for=safe_query if safe_query.lower() == "kerala" else None,
        )
        if matched is not None:
            return matched

        if require_india:
            india_search = await self._search_waqi_keyword(
                keyword=f"{safe_query} India",
                token=token,
                fallback_query=safe_query,
                resolved_pin=resolved_pin,
                require_india=True,
                must_match_query=True,
                nearby_for=safe_query if safe_query.lower() == "kerala" else None,
            )
            if india_search is not None:
                return india_search

            coords = _INDIAN_CITY_COORDS.get(safe_query.lower())
            if coords is not None:
                city_lat, city_lon = coords
                return await self._fetch_waqi_feed_payload(
                    f"https://api.waqi.info/feed/geo:{city_lat};{city_lon}/",
                    token=token,
                    fallback_name=safe_query,
                    resolved_pin=resolved_pin,
                    grid_lat=city_lat,
                    grid_lon=city_lon,
                    require_india=True,
                    nearby_for=safe_query,
                )
        return None

    async def _fetch_openaq(
        self,
        *,
        query: str | None,
        grid_lat: float | None,
        grid_lon: float | None,
        demo_key: str | None = None,
    ) -> AQIData | None:
        """Query OpenAQ v3 API as secondary fallback provider."""
        api_key = (
            self.settings.openaq_api_key.get_secret_value().strip()
            if self.settings.openaq_api_key
            else ""
        )
        if not api_key:
            return None

        headers = {"X-API-Key": api_key}
        if grid_lat is None or grid_lon is None:
            locations: dict[str, dict[str, Any]] = self._demo_data["locations"]
            entry: dict[str, Any] | None = None
            if demo_key and demo_key in locations:
                entry = locations[demo_key]
            elif query:
                matched = self._find_demo_entry_for_query(query)
                if matched:
                    entry = matched[1]
            if entry is not None:
                grid_lat = float(entry["grid_lat"])
                grid_lon = float(entry["grid_lon"])
            elif query and query.lower() in _INDIAN_CITY_COORDS:
                grid_lat, grid_lon = _INDIAN_CITY_COORDS[query.lower()]
            else:
                return None

        loc_payload = await self._request_json(
            "https://api.openaq.org/v3/locations",
            params={
                "coordinates": f"{grid_lat},{grid_lon}",
                "radius": 15000,
                "limit": 3,
            },
            headers=headers,
        )
        results = loc_payload.get("results")
        if not isinstance(results, list) or not results:
            return None

        first = results[0]
        loc_id = first.get("id")
        if loc_id is None:
            return None

        latest = await self._request_json(
            f"https://api.openaq.org/v3/locations/{loc_id}/latest",
            headers=headers,
        )
        latest_results = latest.get("results")
        if not isinstance(latest_results, list) or not latest_results:
            return None

        pm25_val: float | None = None
        pm10_val: float | None = None
        for item in latest_results:
            if not isinstance(item, dict):
                continue
            val = item.get("value")
            param = str(item.get("parameter") or "").lower()
            if not isinstance(val, (int, float)):
                continue
            if "25" in param and pm25_val is None:
                pm25_val = float(val)
            elif "10" in param and pm10_val is None:
                pm10_val = float(val)

        if pm25_val is None and pm10_val is None:
            return None

        effective_pm25 = pm25_val if pm25_val is not None else (pm10_val or 50) * 0.5
        computed_aqi = pm25_to_cpcb_aqi(effective_pm25)
        loc_name = str(first.get("name") or query or "OpenAQ Station")
        return self._build_aqi_data(
            location_name=loc_name,
            aqi=computed_aqi,
            source=AQIProviderSource.OPENAQ,
            pm25=pm25_val,
            pm10=pm10_val,
            dominant_pollutant="PM2.5" if pm25_val is not None else "PM10",
            is_fallback=True,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
        )

    def _lookup_demo_entry(
        self,
        *,
        query: str | None,
        grid_lat: float | None,
        grid_lon: float | None,
        pin_match: tuple[str | None, str, str, bool] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Resolve matched city/PIN/nearby coordinates from seeded winter smog data."""
        locations: dict[str, dict[str, Any]] = self._demo_data["locations"]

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
            matched = self._find_demo_entry_for_query(query)
            if matched is None:
                raise AQILocationUnresolvableError(
                    f"No live or regional demo data found for '{query}'. "
                    "Please try Delhi-NCR, Rohini, Gurugram, Noida, Mumbai, Bengaluru, "
                    "Kolkata, or Lucknow — or configure a WAQI/OpenAQ API key."
                )
            return str(matched[1]["location_name"]), matched[1]

        if grid_lat is not None and grid_lon is not None:
            nearest = min(
                locations.values(),
                key=lambda item: _haversine_km(
                    grid_lat, grid_lon, float(item["grid_lat"]), float(item["grid_lon"])
                ),
            )
            dist = _haversine_km(
                grid_lat, grid_lon, float(nearest["grid_lat"]), float(nearest["grid_lon"])
            )
            if dist <= 150.0:
                return str(nearest["location_name"]), nearest
            raise AQILocationUnresolvableError(
                "No nearby demo station found for your coordinates. "
                "Please enter a city or PIN code."
            )

        default_key = str(self._demo_data.get("default_location", "delhi-ncr"))
        entry = locations[default_key]
        return str(entry["location_name"]), entry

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
        clean_query = sanitize_user_text(query, max_length=100) if query else None
        pin_match = self.resolve_pin_query(clean_query) if clean_query else None
        provider_query = (
            pin_match[1]
            if pin_match
            else (
                _PROVIDER_QUERY_ALIASES.get(clean_query.lower(), clean_query)
                if clean_query
                else None
            )
        )
        resolved_pin = pin_match[2] if pin_match else None
        demo_key = pin_match[0] if pin_match else None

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

        if prefer_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached.model_copy(
                    update={"source": AQIProviderSource.CACHE, "is_fallback": True}
                )

        # 1. Primary provider: WAQI
        require_india = bool(pin_match) or bool(
            provider_query and provider_query.lower() in _INDIA_SCOPED_QUERIES
        )
        try:
            waqi_data = await self._fetch_waqi(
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
        except Exception as exc:
            log_event(logger, "aqi_provider_failed", provider="waqi", error=type(exc).__name__)

        # 2. Secondary provider: OpenAQ
        try:
            openaq_data = await self._fetch_openaq(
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
        except Exception as exc:
            log_event(logger, "aqi_provider_failed", provider="openaq", error=type(exc).__name__)

        # 3. Stale cache fallback (if previously fetched live)
        if cache_key in self._stale_cache:
            stale = self._stale_cache[cache_key]
            log_event(logger, "aqi_served_stale_cache", band=stale.band.value)
            return stale.model_copy(update={"source": AQIProviderSource.CACHE, "is_fallback": True})

        if not allow_demo:
            raise AQIDataUnavailableError("No live or cached AQI data available for this location.")

        # 4. Seeded demo snapshot fallback (only for matched city/PIN/nearby coords)
        location_label, demo_entry = self._lookup_demo_entry(
            query=clean_query,
            grid_lat=grid_lat,
            grid_lon=grid_lon,
            pin_match=pin_match,
        )

        demo_aqi = self._build_aqi_data(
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
        location: str,
        lat: float | None = None,
        lon: float | None = None,
    ) -> ForecastResponse:
        """Build a 7-day winter smog trajectory grounded in current AQI."""
        current = await self.get_aqi(query=location, lat=lat, lon=lon)
        offsets = (0, 18, -14, -26, 22, -32, -18)
        today = datetime.now(tz=UTC).date()
        days: list[ForecastDay] = []
        for idx, offset in enumerate(offsets):
            day_date = today + timedelta(days=idx)
            expected_aqi = max(25, min(490, current.aqi + offset))
            band, label_en, _, _ = classify_aqi_band(expected_aqi)
            expected_pm25 = round(max(8.0, (current.pm25 or expected_aqi * 0.52) + offset * 0.5), 1)
            window = "13:00-16:00" if expected_aqi <= 400 else "Keep sealed (filtration only)"
            note = (
                f"{label_en}: prioritize indoor play and afternoon cross-ventilation."
                if expected_aqi > 200
                else f"{label_en}: lighter outdoor errands are safer midday."
            )
            days.append(
                ForecastDay(
                    date=day_date.isoformat(),
                    day_label="Today" if idx == 0 else day_date.strftime("%a"),
                    expected_aqi=expected_aqi,
                    band=band,
                    expected_pm25=expected_pm25,
                    best_ventilation_window=window,
                    notes=note,
                )
            )
        return ForecastResponse(
            location_name=current.location_name,
            source=current.source,
            days=days,
        )


def _parse_waqi_aqi(value: Any) -> int | None:
    """Extract a valid non-negative integer AQI from a WAQI numeric or string field."""
    if isinstance(value, (int, float)):
        return round(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _parse_waqi_geo(geo: Any) -> tuple[float | None, float | None]:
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


def _is_non_india_station(name: str, geo: Any = None) -> bool:
    """Return True when a station sits outside India bounds or carries foreign labels."""
    lat, lon = _parse_waqi_geo(geo)
    if lat is not None and lon is not None:
        return not (
            _INDIA_LAT_MIN <= lat <= _INDIA_LAT_MAX and _INDIA_LON_MIN <= lon <= _INDIA_LON_MAX
        )
    lower = name.lower()
    if re.search(r"\bindia\b", lower):
        return False
    return any(
        re.search(rf"(?:^|[,\s]){re.escape(marker)}(?:$|[,\s])", lower)
        for marker in _FOREIGN_PLACE_MARKERS
    )


def _format_waqi_station_name(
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


def _extract_nested_float(mapping: dict[str, Any], key: str, subkey: str) -> float | None:
    """Safely extract a numeric value from nested WAQI iaqi dictionary."""
    node = mapping.get(key)
    if isinstance(node, dict):
        val = node.get(subkey)
        if isinstance(val, (int, float)):
            return float(val)
    return None
