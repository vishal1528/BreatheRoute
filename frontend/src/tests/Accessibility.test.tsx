import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { axe } from "vitest-axe";
import App from "../App";
import { ChatAssistant } from "../components/ChatAssistant";
import { DailyPlanView } from "../components/DailyPlanView";
import { LocationPicker } from "../components/LocationPicker";
import { OnboardingForm } from "../components/OnboardingForm";
import { SharePlanModal } from "../components/SharePlanModal";
import { AQISkeletonCard, PlanSkeletonView } from "../components/SkeletonCards";
import { VisionCheck } from "../components/VisionCheck";
import { WeeklyPlanView } from "../components/WeeklyPlanView";
import { getTranslations } from "../i18n";
import type {
  AQIData,
  ChatMessage,
  DailyPlanResponse,
  HouseholdProfile,
  Language,
  WeeklyPlanResponse,
} from "../types/api";

const SAMPLE_AQI: AQIData = {
  location_name: "Delhi (Anand Vihar)",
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
  source: "waqi",
  observed_at: "2026-11-29T10:00:00.000Z",
  is_fallback: false,
  advisory_summary: "Limit prolonged outdoor exertion.",
  grid_lat: 28.65,
  grid_lon: 77.31,
};

const BASE_PROFILE: HouseholdProfile = {
  members: ["kids", "asthma_sensitive"],
  commute_mode: "metro_bus",
  home_type: "apartment",
  cooking_fuel: "lpg",
  budget: "low",
  room_area_sqft: 180,
  language: "en",
};

const SAMPLE_PLAN: DailyPlanResponse = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  aqi_data: SAMPLE_AQI,
  headline: "Avoid morning peak outdoor exertion cleanly.",
  vulnerable_alert: "Keep prescribed inhalers nearby.",
  routine: [
    {
      slot: "morning",
      time_window: "06:00 - 10:00",
      title: "Morning indoor buffer",
      guidance: "Keep balcony doors shut during morning smog peak.",
      action_id: "avoid_peak_outdoor_morning",
      priority_for_vulnerable: true,
      impact: {
        action_id: "avoid_peak_outdoor_morning",
        exposure_reduction_pct: 28,
        co2_saved_kg_per_week: 0,
        pm25_saved_grams_per_week: 0,
        assumption: "Morning peak avoid.",
        source_reference: "CPCB",
        summary_line: "~28% exposure drop",
      },
    },
  ],
  indoor_hacks: [
    {
      title: "Wet mopping",
      cost_tier: "free",
      estimated_cost_inr: "Rs 0",
      steps: "Wipe hard floors with a damp cloth daily.",
      action_id: "wet_mopping_no_incense",
      note: null,
      impact: null,
    },
  ],
  alternatives: [
    {
      category: "Commute",
      title: "Take Metro",
      description: "Shift commute from motorbike to enclosed transit.",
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
  total_estimated_exposure_reduction_pct: 72,
  total_co2_saved_kg_per_week: 12.6,
  citations: ["CPCB Advisory (kb-01)"],
  search_advisories: [],
  whatsapp_summary: "BreatheRoute Clean Air Plan",
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "gemini",
  cache_hit: false,
};

const SAMPLE_WEEKLY: WeeklyPlanResponse = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  location_name: "Delhi (Anand Vihar)",
  days: [
    {
      day_label: "Mon",
      date: "2026-11-30",
      expected_aqi: 310,
      band: "very_poor",
      key_focus: "Keep doors sealed until afternoon.",
      commute_plan: "Use enclosed metro.",
      indoor_window: "13:00 - 16:00",
      impact_summary: "~28% exposure drop",
    },
  ],
  weekly_co2_saved_kg: 12.6,
  weekly_exposure_reduction_pct: 58,
  planner_steps: ["get_forecast('Delhi') -> 7-day AQI outlook"],
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "demo",
};

async function expectZeroAxeViolations(container: HTMLElement): Promise<void> {
  // jsdom lacks HTMLCanvasElement.getContext; WCAG AA contrast ratios are verified in themeContrast.test.ts.
  const results = await axe(container, { rules: { "color-contrast": { enabled: false } } });
  expect(results.violations).toEqual([]);
}

