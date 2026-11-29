# Testing Strategy & Quality Gates

BreatheRoute combines deterministic unit tests, property-based tests, WCAG 2.2 AA accessibility audits, static security/dead-code checks, and mocked/live GenAI evaluations. Every pull request runs the full pipeline in [ci.yml](../.github/workflows/ci.yml), building `frontend/dist` before running `pytest` so FastAPI SPA asset serving is verified unskipped.

## Test Suites

### Backend (`tests/`)
- `test_api_phase1.py` & `test_phase2_features.py`: FastAPI endpoints (`/api/v1/aqi`, `/api/v1/plan`, `/api/v1/plan/weekly`, `/api/v1/plan/card`, `/api/v1/chat`, `/api/v1/chat/stream`, `/api/v1/vision/analyze`, `/api/v1/voice/transcribe`, `/api/v1/voice/speak`, `/health`).
- `test_aqi_service.py`: WAQI primary lookup, India PIN/Kerala/Kochi scoping, OpenAQ fallback, 15m TTL cache, and demo winter smog fallback.
- `test_llm_and_advice.py`: Structured plan validation, 6-language fallbacks, grounded tool dispatch, and advice service caching.
- `test_coverage_services_and_llm.py`: Deterministic failure paths (provider timeouts, malformed JSON, empty/oversized/corrupt uploads, `gTTS` fallback, Gemini context cache/retry exhaustion, HTTP 422/503).
- `test_properties.py`: Hypothesis property-based invariants for `classify_aqi_band`, `ImpactCalculator`, and `calculate_recommended_cadr`.
- `test_security_hardening.py`: Security headers (`Content-Security-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Referrer-Policy`), SSRF allowlist (`validate_trusted_outbound_url`), opt-in `TRUST_PROXY_HEADERS` rate limiting, payload size caps (`413`), malformed uploads (`400`), and 6-language prompt-injection screening.
- `test_spa_and_evals.py`: Built SPA serving (`frontend/dist/index.html`) and mocked GenAI evaluation suite.

### Frontend (`frontend/src/tests/`)
- `App.test.tsx`: End-to-end 3-step Clean Air Plan flow across 6 languages, AQI-adaptive theme transitions, `localStorage` offline caching, PIN validation, and persistent Vayu drawer behavior.
- `PolishComponents.test.tsx`: Semicircle AQI gauge, family priority chips, Before/After impact bars, Step indicator, and layered CSS rules.
- `ComponentsAndErrors.test.tsx`: Form validation, share modal (clipboard/print/PNG card), `VisionCheck`, API timeouts/HTTP error mapping, `AtAGlanceCard` bands, `ChatAssistant` stop/clear/error states, and `storage.ts` guards.
- `Accessibility.test.tsx`: Automated `vitest-axe` zero-violation audits and step-heading focus transitions across Step 1, Step 2, Step 3, Weekly Plan, Photo Check, Share Modal, Loading Skeletons, Vayu drawer, and error states (`en`, `hi`, `ta`).
- `themeContrast.test.ts`: Light and dark WCAG contrast ratio assertions (`>= 4.5:1` text, `>= 3:1` UI) across `neutral` and all 6 CPCB AQI bands plus `prefers-reduced-motion`.
- `speech.test.ts` & `i18n.test.ts`: 6-language key parity, brand-name invariance (`BreatheRoute` and `Vayu`), browser `SpeechSynthesis`/`SpeechRecognition`, pipelined backend TTS segments, and `MediaRecorder` STT fallbacks.

## Coverage & Static Gate Thresholds

| Area | Check | Gate / Threshold |
| :--- | :--- | :--- |
| Backend Tests | `pytest --cov=backend/app --cov-fail-under=95 --cov-report=term-missing` | `>= 95%` total, `>= 90%` per module in `backend/app/services/` |
| Frontend Tests | `npm --prefix frontend run test:coverage` | `>= 90%` statements/lines, `>= 85%` branches/functions ([vite.config.ts](../frontend/vite.config.ts)) |
| Backend Lint & Types | `ruff check backend tests evals`, `black --check`, `mypy backend/app` | `C901 <= 10`, strict typing, Google docstrings |
| Dead Code & Security | `bandit -r backend/app -ll`, `vulture backend tests evals --min-confidence 80` | `0` medium/high Bandit issues, `0` dead symbols |
| Frontend Lint & Types | `prettier --check`, `tsc -b && tsc --noEmit`, `eslint . --max-warnings=0` | `0` errors/warnings (includes `jsx-a11y` recommended) |
| GenAI Evals | `python evals/run_eval.py --mock` | Groundedness, semi-detailed bounds, no-AQI honesty, 6-lang checks |
| Dependency Audits | `pip-audit -r requirements.txt`, `npm --prefix frontend audit --omit=dev` | `0` runtime advisories |

## Determinism Practices

- Frontend tests freeze system clocks (`vi.useFakeTimers` / `vi.setSystemTime`), stub browser `fetch` / `speechSynthesis` / `MediaRecorder` / `HTMLCanvasElement.prototype.getContext`, and clear `localStorage` between cases.
- Backend tests run in offline `DEMO_MODE` with monkeypatched HTTP/SDK clients, isolated `TTLCache` / `ObservabilityMetrics` instances, and zero external network calls.
