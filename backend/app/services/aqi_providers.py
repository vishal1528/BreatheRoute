"""Re-exports for WAQI and OpenAQ air quality provider adapters."""

from __future__ import annotations

from app.services.aqi_openaq import fetch_openaq
from app.services.aqi_waqi import (
    fetch_waqi,
    fetch_waqi_feed_payload,
    request_json,
    search_waqi_keyword,
)

__all__ = [
    "fetch_openaq",
    "fetch_waqi",
    "fetch_waqi_feed_payload",
    "request_json",
    "search_waqi_keyword",
]
