import { readFileSync } from "node:fs";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AQIBanner, formatAqiBandLabel } from "../components/AQIBanner";
import { getTranslations } from "../i18n";
import { loadProfile, saveLastSuccessfulAQI, saveLocation, saveProfile } from "../services/storage";
import type { AQIData, Language } from "../types/api";

const MOCK_AQI: AQIData = {
  location_name: "Delhi-NCR (Central Delhi)",
  aqi: 348,
  band: "very_poor",
  band_label_en: "Very Poor",
  band_label_hi: "बहुत खराब (Very Poor)",
  band_labels: {
    en: "Very Poor",
    hi: "बहुत खराब (Very Poor)",
    ta: "மிக மோசமானது (Very Poor)",
    te: "చాలా చెడ్డది (Very Poor)",
    mr: "अतिशय खराब (Very Poor)",
    ml: "വളരെ മോശം (Very Poor)",
  },
  pm25: 182,
  pm10: 310,
  dominant_pollutant: "PM2.5",
  source: "demo",
  observed_at: "2026-11-28T10:00:00Z",
  is_fallback: true,
  advisory_summary: "Keep kids indoors.",
  grid_lat: 28.61,
  grid_lon: 77.21,
};

const MOCK_PLAN = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  aqi_data: MOCK_AQI,
  headline: "Move morning walks indoors today.",
  vulnerable_alert: "Keep kids indoors 06:00-09:30.",
  routine: [
    {
      slot: "morning",
      time_window: "06:00 - 10:00",
      title: "Stay indoors",
      guidance: "Avoid outdoor play.",
      action_id: "avoid_peak_outdoor_morning",
      priority_for_vulnerable: true,
      impact: {
        action_id: "avoid_peak_outdoor_morning",
        exposure_reduction_pct: 28,
        co2_saved_kg_per_week: 0,
        pm25_saved_grams_per_week: 0,
        assumption: "Winter morning inversion peak.",
        source_reference: "CPCB",
        summary_line: "~28% personal PM2.5 exposure reduction",
      },
    },
  ],
  indoor_hacks: [
    {
      title: "Wet mopping",
      cost_tier: "free",
      estimated_cost_inr: "Rs 0",
      steps: "Mop damply.",
      action_id: "wet_mopping_no_incense",
      note: null,
      impact: null,
    },
  ],
  alternatives: [
    {
      category: "Commute",
      title: "Take Metro",
      description: "Skip solo car.",
      community_level: false,
      action_id: "metro_or_carpool_commute",
      impact: null,
    },
  ],
  purifier_sizing: {
    room_area_sqft: 180,
    recommended_cadr_m3_per_hr: 225,
    min_ach: 4.8,
    guidance: "Pick >= 225 m3/hr CADR.",
  },
  total_estimated_exposure_reduction_pct: 72.5,
  total_co2_saved_kg_per_week: 12.6,
  citations: ["CPCB (cpcb#1)"],
  search_advisories: [],
  whatsapp_summary: "BreatheRoute Clean Air Plan",
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "demo",
  cache_hit: false,
};

