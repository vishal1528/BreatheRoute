"""Pure plan-enrichment, rule-based draft, weekly-row, and citation builders for AdviceService."""

from __future__ import annotations

from typing import Any

from app.core.config import APP_TAGLINE, APP_TAGLINES_BY_LANG
from app.core.security import is_delhi_ncr_location
from app.llm.fallbacks import _LOCAL_PLAN_TEXT
from app.llm.safety import get_medical_disclaimer
from app.models.aqi import AQIData, ForecastDay
from app.models.chat import CitationItem
from app.models.plan import (
    CostTier,
    DailyPlanResponse,
    ImpactMetric,
    IndoorHack,
    LLMPlanDraft,
    RoutineItem,
    SustainableAlternative,
    TimeSlot,
    WeeklyDayPlan,
)
from app.models.profile import HouseholdProfile, Language
from app.services.impact import ImpactCalculator

HIGH_AQI_THRESHOLD = 200
SEVERE_AQI_THRESHOLD = 400
MAX_LOCATION_SCOPE_CHARS = 60

_GRAP_WEB_KEYWORDS = ("grap", "school", "odd-even", "closure", "advisory")

_WHATSAPP_HEADERS: dict[Language, tuple[str, str, str]] = {
    Language.EN: (
        "BreatheRoute Clean Air Plan",
        "Top indoor hack",
        "Combined impact: ~{exp}% lower PM2.5 exposure | {co2} kg CO2/week saved",
    ),
    Language.HI: (
        "BreatheRoute क्लीन एयर प्लान",
        "प्रमुख उपाय",
        "अनुमानित प्रभाव: ~{exp}% कम एक्सपोज़र | {co2} kg CO2/सप्ताह बचत",
    ),
    Language.TA: (
        "BreatheRoute சுத்தமான காற்று திட்டம்",
        "முக்கிய வீட்டு வழிமுறை",
        "தாக்கம்: ~{exp}% குறைந்த PM2.5 பாதிப்பு | {co2} kg CO2/வாரம் சேமிப்பு",
    ),
    Language.TE: (
        "BreatheRoute స్వచ్ఛమైన గాలి ప్రణాళిక",
        "ప్రధాన గృహ చర్య",
        "ప్రభావం: ~{exp}% తక్కువ PM2.5 | {co2} kg CO2/వారం ఆదా",
    ),
    Language.MR: (
        "BreatheRoute स्वच्छ हवा योजना",
        "प्रमुख घरगुती उपाय",
        "परिणाम: ~{exp}% कमी PM2.5 | {co2} kg CO2/आठवडा बचत",
    ),
    Language.ML: (
        "BreatheRoute ശുദ്ധവായു പദ്ധതി",
        "പ്രധാന വീട്ടുവഴി",
        "ഫലം: ~{exp}% കുറഞ്ഞ PM2.5 | {co2} kg CO2/ആഴ്ച ലാഭം",
    ),
}


def safe_action_id(calculator: ImpactCalculator, action_id: str, default_id: str) -> str:
    """Ensure action_id belongs to the verified emission_factors allowlist."""
    if action_id in calculator.valid_action_ids:
        return action_id
    return default_id


def format_whatsapp_summary(
    *,
    aqi_data: AQIData,
    routine: list[RoutineItem],
    hacks: list[IndoorHack],
    total_exposure: float,
    total_co2: float,
    language: Language,
) -> str:
    """Create a compact copy-paste WhatsApp Clean Air Plan in the selected language."""
    top_routine = "\n".join(f"- {r.time_window}: {r.title}" for r in routine[:3])
    top_hack = hacks[0].title if hacks else "Wet mopping + timed ventilation"
    band_disp = aqi_data.band_labels.get(language.value, aqi_data.band_label_en)
    tagline = APP_TAGLINES_BY_LANG.get(language.value, APP_TAGLINE)
    title, hack_lbl, impact_tmpl = _WHATSAPP_HEADERS[language]
    impact_lbl = impact_tmpl.format(exp=total_exposure, co2=total_co2)
    return (
        f"*{title}* — {aqi_data.location_name}\n"
        f"AQI: {aqi_data.aqi} ({band_disp})\n"
        f"{top_routine}\n"
        f"{hack_lbl}: {top_hack}\n"
        f"{impact_lbl}\n"
        f"_{tagline}_"
    )


