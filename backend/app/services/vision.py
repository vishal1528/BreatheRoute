"""Multimodal room/window/kitchen/sky inspection with strict EXIF/GPS removal."""

from __future__ import annotations

import io
import time

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import Settings
from app.core.logging import ObservabilityMetrics, get_logger, log_event
from app.core.security import moderate_user_input
from app.llm.client import _LOCAL_PLAN_TEXT, LLMClient, sanitize_error_details
from app.llm.safety import get_medical_disclaimer
from app.llm.schemas import LLM_PROVIDER_ERRORS
from app.models.aqi import AQIData
from app.models.plan import CostTier
from app.models.profile import HouseholdProfile
from app.models.vision import VisionAnalysisResponse, VisionFinding

logger = get_logger("services.vision")

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
_ALLOWED_PIL_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


class InvalidImageError(ValueError):
    """Raised when an uploaded image fails MIME, magic-byte, or size validation."""


class VisionService:
    """Validates, strips metadata, downscales, and analyzes household photos in memory."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm_client: LLMClient,
        metrics: ObservabilityMetrics,
    ) -> None:
        """Initialize VisionService with limits, LLM client, and metrics."""
        self.settings = settings
        self.llm_client = llm_client
        self.metrics = metrics

    def sanitize_and_downscale(
        self,
        raw_bytes: bytes,
        declared_mime: str | None,
    ) -> tuple[bytes, str]:
        """Verify image magic bytes, strip EXIF/GPS metadata, and resize within limits."""
        if declared_mime and declared_mime.lower() not in ALLOWED_IMAGE_MIME_TYPES:
            raise InvalidImageError("Unsupported image type. Upload JPEG, PNG, or WebP.")
        if not raw_bytes:
            raise InvalidImageError("Empty image upload.")
        if len(raw_bytes) > self.settings.max_upload_bytes:
            raise InvalidImageError("Image exceeds maximum allowed upload size.")

        try:
            with Image.open(io.BytesIO(raw_bytes)) as opened:
                img_format = (opened.format or "").upper()
                if img_format not in _ALLOWED_PIL_FORMATS:
                    raise InvalidImageError("Unsupported or unrecognized image format.")
                oriented = ImageOps.exif_transpose(opened)
                rgb = oriented.convert("RGB")
        except (UnidentifiedImageError, OSError) as exc:
            raise InvalidImageError("Uploaded file is not a valid image.") from exc

        max_dim = self.settings.max_image_dimension
        if rgb.width > max_dim or rgb.height > max_dim:
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        # Create a brand-new Image from raw pixel bytes so zero EXIF/GPS/text chunks remain.
        stripped = Image.frombytes("RGB", rgb.size, rgb.tobytes())
        out = io.BytesIO()
        stripped.save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue(), "image/jpeg"

    async def analyze_photo(
        self,
        *,
        raw_bytes: bytes,
        declared_mime: str | None,
        note: str,
        aqi_data: AQIData,
        profile: HouseholdProfile,
    ) -> VisionAnalysisResponse:
        """Strip EXIF, moderate note text, and inspect photo via LLM with fallback."""
        started = time.perf_counter()
        clean_bytes, clean_mime = self.sanitize_and_downscale(raw_bytes, declared_mime)

        sanitized_note = ""
        if note.strip():
            decision = moderate_user_input(note, max_length=250)
            if not decision.allowed:
                raise InvalidImageError(decision.reason or "Image note rejected by safety filter.")
            sanitized_note = decision.sanitized_text

        try:
            result, usage = await self.llm_client.analyze_image(
                image_bytes=clean_bytes,
                mime_type=clean_mime,
                note=sanitized_note,
                aqi_data=aqi_data,
                profile=profile,
            )
            self.metrics.record_request(
                latency_ms=(time.perf_counter() - started) * 1000,
                prompt_tokens=usage.prompt_tokens,
                output_tokens=usage.output_tokens,
            )
            return result.model_copy(
                update={
                    "exif_stripped": True,
                    "medical_disclaimer": get_medical_disclaimer(profile.language),
                }
            )
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "vision_llm_fallback", **sanitize_error_details(exc))
            loc_text = _LOCAL_PLAN_TEXT[profile.language]
            return VisionAnalysisResponse(
                scene_type="indoor_or_sky",
                summary=str(loc_text["vision_summary"]).format(aqi=aqi_data.aqi),
                findings=[
                    VisionFinding(
                        issue=str(loc_text["vision_issue"]),
                        fix=str(loc_text["vision_fix"]),
                        cost_tier=CostTier.FREE,
                        action_id="indoor_ventilation_timing",
                    )
                ],
                exif_stripped=True,
                medical_disclaimer=get_medical_disclaimer(profile.language),
                generation_mode="rule_fallback",
            )
