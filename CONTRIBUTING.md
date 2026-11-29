# Contributing to BreatheRoute

Thank you for helping improve BreatheRoute! Please follow these engineering and quality standards before opening a pull request.

## Local Setup

```bash
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
cd frontend && npm ci && cd ..
```

To configure optional live API keys locally, copy [.env.example](.env.example) to `.env` (never commit `.env`).

## Non-Negotiable Product Guardrails

- Preserve existing REST API contracts (`/api/v1/*`, `/health`), 6-language UI key parity (`frontend/src/i18n/{en,hi,ta,te,mr,ml}.json`), and CPCB AQI-adaptive theme contrast (`>= 4.5:1` text, `>= 3:1` UI).
- Always keep **"BreatheRoute"** and **"Vayu"** unchanged in Latin script across all 6 languages.
- Keep user privacy intact: zero login walls, zero server-side PII persistence, and in-memory EXIF stripping on photo uploads.

## Code Quality Standards

- **Backend (Python >= 3.11)**:
  - Format with `black` (line length 100) and sort/lint with `ruff` (`E, F, I, N, UP, B, S, ASYNC, SIM, RUF, C90, D, PIE, RET, ERA, BLE`, max complexity `10`, Google-style docstrings).
  - Strict typing via `mypy backend/app` (`strict = true`).
  - Narrow exception handling using explicit SDK/HTTP/domain error tuples with structured contextual logging (no bare `except`, no silent `pass`).
  - Keep modules cohesive and under ~400 lines with functions concise (`<= 40` lines where practical).
- **Frontend (TypeScript + React)**:
  - Format with `prettier` and lint with `eslint --max-warnings=0` (`typescript-eslint`, `react-hooks`, `jsx-a11y` recommended).
  - Zero `any`, `@ts-ignore`, or unused locals/parameters (`tsc --noEmit`).
  - Import layered styles in [styles.css](frontend/src/styles.css) rather than rebuilding a CSS monolith.

## Required Checks Before Opening a PR

See [docs/TESTING.md](docs/TESTING.md) and [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md) for full details, or run the full local verification suite:

```bash
cd frontend
npm run format:check
npm run typecheck
npm run lint
npm run test:coverage
npm run build
npm audit --omit=dev
cd ..

ruff check backend tests evals
black --check backend tests evals
mypy backend/app
bandit -r backend/app -ll
vulture backend tests evals --min-confidence 80
pytest --cov=backend/app --cov-fail-under=95 --cov-report=term-missing
python evals/run_eval.py --mock
pip-audit -r requirements.txt
```
