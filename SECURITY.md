# Security Policy

## Supported Versions

Security fixes are applied to the active `main` branch and included in container builds deployed from it.

## Reporting a Vulnerability

Please **do not** disclose security vulnerabilities, API key exposure, or bypass techniques in public GitHub issues.

1. Use GitHub's private **Security Advisories** ("Report a vulnerability") on the repository, or contact the repository maintainer directly.
2. Include steps to reproduce, affected endpoints or modules, and impact assessment.
3. Never include real API credentials (`GEMINI_API_KEY`, `WAQI_API_KEY`, `OPENAQ_API_KEY`) in reports or logs.

## Security Architecture & Controls

BreatheRoute enforces defense-in-depth across backend API, GenAI inputs, outbound requests, and browser storage:

- **HTTP Security Headers & CSP (`backend/app/core/security.py`, `backend/app/main.py`)**:
  - `Content-Security-Policy` restricting scripts/connections to `'self'` while allowing inline styles, `data:`/`blob:` images, and `data:`/`blob:` audio playback for offline/cloud TTS.
  - `Permissions-Policy: camera=(), geolocation=(self), microphone=(self)`
  - `Cross-Origin-Opener-Policy: same-origin`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`
  - Strict CORS origin allowlist (`CORS_ORIGINS`, `allow_credentials=False`, methods restricted to `GET`, `POST`, `OPTIONS`).
- **Opt-In Proxy Trust & Rate Limiting (`backend/app/core/config.py`, `backend/app/core/security.py`)**:
  - Per-IP sliding-window rate limiter on `/api/*` (`RATE_LIMIT_PER_MINUTE`).
  - `X-Forwarded-For` header inspection is gated behind `TRUST_PROXY_HEADERS` (default `false`) to prevent trivial rate-limit spoofing on unproxied hosts.
  - Hard request payload cap (`MAX_REQUEST_BYTES`) returning HTTP `413` early when exceeded.
- **SSRF Host Allowlist (`backend/app/core/security.py`)**:
  - `validate_trusted_outbound_url` restricts outbound HTTP fetches in AQI and fallback TTS services (`aqi_waqi.py`, `aqi_openaq.py`, `voice.py`) to `https` calls against fixed trusted hostnames (`api.waqi.info`, `api.openaq.org`, `translate.google.com`).
- **Privacy & In-Memory Media Handling (`backend/app/services/vision.py`)**:
  - Household profiles and plans stay in browser `localStorage`; GPS coordinates are rounded to coarse grid precision before AQI requests.
  - Uploaded photos are decoded, resized (max `1024px`), and re-encoded from raw pixels (`Image.frombytes`) strictly in memory, stripping EXIF/GPS metadata without disk persistence.
- **GenAI Safety & Injection Defense (`backend/app/core/security.py`, `backend/app/llm/safety.py`)**:
  - Six-language prompt-injection pattern screening (`en`, `hi`, `ta`, `te`, `mr`, `ml`) plus `<user_input>` prompt delimitation and Gemini safety settings.
- **Automated Static & Dependency Verification**:
  - CI runs `bandit -r backend/app -ll`, a tracked-file secret scan, `pip-audit -r requirements.txt`, and `npm audit --omit=dev`.
  - GitHub Actions runs CodeQL (`python`, `javascript-typescript`) and Dependabot monitors `pip`, `npm`, and `github-actions` updates weekly.
