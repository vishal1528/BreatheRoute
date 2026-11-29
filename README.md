# BreatheRoute: plan your family's cleaner-air day.

[![CI](https://github.com/vishal1528/BreatheRoute/actions/workflows/ci.yml/badge.svg)](https://github.com/vishal1528/BreatheRoute/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![TypeScript 5.6](https://img.shields.io/badge/typescript-5.6-3178C6?logo=typescript&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**BreatheRoute** is a GenAI-powered, privacy-first air-quality assistant that helps families and housing societies (RWAs) navigate air pollution (with rich Delhi-NCR GRAP support when in NCR, and clean location-scoped guidance for any city worldwide). Every screen answers one practical question: **"What should my family do today, and what difference will it make?"**

- **Live Deployment (Render Free Tier)**: https://breatheroute.onrender.com/
- **Architecture & Trade-offs**: [DESIGN.md](DESIGN.md)
- **Testing & Quality Gates**: [docs/TESTING.md](docs/TESTING.md)
- **Accessibility (WCAG 2.2 AA)**: [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md)
- **Security & Contributing**: [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md)

> *General air-quality guidance only — not medical advice. Consult a doctor promptly for respiratory symptoms.*

---

## Architecture

```mermaid
flowchart LR
    U["Mobile-First PWA<br/>(React + Vite + TypeScript)<br/>localStorage Profile · SW Shell Cache"] -->|HTTPS / SSE / Multipart| API["FastAPI Backend<br/>Rate Limit · Security Headers · CORS · Pydantic v2"]

    API --> AQI["AQIService<br/>1. WAQI Primary (incl. Delhi-NCR → delhi)<br/>2. OpenAQ Fallback<br/>3. 15m TTL Cache · 4. Demo Fallback"]
    U -.->|Saved live reading + timestamp| LS["Browser localStorage<br/>Profile · Location · Offline Plan"]
    API --> ADV["AdviceService & Weekly Planner<br/>Location-Scoped RAG + Plan Cache<br/>6-Lang Honest Fallback"]
    API --> VIS["VisionService<br/>Pillow EXIF/GPS Strip<br/>Resize <=1024px · In-Memory"]
    API --> VOICE["VoiceService & CardService<br/>Gemini TTS / gTTS MP3 Fallback<br/>Branded Noto PNG"]

    ADV --> IMP["ImpactCalculator & CADR Sizer<br/>backend/app/data/emission_factors.json"]
    ADV --> RAG["KnowledgeBaseIndex<br/>FAISS FlatIP (NumPy fallback)<br/>Location-Scoped KB"]
    ADV --> LLM["Swappable LLMClient<br/>GeminiLLMClient (Slim JSON + Retry) | MockLLMClient"]

    LLM -->|Structured JSON, Tools, Context Cache, Search Grounding| GEM["Google Gemini API"]
    AQI -->|Coarse 2-decimal grid coords| EXT["WAQI / OpenAQ APIs"]
```

---

## Key Features

1. **Location-Aware AQI Hierarchy**: City, Delhi-NCR area, Indian PIN code, or opt-in coarse GPS (rounded to 2 decimals ~ 1.1 km before external calls). Fetches live AQI/PM2.5/PM10 via **WAQI** → **OpenAQ fallback** → **15-minute TTL cache** → **last successful reading in `localStorage` (with timestamp)** → **seeded demo winter smog data**, with a clear `"Showing estimated/last known data from <time>"` label, **Retry** action, and friendly error state if unavailable.
2. **AQI-Adaptive & Neutral WCAG 2.1 AA Theme**: Soft tinted light & dark themes driven by `data-aqi-band` CSS custom properties (`neutral` calm grey-blue when no valid reading is active, `Good` green, `Satisfactory` teal, `Moderate` amber, `Poor` orange, `Very Poor` red, `Severe` deep maroon/purple), smooth 350ms transitions (disabled under `prefers-reduced-motion`), dynamic PWA `theme-color` updates, and matching colors on shareable PNG and print cards. Disabled Continue safeguard prevents advancing silently after failed lookups and offers an explicit `"Use <City> instead"` option when another city was previously checked.
3. **60-Second Anonymous Onboarding**: Household members (`kids`, `elderly`, `asthma_sensitive`, `pets`), commute mode, home type, cooking fuel (`LPG`/`induction`/`biomass`), budget (`low`/`medium`/`high`), and room area — saved **only in `localStorage`** (zero accounts, zero server PII).
4. **Personalized Daily & Weekly Plans + Verified Impact**:
   - Morning / Afternoon / Evening routine tailored to CPCB AQI band and vulnerable members.
   - Indoor air hacks ranked by cost (**Free** → **Low Cost** → **Higher Cost** + exact HEPA CADR sizing).
   - Sustainable household & community/RWA alternatives.
   - Deterministic **IMPACT** line on every action computed by `ImpactCalculator` from `backend/app/data/emission_factors.json` — the LLM explains returned metrics and never invents numbers.
5. **Persistent "Vayu" Guide Across Every Screen**: Floating `"Ask Vayu"` trigger opens an accessible slide-over side drawer on desktop (bottom sheet on mobile) with persistent conversation history across steps/tabs/Share modal (automatically cleared when switching cities to prevent cross-city bleed), step-specific suggested question chips in all 6 languages (`Vayu` & `BreatheRoute` kept in Latin script), minimal profile forwarding on general location questions, strict location scoping (no Delhi/GRAP mentions outside Delhi-NCR), honest no-AQI general guidance without inventing numbers, streaming SSE with **Stop**, **Clear chat**, keyboard focus trapping + `Esc` close, curated KB (`FAISS`) + separated external advisories, prompt-injection defense, voice I/O, and clinical escalation notices.
6. **Multimodal Vision, 6-Language Voice & Community Sharing**:
   - Upload room/window/kitchen/sky photos (EXIF/GPS stripped, downscaled in memory, never stored).
   - Voice input & read-aloud across **English (`en-IN`), हिन्दी (`hi-IN`), தமிழ் (`ta-IN`), తెలుగు (`te-IN`), मराठी (`mr-IN`), and മലയാളം (`ml-IN`)** (`voiceschanged` + explicit voice selection, `/api/v1/voice/speak` supporting full Daily Plans up to 5,000 chars with Gemini TTS + `gTTS` MP3 fallback when live, and localized unavailability notice offline).
   - Shareable 1-page printable PDF Clean Air Plan, downloadable AQI-themed PNG infographic card rendered with bundled OFL Noto Sans fonts, and copyable WhatsApp text summary in the selected language.
7. **Multilingual, Semi-Detailed & Accessible (WCAG 2.1 AA)**: Supports **English**, **हिन्दी**, **தமிழ்**, **తెలుగు**, **मराठी**, and **മലയാളം** using one fixed **Semi-Detailed** explanation style (short action + reason + verified impact line per item, ~120–150 word chat answers, vulnerable advice first), honest `rule_fallback` notices across all 6 languages if live AI is unavailable, icon + text + color AQI indicators, and resilient Service Worker shell caching (`/` + `/manifest.webmanifest`, never caching `/api/*`).

---

## Supported Languages, Fonts & Voice Requirements

| Code | Native Name | Speech Locale | Bundled Backend/Web Font (OFL) |
| :--- | :--- | :--- | :--- |
| `en` | English | `en-IN` | `NotoSans-Regular.ttf` |
| `hi` | हिन्दी | `hi-IN` | `NotoSansDevanagari-Regular.ttf` |
| `ta` | தமிழ் | `ta-IN` | `NotoSansTamil-Regular.ttf` |
| `te` | తెలుగు | `te-IN` | `NotoSansTelugu-Regular.ttf` |
| `mr` | मराठी | `mr-IN` | `NotoSansDevanagari-Regular.ttf` |
| `ml` | മലയാളം | `ml-IN` | `NotoSansMalayalam-Regular.ttf` |

- **Font License**: All bundled Noto Sans fonts in `backend/app/data/fonts/` are licensed under the **SIL Open Font License 1.1** ([OFL.txt](backend/app/data/fonts/OFL.txt)).
- **Complex Text Shaping**: The [Dockerfile](Dockerfile) installs `libraqm0`, `libfribidi0`, and `libharfbuzz0b` so Pillow uses `ImageFont.Layout.RAQM` for Indic conjunct shaping in Linux/Docker containers (with `BASIC` fallback on hosts without `libraqm`).
- **Voice Notes**: Desktop browsers frequently lack built-in OS voices for Tamil, Telugu, Marathi, and Malayalam; when missing, BreatheRoute automatically calls `/api/v1/voice/speak` (`max_length=5000`), trying Gemini TTS and falling back cleanly to `gTTS` (`audio/mpeg`) when online (`DEMO_MODE=false`).

### How to Add Another Language

1. Add the ISO code to `Language` in `backend/app/models/profile.py` and add its localized disclaimer, emergency escalation, prompts, and card strings in `backend/app/core/config.py`, `backend/app/llm/safety.py`, `backend/app/llm/prompts.py`, `backend/app/llm/fallback_texts.py`, `backend/app/data/localized_plan_text.json`, `backend/app/services/voice.py`, and `backend/app/services/card.py`.
2. Add the script's OFL Noto font to `backend/app/data/fonts/` and map it in `backend/app/services/card_fonts.py` (`FONT_FILE_BY_LANG`) and `frontend/src/styles/base.css` (`@font-face`).
3. Create `frontend/src/i18n/<code>.json` matching `en.json` keys and register it in `frontend/src/i18n/index.ts`, `frontend/src/types/api.ts`, and `frontend/src/services/speechRecognition.ts`.
4. Add Q&A cases to [golden_qa.json](evals/golden_qa.json) and run `pytest`, `vitest`, and `python evals/run_eval.py --mock`.

---

## Module Structure

- **Backend (`backend/app/`)**:
  - `api/`: Thin route handlers (`aqi.py`, `chat.py`, `health.py`, `plan.py`, `vision.py`, `voice.py`) and dependency wiring (`deps.py`).
  - `core/`: Settings (`config.py`), structured JSON logs & metrics (`logging.py`), security headers / rate limiter / moderation (`security.py`), and bounded LRU+TTL cache (`cache.py`).
  - `llm/`: Facade (`client.py`), protocol & slim Gemini schemas (`schemas.py`), prompts/safety/tools (`prompts.py`, `safety.py`, `tools.py`), deterministic mock & localized fallbacks (`mock_client.py`, `fallback_texts.py`, `fallbacks.py`), and focused Gemini adapters (`gemini_client.py`, `gemini_helpers.py`, `gemini_chat.py`, `gemini_media.py`).
  - `services/`: Cohesive AQI lookup modules (`aqi.py`, `aqi_constants.py`, `aqi_providers.py`, `aqi_waqi.py`, `aqi_openaq.py`, `aqi_resolver.py`), advice & builders (`advice.py`, `advice_builders.py`), card rendering & font shaping (`card.py`, `card_fonts.py`), deterministic impact calculator (`impact.py`), location-scoped RAG (`rag.py`), vision privacy scrubber (`vision.py`), and voice synthesis/STT (`voice.py`).
- **Frontend (`frontend/src/`)**:
  - `hooks/`: `useCleanAirSession.ts`, `useVayuVoice.ts`, `useDialogFocusTrap.ts`, and `chatPromptHelpers.ts`.
  - `components/`: `AQIBanner.tsx`, `AtAGlanceCard.tsx`, `DailyPlanView.tsx`, `FamilyTipsCard.tsx`, `ImpactExposureChip.tsx`, `ChatAssistant.tsx`, `ChatMessageList.tsx`, `LocationPicker.tsx`, `OnboardingForm.tsx`, `SharePlanModal.tsx`, `SkeletonCards.tsx`, `VisionCheck.tsx`, and `WeeklyPlanView.tsx`.
  - `services/`: `api.ts`, `storage.ts`, and modular speech utilities (`speech.ts` facade over `speechPlayback.ts`, `speechRecognition.ts`, `speechUtils.ts`).
  - `styles/`: `styles.css` entry importing ordered CSS layers (`tokens.css`, `base.css`, `layout.css`, `components.css`, `vayu.css`, `a11y.css`).
  - `tests/`: `App.test.tsx`, `PolishComponents.test.tsx`, `ComponentsAndErrors.test.tsx`, `Accessibility.test.tsx` (`vitest-axe`), `themeContrast.test.ts`, `speech.test.ts`, and `i18n.test.ts`.
- **Backend Tests & Docs**:
  - `tests/`: Pytest unit/API suites (`test_*.py`), Hypothesis property tests (`test_properties.py`), security hardening tests (`test_security_hardening.py`), and SPA integration tests (`test_spa_and_evals.py`).
  - `docs/`: [TESTING.md](docs/TESTING.md) and [ACCESSIBILITY.md](docs/ACCESSIBILITY.md).

---

## Quickstart (One-Command Local Run in Demo Mode)

BreatheRoute runs out of the box **with zero API keys** in seeded Demo Mode.

### 1. Install Dependencies & Build Frontend
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

cd frontend && npm ci && npm run build && cd ..
```

### 2. Run Locally (Single Command)
```bash
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
# or: make run
```
Open `http://127.0.0.1:8000`.

### 3. Docker Run
```bash
docker build -t breatheroute .
docker run --rm -p 8000:8000 --env-file .env.example breatheroute
```
(`Dockerfile` binds dynamically to `${PORT:-8000}` for Render and container PaaS hosting.)

---

## Environment Variables

Copy [.env.example](.env.example) to `.env` to enable live APIs:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Environment label exposed on `/health` (`development` / `test` / `production`) |
| `DEMO_MODE` | `true` | Set `false` with `GEMINI_API_KEY` to use live Gemini models & `gTTS` fallback |
| `LOG_LEVEL` | `INFO` | Application JSON logging verbosity |
| `GEMINI_API_KEY` | empty | Google Gemini API key (`google-genai`; kept secret in `.env`, never committed) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite-preview` | Primary chat, structured plan, tool calling & vision model (with runtime fallback chain) |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Multilingual embeddings for curated KB RAG index |
| `GEMINI_IMAGE_MODEL` | `imagen-3.0-generate-002` | Optional card illustration generation (Noto PNG fallback included) |
| `GEMINI_JUDGE_MODEL` | `gemini-3.1-flash-lite-preview` | Live `--live` evaluation judge model |
| `WAQI_API_KEY` | empty | Primary live AQI provider token |
| `OPENAQ_API_KEY` | empty | Secondary fallback AQI provider key |
| `ENABLE_SEARCH_GROUNDING` | `true` | Enables Google Search grounding; auto-retried without search if key quota/tier rejects it |
| `ENABLE_CONTEXT_CACHING` | `true` | Enables explicit Gemini context cache; auto-skipped with cooldown if key tier quota is 0 |
| `RATE_LIMIT_PER_MINUTE` | `60` | Per-IP sliding-window limit on `/api/*` |
| `TRUST_PROXY_HEADERS` | `false` | Opt-in flag to trust `X-Forwarded-For` proxy client IPs in rate limiting |
| `CORS_ORIGINS` | localhost + Render URL | Strict CORS origin allowlist (`http://localhost:*`, `http://127.0.0.1:*`, `https://breatheroute.onrender.com`) |
| `AQI_CACHE_TTL_SECONDS` | `900` | In-memory AQI TTL cache duration |
| `PLAN_CACHE_TTL_SECONDS` | `1800` | In-memory Daily Plan TTL cache duration |

---

## Testing, Linting, Evals & Audit

See [docs/TESTING.md](docs/TESTING.md) and [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md) for detailed test matrices and WCAG 2.2 AA audit coverage.

```bash
cd frontend && npm ci && npm run build && cd ..           # Build frontend SPA before pytest so SPA route tests run
make test                                              # pytest + Hypothesis + security tests (>=95% total, >=90% per service)
make lint                                              # ruff (incl. C901, PIE, RET, ERA, BLE) + black --check + mypy --strict
make security                                          # bandit -r backend/app -ll
make deadcode                                          # vulture backend tests evals --min-confidence 80
make eval                                              # evals/run_eval.py --mock (Q&A + 6-lang plans + Vayu no-AQI)
make eval-live                                         # manual evaluation against live Gemini API
make audit                                             # pip-audit -r requirements.txt
cd frontend && npm run format:check && npm run typecheck && npm run lint   # Prettier + TypeScript + ESLint/jsx-a11y (--max-warnings=0)
cd frontend && npm run test:coverage                   # Vitest + axe coverage (>=90% stmts/lines, >=85% branches/funcs)
cd frontend && npm run build && npm audit --omit=dev   # Production bundle + runtime dependency audit
```

---

## Complexity & Efficiency Notes

- **Startup RAG Index Build**: $O(N \cdot d)$ time and $O(N \cdot d)$ memory once during FastAPI lifespan for $N$ curated KB chunks of dimension $d = 256$.
- **RAG Retrieval**: $O(N \cdot d)$ dense dot product via FAISS `IndexFlatIP` (or NumPy fallback) + $O(|Q|)$ token overlap per query, with Delhi GRAP chunk filtering for non-NCR cities.
- **TTL Caches (AQI 15m, Plans 30m)**: Bounded `OrderedDict` LRU + TTL gives $O(1)$ lookups and bounded memory (`max_entries`).
- **Impact Calculator & Purifier Sizer**: $O(1)$ hash lookup in [emission_factors.json](backend/app/data/emission_factors.json) and constant-time arithmetic.
- **Image Sanitization**: $O(W \cdot H)$ in-memory Pillow resize (max `1024px`) and pixel copy to strip EXIF/GPS before LLM upload.

---

## Known Limitations

- **Forecast Horizon (Modeled Outlook)**: 7-day forecasts apply winter diurnal dispersion offsets anchored to the station's current AQI rather than a meteorological WRF-Chem dispersion model.
- **Multilingual Translations**: Initial drafts for UI labels, Vayu quick suggestions, and 6-language fallback templates in Hindi, Tamil, Telugu, Marathi, and Malayalam should be reviewed by native speakers before broad public launch.
- **Browser Voice & Cloud TTS Fallback**: Client-side SpeechRecognition and `speechSynthesis` depend on OS/browser packs (Chrome on Windows often omits `ta-IN`/`te-IN`/`mr-IN`/`ml-IN` voices). When missing, `/api/v1/voice/speak` uses Gemini TTS and falls back to `gTTS` MP3 (`DEMO_MODE=false`); when `DEMO_MODE=true` (offline/tests), a localized unavailability notice is shown.
- **Live AI & Search Grounding Dependency**: Live Gemini plan generation, RAG embeddings, and Google Search grounding depend on valid API keys, tier permissions, and active quota (e.g., free-tier keys have limit `0` on explicit context caching and Search grounding). If Gemini returns `429`/`503`/timeout, BreatheRoute gracefully strips optional features or retries candidate models, and if all fail, displays an honest localized notice alongside verified `rule_fallback` guidance.
- **Frontend Audit Scope**: Runtime dependencies (`npm audit --omit=dev`) report 0 vulnerabilities; any remaining advisories reported by full `npm audit` belong solely to dev/test tooling (`vitest`/`vite`/`esbuild`/`tinypool`) not shipped in `frontend/dist`.
- **Non-Medical Scope**: Guidance follows CPCB/WHO public health bands and cannot diagnose respiratory illness or adjust prescribed medications.
