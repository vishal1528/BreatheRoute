# Changelog

All notable changes to BreatheRoute are documented in this file.

## Unreleased

### Added
- Security workflows and repo standards: GitHub Dependabot (`.github/dependabot.yml`), CodeQL static analysis (`.github/workflows/codeql.yml`), `bandit` SAST and tracked-file secret checks in CI, `LICENSE` (MIT), `SECURITY.md`, `CONTRIBUTING.md`, `.editorconfig`, `docs/TESTING.md`, and `docs/ACCESSIBILITY.md`.
- Security hardening & tests (`tests/test_security_hardening.py`): `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Referrer-Policy`, opt-in `TRUST_PROXY_HEADERS` rate-limit IP resolution, `validate_trusted_outbound_url` SSRF host allowlist for WAQI/OpenAQ/gTTS, and expanded 6-language prompt-injection checks (including Marathi, Telugu, and Malayalam patterns).
- Automated WCAG 2.2 AA verification (`frontend/src/tests/Accessibility.test.tsx` via `vitest-axe` and `eslint-plugin-jsx-a11y`), focus transfer to active step headings on step transitions, `@media (forced-colors: active)`, and >=44px interactive touch targets in `frontend/src/styles/a11y.css`.

### Changed
- Split `frontend/src/styles.css` into focused ordered stylesheets under `frontend/src/styles/` (`tokens.css`, `base.css`, `layout.css`, `components.css`, `vayu.css`, `a11y.css`) and converted tile lists/drawer scrims to semantic HTML controls.
- Broadened Python `ruff` enforcement (`PIE`, `RET`, `ERA`, `BLE`, `C90 <= 10`), enforced `mypy` strict checks across `backend/app`, narrowed backend `except` handlers to explicit domain/SDK/HTTP error tuples (`LLM_PROVIDER_ERRORS`, `AQI_PROVIDER_ERRORS`), and added defensive non-dict `time` parsing in `aqi_waqi.py`.
- Raised automated CI and test coverage thresholds: backend `pytest --cov-fail-under=95` (with per-service >=90% check in CI after building `frontend/dist`), plus frontend Vitest coverage thresholds (`statements: 90`, `branches: 85`, `functions: 85`, `lines: 90`).

## Prior Releases

- **v0.1.0**: Mobile-first BreatheRoute Clean Air Plan PWA & FastAPI backend featuring India-scoped WAQI/OpenAQ/demo AQI resolution, `neutral` + 6 CPCB AQI-adaptive light/dark themes, 6-language UI/voice/PNG support (`en`, `hi`, `ta`, `te`, `mr`, `ml`), persistent **Vayu** SSE assistant with curated FAISS RAG and Search grounding, EXIF-free Vision Check, deterministic `ImpactCalculator`, and mocked/live GenAI evaluation harness (`evals/run_eval.py`).