describe("BreatheRoute PWA", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-aqi-band");
    vi.restoreAllMocks();
  });

  it("renders 6 native languages, applies AQI theme, and completes 3-step plan flow", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/v1/plan")) {
          return Promise.resolve({ ok: true, json: async () => MOCK_PLAN });
        }
        return Promise.resolve({ ok: true, json: async () => MOCK_AQI });
      })
    );

    render(<App />);
    expect(
      screen.getByText("BreatheRoute: plan your family's cleaner-air day.")
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/AQI 348/)).toBeInTheDocument());

    // Manual AQI slider must not exist
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();

    // Adaptive band theme applied on root + meta theme-color updated
    await waitFor(() =>
      expect(document.documentElement.getAttribute("data-aqi-band")).toBe("very_poor")
    );
    const themeMeta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    expect(themeMeta?.content).toBe("#991b1b");

    // Non-live demo banner clearly labeled + Retry present (never shows duplicate Very Poor or LOCAL_CACHE)
    expect(screen.getByText(/⚠ Very Poor$/)).toBeInTheDocument();
    expect(screen.queryByText(/Very Poor \(Very Poor\)/)).not.toBeInTheDocument();
    expect(screen.getByText(/Source: Demo data/i)).toBeInTheDocument();
    expect(screen.getByText(/Demo only · Not live/i)).toBeInTheDocument();
    expect(screen.getByText(/Demo data \(not live\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Retry$/i })).toBeInTheDocument();

    // Verify all 6 native language options exist
    const langSelect = screen.getByLabelText(/Language/i);
    expect(langSelect.querySelectorAll("option")).toHaveLength(6);

    // Language switch stops ongoing speech & switches UI to Tamil
    const cancelSpy = vi.fn();
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [],
      speak: vi.fn(),
      cancel: cancelSpy,
    });
    fireEvent.change(langSelect, { target: { value: "ta" } });
    expect(cancelSpy).toHaveBeenCalled();
    expect(
      screen.getByRole("heading", { name: /இன்று உங்கள் குடும்பம் எங்கே உள்ளது/ })
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/மொழி/), { target: { value: "en" } });
    fireEvent.click(screen.getByRole("button", { name: /Continue to 60s Family Setup/i }));
    fireEvent.click(screen.getByRole("button", { name: /Build Today's Clean Air Plan/i }));

    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: /Move morning walks indoors today/i })
      ).toBeInTheDocument()
    );
    expect(screen.getByText(/This is general guidance, not medical advice/i)).toBeInTheDocument();
  });

  it("prefers matching localStorage saved live reading with honest label and isolates other cities", async () => {
    saveLocation("Gurugram");
    saveLastSuccessfulAQI(
      {
        ...MOCK_AQI,
        location_name: "Gurugram Saved Live",
        aqi: 92,
        band: "satisfactory",
        band_label_en: "Satisfactory",
        source: "waqi",
        is_fallback: false,
      },
      "Gurugram"
    );

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("Mumbai")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              ...MOCK_AQI,
              location_name: "Mumbai (Bandra-Kurla Complex)",
              aqi: 142,
              band: "moderate",
              band_label_en: "Moderate",
            }),
          });
        }
        return Promise.resolve({ ok: true, json: async () => MOCK_AQI });
      })
    );

    render(<App />);
    await waitFor(() => expect(screen.getByText(/Gurugram Saved Live/)).toBeInTheDocument());
    expect(screen.getByText(/Source: Saved reading/i)).toBeInTheDocument();
    expect(screen.queryByText(/LOCAL_CACHE/i)).not.toBeInTheDocument();
    expect(document.documentElement.getAttribute("data-aqi-band")).toBe("satisfactory");

    // Switching to Mumbai must never display Gurugram's saved live reading
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Mumbai" } });
    fireEvent.click(screen.getByRole("button", { name: /Check Air/i }));
    await waitFor(() =>
      expect(screen.getByText(/Mumbai \(Bandra-Kurla Complex\)/)).toBeInTheDocument()
    );
    expect(screen.queryByText(/Gurugram Saved Live/)).not.toBeInTheDocument();
  });

  it("shows friendly error state with neutral theme and Retry when no data is available", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        json: async () => ({ detail: "Service unavailable" }),
      })
    );

    render(<App />);
    await waitFor(() =>
      expect(
        screen.getByText(/Live or cached air-quality data is currently unavailable/i)
      ).toBeInTheDocument()
    );
    expect(document.documentElement.getAttribute("data-aqi-band")).toBe("neutral");
    const themeMeta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    expect(themeMeta?.content).toBe("#334e68");
    expect(screen.getByRole("button", { name: /^Retry$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Pick a Different Location/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Continue to 60s Family Setup/i })).toBeDisabled();
  });

  it("persists household profile strictly in browser localStorage", () => {
    saveProfile({
      members: ["kids", "elderly"],
      commute_mode: "car",
      home_type: "apartment",
      cooking_fuel: "biomass",
      budget: "low",
      room_area_sqft: 220,
      language: "ta",
    });
    const loaded = loadProfile();
    expect(loaded.commute_mode).toBe("car");
    expect(loaded.cooking_fuel).toBe("biomass");
    expect(loaded.language).toBe("ta");
    expect(loaded.room_area_sqft).toBe(220);
  });

  it("does not render the removed explanation-style toggle in the header", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "BreatheRoute" })).toBeTruthy());
    expect(document.getElementById("detail-select")).toBeNull();
  });

  it("validates 6-digit PINs, hides raw 'Failed to fetch', and separates previous location on failure", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.includes("Delhi")) {
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({
          ...MOCK_AQI,
          location_name: "Shillong",
          aqi: 64,
          band: "satisfactory",
          band_label_en: "Satisfactory",
          source: "waqi",
          is_fallback: false,
        }),
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    saveLocation("Shillong");

    render(<App />);
    await waitFor(() => expect(screen.getByText("Shillong")).toBeInTheDocument());
    expect(screen.getByText(/Source: Live \(WAQI\)/i)).toBeInTheDocument();

    // 5-digit PIN must fail validation locally without calling fetch
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: "11005" } });
    fireEvent.click(screen.getByRole("button", { name: /Check Air/i }));
    expect(screen.getByText(/Please enter a valid 6-digit Indian PIN code/i)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // Failed lookup for Delhi must switch to neutral theme, hide "Failed to fetch", and disable Continue
    fireEvent.change(input, { target: { value: "Delhi" } });
    fireEvent.click(screen.getByRole("button", { name: /Check Air/i }));
    await waitFor(() =>
      expect(screen.getByText(/Could not load air quality for Delhi/i)).toBeInTheDocument()
    );
    expect(document.documentElement.getAttribute("data-aqi-band")).toBe("neutral");
    expect(screen.queryByText(/Failed to fetch/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Last checked location:/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Continue to 60s Family Setup/i })).toBeDisabled();

    // Clicking explicit recovery button switches intentionally back to Shillong
    fireEvent.click(screen.getByRole("button", { name: /Use Shillong instead/i }));
    await waitFor(() => expect(screen.getByText("Shillong")).toBeInTheDocument());
    expect(document.documentElement.getAttribute("data-aqi-band")).toBe("satisfactory");
    expect(screen.getByRole("button", { name: /Continue to 60s Family Setup/i })).toBeEnabled();
  });

  it("never duplicates English band labels across all 6 languages", () => {
    expect(formatAqiBandLabel(MOCK_AQI, "en")).toBe("Very Poor");
    expect(formatAqiBandLabel(MOCK_AQI, "hi")).toBe("बहुत खराब (Very Poor)");
    expect(formatAqiBandLabel(MOCK_AQI, "ta")).toBe("மிக மோசமானது (Very Poor)");
    expect(formatAqiBandLabel(MOCK_AQI, "te")).toBe("చాలా చెడ్డది (Very Poor)");
    expect(formatAqiBandLabel(MOCK_AQI, "mr")).toBe("अतिशय खराब (Very Poor)");
    expect(formatAqiBandLabel(MOCK_AQI, "ml")).toBe("വളരെ മോശം (Very Poor)");

    for (const lang of ["en", "hi", "ta", "te", "mr", "ml"] as Language[]) {
      const label = formatAqiBandLabel(MOCK_AQI, lang);
      expect(label).not.toMatch(/Very Poor.*Very Poor/);
    }

    const enBanner = render(<AQIBanner aqi={MOCK_AQI} language="en" t={getTranslations("en")} />);
    expect(enBanner.getByText(/AQI 348 · ⚠ Very Poor$/)).toBeInTheDocument();
    enBanner.unmount();

    const openAqBanner = render(
      <AQIBanner
        aqi={{ ...MOCK_AQI, source: "openaq", is_fallback: false }}
        language="en"
        t={getTranslations("en")}
      />
    );
    expect(openAqBanner.getByText(/Source: Live \(OpenAQ\)/i)).toBeInTheDocument();
    openAqBanner.unmount();
  });

  it("service worker precaches / resiliently without /index.html 404 and skips /api/", () => {
    const swCode = readFileSync("public/sw.js", "utf-8");
    expect(swCode).toContain('SHELL_URLS = ["/", "/manifest.webmanifest"]');
    expect(swCode).not.toContain("/index.html");
    expect(swCode).toContain("Promise.allSettled");
    expect(swCode).toContain('url.pathname.startsWith("/api/")');
    expect(swCode).toContain("url.origin !== self.location.origin");
  });

  it("provides persistent Ask Vayu drawer across all steps/tabs/share with step suggestions, context, Esc, and focus return", async () => {
    const chatPayloads: Array<Record<string, unknown>> = [];
    const makeSse = (reply: string) =>
      ({
        ok: true,
        body: new ReadableStream({
          start(controller) {
            const enc = new TextEncoder();
            controller.enqueue(
              enc.encode(
                `event: metadata\ndata: ${JSON.stringify({
                  kb_citations: [],
                  search_citations: [],
                  medical_disclaimer: "This is general guidance, not medical advice.",
                  escalate_to_doctor: false,
                  blocked: false,
                })}\n\n`
              )
            );
            controller.enqueue(
              enc.encode(`event: chunk\ndata: ${JSON.stringify({ text: reply })}\n\n`)
            );
            controller.enqueue(
              enc.encode(`event: done\ndata: ${JSON.stringify({ generation_mode: "demo" })}\n\n`)
            );
            controller.close();
          },
        }),
      }) as unknown as Response;

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string, init?: RequestInit) => {
        if (url.includes("/api/v1/chat/stream")) {
          const parsed = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
          chatPayloads.push(parsed);
          return Promise.resolve(makeSse(`Vayu reply for ${parsed.current_step}`));
        }
        if (url.includes("/api/v1/plan/weekly")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              tagline: "BreatheRoute: plan your family's cleaner-air day.",
              location_name: MOCK_AQI.location_name,
              days: [],
              weekly_co2_saved_kg: 10,
              weekly_exposure_reduction_pct: 40,
              planner_steps: ["step 1"],
              medical_disclaimer: "Not medical advice.",
              generation_mode: "demo",
            }),
          });
        }
        if (url.includes("/api/v1/plan")) {
          return Promise.resolve({ ok: true, json: async () => MOCK_PLAN });
        }
        return Promise.resolve({ ok: true, json: async () => MOCK_AQI });
      })
    );

    render(<App />);
    await waitFor(() => expect(screen.getByText(/AQI 348/)).toBeInTheDocument());

    // Step 1: Ask Vayu FAB visible and opens drawer
    const askBtn = screen.getByRole("button", { name: "Ask Vayu" });
    fireEvent.click(askBtn);
    const dialog = screen.getByRole("dialog", { name: /Vayu — BreatheRoute Guide/i });
    expect(dialog).toBeInTheDocument();

    // Step 1 suggested chips rendered; tapping chip sends request with location step + valid AQI + minimal profile
    const step1Chip = screen.getByRole("button", {
      name: "What does today's AQI mean for my family?",
    });
    expect(
      screen.getByRole("button", { name: "Is it safe for my child to play outside today?" })
    ).toBeInTheDocument();
    fireEvent.click(step1Chip);
    await waitFor(() => expect(screen.getByText("Vayu reply for location")).toBeInTheDocument());

    expect(chatPayloads[0]).toMatchObject({
      current_step: "location",
      has_valid_aqi: true,
      current_aqi: 348,
      profile: { language: "en", members: ["kids"] },
    });
    expect((chatPayloads[0].profile as Record<string, unknown>).budget).toBeUndefined();
    expect((chatPayloads[0].profile as Record<string, unknown>).room_area_sqft).toBeUndefined();

    // General Step 1 question without personal cues sends minimal profile (language only)
    const chatInput = screen.getByPlaceholderText(/6-year-old/i);
    fireEvent.change(chatInput, { target: { value: "What is PM2.5?" } });
    fireEvent.click(screen.getByRole("button", { name: /^Ask$/i }));
    await waitFor(() => expect(chatPayloads).toHaveLength(2));
    expect(chatPayloads[1].profile).toEqual({ language: "en" });

    // Keyboard focus trap wraps Shift+Tab from first focusable control to last control inside dialog
    const focusables = Array.from(
      dialog.querySelectorAll(
        "button:not([disabled]), input:not([disabled]), select:not([disabled]), a[href]"
      )
    );
    const firstCtrl = focusables[0] as HTMLElement;
    const lastCtrl = focusables[focusables.length - 1] as HTMLElement;
    firstCtrl.focus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(lastCtrl);

    // Pressing Escape closes panel and restores focus to Ask Vayu trigger
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: /Vayu — BreatheRoute Guide/i })).toBeNull();
    expect(document.activeElement).toBe(askBtn);

    // Move to Step 2 Family Profile -> Ask Vayu persists history & swaps to Step 2 suggestions
    fireEvent.click(screen.getByRole("button", { name: /Continue to 60s Family Setup/i }));
    expect(screen.getByRole("button", { name: "Ask Vayu" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ask Vayu" }));
    expect(screen.getAllByText("Vayu reply for location")).toHaveLength(2);
    expect(
      screen.getByRole("button", { name: "Which mask should I buy and how do I wear it?" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "What size air purifier do I need for my room?" })
    ).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });

    // Generate Step 3 Plan -> no redundant Chat tab; Vayu works on Plan, Weekly, Vision, and Share
    fireEvent.click(screen.getByRole("button", { name: /Build Today's Clean Air Plan/i }));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: /Move morning walks indoors today/i })
      ).toBeInTheDocument()
    );
    expect(screen.queryByRole("tab", { name: /Ask Assistant/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Ask Vayu" }));
    expect(screen.getAllByText("Vayu reply for location")).toHaveLength(2);
    expect(
      screen.getByRole("button", { name: "Explain my plan in simple words." })
    ).toBeInTheDocument();

    // Language switch keeps history and updates Ask button + Step 3 chips to Hindi while keeping Vayu in Latin
    fireEvent.change(screen.getByLabelText(/Language/i), { target: { value: "hi" } });
    expect(screen.getAllByText("Vayu reply for location")).toHaveLength(2);
    expect(
      screen.getByRole("button", { name: "मेरे प्लान को आसान शब्दों में समझाइए।" })
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Vayu से पूछें" })).toBeInTheDocument();

    // Clear chat clears messages cleanly
    fireEvent.click(screen.getByRole("button", { name: "चैट साफ़ करें" }));
    expect(screen.queryAllByText("Vayu reply for location")).toHaveLength(0);
    fireEvent.keyDown(document, { key: "Escape" });

    // Switch back to English and verify Vayu FAB stays visible across Weekly, Vision, and Share modal
    fireEvent.change(screen.getByLabelText(/भाषा/i), { target: { value: "en" } });
    fireEvent.click(screen.getByRole("tab", { name: /7-Day Planner/i }));
    expect(screen.getByRole("button", { name: "Ask Vayu" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Room \/ Sky Check/i }));
    expect(screen.getByRole("button", { name: "Ask Vayu" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Today's Plan/i }));
    fireEvent.click(
      screen.getByRole("button", { name: /Share \/ Print Community Clean Air Plan/i })
    );
    expect(screen.getByRole("button", { name: "Ask Vayu" })).toBeInTheDocument();
  });

  it("passes no-AQI context to Vayu and stays on neutral theme when selected location lookup fails", async () => {
    const chatPayloads: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string, init?: RequestInit) => {
        if (url.includes("/api/v1/chat/stream")) {
          chatPayloads.push(JSON.parse(String(init?.body || "{}")) as Record<string, unknown>);
          return Promise.resolve({
            ok: true,
            body: new ReadableStream({
              start(controller) {
                const enc = new TextEncoder();
                controller.enqueue(
                  enc.encode(
                    `event: metadata\ndata: ${JSON.stringify({
                      kb_citations: [],
                      search_citations: [],
                      medical_disclaimer: "General guidance, not medical advice.",
                      escalate_to_doctor: false,
                      blocked: false,
                    })}\n\n`
                  )
                );
                controller.enqueue(
                  enc.encode(
                    `event: chunk\ndata: ${JSON.stringify({
                      text: "I am Vayu, the BreatheRoute guide. No verified AQI reading right now.",
                    })}\n\n`
                  )
                );
                controller.enqueue(
                  enc.encode(
                    `event: done\ndata: ${JSON.stringify({ generation_mode: "demo" })}\n\n`
                  )
                );
                controller.close();
              },
            }),
          } as unknown as Response);
        }
        return Promise.resolve({
          ok: false,
          status: 422,
          json: async () => ({ detail: "No live or regional demo data found for 'Shillong'." }),
        });
      })
    );

    saveLocation("Shillong");
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/Could not load air quality for Shillong/i)).toBeInTheDocument()
    );
    expect(document.documentElement.getAttribute("data-aqi-band")).toBe("neutral");

    fireEvent.click(screen.getByRole("button", { name: "Ask Vayu" }));
    expect(
      screen.getByText(/No valid AQI reading for this location right now/i)
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "What does today's AQI mean for my family?" })
    );
    await waitFor(() =>
      expect(screen.getByText(/I am Vayu, the BreatheRoute guide/i)).toBeInTheDocument()
    );

    expect(chatPayloads[0]).toMatchObject({
      location: "Shillong",
      current_aqi: null,
      current_step: "location",
      has_valid_aqi: false,
    });
  });

  it("clears Vayu conversation when switching cities and shows honest fallback notice on rule_fallback", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string, init?: RequestInit) => {
        if (url.includes("/api/v1/chat/stream")) {
          const parsed = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
          return Promise.resolve({
            ok: true,
            body: new ReadableStream({
              start(controller) {
                const enc = new TextEncoder();
                controller.enqueue(
                  enc.encode(
                    `event: metadata\ndata: ${JSON.stringify({
                      kb_citations: [],
                      search_citations: [],
                      medical_disclaimer: "Not medical advice.",
                      escalate_to_doctor: false,
                      blocked: false,
                    })}\n\n`
                  )
                );
                controller.enqueue(
                  enc.encode(
                    `event: chunk\ndata: ${JSON.stringify({
                      text: `City message for ${parsed.location}`,
                    })}\n\n`
                  )
                );
                controller.enqueue(
                  enc.encode(
                    `event: done\ndata: ${JSON.stringify({ generation_mode: "demo" })}\n\n`
                  )
                );
                controller.close();
              },
            }),
          } as unknown as Response);
        }
        if (url.includes("/api/v1/plan")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              ...MOCK_PLAN,
              generation_mode: "rule_fallback",
            }),
          });
        }
        if (url.includes("Mumbai")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              ...MOCK_AQI,
              location_name: "Mumbai (Bandra-Kurla Complex)",
              aqi: 142,
              band: "moderate",
              band_label_en: "Moderate",
            }),
          });
        }
        return Promise.resolve({ ok: true, json: async () => MOCK_AQI });
      })
    );

    render(<App />);
    await waitFor(() => expect(screen.getByText(/AQI 348/)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Ask Vayu" }));
    fireEvent.click(
      screen.getByRole("button", { name: "What does today's AQI mean for my family?" })
    );
    await waitFor(() => expect(screen.getByText("City message for Delhi-NCR")).toBeInTheDocument());
    fireEvent.keyDown(document, { key: "Escape" });

    // Switching location clears old Delhi-NCR chat history so it cannot contaminate Mumbai
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Mumbai" } });
    fireEvent.click(screen.getByRole("button", { name: /Check Air/i }));
    await waitFor(() =>
      expect(screen.getByText(/Mumbai \(Bandra-Kurla Complex\)/)).toBeInTheDocument()
    );
    fireEvent.click(screen.getByRole("button", { name: "Ask Vayu" }));
    expect(screen.queryByText("City message for Delhi-NCR")).not.toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });

    fireEvent.click(screen.getByRole("button", { name: /Continue to 60s Family Setup/i }));
    fireEvent.click(screen.getByRole("button", { name: /Build Today's Clean Air Plan/i }));
    await waitFor(() =>
      expect(
        screen.getByText(
          /Live AI is temporarily busy, so this plan uses verified offline clean-air guidance/i
        )
      ).toBeInTheDocument()
    );
  });

  it("keeps Vayu mic accessible across all 6 languages and falls back to MediaRecorder STT", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.includes("/api/v1/voice/transcribe")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            transcript: "இன்று வெளியே விளையாடலாமா?",
            detected_language: "ta",
            generation_mode: "gemini",
          }),
        });
      }
      return Promise.resolve({ ok: true, json: async () => MOCK_AQI });
    });
    vi.stubGlobal("fetch", fetchMock);

    let triggerSpeechError!: (ev: { error: string }) => void;
    vi.stubGlobal("SpeechRecognition", function (this: Record<string, unknown>) {
      this.start = () => {
        triggerSpeechError = this.onerror as (ev: { error: string }) => void;
      };
      this.stop = vi.fn();
    });

    const stopTrackSpy = vi.fn();
    let mediaRecorderInst: {
      state: string;
      mimeType: string;
      ondataavailable: ((e: { data: Blob }) => void) | null;
      onstop: (() => void) | null;
      start: () => void;
      stop: () => void;
    } | null = null;

    class MockMediaRecorder {
      state = "inactive";
      mimeType = "audio/webm;codecs=opus";
      ondataavailable: ((e: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      static isTypeSupported = () => true;
      start() {
        this.state = "recording";
        // eslint-disable-next-line @typescript-eslint/no-this-alias
        mediaRecorderInst = this;
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["webm-ta"], { type: this.mimeType }) });
        this.onstop?.();
      }
    }
    vi.stubGlobal("MediaRecorder", MockMediaRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue({
          getTracks: () => [{ stop: stopTrackSpy }],
        }),
      },
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText(/AQI 348/)).toBeInTheDocument());

    const langSelect = screen.getByLabelText(/Language/i);
    for (const [code, nativeName] of [
      ["hi", "हिन्दी"],
      ["ta", "தமிழ்"],
      ["te", "తెలుగు"],
      ["mr", "मराठी"],
      ["ml", "മലയാളം"],
      ["ta", "தமிழ்"],
    ]) {
      fireEvent.change(langSelect, { target: { value: code } });
      const askBtn = screen.getByRole("button", { name: /Vayu/i });
      if (askBtn.getAttribute("aria-expanded") !== "true") {
        fireEvent.click(askBtn);
      }
      const micBtn = screen.getByRole("button", { name: new RegExp(nativeName) });
      expect(micBtn).toHaveAttribute("aria-pressed", "false");
    }

    // Trigger Tamil mic: Web Speech fails -> falls back to MediaRecorder -> transcribes cleanly
    const tamilMic = screen.getByRole("button", { name: /தமிழ்/ });
    fireEvent.click(tamilMic);
    expect(tamilMic).toHaveAttribute("aria-pressed", "true");
    triggerSpeechError({ error: "language-not-supported" });

    await waitFor(() => expect(mediaRecorderInst?.state).toBe("recording"));
    fireEvent.click(screen.getByRole("button", { name: /தமிழ்/ }));
    await waitFor(() =>
      expect((screen.getByRole("textbox", { name: /Vayu/i }) as HTMLInputElement).value).toContain(
        "விளையாடலாமா"
      )
    );
    expect(stopTrackSpy).toHaveBeenCalled();
  });
});