def enrich_plan_draft(
    *,
    calculator: ImpactCalculator,
    draft: LLMPlanDraft,
    aqi_data: AQIData,
    profile: HouseholdProfile,
    search_advisories: list[dict[str, str]],
    citations: list[str],
    generation_mode: str,
) -> DailyPlanResponse:
    """Attach deterministic calculator metrics to every routine, hack, and alternative."""
    collected: list[ImpactMetric] = []

    def _enrich(items: list[Any], fallback_action_id: str) -> list[Any]:
        out: list[Any] = []
        for item in items:
            aid = safe_action_id(calculator, item.action_id, fallback_action_id)
            metric = calculator.calculate_impact(aid, profile)
            collected.append(metric)
            out.append(item.model_copy(update={"action_id": aid, "impact": metric}))
        return out

    enriched_routine: list[RoutineItem] = _enrich(draft.routine, "avoid_peak_outdoor_morning")
    enriched_hacks: list[IndoorHack] = _enrich(draft.indoor_hacks, "wet_mopping_no_incense")
    enriched_alts: list[SustainableAlternative] = _enrich(
        draft.alternatives, "metro_or_carpool_commute"
    )

    total_exposure, total_co2 = calculator.aggregate_impacts(collected)
    purifier_rec = calculator.find_purifier_size(profile.room_area_sqft)
    whatsapp_summary = format_whatsapp_summary(
        aqi_data=aqi_data,
        routine=enriched_routine,
        hacks=enriched_hacks,
        total_exposure=total_exposure,
        total_co2=total_co2,
        language=profile.language,
    )
    return DailyPlanResponse(
        tagline=APP_TAGLINES_BY_LANG.get(profile.language.value, APP_TAGLINE),
        aqi_data=aqi_data,
        headline=draft.headline,
        vulnerable_alert=draft.vulnerable_alert,
        routine=enriched_routine,
        indoor_hacks=enriched_hacks,
        alternatives=enriched_alts,
        purifier_sizing=purifier_rec,
        total_estimated_exposure_reduction_pct=total_exposure,
        total_co2_saved_kg_per_week=total_co2,
        citations=citations,
        search_advisories=search_advisories,
        whatsapp_summary=whatsapp_summary,
        medical_disclaimer=get_medical_disclaimer(profile.language),
        generation_mode=generation_mode,
        cache_hit=False,
    )


def build_rule_based_draft(*, aqi_data: AQIData, profile: HouseholdProfile) -> LLMPlanDraft:
    """Build deterministic 6-language fallback plan if LLM fails or rejects bounds."""
    high = aqi_data.aqi > HIGH_AQI_THRESHOLD
    severe = aqi_data.aqi > SEVERE_AQI_THRESHOLD
    loc_text = _LOCAL_PLAN_TEXT[profile.language]
    band_disp = aqi_data.band_labels.get(profile.language.value, aqi_data.band_label_en)
    return LLMPlanDraft(
        headline=(
            f"{aqi_data.location_name} (AQI {aqi_data.aqi} · {band_disp}): "
            f"{loc_text['headline_high'] if high else loc_text['headline_ok']}"
        )[:200],
        vulnerable_alert=(
            str(loc_text["vuln_alert"])[:320] if profile.has_vulnerable_members and high else None
        ),
        routine=[
            RoutineItem(
                slot=TimeSlot.MORNING,
                time_window="06:00 - 10:00",
                title=str(loc_text["morning_title"]),
                guidance=str(loc_text["morning_high"] if high else loc_text["morning_ok"]),
                action_id="avoid_peak_outdoor_morning",
                priority_for_vulnerable=profile.has_vulnerable_members,
            ),
            RoutineItem(
                slot=TimeSlot.AFTERNOON,
                time_window="13:00 - 16:00",
                title=str(loc_text["afternoon_title"]),
                guidance=str(loc_text["afternoon_sev"] if severe else loc_text["afternoon_ok"]),
                action_id="indoor_ventilation_timing",
            ),
            RoutineItem(
                slot=TimeSlot.EVENING,
                time_window="18:00 - 22:00",
                title=str(loc_text["evening_title"]),
                guidance=str(loc_text["evening_body"]),
                action_id="wet_mopping_no_incense",
                priority_for_vulnerable=profile.has_vulnerable_members,
            ),
        ],
        indoor_hacks=[
            IndoorHack(
                title=str(loc_text["hack_free_t"]),
                cost_tier=CostTier.FREE,
                estimated_cost_inr=str(loc_text["hack_free_c"]),
                steps=str(loc_text["hack_free_s"]),
                action_id="wet_mopping_no_incense",
            ),
            IndoorHack(
                title=str(loc_text["hack_mask_t"]),
                cost_tier=CostTier.LOW,
                estimated_cost_inr=str(loc_text["hack_mask_c"]),
                steps=str(loc_text["hack_mask_s"]),
                action_id="n95_ffp2_outdoor",
            ),
            IndoorHack(
                title=str(loc_text["hack_hepa_t"]),
                cost_tier=CostTier.HIGHER,
                estimated_cost_inr=str(loc_text["hack_hepa_c"]),
                steps=str(loc_text["hack_hepa_s"]),
                action_id="hepa_purifier_sized",
            ),
        ],
        alternatives=[
            SustainableAlternative(
                category=str(loc_text["alt_commute_cat"]),
                title=str(loc_text["alt_commute_t"]),
                description=str(loc_text["alt_commute_d"]).format(co2="2.0-12.6"),
                action_id="metro_or_carpool_commute",
            ),
            SustainableAlternative(
                category=str(loc_text["alt_comm_cat"]),
                title=str(loc_text["alt_comm_t"]),
                description=str(loc_text["alt_comm_d"]),
                community_level=True,
                action_id="stop_waste_leaf_burning",
            ),
        ],
    )


