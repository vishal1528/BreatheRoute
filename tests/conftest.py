"""Test isolation fixture preventing developer .env keys from triggering live API calls."""

from __future__ import annotations

import os

import pytest

# Clear developer .env live keys before test modules import app.main at collection time.
os.environ["DEMO_MODE"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["WAQI_API_KEY"] = ""
os.environ["OPENAQ_API_KEY"] = ""


@pytest.fixture(autouse=True)
def isolate_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure local developer .env credentials never leak into mocked/demo unit tests."""
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("WAQI_API_KEY", "")
    monkeypatch.setenv("OPENAQ_API_KEY", "")
