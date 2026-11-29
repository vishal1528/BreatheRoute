"""Unit tests for AQIService provider fallback chain, coarse rounding, and CPCB bands."""

from __future__ import annotations

import json

import httpx
import pytest

from app.core.config import Settings
from app.models.aqi import AQIBand, AQIProviderSource
from app.services.aqi import (
    AQIDataUnavailableError,
    AQILocationUnresolvableError,
    AQIService,
    classify_aqi_band,
    pm25_to_cpcb_aqi,
    round_coordinates,
)


def test_cpcb_band_classification_and_pm25_conversion() -> None:
    """CPCB banding and PM2.5 sub-index conversion match national breakpoints."""
    assert classify_aqi_band(35)[0] == AQIBand.GOOD
    assert classify_aqi_band(80)[0] == AQIBand.SATISFACTORY
    assert classify_aqi_band(150)[0] == AQIBand.MODERATE
    assert classify_aqi_band(250)[0] == AQIBand.POOR
    assert classify_aqi_band(348)[0] == AQIBand.VERY_POOR
    assert classify_aqi_band(430)[0] == AQIBand.SEVERE

    assert pm25_to_cpcb_aqi(30.0) == 50
    assert pm25_to_cpcb_aqi(120.0) == 300


def test_round_coordinates_coarsens_location_for_privacy() -> None:
    """GPS coordinates are rounded to 2 decimal places before outbound calls."""
    lat, lon = round_coordinates(28.613945, 77.209021, decimals=2)
    assert lat == 28.61
    assert lon == 77.21


