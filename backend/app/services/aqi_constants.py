"""Constants, Indian geolocation bounds, PIN prefix maps, and CPCB AQI conversions."""

from __future__ import annotations

import math

import httpx

from app.models.aqi import AQIBand

AQI_PROVIDER_ERRORS: tuple[type[Exception], ...] = (
    httpx.HTTPError,
    OSError,
    TimeoutError,
    ValueError,
    RuntimeError,
    LookupError,
)

INDIA_LAT_MIN = 6.0
INDIA_LAT_MAX = 37.5
INDIA_LON_MIN = 68.0
INDIA_LON_MAX = 97.6

MAX_AQI_VALUE = 999
MAX_QUERY_LEN = 100
MAX_LOCATION_NAME_LEN = 120
MAX_POLLUTANT_LEN = 32
MAX_WAQI_QUERY_LEN = 64
DEMO_COORD_RADIUS_KM = 150.0
EARTH_RADIUS_KM = 6371.0
RETRY_BACKOFF_BASE_SECONDS = 0.25

OPENAQ_SEARCH_RADIUS_M = 15000
OPENAQ_SEARCH_LIMIT = 3
OPENAQ_DEFAULT_PM10 = 50.0
OPENAQ_PM10_TO_PM25_RATIO = 0.5

FORECAST_OFFSETS: tuple[int, ...] = (0, 12, -18, 8, -28, -14, 10)
FORECAST_AQI_MIN = 25
FORECAST_AQI_MAX = 490
FORECAST_PM25_MIN = 8.0
FORECAST_PM25_DEFAULT_RATIO = 0.52
FORECAST_HIGH_AQI_THRESHOLD = 200
FORECAST_SEVERE_AQI_THRESHOLD = 400

# Ordered most-specific prefix first: maps Indian postal PIN prefixes to (demo_key, city_name).
PIN_PREFIX_RESOLUTION: tuple[tuple[str, tuple[str | None, str]], ...] = (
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

CITY_NAME_ALIASES: dict[str, str] = {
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

PROVIDER_QUERY_ALIASES: dict[str, str] = {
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

FOREIGN_PLACE_MARKERS: tuple[str, ...] = (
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

INDIAN_CITY_COORDS: dict[str, tuple[float, float]] = {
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

INDIA_SCOPED_QUERIES: frozenset[str] = frozenset(INDIAN_CITY_COORDS.keys()) | {
    city.lower() for _, (_, city) in PIN_PREFIX_RESOLUTION
}

CPCB_BANDS: tuple[tuple[int, AQIBand, str, str, str], ...] = (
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

BAND_LABELS_MULTILINGUAL: dict[AQIBand, dict[str, str]] = {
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
        "te": "చెడ్డది (Poor)",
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

_PM25_BREAKPOINTS: tuple[tuple[float, float, int, int], ...] = (
    (0.0, 30.0, 0, 50),
    (30.0, 60.0, 51, 100),
    (60.0, 90.0, 101, 200),
    (90.0, 120.0, 201, 300),
    (120.0, 250.0, 301, 400),
    (250.0, 500.0, 401, 500),
)


class AQIDataUnavailableError(RuntimeError):
    """Raised when no live, cached, or permitted demo AQI reading exists."""


class AQILocationUnresolvableError(ValueError):
    """Raised when a user query or PIN cannot resolve to a monitored station."""


def classify_aqi_band(aqi: int) -> tuple[AQIBand, str, str, str]:
    """Return CPCB (band, English label, Hindi label, advisory summary) for an AQI value."""
    for upper, band, label_en, label_hi, summary in CPCB_BANDS:
        if aqi <= upper:
            return band, label_en, label_hi, summary
    _, band, label_en, label_hi, summary = CPCB_BANDS[-1]
    return band, label_en, label_hi, summary


def pm25_to_cpcb_aqi(pm25: float) -> int:
    """Convert PM2.5 ug/m3 concentration to approximate Indian CPCB AQI sub-index."""
    clamped = max(0.0, pm25)
    for c_low, c_high, i_low, i_high in _PM25_BREAKPOINTS:
        if clamped <= c_high:
            return round(((i_high - i_low) / (c_high - c_low)) * (clamped - c_low) + i_low)
    return 500


def round_coordinates(lat: float, lon: float, decimals: int = 2) -> tuple[float, float]:
    """Coarsen GPS coordinates (~1.1 km at 2 decimal places) before outbound API calls."""
    return round(lat, decimals), round(lon, decimals)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate approximate surface distance between two coordinates in km."""
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(a))
