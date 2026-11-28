"""Structured JSON logging and privacy-safe observability metrics."""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="system")

# Never log user prompts, locations, image bytes, or credentials.
_BLOCKED_LOG_KEYS = frozenset(
    {
        "message",
        "question",
        "prompt",
        "user_text",
        "location",
        "lat",
        "lon",
        "api_key",
        "authorization",
        "token",
        "profile",
        "image",
    }
)


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON without PII or user text."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a log record into JSON."""
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "event": record.getMessage(),
        }
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            for key, value in extra_fields.items():
                if key.lower() not in _BLOCKED_LOG_KEYS:
                    payload[key] = value
        if record.exc_info:
            payload["error_type"] = record.exc_info[0].__name__ if record.exc_info[0] else "Error"
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logger with structured JSON output."""
    root = logging.getLogger("breatheroute")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the breatheroute namespace."""
    return logging.getLogger(f"breatheroute.{name}")


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    """Emit a structured log line with safe non-PII metadata fields."""
    logger.info(event, extra={"extra_fields": fields})


@dataclass
class ObservabilityMetrics:
    """In-memory counters for LLM token usage, latency, and cache hit rates."""

    total_requests: int = 0
    total_latency_ms: float = 0.0
    prompt_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    _lock: Lock = field(default_factory=Lock, repr=False)

    def record_request(
        self,
        *,
        latency_ms: float,
        prompt_tokens: int = 0,
        output_tokens: int = 0,
        cached_tokens: int = 0,
        cache_hit: bool | None = None,
    ) -> None:
        """Record metrics for a completed service/API operation."""
        with self._lock:
            self.total_requests += 1
            self.total_latency_ms += max(latency_ms, 0.0)
            self.prompt_tokens += max(prompt_tokens, 0)
            self.output_tokens += max(output_tokens, 0)
            self.cached_tokens += max(cached_tokens, 0)
            if cache_hit is True:
                self.cache_hits += 1
            elif cache_hit is False:
                self.cache_misses += 1

    def snapshot(self) -> dict[str, Any]:
        """Return aggregated metrics safe to expose on /health."""
        with self._lock:
            cache_total = self.cache_hits + self.cache_misses
            hit_rate = round(self.cache_hits / cache_total, 3) if cache_total > 0 else 0.0
            avg_latency = (
                round(self.total_latency_ms / self.total_requests, 2)
                if self.total_requests > 0
                else 0.0
            )
            return {
                "total_requests": self.total_requests,
                "avg_latency_ms": avg_latency,
                "prompt_tokens": self.prompt_tokens,
                "output_tokens": self.output_tokens,
                "cached_tokens": self.cached_tokens,
                "cache_hits": self.cache_hits,
                "cache_misses": self.cache_misses,
                "cache_hit_rate": hit_rate,
            }
