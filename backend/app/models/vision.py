"""Multimodal room/sky photo analysis schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.plan import CostTier


class VisionFinding(BaseModel):
    """One actionable finding from an uploaded room, window, kitchen, or sky photo."""

    issue: str = Field(..., max_length=180)
    fix: str = Field(..., max_length=360)
    cost_tier: CostTier
    action_id: str | None = Field(default=None, max_length=64)


class VisionAnalysisResponse(BaseModel):
    """Sanitized vision inspection result (images are never stored)."""

    scene_type: str = Field(..., max_length=80)
    summary: str = Field(..., max_length=400)
    findings: list[VisionFinding] = Field(default_factory=list, max_length=6)
    exif_stripped: bool = True
    medical_disclaimer: str
    generation_mode: str
