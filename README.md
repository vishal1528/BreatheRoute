# BreatheRoute: plan your family's cleaner-air day.

**BreatheRoute** is a GenAI-powered, privacy-first air-quality assistant that helps families and housing societies (RWAs) navigate severe winter smog (primarily designed around Delhi-NCR, and compatible with any city worldwide). Every screen answers one practical question: **"What should my family do today, and what difference will it make?"**

> *General air-quality guidance only — not medical advice. Consult a doctor promptly for respiratory symptoms.*

---

## Architecture

```mermaid
flowchart LR
    U["Mobile-First PWA<br/>(React + Vite + TypeScript)<br/>localStorage Profile & Offline Plan"] -->|HTTPS / SSE / Multipart| API["FastAPI Backend<br/>Rate Limit · Security Headers · Pydantic v2"]

    API --> AQI["AQIService<br/>1. WAQI Primary<br/>2. OpenAQ Fallback<br/>3. 15m TTL Cache<br/>4. Demo Fallback"]
    U -.->|Fallback before demo| LS["Browser localStorage<br/>Last Successful Reading + Timestamp"]
    API --> ADV["AdviceService & Weekly Planner<br/>Plan Cache (band + profile hash)<br/>Rule-Based Fallback"]
    API --> VIS["VisionService<br/>Pillow EXIF/GPS Strip<br/>Resize <=1024px · In-Memory"]
    API --> VOICE["VoiceService & CardService<br/>Web Speech Fallback · Branded PNG"]

    ADV --> IMP["ImpactCalculator & CADR Sizer<br/>data/emission_factors.json"]
    ADV --> RAG["KnowledgeBaseIndex<br/>FAISS FlatIP (NumPy fallback)<br/>data/kb/*.md"]
    ADV --> LLM["Swappable LLMClient<br/>GeminiLLMClient (google-genai) | MockLLMClient"]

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
5. **Persistent "Vayu" Guide Across Every Screen**: Floating `"Ask Vayu"` trigger opens an accessible slide-over side drawer on desktop (bottom sheet on mobile) with persistent conversation history across steps/tabs/Share modal, step-specific suggested question chips in all 6 languages (`Vayu` & `BreatheRoute` kept in Latin script), minimal profile forwarding on general location questions, honest no-AQI general guidance without inventing numbers, streaming SSE with **Stop**, **Clear chat**, keyboard focus trapping + `Esc` close, curated KB (`FAISS`) + separated Google Search citations, prompt-injection defense, voice I/O, and clinical escalation notices.
6. **Multimodal Vision, 6-Language Voice & Community Sharing**:
   - Upload room/window/kitchen/sky photos (EXIF/GPS stripped, downscaled in memory, never stored).
   - Voice input & read-aloud across **English (`en-IN`), हिन्दी (`hi-IN`), தமிழ் (`ta-IN`), తెలుగు (`te-IN`), मराठी (`mr-IN`), and മലയാളം (`ml-IN`)** (`voiceschanged` + explicit voice selection, backend Gemini TTS fallback via `/api/v1/voice/speak`, and clear localized unavailability notice rather than reading Indic text with a wrong-language voice).
   - Shareable 1-page printable PDF Clean Air Plan, downloadable AQI-themed PNG infographic card rendered with bundled OFL Noto Sans fonts, and copyable WhatsApp text summary in the selected language.
7. **Multilingual, Semi-Detailed & Accessible (WCAG 2.1 AA)**: Supports **English**, **हिन्दी**, **தமிழ்**, **తెలుగు**, **मराठी**, and **മലയാളം** using one fixed **Semi-Detailed** explanation style (short action + reason + verified impact line per item, ~120–150 word chat answers, vulnerable advice first), icon + text + color AQI indicators, and offline last-plan PWA caching.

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
- **Complex Text Shaping**: The Dockerfile installs `libraqm0`, `libfribidi0`, and `libharfbuzz0b` so Pillow uses `ImageFont.Layout.RAQM` for Indic conjunct shaping in Linux/Docker containers (with `BASIC` fallback on hosts without `libraqm`).
- **Voice Notes**: Browsers and OSes frequently omit built-in TTS voices for Tamil, Telugu, Marathi, and Malayalam; when missing, BreatheRoute automatically falls back to `/api/v1/voice/speak` (requiring a live `GEMINI_API_KEY`).

### How to Add Another Language

1. Add the ISO code to `Language` in `backend/app/models/profile.py` and add its localized disclaimer, emergency escalation, prompts, and card strings in `backend/app/core/config.py`, `backend/app/llm/safety.py`, `backend/app/llm/prompts.py`, `backend/app/llm/client.py`, `backend/app/services/voice.py`, and `backend/app/services/card.py`.
2. Add the script's OFL Noto font to `backend/app/data/fonts/` and map it in `card.py` (`_FONT_FILE_BY_LANG`) and `frontend/src/styles.css` (`@font-face`).
3. Create `frontend/src/i18n/<code>.json` matching `en.json` keys and register it in `frontend/src/i18n/index.ts`, `frontend/src/types/api.ts`, and `frontend/src/services/speech.ts`.
4. Add Q&A cases to `evals/golden_qa.json` and run `pytest`, `vitest`, and `python evals/run_eval.py --mock`.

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

---

## Environment Variables

Copy `.env.example` to `.env` to enable live APIs:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DEMO_MODE` | `true` | Set `false` with `GEMINI_API_KEY` to use live Gemini models |
| `GEMINI_API_KEY` | empty | Google AI Studio API key for Gemini (`google-genai`) |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary structured output, tool calling, streaming & vision model |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Multilingual embeddings for curated KB RAG index |
| `GEMINI_IMAGE_MODEL` | `imagen-3.0-generate-002` | Optional card illustration generation (Pillow fallback included) |
| `WAQI_API_KEY` | empty | Primary live AQI provider token |
| `OPENAQ_API_KEY` | empty | Secondary fallback AQI provider key |
| `ENABLE_SEARCH_GROUNDING` | `true` | Enables Google Search grounding for live GRAP/school advisories |
| `ENABLE_CONTEXT_CACHING` | `true` | Enables Gemini explicit context cache for static KB/system prompt |
| `RATE_LIMIT_PER_MINUTE` | `60` | Per-IP sliding-window limit on `/api/*` |
| `CORS_ORIGINS` | localhost origins | Strict CORS origin allowlist |