@pytest.mark.asyncio
async def test_aqi_service_prioritizes_waqi_then_openaq_then_cache_then_demo() -> None:
    """Verify WAQI -> OpenAQ -> 15-min TTL cache -> demo -> unavailable error chain."""
    captured_urls: list[str] = []

    def waqi_success_handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "data": {
                    "aqi": 315,
                    "dominentpol": "pm25",
                    "city": {"name": "Delhi Rohini"},
                    "iaqi": {"pm25": {"v": 165.4}, "pm10": {"v": 280.0}},
                    "time": {"iso": "2026-11-28T08:00:00Z"},
                },
            },
        )

    settings = Settings(
        demo_mode=False,
        waqi_api_key="fake-waqi-key",
        openaq_api_key="fake-openaq-key",
        max_retries=0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(waqi_success_handler)) as client:
        service = AQIService(settings, http_client=client)
        res = await service.get_aqi(lat=28.73412, lon=77.12345)
        assert res.source == AQIProviderSource.WAQI
        assert res.aqi == 315
        assert res.band == AQIBand.VERY_POOR
        assert res.is_fallback is False
        assert "geo:28.73;77.12" in captured_urls[0]

        # Second call hits 15-min TTL cache
        cached = await service.get_aqi(lat=28.73412, lon=77.12345)
        assert cached.source == AQIProviderSource.CACHE
        assert cached.is_fallback is True
        assert len(captured_urls) == 1

        # Refresh bypasses TTL cache and re-fetches WAQI
        refreshed = await service.get_aqi(lat=28.73412, lon=77.12345, prefer_cache=False)
        assert refreshed.source == AQIProviderSource.WAQI
        assert len(captured_urls) == 2

    # WAQI fails -> OpenAQ fallback succeeds
    def openaq_fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.waqi.info" in url:
            return httpx.Response(503, json={"status": "error"})
        if url.endswith("/v3/locations") or "/v3/locations?" in url:
            return httpx.Response(200, json={"results": [{"id": 99, "name": "Okhla Station"}]})
        return httpx.Response(
            200,
            json={"results": [{"parameter": "pm25", "value": 150.0}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(openaq_fallback_handler)) as client:
        service2 = AQIService(settings, http_client=client)
        res2 = await service2.get_aqi(query="Delhi", prefer_cache=False)
        assert res2.source == AQIProviderSource.OPENAQ
        assert res2.band == AQIBand.VERY_POOR

    # Both APIs fail -> Demo fallback, or error when allow_demo=False
    def all_fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=json.dumps({"error": "down"}))

    async with httpx.AsyncClient(transport=httpx.MockTransport(all_fail_handler)) as client:
        service3 = AQIService(settings, http_client=client)
        demo_res = await service3.get_aqi(query="110085", prefer_cache=False)
        assert demo_res.source == AQIProviderSource.DEMO
        assert demo_res.is_fallback is True
        assert "Rohini" in demo_res.location_name

        with pytest.raises(AQIDataUnavailableError):
            await service3.get_aqi(query="110085", prefer_cache=False, allow_demo=False)


@pytest.mark.asyncio
async def test_forecast_generates_seven_days() -> None:
    """get_forecast returns 7 days with ventilation windows."""
    service = AQIService(Settings(demo_mode=True))
    forecast = await service.get_forecast(location="Anand Vihar")
    assert len(forecast.days) == 7
    assert forecast.days[0].day_label == "Today"


@pytest.mark.asyncio
async def test_pin_resolution_exact_prefix_waqi_search_and_errors() -> None:
    """Exact PIN, prefix mapping (110059/122/201), WAQI keyword search, and errors work."""
    # 1. Demo mode prefix resolution for unseeded PIN 110059 -> Delhi, 122018 -> Gurugram
    demo_svc = AQIService(Settings(demo_mode=True))
    res_110059 = await demo_svc.get_aqi(query="110059", prefer_cache=False)
    assert "Delhi" in res_110059.location_name
    assert "110059" in res_110059.location_name
    assert res_110059.source == AQIProviderSource.DEMO

    res_gurugram = await demo_svc.get_aqi(query="122018", prefer_cache=False)
    assert "Gurugram" in res_gurugram.location_name
    res_ghaziabad = await demo_svc.get_aqi(query="201014", prefer_cache=False)
    assert "Ghaziabad" in res_ghaziabad.location_name

    # 2. Malformed numeric PIN and unresolvable PIN/city raise clear errors
    for bad in ("11005", "999999", "Shillong"):
        with pytest.raises(AQILocationUnresolvableError):
            await demo_svc.get_aqi(query=bad, prefer_cache=False)

    # 3. Live WAQI: /feed/Delhi/ misses -> falls back to /search/?keyword=Delhi for PIN 110059
    captured_urls: list[str] = []

    def waqi_search_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        captured_urls.append(url)
        if "/feed/Delhi/" in url:
            return httpx.Response(200, json={"status": "error", "data": "Unknown station"})
        if "/search/" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {
                            "aqi": "284",
                            "station": {"name": "Mandir Marg, Delhi"},
                            "time": {"stime": "2026-11-28T10:00:00Z"},
                        }
                    ],
                },
            )
        return httpx.Response(500, json={})

    live_settings = Settings(demo_mode=False, waqi_api_key="fake-key", max_retries=0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(waqi_search_handler)) as client:
        live_svc = AQIService(live_settings, http_client=client)
        live_110059 = await live_svc.get_aqi(query="110059", prefer_cache=False)
        assert live_110059.source == AQIProviderSource.WAQI
        assert live_110059.aqi == 284
        assert "Delhi" in live_110059.location_name
        assert "110059" in live_110059.location_name
        assert any("/search/" in u and "keyword=Delhi" in u for u in captured_urls)


