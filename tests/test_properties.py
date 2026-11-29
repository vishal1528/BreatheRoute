"""Property-based tests for CPCB AQI classification and deterministic impact math."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from app.models.aqi import AQIBand
from app.models.profile import (
    BudgetLevel,
    CommuteMode,
    CookingFuel,
    HomeType,
    HouseholdMember,
    HouseholdProfile,
    Language,
)
from app.services.aqi import classify_aqi_band, pm25_to_cpcb_aqi, round_coordinates
from app.services.impact import ImpactCalculator

_BAND_ORDER: dict[AQIBand, int] = {
    AQIBand.GOOD: 0,
    AQIBand.SATISFACTORY: 1,
    AQIBand.MODERATE: 2,
    AQIBand.POOR: 3,
    AQIBand.VERY_POOR: 4,
    AQIBand.SEVERE: 5,
}

_CALC = ImpactCalculator()

_PROFILES = st.builds(
    HouseholdProfile,
    members=st.lists(st.sampled_from(list(HouseholdMember)), max_size=4, unique=True),
    commute_mode=st.sampled_from(list(CommuteMode)),
    home_type=st.sampled_from(list(HomeType)),
    cooking_fuel=st.sampled_from(list(CookingFuel)),
    budget=st.sampled_from(list(BudgetLevel)),
    room_area_sqft=st.floats(min_value=40.0, max_value=2000.0, allow_nan=False),
    language=st.sampled_from(list(Language)),
)


@settings(deadline=None)
@given(aqi=st.integers(min_value=0, max_value=999))
def test_classify_aqi_band_returns_valid_cpcb_metadata(aqi: int) -> None:
    """Every AQI in 0..999 resolves to a valid AQIBand and non-empty bilingual labels."""
    band, label_en, label_hi, summary = classify_aqi_band(aqi)
    assert band in _BAND_ORDER
    assert label_en
    assert label_hi
    assert summary


@settings(deadline=None)
@given(
    low=st.integers(min_value=0, max_value=999),
    high=st.integers(min_value=0, max_value=999),
)
def test_classify_aqi_band_is_monotone(low: int, high: int) -> None:
    """Higher AQI never yields a milder AQIBand than a lower AQI."""
    if low > high:
        low, high = high, low
    band_low, *_ = classify_aqi_band(low)
    band_high, *_ = classify_aqi_band(high)
    assert _BAND_ORDER[band_low] <= _BAND_ORDER[band_high]


@settings(deadline=None)
@given(
    pm_a=st.floats(min_value=-20.0, max_value=1200.0, allow_nan=False, allow_infinity=False),
    pm_b=st.floats(min_value=0.0, max_value=1200.0, allow_nan=False, allow_infinity=False),
)
def test_pm25_to_cpcb_aqi_bounds_and_monotonicity(pm_a: float, pm_b: float) -> None:
    """PM2.5-to-AQI conversion is bounded to [0, 500] and monotonic for non-negative inputs."""
    aqi_a = pm25_to_cpcb_aqi(pm_a)
    assert 0 <= aqi_a <= 500
    if pm_a >= 0.0:
        low_pm, high_pm = min(pm_a, pm_b), max(pm_a, pm_b)
        assert pm25_to_cpcb_aqi(low_pm) <= pm25_to_cpcb_aqi(high_pm)


@settings(deadline=None)
@given(
    lat=st.floats(min_value=-90.0, max_value=90.0, allow_nan=False, allow_infinity=False),
    lon=st.floats(min_value=-180.0, max_value=180.0, allow_nan=False, allow_infinity=False),
)
def test_round_coordinates_stays_within_grid_tolerance(lat: float, lon: float) -> None:
    """Coordinate coarsening stays within 0.005 degrees (~550m) on both axes."""
    r_lat, r_lon = round_coordinates(lat, lon)
    assert abs(r_lat - lat) <= 0.005 + 1e-9
    assert abs(r_lon - lon) <= 0.005 + 1e-9


@settings(deadline=None)
@given(
    action_id=st.sampled_from(_CALC.valid_action_ids),
    profile=_PROFILES,
)
def test_impact_calculator_bounds_across_profiles(
    action_id: str, profile: HouseholdProfile
) -> None:
    """Every allowlisted action produces bounded non-negative impact metrics."""
    metric = _CALC.calculate_impact(action_id, profile)
    assert metric.action_id == action_id
    assert 0.0 <= metric.exposure_reduction_pct <= 95.0
    assert metric.co2_saved_kg_per_week >= 0.0
    assert metric.pm25_saved_grams_per_week >= 0.0
    assert metric.assumption
    assert metric.summary_line


@settings(deadline=None)
@given(
    sqft_low=st.floats(min_value=1.0, max_value=3000.0, allow_nan=False, allow_infinity=False),
    sqft_high=st.floats(min_value=1.0, max_value=3000.0, allow_nan=False, allow_infinity=False),
)
def test_purifier_sizing_is_monotone_and_bounded(sqft_low: float, sqft_high: float) -> None:
    """Recommended CADR increases monotonically with room size and stays within [50, 3000]."""
    if sqft_low > sqft_high:
        sqft_low, sqft_high = sqft_high, sqft_low
    rec_low = _CALC.find_purifier_size(sqft_low)
    rec_high = _CALC.find_purifier_size(sqft_high)
    assert 50 <= rec_low.recommended_cadr_m3_per_hr <= 3000
    assert 50 <= rec_high.recommended_cadr_m3_per_hr <= 3000
    assert rec_low.recommended_cadr_m3_per_hr <= rec_high.recommended_cadr_m3_per_hr


@settings(deadline=None)
@given(
    actions=st.lists(st.sampled_from(_CALC.valid_action_ids), min_size=1, max_size=6),
    profile=_PROFILES,
)
def test_aggregate_impacts_deduplicates_and_caps_combined_exposure(
    actions: list[str], profile: HouseholdProfile
) -> None:
    """Aggregate exposure caps at 92% and deduplicates repeated action_id entries."""
    metrics = [_CALC.calculate_impact(aid, profile) for aid in actions]
    dedup_metrics = [_CALC.calculate_impact(aid, profile) for aid in dict.fromkeys(actions)]
    exp_all, co2_all = _CALC.aggregate_impacts(metrics)
    exp_dedup, co2_dedup = _CALC.aggregate_impacts(dedup_metrics)
    assert exp_all == exp_dedup
    assert co2_all == co2_dedup
    assert 0.0 <= exp_all <= 92.0
    assert co2_all >= 0.0
