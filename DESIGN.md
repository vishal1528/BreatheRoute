# BreatheRoute Design & Technical Trade-offs

## 1. Architectural Trade-offs

| Decision | Choice Made | Alternative Considered | Rationale |
| :--- | :--- | :--- | :--- |
| **LLM Abstraction & Schema Resilience** | `LLMClient` protocol in `app/llm/schemas.py` + split modules (`gemini_client`, `gemini_chat`, `gemini_media`, `gemini_helpers`, `mock_client`, `fallbacks`) + slim Gemini schemas | Passing full `LLMPlanDraft` bounds directly or keeping one monolithic client file | Avoids Gemini FSM state-limit `400` errors on nested metrics, keeps each LLM concern modular and strictly typed (`mypy --strict`, `C901 <= 10`), strips failing cache/Search tools on 4xx quota errors, and always returns localized honest `rule_fallback` notices. |
| **Primary / Fallback AQI** | Cohesive AQI modules (`aqi`, `aqi_waqi`, `aqi_openaq`, `aqi_resolver`, `aqi_constants`) resolving WAQI → OpenAQ → 15m TTL Cache → `localStorage` → Demo | Manual AQI slider or monolithic provider file | Resolves India-scoped queries and Delhi-NCR stations accurately, preserves prior live readings in `localStorage` ahead of demo data, and isolates errors cleanly per selected location. |
| **Frontend Session & Accessibility** | Decoupled hooks (`useCleanAirSession`, `useVayuVoice`, `useDialogFocusTrap`), layered CSS (`frontend/src/styles/*`), ESLint (`typescript-eslint`, `react-hooks`, `jsx-a11y`), `vitest-axe`, and Vitest coverage gates | Stateful god-components or unlinted styles | Keeps React components strictly typed (zero `any` or `@ts-ignore`), enforces WCAG 2.2 AA skip links/step-heading focus transfer/forced-colors/axe zero-violation audits, and verifies all error states cleanly ([ACCESSIBILITY.md](docs/ACCESSIBILITY.md)). |
| **Defense-in-Depth Security** | Opt-in `TRUST_PROXY_HEADERS` rate limiting, `validate_trusted_outbound_url` SSRF allowlist, `Permissions-Policy` + `Cross-Origin-Opener-Policy` + CSP, Bandit/CodeQL/Dependabot, and 6-language prompt-injection checks | Unbounded outbound hosts or implicit proxy trust | Prevents header-spoofed rate-limit bypass and outbound SSRF without breaking inline SVG AQI gauges or `gTTS` audio playback ([SECURITY.md](SECURITY.md)). |
| **AQI-Adaptive Theme** | `data-aqi-band` CSS tokens (`neutral` grey-blue + 6 CPCB bands, light + dark, reduced-motion aware) | Static single palette or green default on errors | Keeps a calm neutral grey-blue palette whenever no valid reading exists for the selected location, transitions smoothly to CPCB band tokens only when verified, updates `theme-color`, PNG cards, and printouts, and enforces WCAG 2.1 AA contrast via Vitest. |
| **Persistent "Vayu" Drawer & City Scoping** | Lifted conversation state in `App` cleared on city switch + accessible desktop drawer / mobile sheet + server location-scoped RAG/prompts | Separate chat tab or sharing history across cities | Makes **Vayu** reachable from every step/tab/modal without duplicating chat logic, clears old Delhi history when switching to another city, and filters `grap_stages_delhi` chunks outside Delhi-NCR. |
| **Vector Index** | FAISS `IndexFlatIP` + pure-NumPy cosine fallback + `HashingEmbedder` fallback | External hosted vector DB (Pinecone/Qdrant) | Zero external infra, sub-millisecond retrieval for ~32 curated chunks, built once at startup, works in offline tests and Python 3.11–3.14. |
| **Profile & Offline Storage** | Browser `localStorage` + Service Worker (`sw.js`) | Server PostgreSQL + user accounts | Privacy by design: zero PII stored server-side, under-60-second onboarding with no login wall, and last plan remains viewable offline. |
| **Image Privacy** | In-memory Pillow pixel re-encoding (`Image.frombytes`) | Storing uploads in temp files | Guarantees EXIF/GPS tags and embedded metadata are wiped before sending bytes to Gemini, and nothing touches disk. |

