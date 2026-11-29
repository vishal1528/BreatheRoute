"""FastAPI API route modules and dependency-injection container re-exports."""

from __future__ import annotations

from app.api import aqi, chat, health, plan, vision, voice
from app.api.deps import AppContainer, build_container

__all__ = [
    "AppContainer",
    "aqi",
    "build_container",
    "chat",
    "health",
    "plan",
    "vision",
    "voice",
]
