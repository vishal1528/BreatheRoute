"""Multilingual fallback template loader and deterministic tool-grounded Vayu chat replies."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from app.core.config import LOCALIZED_PLAN_TEXT_PATH
from app.core.security import is_delhi_ncr_location
from app.llm.fallback_texts import (
    GRAP_BY_LANG,
    HONEST_AI_FALLBACK_PREFIX_BY_LANG,
    NO_AQI_NOTES_BY_LANG,
    NO_AQI_TIPS_BY_LANG,
    SPEECH_LOCALE_BY_LANG,
)
from app.models.aqi import AQIData
from app.models.chat import CitationItem
from app.models.profile import HouseholdProfile, Language

if TYPE_CHECKING:
    from app.llm.tools import ToolDispatcher

_PLANT_CUES = ("plant", "पौध", "झाड", "செடி", "మొక్క", "ചെടി")
_PURIFIER_CUES = ("प्यूरीफायर", "प्युरीफायर", "சுத்திகரி", "ప్యూరిఫైయర్", "പ്യൂരിഫയർ")
_MASK_CUES = ("mask", "n95", "ffp2", "मास्क", "முகக்கவசம்", "மாஸ்க்", "మాస్క్", "മാസ്ക്")
_KID_CUES = (
    "play",
    "child",
    "kid",
    "बच्च",
    "मुल",
    "குழந்தை",
    "விளையாட",
    "పిల్ల",
    "ఆడు",
    "കുട്ടി",
    "കളിക്ക",
)
_GRAP_CUES = ("grap", "odd-even", "closure", "स्कूल", "பள்ளி", "పాఠశాల")
_ADVISORY_CUES = (*_GRAP_CUES, "school", "advisory")
_HIGH_AQI_THRESHOLD = 200


def _load_localized_plan_text() -> dict[Language, dict[str, Any]]:
    """Load localized semi-detailed strings keyed by Language enum."""
    raw: dict[str, dict[str, Any]] = json.loads(
        LOCALIZED_PLAN_TEXT_PATH.read_text(encoding="utf-8")
    )
    return {Language(lang_code): payload for lang_code, payload in raw.items()}


_LOCAL_PLAN_TEXT: dict[Language, dict[str, Any]] = _load_localized_plan_text()


async def _reply_plant(
    aqi_data: AQIData | None,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    loc_text: dict[str, Any],
) -> str:
    """Return indoor plant guidance backed by impact calculator metrics."""
    impact = await tools.execute(
        "calculate_impact", {"action_id": "indoor_plants_minor"}, profile=profile
    )
    reply = str(loc_text["chat_plant"]).format(exp=impact["exposure_reduction_pct"])
    if aqi_data is None:
        return f"{NO_AQI_NOTES_BY_LANG[profile.language]}\n{reply}"
    return reply


async def _reply_purifier(
    aqi_data: AQIData | None,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    loc_text: dict[str, Any],
    purifier_tip: str,
) -> str:
    """Return CADR sizing and HEPA guidance in the active language."""
    purifier = await tools.execute(
        "find_purifier_size", {"room_area": profile.room_area_sqft}, profile=profile
    )
    impact = await tools.execute(
        "calculate_impact", {"action_id": "hepa_purifier_sized"}, profile=profile
    )
    if aqi_data is None:
        tip = purifier_tip.format(
            sqft=purifier["room_area_sqft"],
            cadr=purifier["recommended_cadr_m3_per_hr"],
            ach=purifier["min_ach"],
            exp=impact["exposure_reduction_pct"],
        )
        return f"{NO_AQI_NOTES_BY_LANG[profile.language]}\n- {tip}"
    return str(loc_text["chat_purifier"]).format(
        sqft=purifier["room_area_sqft"],
        aqi=aqi_data.aqi,
        cadr=purifier["recommended_cadr_m3_per_hr"],
        ach=purifier["min_ach"],
        exp=impact["exposure_reduction_pct"],
    )


async def _reply_mask(
    aqi_data: AQIData | None,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    loc_text: dict[str, Any],
    mask_tip: str,
) -> str:
    """Return N95/FFP2 respirator guidance in the active language."""
    impact = await tools.execute(
        "calculate_impact", {"action_id": "n95_ffp2_outdoor"}, profile=profile
    )
    if aqi_data is None:
        tip = mask_tip.format(exp=impact["exposure_reduction_pct"])
        return f"{NO_AQI_NOTES_BY_LANG[profile.language]}\n- {tip}"
    return str(loc_text["chat_mask"]).format(aqi=aqi_data.aqi, exp=impact["exposure_reduction_pct"])


async def _reply_kids(
    aqi_data: AQIData | None,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    loc_text: dict[str, Any],
    kid_tip: str,
) -> str:
    """Return outdoor play guidance for children based on AQI severity."""
    impact = await tools.execute(
        "calculate_impact", {"action_id": "avoid_peak_outdoor_morning"}, profile=profile
    )
    if aqi_data is None:
        tip = kid_tip.format(exp=impact["exposure_reduction_pct"])
        return f"{NO_AQI_NOTES_BY_LANG[profile.language]}\n- {tip}"
    band_disp = aqi_data.band_labels.get(profile.language.value, aqi_data.band_label_en)
    key = "chat_kid_high" if aqi_data.aqi > _HIGH_AQI_THRESHOLD else "chat_kid_ok"
    return str(loc_text[key]).format(
        aqi=aqi_data.aqi, band=band_disp, exp=impact["exposure_reduction_pct"]
    )


def _reply_grap(aqi_data: AQIData | None, language: Language) -> str:
    """Format Delhi-NCR GRAP Stage advisory summary."""
    prefix_note = (
        f"Vayu (BreatheRoute) · {aqi_data.location_name} (AQI {aqi_data.aqi}): "
        if aqi_data is not None
        else f"{NO_AQI_NOTES_BY_LANG[language]}\n"
    )
    return f"{prefix_note}{GRAP_BY_LANG[language]}"


def _reply_general(
    aqi_data: AQIData | None,
    language: Language,
    loc_text: dict[str, Any],
    general_tip: str,
) -> str:
    """Return general location-aware clean air guidance."""
    if aqi_data is None:
        return (
            f"{NO_AQI_NOTES_BY_LANG[language]}\n"
            f"- {general_tip}\n"
            f"- {loc_text['evening_body']}"
        )
    band_disp = aqi_data.band_labels.get(language.value, aqi_data.band_label_en)
    high = aqi_data.aqi > _HIGH_AQI_THRESHOLD
    summary_line = loc_text["headline_high"] if high else loc_text["headline_ok"]
    second_line = loc_text["morning_high"] if high else loc_text["morning_ok"]
    return (
        f"Vayu (BreatheRoute) · {aqi_data.location_name} "
        f"(AQI {aqi_data.aqi} · {band_disp}): {summary_line}\n"
        f"- {second_line}\n"
        f"- {loc_text['evening_body']}"
    )


def _matches_purifier(q_lower: str) -> bool:
    """Return True when the question asks about HEPA purifiers or room sizing."""
    return (
        "purifier" in q_lower
        or "hepa" in q_lower
        or bool(re.search(r"\broom\b", q_lower))
        or any(k in q_lower for k in _PURIFIER_CUES)
    )


def _build_advisory_citations(
    q_lower: str,
    active_loc: str | None,
    include_web_grounding: bool,
) -> list[CitationItem]:
    """Attach official CAQM or CPCB advisory citations when relevant."""
    if not (include_web_grounding or any(kw in q_lower for kw in _ADVISORY_CUES)):
        return []
    if is_delhi_ncr_location(active_loc) or "grap" in q_lower or "delhi" in q_lower:
        return [
            CitationItem(
                source_id="web-demo-caqm",
                title="CAQM / Delhi Govt GRAP Advisory Portal",
                excerpt=(
                    "Advisory reference: verify active GRAP stage and school timings on "
                    "official CAQM / State Directorate of Education circulars."
                ),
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


async def build_localized_chat_reply(
    *,
    question: str,
    aqi_data: AQIData | None,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    include_web_grounding: bool = False,
    location: str | None = None,
) -> tuple[str, list[CitationItem]]:
    """Generate a 6-language, strictly location-scoped Vayu reply using deterministic tools."""
    q_lower = question.lower()
    loc_text = _LOCAL_PLAN_TEXT[profile.language]
    purifier_tip, mask_tip, kid_tip, general_tip = NO_AQI_TIPS_BY_LANG[profile.language]
    active_loc = aqi_data.location_name if aqi_data else location

    if any(k in q_lower for k in _PLANT_CUES):
        reply = await _reply_plant(aqi_data, profile, tools, loc_text)
    elif _matches_purifier(q_lower):
        reply = await _reply_purifier(aqi_data, profile, tools, loc_text, purifier_tip)
    elif any(k in q_lower for k in _MASK_CUES):
        reply = await _reply_mask(aqi_data, profile, tools, loc_text, mask_tip)
    elif any(k in q_lower for k in _KID_CUES):
        reply = await _reply_kids(aqi_data, profile, tools, loc_text, kid_tip)
    elif any(k in q_lower for k in (*_GRAP_CUES, "school", "stage")) and (
        is_delhi_ncr_location(active_loc) or "grap" in q_lower or "delhi" in q_lower
    ):
        reply = _reply_grap(aqi_data, profile.language)
    else:
        reply = _reply_general(aqi_data, profile.language, loc_text, general_tip)

    return reply, _build_advisory_citations(q_lower, active_loc, include_web_grounding)


__all__ = [
    "HONEST_AI_FALLBACK_PREFIX_BY_LANG",
    "SPEECH_LOCALE_BY_LANG",
    "_LOCAL_PLAN_TEXT",
    "build_localized_chat_reply",
]