---

## 2. Impact Calculator Assumptions & Sources

All numeric exposure and emissions figures come from `backend/app/data/emission_factors.json`. The LLM is explicitly instructed to invoke `calculate_impact` / `find_purifier_size` tools and explain returned values without inventing numbers.

| Action ID | Exposure Drop | Weekly CO₂ / PM₂.₅ Saved | Core Assumption & Source |
| :--- | :--- | :--- | :--- |
| `avoid_peak_outdoor_morning` | 28% | — | Avoids 45–60 min 06:00–09:00 inversion peak (~35–45% above afternoon baseline). *Source: CPCB CAAQMS winter diurnal profile; WHO 2021 AQG.* |
| `indoor_ventilation_timing` | 22% | — | Afternoon cross-ventilation (13:00–16:00) + night gap sealing lowers I/O ratio ~0.75 → 0.55. *Source: US EPA IAQ; IIT Delhi.* |
| `wet_mopping_no_incense` | 18% | 0.1 kg CO₂ / 2.4 g PM₂.₅ | Replaces dry sweeping and stops 1 incense stick/coil per day indoors. *Source: TERI & IIT Kanpur; WHO Indoor AQG.* |
| `n95_ffp2_outdoor` | 75% | — | ≥94% filter efficiency derated for real-world community facial fit. *Source: NIOSH N95 / BIS IS 9473 FFP2.* |
| `diy_corsi_rosenthal_filter` | 52% | — | Box fan + MERV-13 pleated filter delivering ~3–4 ACH in closed 150–180 sq ft room. *Source: US EPA DIY Air Cleaner studies.* |
| `hepa_purifier_sized` | 68% | — | True HEPA H13 sized at 4.8 ACH (`CADR ≈ 1.22 × sqft` m³/hr for 9 ft ceiling). *Source: US EPA; AHAM AC-1.* |
| `indoor_plants_minor` | 2% | 0.05 kg CO₂ / 0.1 g PM₂.₅ | Chamber-to-room scaling confirms <3% PM₂.₅ clearance; marked strictly as minor aid. *Source: Cummings & Waring (2020), JESEE.* |
| `metro_or_carpool_commute` | 15–48% | 2.0–12.6 kg CO₂ / up to 1.4 g PM₂.₅ | 20 km/day × 5 days shift from solo petrol car/two-wheeler to electric Metro/carpool. *Source: CEA India Grid Baseline; ARAI/CPCB.* |
| `switch_biomass_to_induction` | 10–65% | 0.5–8.4 kg CO₂ / up to 18.5 g PM₂.₅ | Replaces 1.5 hr/day biomass or high-flame LPG cooking with induction + exhaust. *Source: WHO Household Energy Guidelines; CEEW.* |
| `stop_waste_leaf_burning` | 15% | 7.5 kg CO₂ / 42.0 g PM₂.₅ | Prevents ~5 kg/week open leaf/mixed waste burning (~8.5 g PM₂.₅/kg). *Source: UNEP/CCAC Open Burning Inventory; CPCB.* |
| `rwa_dust_control_carpool` | 12% | 18.0 kg CO₂ / 6.5 g PM₂.₅ | 3-household shared carpool (~150 km/wk avoided) + wet lane sweeping. *Source: CAQM GRAP; CPCB Road Dust Studies.* |

---

## 3. GenAI Capability Mapping

