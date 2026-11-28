"""Voice speech-to-text and text-to-speech schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.profile import Language

MAX_SPEAK_TEXT_CHARS = 5000


class TranscribeResponse(BaseModel):
    """Result of transcribing a spoken question across supported languages."""

    transcript: str = Field(..., max_length=500)
    detected_language: str = Field(default="en", max_length=16)
    generation_mode: str


class SpeakRequest(BaseModel):
    """Request to read aloud a plan or answer."""

    text: str = Field(..., min_length=1, max_length=MAX_SPEAK_TEXT_CHARS)
    language: Language = Language.EN


class SpeakResponse(BaseModel):
    """Audio payload or graceful instruction to use browser Web Speech API."""

    audio_base64: str | None = None
    mime_type: str = "audio/wav"
    use_browser_tts: bool = True
    language: Language = Language.EN
    text: str
    unavailable_reason: str | None = None
    generation_mode: str
