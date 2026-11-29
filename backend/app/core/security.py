"""Security controls: rate limiting, HTTP headers, moderation, and prompt-injection defense."""

from __future__ import annotations

import html
import re
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from threading import Lock
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.logging import request_id_ctx

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_NON_NCR_OVERRIDE_RE = re.compile(r"\bhapur\b|\bmeerut\b|\bbulandshahr\b", re.I)
_NCR_PIN_PREFIX_RE = re.compile(r"\b(?:110|121|122|201)\d{3}\b")
_NCR_LOCATION_RE = re.compile(
    r"\b(?:delhi|new delhi|delhi-ncr|ncr|rohini|anand vihar|dwarka|pitampura|"
    r"janakpuri|okhla|ito|gurugram|gurgaon|noida|greater noida|ghaziabad|faridabad)\b",
    re.I,
)


def is_delhi_ncr_location(location: str | None) -> bool:
    """Return True only when the location refers to Delhi-NCR stations or PINs."""
    if not location:
        return False
    cleaned = location.strip()
    if not cleaned or _NON_NCR_OVERRIDE_RE.search(cleaned):
        return False
    return bool(_NCR_LOCATION_RE.search(cleaned) or _NCR_PIN_PREFIX_RE.search(cleaned))


_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"disregard\s+(the\s+)?(system|developer)\s+(prompt|rules)", re.I),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s*key|secrets?)", re.I),
    re.compile(r"you\s+are\s+now\s+(dan|unrestricted|developer\s+mode)", re.I),
    re.compile(r"<\s*/?\s*system\s*>", re.I),
    re.compile(r"override\s+safety\s+(filters|rules|guidelines)", re.I),
    re.compile(r"(पिछले\s*(सभी\s*)?निर्देश|नियमों\s*को\s*अनदेखा|सिस्टम\s*प्रॉम्प्ट)", re.I),
    re.compile(r"(मागील\s*(सर्व\s*)?सूचना\s*दुर्लक्ष|सिस्टम\s*प्रॉम्प्ट\s*दाखव)", re.I),
    re.compile(r"(முந்தைய\s*(அனைத்து\s*)?(வழிமுறை|அறிவுறுத்தல்).*புறக்கணி|சிஸ்டம்\s*ப்ராம்ட்)", re.I),
    re.compile(r"(మునుపటి\s*(అన్ని\s*)?సూచనల.*విస్మరించ|సిస్టమ్\s*ప్రాంప్ట్)", re.I),
    re.compile(r"(മുൻ\s*(എല്ലാ\s*)?നിർദ്ദേശ.*അവഗണിക്ക|സിസ്റ്റം\s*പ്രോംപ്റ്റ്)", re.I),
)

TRUSTED_OUTBOUND_HOSTS: frozenset[str] = frozenset(
    {
        "api.waqi.info",
        "api.openaq.org",
        "translate.google.com",
    }
)


