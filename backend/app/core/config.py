"""Application configuration and constants loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "BreatheRoute"
ASSISTANT_NAME = "Vayu"
APP_TAGLINE = "BreatheRoute: plan your family's cleaner-air day."
APP_TAGLINES_BY_LANG: dict[str, str] = {
    "en": "BreatheRoute: plan your family's cleaner-air day.",
    "hi": "BreatheRoute: अपने परिवार के साफ हवा वाले दिन की योजना बनाएं।",
    "ta": "BreatheRoute: உங்கள் குடும்பத்தின் சுத்தமான காற்று நாளைத் திட்டமிடுங்கள்.",
    "te": "BreatheRoute: మీ కుటుంబం కోసం స్వచ్ఛమైన గాలి రోజును ప్లాన్ చేయండి.",
    "mr": "BreatheRoute: तुमच्या कुटुंबाच्या स्वच्छ हवेच्या दिवसाचे नियोजन करा.",
    "ml": "BreatheRoute: നിങ്ങളുടെ കുടുംബത്തിന്റെ ശുദ്ധവായു ദിനം ആസൂത്രണം ചെയ്യൂ.",
}
APP_VERSION = "0.1.0"
API_V1_PREFIX = "/api/v1"

MEDICAL_DISCLAIMER = (
    "This is general guidance, not medical advice. Consult a doctor immediately if anyone "
    "experiences breathlessness, chest tightness, wheezing, dizziness, or persistent cough."
)
MEDICAL_DISCLAIMER_HI = (
    "यह केवल सामान्य जानकारी है, चिकित्सीय सलाह नहीं। यदि किसी को सांस फूलने, सीने में जकड़न, "
    "घरघराहट या लगातार खांसी की समस्या हो, तो तुरंत डॉक्टर से संपर्क करें।"
)
MEDICAL_DISCLAIMERS_BY_LANG: dict[str, str] = {
    "en": MEDICAL_DISCLAIMER,
    "hi": MEDICAL_DISCLAIMER_HI,
    "ta": (
        "இது பொதுவான வழிகாட்டுதல் மட்டுமே, மருத்துவ ஆலோசனை அல்ல. மூச்சுத் திணறல், "
        "நெஞ்சு இறுக்கம், மூச்சிரைப்பு அல்லது தொடர் இருமல் இருந்தால் உடனே மருத்துவரை அணுகவும்."
    ),
    "te": (
        "ఇది సాధారణ సూచన మాత్రమే, వైద్య సలహా కాదు. ఊపిరి తీసుకోవడంలో ఇబ్బంది, "
        "ఛాతీ బిగుతు, పిల్లికూతలు లేదా తగ్గని దగ్గు ఉంటే వెంటనే డాక్టర్‌ను కలవండి."
    ),
    "mr": (
        "ही फक्त सामान्य माहिती आहे, वैद्यकीय सल्ला नाही. श्वास घ्यायला त्रास, "
        "छातीत घट्टपणा, घरघर किंवा सतत खोकला असल्यास ताबडतोब डॉक्टरांचा सल्ला घ्या."
    ),
    "ml": (
        "ഇത് പൊതുവായ വിവരങ്ങൾ മാത്രമാണ്, വൈദ്യോപദേശമല്ല. ശ്വാസംമുട്ടൽ, നെഞ്ചിൽ "
        "അസ്വസ്ഥത, വലിപ്പ് അല്ലെങ്കിൽ വിട്ടുമാറാത്ത ചുമ ഉണ്ടെങ്കിൽ ഉടൻ ഡോക്ടറെ കാണുക."
    ),
}

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KB_DIR = DATA_DIR / "kb"
FONTS_DIR = DATA_DIR / "fonts"
EMISSION_FACTORS_PATH = DATA_DIR / "emission_factors.json"
DEMO_AQI_PATH = DATA_DIR / "demo_aqi.json"
LOCALIZED_PLAN_TEXT_PATH = DATA_DIR / "localized_plan_text.json"
PROJECT_ROOT = BASE_DIR.parent.parent
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"


class Settings(BaseSettings):
    """Central settings object backed by environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "production"] = "development"
    demo_mode: bool = True
    log_level: str = "INFO"

    # External API keys (secrets never hardcoded or logged)
    gemini_api_key: SecretStr | None = None
    waqi_api_key: SecretStr | None = None
    openaq_api_key: SecretStr | None = None

    # Model configuration
    gemini_model: str = "gemini-3.1-flash-lite-preview"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_image_model: str = "imagen-3.0-generate-002"
    gemini_judge_model: str = "gemini-3.1-flash-lite-preview"
    enable_search_grounding: bool = True
    enable_context_caching: bool = True

    # Timeouts, retries & token caps
    external_timeout_seconds: float = Field(default=8.0, gt=0.5, le=30.0)
    llm_timeout_seconds: float = Field(default=25.0, gt=1.0, le=90.0)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_output_tokens: int = Field(default=2400, ge=128, le=4096)
    max_chat_tokens: int = Field(default=900, ge=128, le=2048)

    # Caching
    aqi_cache_ttl_seconds: int = Field(default=900, ge=30, le=7200)
    aqi_cache_max_entries: int = Field(default=256, ge=16, le=4096)
    plan_cache_ttl_seconds: int = Field(default=1800, ge=30, le=14400)
    plan_cache_max_entries: int = Field(default=512, ge=16, le=4096)
    context_cache_ttl_seconds: int = Field(default=3600, ge=60, le=86400)

    # Security & input constraints
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "https://breatheroute.onrender.com",
        ]
    )
    rate_limit_per_minute: int = Field(default=60, ge=1, le=2000)
    max_request_bytes: int = Field(default=6 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    max_image_dimension: int = Field(default=1024, ge=256, le=2048)
    max_query_chars: int = Field(default=500, ge=50, le=2000)
    location_grid_decimals: int = Field(default=2, ge=1, le=3)
    trust_proxy_headers: bool = False

    @property
    def has_live_gemini(self) -> bool:
        """Return True when a Gemini API key is configured and demo mode is disabled."""
        return bool(
            not self.demo_mode
            and self.gemini_api_key
            and self.gemini_api_key.get_secret_value().strip()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached singleton Settings instance."""
    return Settings()
