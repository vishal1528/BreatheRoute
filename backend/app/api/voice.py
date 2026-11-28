"""Voice speech-to-text and text-to-speech endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api.deps import get_settings_dep, get_voice_service
from app.core.config import Settings
from app.models.voice import SpeakRequest, SpeakResponse, TranscribeResponse
from app.services.voice import InvalidAudioError, VoiceService

router = APIRouter(tags=["voice"])


@router.post("/voice/transcribe", response_model=TranscribeResponse)
async def transcribe_voice(
    file: UploadFile = File(...),
    language_hint: str = Form(default="en", max_length=16),
    settings: Settings = Depends(get_settings_dep),
    voice_service: VoiceService = Depends(get_voice_service),
) -> TranscribeResponse:
    """Transcribe a Hindi or English voice recording."""
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded audio exceeds size limit.")
    try:
        return await voice_service.transcribe(
            audio_bytes=raw,
            declared_mime=file.content_type,
            language_hint=language_hint,
        )
    except InvalidAudioError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/voice/speak", response_model=SpeakResponse)
async def speak_text(
    payload: SpeakRequest,
    voice_service: VoiceService = Depends(get_voice_service),
) -> SpeakResponse:
    """Synthesize speech via Gemini TTS when available or return fallback metadata."""
    return await voice_service.synthesize(payload.text, payload.language)
