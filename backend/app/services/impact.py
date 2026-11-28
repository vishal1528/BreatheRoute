"""Deterministic exposure, emissions impact calculator, and HEPA CADR sizer."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.core.config import EMISSION_FACTORS_PATH
from app.models.plan import ImpactMetric, PurifierRecommendation
from app.models.profile import HouseholdProfile


class ImpactCalculator:
    """Transparent impact calculator backed by documented emission_factors.json."""

    def __init__(self, factors_path: Path = EMISSION_FACTORS_PATH) -> None:
        """Load emission and exposure factors from JSON config."""
        payload = json.loads(factors_path.read_text(encoding="utf-8"))
        actions = payload.get("actions", {})
        if not isinstance(actions, dict) or not actions:
            raise ValueError("emission_factors.json must contain a non-empty 'actions' object")
        self._actions: dict[str, dict[str, Any]] = actions

    @property
    def valid_action_ids(self) -> tuple[str, ...]:
        """Return allowlisted action identifiers recognized by the calculator."""
        return tuple(self._actions.keys())

    def calculate_impact(self, action_id: str, profile: HouseholdProfile) -> ImpactMetric:
        """Compute deterministic impact metrics for an allowlisted action and profile."""
        if action_id not in self._actions:
            raise ValueError(f"Unsupported action_id: {action_id}")

        cfg = self._actions[action_id]
        exposure_pct = float(cfg["exposure_reduction_pct"])
        co2_kg = float(cfg["co2_saved_kg_per_week"])
        pm25_g = float(cfg["pm25_saved_grams_per_week"])

        commute_overrides = cfg.get("by_commute_mode")
        if isinstance(commute_overrides, dict):
            override = commute_overrides.get(profile.commute_mode.value)
            if isinstance(override, dict):
                exposure_pct = float(override["exposure_reduction_pct"])
                co2_kg = float(override["co2_saved_kg_per_week"])
                pm25_g = float(override["pm25_saved_grams_per_week"])

        cooking_overrides = cfg.get("by_cooking_fuel")
        if isinstance(cooking_overrides, dict):
            override = cooking_overrides.get(profile.cooking_fuel.value)
            if isinstance(override, dict):
                exposure_pct = float(override["exposure_reduction_pct"])
                co2_kg = float(override["co2_saved_kg_per_week"])
                pm25_g = float(override["pm25_saved_grams_per_week"])

        assumption = str(cfg["assumption"])
        source_reference = str(cfg["source_reference"])

        parts = [f"~{round(exposure_pct)}% personal PM2.5 exposure reduction"]
        if co2_kg > 0:
            parts.append(f"{co2_kg:.1f} kg CO2/week saved")
        if pm25_g > 0:
            parts.append(f"{pm25_g:.1f} g PM2.5 avoided/week")
        summary_line = f"{' | '.join(parts)} ({assumption})"

        return ImpactMetric(
            action_id=action_id,
            exposure_reduction_pct=round(exposure_pct, 1),
            co2_saved_kg_per_week=round(co2_kg, 2),
            pm25_saved_grams_per_week=round(pm25_g, 2),
            assumption=assumption[:300],
            source_reference=source_reference[:200],
            summary_line=summary_line[:350],
        )

    @staticmethod
    def find_purifier_size(room_area_sqft: float) -> PurifierRecommendation:
        """Compute minimum CADR (m3/hr) for 4.8 ACH in a 9 ft ceiling room."""
        bounded_sqft = max(40.0, min(2000.0, float(room_area_sqft)))
        area_sqm = bounded_sqft * 0.092903
        ceiling_m = 2.7432
        min_ach = 4.8
        raw_cadr = area_sqm * ceiling_m * min_ach
        recommended_cadr = int(math.ceil(raw_cadr / 5.0) * 5)
        guidance = (
            f"For a {round(bounded_sqft)} sq ft room (9 ft ceiling), pick a True HEPA H13 "
            f"purifier rated at >= {recommended_cadr} m3/hr CADR (~{min_ach} air changes/hr), "
            f"or run a sealed DIY box-fan MERV-13 filter on high."
        )
        return PurifierRecommendation(
            room_area_sqft=round(bounded_sqft, 1),
            recommended_cadr_m3_per_hr=max(50, min(3000, recommended_cadr)),
            min_ach=min_ach,
            guidance=guidance,
        )

    @staticmethod
    def aggregate_impacts(metrics: list[ImpactMetric]) -> tuple[float, float]:
        """Combine unique action impacts multiplicatively (exposure) and additively (CO2)."""
        seen: dict[str, ImpactMetric] = {}
        for metric in metrics:
            seen[metric.action_id] = metric

        remaining_exposure = 1.0
        total_co2 = 0.0
        for metric in seen.values():
            fraction = max(0.0, min(0.95, metric.exposure_reduction_pct / 100.0))
            remaining_exposure *= 1.0 - fraction
            total_co2 += metric.co2_saved_kg_per_week

        combined_reduction = min(92.0, round((1.0 - remaining_exposure) * 100.0, 1))
        return combined_reduction, round(total_co2, 2)
