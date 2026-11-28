"""Health and non-PII observability summary endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import AppContainer, get_container
from app.core.config import APP_NAME, APP_TAGLINE, APP_VERSION

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(container: AppContainer = Depends(get_container)) -> dict[str, Any]:
    """Return service status, RAG index health, and aggregated observability metrics."""
    return {
        "status": "ok",
        "app": APP_NAME,
        "tagline": APP_TAGLINE,
        "version": APP_VERSION,
        "environment": container.settings.app_env,
        "demo_mode": not container.settings.has_live_gemini,
        "rag_chunks": len(container.rag_index.chunks),
        "rag_backend": container.rag_index.backend_name,
        "observability": container.metrics.snapshot(),
    }
