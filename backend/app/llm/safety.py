"""Safety settings, multilingual medical escalation notices, and output validation guards."""

from __future__ import annotations

import re

from app.core.config import MEDICAL_DISCLAIMER, MEDICAL_DISCLAIMERS_BY_LANG
from app.models.profile import Language

_MEDICAL_ESCALATION_NOTES: dict[Language, str] = {
    Language.EN: (
        "\n\n**Urgent Care Notice:** Symptoms like difficulty breathing, chest tightness, "
        "wheezing, or blue lips require prompt medical evaluation. Please contact a doctor "
        "or local emergency services right away."
    ),
    Language.HI: (
        "\n\n**तत्काल चिकित्सा सलाह:** सांस लेने में कठिनाई, सीने में जकड़न या लगातार घरघराहट होने पर "
        "तुरंत डॉक्टर या नजदीकी अस्पताल से संपर्क करें।"
    ),
    Language.TA: (
        "\n\n**அவசர மருத்துவ எச்சரிக்கை:** மூச்சுத் திணறல், நெஞ்சு இறுக்கம் அல்லது மூச்சிரைப்பு "
        "போன்ற அறிகுறிகள் இருந்தால் உடனே மருத்துவர் அல்லது அருகிலுள்ள மருத்துவமனையை அணுகவும்."
    ),
    Language.TE: (
        "\n\n**అత్యవసర వైద్య సూచన:** ఊపిరి తీసుకోవడంలో ఇబ్బంది, ఛాతీ బిగుతు లేదా పిల్లికూతలు "
        "కనిపిస్తే వెంటనే డాక్టర్ లేదా సమీప ఆసుపత్రిని సంప్రదించండి."
    ),
    Language.MR: (
        "\n\n**तातडीची वैद्यकीय सूचना:** श्वास घ्यायला त्रास, छातीत घट्टपणा किंवा सतत घरघर "
        "असल्यास ताबडतोब डॉक्टर किंवा जवळच्या रुग्णालयाशी संपर्क साधा."
    ),
    Language.ML: (
        "\n\n**അടിയന്തര വൈദ്യനിർദ്ദേശം:** ശ്വാസംമുട്ടൽ, നെഞ്ചിൽ അസ്വസ്ഥത അല്ലെങ്കിൽ വലിപ്പ് "
        "പോലുള്ള ലക്ഷണങ്ങൾ ഉണ്ടെങ്കിൽ ഉടൻ തന്നെ ഡോക്ടറെയോ അടുത്തുള്ള ആശുപത്രിയെയോ സമീപിക്കുക."
    ),
}

# Guard against LLM fabricating percentages outside calculator bounds if ungrounded.
_PERCENT_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*%")


def get_medical_disclaimer(language: Language) -> str:
    """Return localized non-medical advice disclaimer for any supported language."""
    return MEDICAL_DISCLAIMERS_BY_LANG.get(language.value, MEDICAL_DISCLAIMER)


def append_medical_escalation(
    answer: str,
    *,
    is_emergency: bool,
    language: Language,
) -> str:
    """Attach clinical escalation guidance when respiratory warning signs are mentioned."""
    if not is_emergency:
        return answer
    note = _MEDICAL_ESCALATION_NOTES.get(language, _MEDICAL_ESCALATION_NOTES[Language.EN])
    if note.strip() in answer:
        return answer
    return f"{answer.rstrip()}{note}"


def has_suspicious_percentage(text: str, allowed_percentages: set[float]) -> bool:
    """Detect whether model text invented out-of-range percentages not returned by tools."""
    for match in _PERCENT_RE.finditer(text):
        value = float(match.group(1))
        if value > 100.0:
            return True
        if (
            allowed_percentages
            and not any(abs(value - a) <= 1.5 for a in allowed_percentages)
            and value not in {94.0, 95.0, 99.0, 99.97}
        ):
            return True
    return False
