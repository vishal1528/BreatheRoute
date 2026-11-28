"""Tests for built SPA serving and offline mocked GenAI evaluations."""

from __future__ import annotations

import httpx
import pytest
from evals.run_eval import evaluate_all

from app.api.deps import build_container
from app.core.config import FRONTEND_DIST_DIR, Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_spa_serves_built_frontend_with_tagline() -> None:
    """FastAPI serves frontend/dist/index.html containing the required BreatheRoute tagline."""
    if not (FRONTEND_DIST_DIR / "index.html").is_file():
        pytest.skip("frontend/dist not built; run `npm run build` in frontend/ first")
    settings = Settings(demo_mode=True)
    app = create_app(settings, container=build_container(settings))

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.get("/")
        assert res.status_code == 200
        assert "BreatheRoute: plan your family's cleaner-air day." in res.text
        index_res = await client.get("/index.html")
        assert index_res.status_code == 200
        manifest_res = await client.get("/manifest.webmanifest")
        assert manifest_res.status_code == 200
        sw_res = await client.get("/sw.js")
        assert sw_res.status_code == 200
        assert 'SHELL_URLS = ["/", "/manifest.webmanifest"]' in sw_res.text


@pytest.mark.asyncio
async def test_mock_eval_suite_passes_all_golden_cases() -> None:
    """All 20 golden Q&A evaluation cases pass under MockLLMClient."""
    passed, total = await evaluate_all(live=False)
    assert total >= 20
    assert passed == total
