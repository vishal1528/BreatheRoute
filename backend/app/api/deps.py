"""Application dependency container and FastAPI Depends providers."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.logging import ObservabilityMetrics
from app.core.security import SlidingWindowRateLimiter
from app.llm.client import GeminiLLMClient, LLMClient, MockLLMClient
from app.services.advice import AdviceService
from app.services.aqi import AQIService
from app.services.card import CardService
from app.services.impact import ImpactCalculator
from app.services.rag import Embedder, GeminiEmbedder, HashingEmbedder, KnowledgeBaseIndex
from app.services.vision import VisionService
from app.services.voice import VoiceService


@dataclass
class AppContainer:
    """Singleton service container constructed once during application startup."""

    settings: Settings
    metrics: ObservabilityMetrics
    rate_limiter: SlidingWindowRateLimiter
    aqi_service: AQIService
    impact_calculator: ImpactCalculator
    rag_index: KnowledgeBaseIndex
    llm_client: LLMClient
    advice_service: AdviceService
    vision_service: VisionService
    voice_service: VoiceService
    card_service: CardService


def build_container(
    settings: Settings | None = None,
    *,
    llm_client: LLMClient | None = None,
    aqi_service: AQIService | None = None,
) -> AppContainer:
    """Construct application services with explicit dependency injection."""
    cfg = settings or get_settings()
    metrics = ObservabilityMetrics()
    rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.rate_limit_per_minute,
        window_seconds=60,
    )
    aqi = aqi_service or AQIService(cfg)
    impact = ImpactCalculator()

    embedder: Embedder
    if cfg.has_live_gemini and cfg.gemini_api_key is not None:
        embedder = GeminiEmbedder(
            api_key=cfg.gemini_api_key.get_secret_value(),
            model=cfg.gemini_embedding_model,
        )
    else:
        embedder = HashingEmbedder()

    rag = KnowledgeBaseIndex(embedder=embedder)

    if llm_client is not None:
        client: LLMClient = llm_client
    elif cfg.has_live_gemini:
        client = GeminiLLMClient(cfg, rag.full_context_text())
    else:
        client = MockLLMClient()

    advice = AdviceService(
        settings=cfg,
        aqi_service=aqi,
        impact_calculator=impact,
        rag_index=rag,
        llm_client=client,
        metrics=metrics,
    )
    vision = VisionService(settings=cfg, llm_client=client, metrics=metrics)
    voice = VoiceService(settings=cfg, llm_client=client)
    card = CardService(llm_client=client)
    return AppContainer(
        settings=cfg,
        metrics=metrics,
        rate_limiter=rate_limiter,
        aqi_service=aqi,
        impact_calculator=impact,
        rag_index=rag,
        llm_client=client,
        advice_service=advice,
        vision_service=vision,
        voice_service=voice,
        card_service=card,
    )


def get_container(request: Request) -> AppContainer:
    """Retrieve initialized AppContainer from FastAPI app state."""
    container: AppContainer = request.app.state.container
    return container


def get_settings_dep(container: AppContainer = Depends(get_container)) -> Settings:
    """Dependency provider for Settings."""
    return container.settings


def get_aqi_service(container: AppContainer = Depends(get_container)) -> AQIService:
    """Dependency provider for AQIService."""
    return container.aqi_service


def get_advice_service(container: AppContainer = Depends(get_container)) -> AdviceService:
    """Dependency provider for AdviceService."""
    return container.advice_service


def get_vision_service(container: AppContainer = Depends(get_container)) -> VisionService:
    """Dependency provider for VisionService."""
    return container.vision_service


def get_voice_service(container: AppContainer = Depends(get_container)) -> VoiceService:
    """Dependency provider for VoiceService."""
    return container.voice_service


def get_card_service(container: AppContainer = Depends(get_container)) -> CardService:
    """Dependency provider for CardService."""
    return container.card_service