---

## Testing, Linting, Evals & Audit

```bash
make test           # pytest + >=80% coverage check on backend/app/services
make lint           # ruff + black --check + mypy --strict
make eval           # runs evals/run_eval.py --mock across Q&A and 6-language plan cases
make eval-live      # manual run against live Gemini API
make audit          # pip-audit dependency vulnerability scan
make frontend-test  # Vitest component & storage tests
```

---

## Complexity & Efficiency Notes

- **Startup RAG Index Build**: $O(N \cdot d)$ time and $O(N \cdot d)$ memory once during FastAPI lifespan for $N$ curated KB chunks of dimension $d = 256$.
- **RAG Retrieval**: $O(N \cdot d)$ dense dot product via FAISS `IndexFlatIP` (or NumPy fallback) + $O(|Q|)$ token overlap per query.
- **TTL Caches (AQI 15m, Plans 30m)**: Bounded `OrderedDict` LRU + TTL gives $O(1)$ lookups and bounded memory (`max_entries`).
- **Impact Calculator & Purifier Sizer**: $O(1)$ hash lookup in `emission_factors.json` and constant-time arithmetic.
- **Image Sanitization**: $O(W \cdot H)$ in-memory Pillow resize (max `1024px`) and pixel copy to strip EXIF/GPS before LLM upload.

---

## Known Limitations

- **Live Advisories in Demo Mode**: Without `GEMINI_API_KEY`, Search grounding links point to official CAQM reference portals rather than live scraped school-closure bulletins.
- **Forecast Horizon**: 7-day forecasts project winter diurnal dispersion trends anchored to current station AQI rather than a meteorological WRF-Chem dispersion model.
- **UI, Vayu & LLM Translations**: Initial drafts for UI text, **Vayu** button/suggested question labels, and mock/LLM outputs in Hindi, Tamil, Telugu, Marathi, and Malayalam should be reviewed by native speakers before public release.
- **Browser Voice & Hindi/Regional TTS Variance**: Client-side STT/TTS depends on OS and browser voice packs (`voiceschanged`). Browsers often lack installed voices for Tamil, Telugu, Marathi, and Malayalam (and sometimes Hindi); in those cases, BreatheRoute falls back to `/api/v1/voice/speak` (which requires a live `GEMINI_API_KEY` for cloud audio synthesis) or displays a localized unavailable notice rather than reading Indic text with a wrong-language voice.
- **Offline Multilingual RAG**: When offline/mocked, `HashingEmbedder` relies on curated keyword anchors (`_INDIC_QUERY_ANCHORS` in `rag.py`) to map Indic queries onto the English KB; full semantic cross-lingual retrieval uses `gemini-embedding-001` in live mode.
- **Non-Medical Scope**: Guidance follows CPCB/WHO public health bands and cannot diagnose respiratory illness or adjust prescribed medications.