| Capability | Where Used | Why Chosen |
| :--- | :--- | :--- |
| **Structured Output** | `GeminiLLMClient.generate_structured_plan` (`_GeminiPlanDraftSchema` → `LLMPlanDraft` Pydantic validation, `max_output_tokens=2400`) | Prevents Gemini FSM `400 INVALID_ARGUMENT` state limits and avoids multi-byte Indic UTF-8 truncation while validating strict Pydantic bounds locally. |
| **Function Calling** | `ToolDispatcher` (`get_live_aqi`, `get_forecast`, `calculate_impact`, `find_purifier_size`, `get_knowledge`) | Ensures live data and exact calculator numbers ground assistant answers. |
| **RAG** | `KnowledgeBaseIndex` (`GeminiEmbedder` + FAISS `IndexFlatIP` / NumPy fallback, location-scoped GRAP filter) | Retrieves CPCB, WHO, mask, and purifier guidance with explicit `curated_kb` citations and excludes Delhi GRAP chunks outside Delhi-NCR. |
| **Search Grounding** | `types.Tool(google_search=types.GoogleSearch())` in `chat` (with auto-fallback without Search on 4xx quota limits) | Surfaces timely GRAP/national advisories visually separated from static KB citations without crashing chat on free-tier keys. |
| **Multimodal Vision** | `VisionService.analyze_photo` + `GeminiLLMClient.analyze_image` (`_GeminiVisionSchema`) | Identifies window drafts, purifier placement issues, or cooking smoke safely in memory. |
| **Multilingual Generation** | Direct generation per language (`en`, `hi`, `ta`, `te`, `mr`, `ml`) + honest 6-language fallback | Preserves everyday family phrasing directly in the target script even when KB snippets are English, keeps `BreatheRoute`/`Vayu` in Latin, and never dumps English KB text on fallback. |
| **Voice (STT/TTS)** | `VoiceService` (`max_length=5000`, Gemini TTS → `gTTS` `audio/mpeg` fallback when live) + `Web Speech API` (`en-IN`..`ml-IN`) | Speaks full Daily Plans in all 6 languages (`audio/mpeg` via `gTTS` when browser lacks Indic OS voices) with deterministic offline test behavior. |
| **PNG Card Shaping** | Bundled OFL Noto Sans fonts + Pillow (`RAQM` / `BASIC` layout + `cmap` segment fallback) | Guarantees zero missing-glyph tofu boxes across Latin, Devanagari, Tamil, Telugu, and Malayalam scripts even in minimal Linux containers. |
| **Streaming Chat & SW** | `POST /api/v1/chat/stream` (SSE) + `AbortController` + resilient `sw.js` (`/` precache, zero `/api/` caching) | Streams fast responses on mobile networks without `/index.html` 404 precache errors or stale `/api/` responses. |
| **Single Style (Semi-Detailed)** | Fixed semi-detailed style across all 6 languages, endpoints, read-aloud, share text, and fallbacks (replaces removed `detail_level`/`tone` toggle) | Gives families consistent 2–3 sentence guidance (action + reason + calculator impact, vulnerable groups first, <=150w chat), removes UI clutter, shrinks prompt surface, and improves plan cache hit rates (`aqi_band + profile_fingerprint`). Old client `tone`/`detail_level` keys are silently ignored by Pydantic `ConfigDict(extra="ignore")` and stripped on `localStorage` load. |
| **Image Generation** | `CardService` (`imagen-3.0-generate-002` + Pillow 960×540 fallback) | Produces original shareable Clean Air Plan infographics for WhatsApp & RWA groups. |
| **Context Caching** | `GeminiLLMClient._get_or_create_context_cache` | Caches the static system prompt + full KB context to cut latency and input token cost. |
| **Safety & Guardrails** | Gemini `SafetySetting`, `moderate_user_input`, `<user_input>` delimiters, medical escalation | Blocks prompt injection and harmful queries while routing breathing emergencies to doctors. |
| **Agentic Planning** | `AdviceService.generate_weekly_plan` | Decomposes "plan my family's week" into forecast, KB, impact, and daily schedule merge steps. |
| **Evaluation** | `evals/run_eval.py` + `evals/golden_qa.json` (20 Q&A + 6-language plan + Vayu no-AQI check) | Automated CI check (`--mock`) and live quality benchmark (`--live`) for groundedness, semi-detailed brevity, & safety. |
| **Observability** | `ObservabilityMetrics` + `JsonFormatter` + `GET /health` | Tracks token usage, latency, and cache hit rate per request without logging user content or PII. |

---

## 4. What We Would Build Next

1. **Hyper-local Sensor Fusion**: Blend official CPCB/WAQI stations with verified community low-cost sensor networks and wind-direction dispersion vectors.
2. **Real-Time GRAP Push Alerts**: Opt-in Web Push notifications when CAQM upgrades Delhi-NCR from Stage II to Stage III/IV.
3. **Interactive Society RWA Dashboard**: Anonymous neighborhood pledge counter (households carpooling, zero leaf burning) aggregated without storing personal identities.
4. **Expanded Indic Languages**: Add Punjabi, Bengali, Kannada, and Gujarati UI translations + neural Indic TTS voices for low-bandwidth devices.
