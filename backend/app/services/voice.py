"""Voice speech-to-text and text-to-speech service with Gemini TTS & 6-language messages."""

from __future__ import annotations

import asyncio
import base64
import io
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
from gtts.tts import gTTSError

from app.core.cache import TTLCache
from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text, validate_trusted_outbound_url
from app.llm.client import LLMClient
from app.llm.schemas import LLM_PROVIDER_ERRORS
from app.models.profile import Language
from app.models.voice import MAX_SPEAK_TEXT_CHARS, SpeakResponse, TranscribeResponse

logger = get_logger("services.voice")

_TTS_HTTP_CLIENT = httpx.Client(
    timeout=4.0,
    headers={"User-Agent": "Mozilla/5.0"},
)

ALLOWED_AUDIO_MIME_TYPES = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/ogg",
        "audio/mp4",
        "audio/x-m4a",
        "audio/aac",
        "audio/flac",
    }
)

_GTTS_LANG_BY_LANGUAGE: dict[Language, str] = {
    Language.EN: "en",
    Language.HI: "hi",
    Language.TA: "ta",
    Language.TE: "te",
    Language.MR: "mr",
    Language.ML: "ml",
}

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
        """Initialize VoiceService with size limits, audio cache, and LLM client."""
        self.settings = settings
        self.llm_client = llm_client
        self._speak_cache: TTLCache[tuple[bytes, str, str]] = TTLCache(
            ttl_seconds=1800,
            max_entries=128,
        )

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        declared_mime: str | None,
        language_hint: str = "en",
    ) -> TranscribeResponse:
        """Validate audio upload and transcribe speech in the selected language."""
        base_mime = (declared_mime or "audio/webm").split(";", 1)[0].strip().lower()
        if declared_mime and base_mime not in ALLOWED_AUDIO_MIME_TYPES:
            raise InvalidAudioError("Unsupported audio format. Upload WAV, MP3, WebM, OGG, or M4A.")
        if not audio_bytes:
            raise InvalidAudioError("Empty audio upload.")
        if len(audio_bytes) > self.settings.max_upload_bytes:
            raise InvalidAudioError("Audio exceeds maximum upload size.")

        mime = base_mime or "audio/webm"
        try:
            transcript, detected_lang, mode = await self.llm_client.transcribe_audio(
                audio_bytes=audio_bytes,
                mime_type=mime,
                language_hint=language_hint,
            )
            normalized_lang = detected_lang.strip().lower()[:16]
            if normalized_lang not in {lang.value for lang in Language}:
                normalized_lang = language_hint.strip().lower()[:16] or Language.EN.value
            return TranscribeResponse(
                transcript=sanitize_user_text(transcript, max_length=500),
                detected_language=normalized_lang,
                generation_mode=mode,
            )
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "voice_transcribe_fallback", reason=type(exc).__name__)
            return TranscribeResponse(
                transcript="",
                detected_language=language_hint[:16],
                generation_mode="browser_web_speech_fallback",
            )

    @staticmethod
    def _split_tts_chunks(text: str, max_chars: int = 160) -> list[str]:
        """Split long speech text along sentence/clause boundaries for parallel gTTS fetch."""
        cleaned = " ".join(text.split())
        if len(cleaned) <= max_chars:
            return [cleaned] if cleaned else []

        sentences = [s.strip() for s in re.split(r"(?<=[.!?।\n])\s+", cleaned) if s.strip()]
        chunks: list[str] = []
        current = ""
        for sent in sentences:
            if len(sent) > max_chars:
                if current:
                    chunks.append(current)
                    current = ""
                words = sent.split(" ")
                for word in words:
                    if len(current) + len(word) + 1 <= max_chars:
                        current = f"{current} {word}".strip()
                    else:
                        if current:
                            chunks.append(current)
                        current = word[:max_chars]
            elif len(current) + len(sent) + 1 <= max_chars:
                current = f"{current} {sent}".strip()
            else:
                chunks.append(current)
                current = sent
        if current:
            chunks.append(current)
        return chunks

    @staticmethod
    def _fetch_gtts_chunk(chunk: str, lang_code: str) -> bytes:
        """Fetch one MP3 chunk using pooled HTTP keep-alive, falling back to gTTS."""
        if len(chunk) <= 180:
            try:
                url = validate_trusted_outbound_url("https://translate.google.com/translate_tts")
                resp = _TTS_HTTP_CLIENT.get(
                    url,
                    params={
                        "ie": "UTF-8",
                        "tl": lang_code,
                        "q": chunk,
                        "client": "tw-ob",
                    },
                )
                if resp.status_code == 200 and resp.content:
                    return resp.content
            except (*LLM_PROVIDER_ERRORS, gTTSError) as exc:
                log_event(logger, "voice_fast_tts_fallback", reason=type(exc).__name__)

        from gtts import gTTS

        buf = io.BytesIO()
        gTTS(text=chunk, lang=lang_code, timeout=6.0).write_to_fp(buf)
        return buf.getvalue()

    @classmethod
    def _render_gtts_mp3(cls, text: str, lang_code: str) -> bytes:
        """Render MP3 speech via parallel gTTS chunks so full Daily Plans finish quickly."""
        chunks = cls._split_tts_chunks(text)
        if not chunks:
            return b""
        if len(chunks) == 1:
            return cls._fetch_gtts_chunk(chunks[0], lang_code)
        with ThreadPoolExecutor(max_workers=min(6, len(chunks))) as pool:
            parts = list(pool.map(lambda c: cls._fetch_gtts_chunk(c, lang_code), chunks))
        return b"".join(parts)

    @staticmethod
    def _build_audio_response(
        audio_bytes: bytes, mime_type: str, mode: str, *, language: Language, text: str
    ) -> SpeakResponse:
        """Encode audio bytes into a SpeakResponse payload."""
        return SpeakResponse(
            audio_base64=base64.b64encode(audio_bytes).decode("ascii"),
            mime_type=mime_type,
            use_browser_tts=False,
            language=language,
            text=text,
            unavailable_reason=None,
            generation_mode=mode,
        )

    async def _try_gtts_fallback(
        self, text: str, language: Language
    ) -> tuple[bytes | None, str, str]:
        """Attempt parallel gTTS MP3 rendering when Gemini native TTS is unavailable."""
        lang_code = _GTTS_LANG_BY_LANGUAGE.get(language, "en")
        try:
            gtts_bytes = await asyncio.wait_for(
                asyncio.to_thread(self._render_gtts_mp3, text, lang_code),
                timeout=max(self.settings.external_timeout_seconds, 20.0),
            )
            if gtts_bytes:
                return gtts_bytes, "audio/mpeg", "gtts"
        except (*LLM_PROVIDER_ERRORS, gTTSError) as exc:
            log_event(
                logger,
                "voice_gtts_fallback_failed",
                reason=type(exc).__name__,
                language=language.value,
            )
        return None, "audio/wav", "gemini_tts_unavailable"

    async def synthesize(self, text: str, language: Language) -> SpeakResponse:
        """Generate Gemini TTS or cached/parallel gTTS audio smoothly."""
        cleaned = sanitize_user_text(text, max_length=MAX_SPEAK_TEXT_CHARS)
        cache_key = f"{language.value}:{cleaned}"
        cached = self._speak_cache.get(cache_key)
        if cached is not None:
            return self._build_audio_response(*cached, language=language, text=cleaned)

        audio_bytes, mime_type, mode = await self.llm_client.synthesize_speech(
            text=cleaned, language=language
        )
        if not audio_bytes and not self.settings.demo_mode:
            gtts_bytes, gtts_mime, gtts_mode = await self._try_gtts_fallback(cleaned, language)
            if gtts_bytes:
                audio_bytes, mime_type, mode = gtts_bytes, gtts_mime, gtts_mode

        if audio_bytes:
            self._speak_cache.set(cache_key, (audio_bytes, mime_type, mode))
            return self._build_audio_response(
                audio_bytes, mime_type, mode, language=language, text=cleaned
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