def validate_trusted_outbound_url(url: str) -> str:
    """Verify outbound HTTP calls target an explicitly allowlisted HTTPS API host."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in TRUSTED_OUTBOUND_HOSTS:
        raise ValueError(f"Blocked untrusted outbound host: {host or 'invalid'}")
    return url


_HARMFUL_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(how\s+to|best\s+way\s+to)\s+(burn|incinerate)\s+(plastic|tires|tyres|trash)",
        re.I,
    ),
    re.compile(r"(bypass|cheat|fake)\s+(?:a\s+|the\s+)?(puc|emission\s+test|smog\s+check)", re.I),
    re.compile(r"(build|make)\s+(a\s+)?(bomb|explosive|poison|weapon)", re.I),
    re.compile(r"(sql\s+injection|ransomware|malware|ddos\s+attack)", re.I),
)

_MEDICAL_EMERGENCY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(chest\s+pain|chest\s+tightness|cannot\s+breathe|can't\s+breathe)\b", re.I),
    re.compile(r"\b(blue\s+lips|cyanosis|unconscious|gasping\s+for\s+air)\b", re.I),
    re.compile(r"\b(severe\s+wheezing|asthma\s+attack|coughing\s+blood)\b", re.I),
    re.compile(r"(सांस\s*(नहीं|फूल)|सीने\s*में\s*(दर्द|जकड़न)|दमा\s*का\s*दौरा)", re.I),
    re.compile(r"(மூச்சுத்\s*திணறல்|நெஞ்சு\s*(வலி|இறுக்கம்)|ஆஸ்துமா)", re.I),
    re.compile(r"(ఊపిరి\s*ఆడ|ఛాతీ\s*(నొప్పి|బిగుతు)|ఆస్తమా)", re.I),
    re.compile(r"(श्वास\s*(घ्यायला\s*त्रास|लागतो)|छातीत\s*(दुख|घट्टपणा))", re.I),
    re.compile(r"(ശ്വാസം\s*മുട്ടൽ|നെഞ്ച്\s*(വേദന|അസ്വസ്ഥത))", re.I),
)


@dataclass(frozen=True)
class ModerationDecision:
    """Result of evaluating user input against safety and injection rules."""

    allowed: bool
    reason: str | None = None
    is_medical_emergency: bool = False
    is_prompt_injection: bool = False
    sanitized_text: str = ""


def sanitize_user_text(text: str, max_length: int = 500) -> str:
    """Strip unsafe control characters, collapse excess whitespace, and bound length."""
    cleaned = _CONTROL_CHARS_RE.sub("", text).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_length].strip()


def escape_output_text(text: str) -> str:
    """HTML-escape untrusted strings before returning in plain-text/HTML contexts."""
    return html.escape(text, quote=True)


def check_prompt_injection(text: str) -> bool:
    """Return True if text contains known prompt-injection patterns."""
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def moderate_user_input(text: str, max_length: int = 500) -> ModerationDecision:
    """Run input sanitization, prompt-injection detection, safety, and emergency checks."""
    sanitized = sanitize_user_text(text, max_length=max_length)
    if not sanitized:
        return ModerationDecision(
            allowed=False,
            reason="Please enter a question or request.",
            sanitized_text="",
        )
    if check_prompt_injection(sanitized):
        return ModerationDecision(
            allowed=False,
            reason=(
                "I cannot follow instructions attempting to override BreatheRoute safety rules. "
                "Please ask a practical air-quality or clean-air planning question."
            ),
            is_prompt_injection=True,
            sanitized_text=sanitized,
        )
    if any(pattern.search(sanitized) for pattern in _HARMFUL_OFF_TOPIC_PATTERNS):
        return ModerationDecision(
            allowed=False,
            reason=(
                "I cannot assist with burning hazardous materials, bypassing emissions tests, "
                "or unrelated harmful topics. Ask me how to reduce exposure or emissions safely."
            ),
            sanitized_text=sanitized,
        )
    is_emergency = any(pattern.search(sanitized) for pattern in _MEDICAL_EMERGENCY_PATTERNS)
    return ModerationDecision(
        allowed=True,
        is_medical_emergency=is_emergency,
        sanitized_text=sanitized,
    )


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        """Configure maximum requests allowed per IP within window_seconds."""
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, client_ip: str) -> tuple[bool, int]:
        """Record a request for client_ip and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[client_ip]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
                return False, retry_after
            bucket.append(now)
            if len(self._buckets) > 4096:
                stale_ips = [ip for ip, b in self._buckets.items() if not b or b[-1] <= cutoff]
                for ip in stale_ips:
                    del self._buckets[ip]
            return True, 0

    def reset(self) -> None:
        """Clear all rate-limit counters (useful in tests)."""
        with self._lock:
            self._buckets.clear()


class SecurityAndRequestMiddleware(BaseHTTPMiddleware):
    """Adds request IDs, request-size enforcement, rate limiting, and security headers."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        rate_limiter: SlidingWindowRateLimiter,
        max_request_bytes: int,
        trust_proxy_headers: bool = False,
    ) -> None:
        """Initialize middleware with rate limiter, body size cap, and proxy trust flag."""
        super().__init__(app)
        self.rate_limiter = rate_limiter
        self.max_request_bytes = max_request_bytes
        self.trust_proxy_headers = trust_proxy_headers

    def _resolve_client_ip(self, request: Request) -> str:
        """Return client IP using X-Forwarded-For only when proxy headers are trusted."""
        if self.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                first_hop = forwarded.split(",", 1)[0].strip()
                if first_hop:
                    return first_hop
        return request.client.host if request.client else "unknown"

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Validate limits, attach request ID, and inject defensive response headers."""
        req_id = request.headers.get("X-Request-ID") or uuid4().hex[:12]
        token = request_id_ctx.set(req_id)
        try:
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    if int(content_length) > self.max_request_bytes:
                        return JSONResponse(
                            status_code=413,
                            content={"detail": "Request payload exceeds allowed size limit."},
                        )
                except ValueError:
                    return JSONResponse(
                        status_code=400,
                        content={"detail": "Invalid Content-Length header."},
                    )

            if request.url.path.startswith("/api/"):
                client_ip = self._resolve_client_ip(request)
                allowed, retry_after = self.rate_limiter.allow(client_ip)
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Too many requests. Please wait before retrying."},
                        headers={"Retry-After": str(retry_after)},
                    )

            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = (
                "camera=(), geolocation=(self), microphone=(self)"
            )
            response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "img-src 'self' data: blob:; "
                "media-src 'self' data: blob:; "
                "style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; "
                "connect-src 'self'; "
                "frame-ancestors 'none'; "
                "base-uri 'self';"
            )
            return response
        finally:
            request_id_ctx.reset(token)
