"""Unit tests for deterministic impact calculator and purifier sizing."""

from __future__ import annotations

import pytest

from app.models.profile import CommuteMode, CookingFuel, HouseholdProfile
from app.services.impact import ImpactCalculator


def test_impact_calculator_known_values_and_profile_overrides() -> None:
    """ImpactCalculator returns exact configured figures without LLM guesswork."""
    calc = ImpactCalculator()

    car_profile = HouseholdProfile(commute_mode=CommuteMode.CAR, cooking_fuel=CookingFuel.BIOMASS)
    commute_impact = calc.calculate_impact("metro_or_carpool_commute", car_profile)
    assert commute_impact.co2_saved_kg_per_week == 12.6
    assert commute_impact.exposure_reduction_pct == 18.0
    assert "CEA" in commute_impact.source_reference

    cooking_impact = calc.calculate_impact("switch_biomass_to_induction", car_profile)
    assert cooking_impact.exposure_reduction_pct == 65.0
    assert cooking_impact.pm25_saved_grams_per_week == 18.5

    plant_impact = calc.calculate_impact("indoor_plants_minor", car_profile)
    assert plant_impact.exposure_reduction_pct == 2.0


def test_impact_calculator_rejects_unknown_action() -> None:
    """Unknown action IDs raise ValueError to prevent invented LLM outputs."""
    calc = ImpactCalculator()
    with pytest.raises(ValueError, match="Unsupported action_id"):
        calc.calculate_impact("invented_magic_action", HouseholdProfile())


def test_find_purifier_size_and_aggregate_impacts() -> None:
    """CADR sizer scales with room area and aggregate_impacts caps combined exposure."""
    small = ImpactCalculator.find_purifier_size(150.0)
    large = ImpactCalculator.find_purifier_size(300.0)
    assert small.recommended_cadr_m3_per_hr >= 180
    assert large.recommended_cadr_m3_per_hr > small.recommended_cadr_m3_per_hr

    calc = ImpactCalculator()
    profile = HouseholdProfile(commute_mode=CommuteMode.CAR)
    m1 = calc.calculate_impact("hepa_purifier_sized", profile)
    m2 = calc.calculate_impact("n95_ffp2_outdoor", profile)
    m3 = calc.calculate_impact("metro_or_carpool_commute", profile)
    combined_exp, total_co2 = ImpactCalculator.aggregate_impacts([m1, m2, m2, m3])
    assert 80.0 <= combined_exp <= 92.0
    assert total_co2 == 12.6