describe("WCAG 2.2 AA Automated Axe & Keyboard Accessibility Audits", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("moves focus to active step heading on step transitions and passes axe on full App flow", async () => {
    const t = getTranslations("en");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/aqi")) {
        return new Response(JSON.stringify(SAMPLE_AQI), { status: 200 });
      }
      if (url.includes("/api/v1/plan")) {
        return new Response(JSON.stringify(SAMPLE_PLAN), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 404 });
    });

    const { container } = render(<App />);
    const skipLink = screen.getByRole("link", { name: t.skipToMain });
    expect(skipLink).toHaveAttribute("href", "#main-content");

    await screen.findByText("Delhi (Anand Vihar)");
    await expectZeroAxeViolations(container);

    fireEvent.click(screen.getByRole("button", { name: t.location.nextBtn }));
    await screen.findByText(t.profile.heading);
    await waitFor(() => {
      expect(document.activeElement?.id).toBe("profile-heading");
    });
    await expectZeroAxeViolations(container);

    fireEvent.click(screen.getByRole("button", { name: t.profile.generateBtn }));
    await screen.findByText(SAMPLE_PLAN.headline);
    await waitFor(() => {
      expect(document.activeElement?.id).toBe("plan-step-heading");
    });
    await expectZeroAxeViolations(container);
  }, 20_000);

  it("passes axe with zero violations on Step 1, Step 2, Step 3, error states across en, hi, and ta", async () => {
    for (const lang of ["en", "hi", "ta"] as Language[]) {
      const t = getTranslations(lang);
      const profile: HouseholdProfile = { ...BASE_PROFILE, language: lang };
      const { container, unmount } = render(
        <div>
          <header>
            <h1>{t.appName}</h1>
          </header>
          <main id="main-content" tabIndex={-1}>
            <LocationPicker
              location="1100"
              aqi={null}
              lastCheckedOther={null}
              lastCheckedOtherQuery={null}
              loading={false}
              error={t.location.invalidPin}
              language={lang}
              t={t}
              onLocationChange={vi.fn()}
              onFetchLocation={vi.fn()}
              onUseOtherLocation={vi.fn()}
              onUseGps={vi.fn()}
              onNext={vi.fn()}
            />
            <OnboardingForm
              profile={profile}
              loading={false}
              t={t}
              onChange={vi.fn()}
              onBack={vi.fn()}
              onSubmit={vi.fn()}
            />
            <DailyPlanView
              plan={SAMPLE_PLAN}
              profile={profile}
              language={lang}
              t={t}
              onOpenShare={vi.fn()}
            />
          </main>
        </div>
      );

      const locInput = document.getElementById("location-input");
      expect(locInput).toHaveAttribute("aria-invalid", "true");
      expect(locInput).toHaveAttribute("aria-describedby", "location-error-alert");

      await expectZeroAxeViolations(container);
      unmount();
    }
  }, 20_000);

  it("passes axe on Weekly Plan, Photo Check (normal & error), Share Modal, Loading skeletons, and Vayu drawer", async () => {
    const t = getTranslations("en");
    const messages: ChatMessage[] = [
      { id: "u-1", role: "user", text: "What mask rating helps?" },
      { id: "a-1", role: "assistant", text: "Use a tight N95 mask outdoors." },
      { id: "a-2", role: "assistant", text: "", streaming: true },
    ];
    const { container } = render(
      <div>
        <header>
          <h1>{t.appName}</h1>
        </header>
        <main id="main-content" tabIndex={-1}>
          <AQISkeletonCard label={t.loading.checkingAir} />
          <PlanSkeletonView label={t.loading.buildingPlan} />
          <WeeklyPlanView weekly={SAMPLE_WEEKLY} loading={false} t={t} onGenerate={vi.fn()} />
          <VisionCheck location="Delhi-NCR" profile={BASE_PROFILE} t={t} />
        </main>
        <SharePlanModal plan={SAMPLE_PLAN} language="en" t={t} onClose={vi.fn()} />
        <ChatAssistant
          isOpen={true}
          onOpenChange={vi.fn()}
          currentStep="plan"
          location="Delhi-NCR"
          validAqi={SAMPLE_AQI}
          profile={BASE_PROFILE}
          messages={messages}
          onMessagesChange={vi.fn()}
          t={t}
        />
      </div>
    );

    // Trigger VisionCheck missing-file error and confirm aria-describedby links properly
    fireEvent.click(screen.getByRole("button", { name: t.vision.uploadBtn }));
    const visionInput = document.getElementById("vision-file-input");
    expect(visionInput).toHaveAttribute("aria-invalid", "true");
    expect(visionInput).toHaveAttribute("aria-describedby", "vision-error-alert");

    await expectZeroAxeViolations(container);
  }, 20_000);
});
