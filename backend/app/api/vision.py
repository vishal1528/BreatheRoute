"""Multimodal room/window/kitchen/sky image inspection endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api.deps import get_aqi_service, get_settings_dep, get_vision_service
from app.core.config import Settings
from app.models.profile import HouseholdProfile, Language
from app.models.vision import VisionAnalysisResponse
from app.services.aqi import AQIService
from app.services.vision import InvalidImageError, VisionService

router = APIRouter(tags=["vision"])


@router.post("/vision/analyze", response_model=VisionAnalysisResponse)
async def analyze_room_photo(
    file: UploadFile = File(...),
    note: str = Form(default="", max_length=250),
    location: str = Form(default="Delhi-NCR", min_length=1, max_length=100),
    language: Language = Form(default=Language.EN),
    settings: Settings = Depends(get_settings_dep),
    aqi_service: AQIService = Depends(get_aqi_service),
    vision_service: VisionService = Depends(get_vision_service),
) -> VisionAnalysisResponse:
    """Inspect uploaded image in memory after EXIF removal and size/MIME checks."""
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded image exceeds size limit.")

    aqi_data = await aqi_service.get_aqi(query=location)
    profile = HouseholdProfile(language=language)
    try:
        return await vision_service.analyze_photo(
            raw_bytes=raw,
            declared_mime=file.content_type,
            note=note,
            aqi_data=aqi_data,
            profile=profile,
        )
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