@pytest.mark.asyncio
async def test_delhi_ncr_chip_queries_live_delhi_waqi_before_demo() -> None:
    """Quick chip 'Delhi-NCR' queries live WAQI 'delhi' feed instead of failing over to demo."""
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_urls.append(url)
        if "/feed/delhi/" in url.lower():
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "aqi": 212,
                        "dominentpol": "pm25",
                        "city": {"name": "ITO, Delhi, Delhi, India"},
                        "iaqi": {"pm25": {"v": 95.0}},
                        "time": {"iso": "2026-11-28T12:00:00Z"},
                    },
                },
            )
        return httpx.Response(200, json={"status": "error", "data": "Unknown station"})

    live_settings = Settings(demo_mode=False, waqi_api_key="fake-key", max_retries=0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        svc = AQIService(live_settings, http_client=client)
        res = await svc.get_aqi(query="Delhi-NCR", prefer_cache=False)
        assert res.source == AQIProviderSource.WAQI
        assert res.is_fallback is False
        assert res.aqi == 212
        assert "ITO, Delhi" in res.location_name
        assert any("/feed/delhi/" in u.lower() for u in seen_urls)


@pytest.mark.asyncio
async def test_kerala_pin_and_kochi_reject_japan_and_use_india_station() -> None:
    """Indian PIN 682001 / Kochi / Kerala must reject Kochi, Japan and resolve in India."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/feed/Kochi/" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "aqi": 7,
                        "city": {
                            "name": "Kera, Kochi, Kochi Prefecture, Japan",
                            "geo": [33.5489, 133.5988],
                        },
                        "time": {"iso": "2026-11-29T07:00:00Z"},
                    },
                },
            )
        if "/search/" in url and "Kochi" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {
                            "uid": 1001,
                            "aqi": "12",
                            "station": {
                                "name": "Kera, Kochi, Kochi Prefecture, Japan",
                                "geo": [33.55, 133.60],
                            },
                            "time": {"stime": "2026-11-29T07:00:00Z"},
                        },
                        {
                            "uid": 1002,
                            "aqi": "-",
                            "station": {
                                "name": "Vyttila, Kochi, India",
                                "geo": [9.969, 76.321],
                            },
                        },
                    ],
                },
            )
        if "/feed/geo:9.98;76.28/" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "aqi": 91,
                        "dominentpol": "pm25",
                        "city": {
                            "name": "Corporation Ground, Thrissur, India",
                            "geo": [10.52, 76.21],
                        },
                        "iaqi": {"pm25": {"v": 91.0}},
                        "time": {"iso": "2026-11-29T07:30:00Z"},
                    },
                },
            )
        if "/feed/Kerala/" in url:
            return httpx.Response(200, json={"status": "error", "data": "Unknown station"})
        if "/search/" in url and "Kerala" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": [
                        {
                            "uid": 2001,
                            "aqi": "113",
                            "station": {
                                "name": "Thavakkara, Kannur, Kerala, India",
                                "geo": [11.875, 75.373],
                            },
                            "time": {"stime": "2026-11-29T07:30:00Z"},
                        }
                    ],
                },
            )
        if "/feed/@2001/" in url:
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "data": {
                        "aqi": 113,
                        "dominentpol": "pm25",
                        "city": {
                            "name": "Thavakkara, Kannur, Kerala, India",
                            "geo": [11.875, 75.373],
                        },
                        "iaqi": {"pm25": {"v": 113.0}},
                        "time": {"iso": "2026-11-29T07:30:00Z"},
                    },
                },
            )
        return httpx.Response(200, json={"status": "error", "data": "Unknown station"})

    live_settings = Settings(demo_mode=False, waqi_api_key="fake-key", max_retries=0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        svc = AQIService(live_settings, http_client=client)

        pin_res = await svc.get_aqi(query="682001", prefer_cache=False)
        assert "Japan" not in pin_res.location_name
        assert "India" in pin_res.location_name
        assert "near Kochi" in pin_res.location_name
        assert "682001" in pin_res.location_name
        assert pin_res.aqi == 91

        kochi_res = await svc.get_aqi(query="Kochi", prefer_cache=False)
        assert "Japan" not in kochi_res.location_name
        assert "near Kochi" in kochi_res.location_name
        assert kochi_res.aqi == 91

        kerala_res = await svc.get_aqi(query="Kerala", prefer_cache=False)
        assert "Japan" not in kerala_res.location_name
        assert "India" in kerala_res.location_name
        assert kerala_res.aqi == 113
