"""FastAPI application factory, security middleware, and static PWA serving."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import aqi, chat, health, plan, vision, voice
from app.api.deps import AppContainer, build_container
from app.core.config import (
    API_V1_PREFIX,
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    FONTS_DIR,
    FRONTEND_DIST_DIR,
    Settings,
    get_settings,
)
from app.core.logging import configure_logging, get_logger, log_event
from app.core.security import SecurityAndRequestMiddleware
from app.services.aqi import AQIDataUnavailableError, AQILocationUnresolvableError

logger = get_logger("main")


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
    static_dir: Path = FRONTEND_DIST_DIR,
) -> FastAPI:
    """Construct and configure the BreatheRoute FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    resolved_container = container or build_container(cfg)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.container = resolved_container
        log_event(
            logger,
            "app_started",
            demo_mode=not cfg.has_live_gemini,
            rag_chunks=len(resolved_container.rag_index.chunks),
            rag_backend=resolved_container.rag_index.backend_name,
        )
        yield
        log_event(logger, "app_stopped")

    application = FastAPI(
        title=APP_NAME,
        description=APP_TAGLINE,
        version=APP_VERSION,
        lifespan=lifespan,
    )
    application.state.container = resolved_container

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
    )
    application.add_middleware(
        SecurityAndRequestMiddleware,
        rate_limiter=resolved_container.rate_limiter,
        max_request_bytes=cfg.max_request_bytes,
    )

    application.include_router(health.router)
    application.include_router(aqi.router, prefix=API_V1_PREFIX)
    application.include_router(plan.router, prefix=API_V1_PREFIX)
    application.include_router(chat.router, prefix=API_V1_PREFIX)
    application.include_router(vision.router, prefix=API_V1_PREFIX)
    application.include_router(voice.router, prefix=API_V1_PREFIX)

    @application.exception_handler(AQILocationUnresolvableError)
    async def handle_unresolvable_location(
        _request: Request, exc: AQILocationUnresolvableError
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @application.exception_handler(AQIDataUnavailableError)
    async def handle_unavailable_aqi(
        _request: Request, exc: AQIDataUnavailableError
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    if FONTS_DIR.is_dir():
        application.mount("/fonts", StaticFiles(directory=FONTS_DIR), name="fonts")

    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @application.get("/", include_in_schema=False)
        @application.get("/index.html", include_in_schema=False)
        async def serve_spa_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        @application.get("/manifest.webmanifest", include_in_schema=False)
        async def serve_manifest() -> FileResponse:
            return FileResponse(
                static_dir / "manifest.webmanifest",
                media_type="application/manifest+json",
            )

        @application.get("/sw.js", include_in_schema=False)
        async def serve_sw() -> FileResponse:
            return FileResponse(static_dir / "sw.js", media_type="application/javascript")

    return application


app = create_app()