def build_weekly_day_plans(
    forecast_days: list[ForecastDay],
    *,
    language: Language,
    commute_co2: float,
    indoor_impact: ImpactMetric,
) -> list[WeeklyDayPlan]:
    """Synthesize a coherent 7-day semi-detailed family clean-air schedule."""
    loc_text = _LOCAL_PLAN_TEXT[language]
    days: list[WeeklyDayPlan] = []
    for day in forecast_days:
        if day.expected_aqi > SEVERE_AQI_THRESHOLD:
            focus = str(loc_text["afternoon_sev"])
            commute = str(loc_text["hack_mask_s"])
        elif day.expected_aqi > HIGH_AQI_THRESHOLD:
            focus = str(loc_text["morning_high"])
            commute = str(loc_text["alt_commute_d"]).format(co2=commute_co2)
        else:
            focus = str(loc_text["morning_ok"])
            commute = str(loc_text["alt_commute_d"]).format(co2=commute_co2)
        days.append(
            WeeklyDayPlan(
                day_label=day.day_label,
                date=day.date,
                expected_aqi=day.expected_aqi,
                band=day.band,
                key_focus=focus,
                commute_plan=commute,
                indoor_window=day.best_ventilation_window,
                impact_summary=(
                    f"{indoor_impact.exposure_reduction_pct}% indoor PM2.5 reduction "
                    f"({indoor_impact.assumption})"
                ),
            )
        )
    return days


def resolve_chat_search_citations(
    question_lower: str,
    *,
    active_loc: str | None,
    include_web_grounding: bool,
) -> list[CitationItem]:
    """Attach location-scoped web advisory portals separate from curated KB citations."""
    if not (include_web_grounding or any(kw in question_lower for kw in _GRAP_WEB_KEYWORDS)):
        return []
    if is_delhi_ncr_location(active_loc) or "grap" in question_lower or "delhi" in question_lower:
        return [
            CitationItem(
                source_id="web-advisory-caqm",
                title="CAQM / State GRAP Advisory Portal",
                excerpt="Verify live GRAP stage and school circulars on official portals.",
                source_type="web_search",
                url="https://caqm.nic.in/",
            )
        ]
    return [
        CitationItem(
            source_id="web-cpcb-portal",
            title="CPCB National Air Quality Index Bulletin",
            excerpt="Verify city-level monitoring updates on official CPCB bulletins.",
            source_type="web_search",
            url="https://airquality.cpcb.gov.in/",
        )
    ]


def stream_metadata_event(
    *,
    disclaimer: str,
    kb_citations: list[CitationItem] | None = None,
    search_citations: list[CitationItem] | None = None,
    escalate_to_doctor: bool = False,
    blocked: bool = False,
) -> dict[str, Any]:
    """Build an SSE metadata event payload for Vayu chat streaming."""
    return {
        "event": "metadata",
        "data": {
            "kb_citations": [c.model_dump(mode="json") for c in (kb_citations or [])],
            "search_citations": [c.model_dump(mode="json") for c in (search_citations or [])],
            "medical_disclaimer": disclaimer,
            "escalate_to_doctor": escalate_to_doctor,
            "blocked": blocked,
        },
    }
