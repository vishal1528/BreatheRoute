"""Voice speech-to-text and text-to-speech service with Gemini TTS & 6-language messages."""

from __future__ import annotations

import base64

from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text
from app.llm.client import LLMClient
from app.models.profile import Language
from app.models.voice import SpeakResponse, TranscribeResponse

logger = get_logger("services.voice")

ALLOWED_AUDIO_MIME_TYPES = frozenset(
    {"audio/webm", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3", "audio/ogg", "audio/mp4"}
)

_VOICE_UNAVAILABLE_BY_LANG: dict[Language, str] = {
    Language.EN: "Voice playback is not available on this device.",
    Language.HI: "इस डिवाइस पर हिंदी आवाज़ उपलब्ध नहीं है।",
    Language.TA: "இந்த சாதனத்தில் தமிழ் குரல் கிடைக்கவில்லை.",
    Language.TE: "ఈ పరికరంలో తెలుగు వాయిస్ అందుబాటులో లేదు.",
    Language.MR: "या डिव्हाइसवर मराठी आवाज उपलब्ध नाही.",
    Language.ML: "ഈ ഉപകരണത്തിൽ മലയാളം ശബ്ദം ലഭ്യമല്ല.",
}


class InvalidAudioError(ValueError):
    """Raised when uploaded audio violates MIME or size constraints."""


class VoiceService:
    """Handles multilingual STT and TTS with Gemini audio fallback."""

    def __init__(self, *, settings: Settings, llm_client: LLMClient) -> None:
        """Initialize VoiceService with size limits and LLM client."""
        self.settings = settings
        self.llm_client = llm_client

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        declared_mime: str | None,
        language_hint: str = "en",
    ) -> TranscribeResponse:
        """Validate audio upload and transcribe speech in the selected language."""
        if declared_mime and declared_mime.lower() not in ALLOWED_AUDIO_MIME_TYPES:
            raise InvalidAudioError("Unsupported audio format. Upload WAV, MP3, WebM, or OGG.")
        if not audio_bytes:
            raise InvalidAudioError("Empty audio upload.")
        if len(audio_bytes) > self.settings.max_upload_bytes:
            raise InvalidAudioError("Audio exceeds maximum upload size.")

        mime = (declared_mime or "audio/webm").lower()
        try:
            transcript, detected_lang, mode = await self.llm_client.transcribe_audio(
                audio_bytes=audio_bytes,
                mime_type=mime,
                language_hint=language_hint,
            )
            return TranscribeResponse(
                transcript=sanitize_user_text(transcript, max_length=500),
                detected_language=detected_lang[:16],
                generation_mode=mode,
            )
        except Exception as exc:
            log_event(logger, "voice_transcribe_fallback", reason=type(exc).__name__)
            return TranscribeResponse(
                transcript="",
                detected_language=language_hint[:16],
                generation_mode="browser_web_speech_fallback",
            )

    async def synthesize(self, text: str, language: Language) -> SpeakResponse:
        """Generate cloud TTS audio when available or return localized unavailability notice."""
        cleaned = sanitize_user_text(text, max_length=1500)
        audio_bytes, mime_type, mode = await self.llm_client.synthesize_speech(
            text=cleaned,
            language=language,
        )
        if audio_bytes:
            return SpeakResponse(
                audio_base64=base64.b64encode(audio_bytes).decode("ascii"),
                mime_type=mime_type,
                use_browser_tts=False,
                language=language,
                text=cleaned,
                unavailable_reason=None,
                generation_mode=mode,
            )

        return SpeakResponse(
            audio_base64=None,
            mime_type="audio/wav",
            use_browser_tts=False,
            language=language,
            text=cleaned,
            unavailable_reason=_VOICE_UNAVAILABLE_BY_LANG[language],
            generation_mode=mode,
        )
