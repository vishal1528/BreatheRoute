import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AQIBanner } from "../components/AQIBanner";
import { AtAGlanceCard } from "../components/AtAGlanceCard";
import { ChatAssistant } from "../components/ChatAssistant";
import { DailyPlanView } from "../components/DailyPlanView";
import { AQISkeletonCard, PlanSkeletonView } from "../components/SkeletonCards";
import { SUPPORTED_LANGUAGES, getTranslations } from "../i18n";
import { doesAqiMatchQuery, saveLocation } from "../services/storage";
import type { AQIData, DailyPlanResponse, HouseholdProfile, Language } from "../types/api";

const BASE_AQI: AQIData = {
  location_name: "Bengaluru (Indiranagar)",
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
  source: "openaq",
  observed_at: new Date().toISOString(),
  is_fallback: false,
  advisory_summary: "Keep outdoor exertion brief.",
  grid_lat: 12.97,
  grid_lon: 77.64,
};

const VULNERABLE_PROFILE: HouseholdProfile = {
  members: ["kids", "elderly", "asthma_sensitive", "pets"],
  commute_mode: "two_wheeler",
  home_type: "apartment",
  cooking_fuel: "lpg",
  budget: "low",
  room_area_sqft: 180,
  language: "en",
};

const SAMPLE_PLAN: DailyPlanResponse = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  aqi_data: BASE_AQI,
  headline: "Limit morning outdoor exposure.",
  vulnerable_alert: "Keep rescue inhalers ready.",
  routine: [
    {
      slot: "morning",
      time_window: "06:00 - 10:00",
      title: "Indoor activity",
      guidance: "Avoid heavy outdoor play.",
      action_id: "avoid_peak_outdoor_morning",
      priority_for_vulnerable: true,
      impact: {
        action_id: "avoid_peak_outdoor_morning",
        exposure_reduction_pct: 28,
        co2_saved_kg_per_week: 0,
        pm25_saved_grams_per_week: 0,
        assumption: "Morning inversion peak.",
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
      steps: "Use a damp mop.",
      action_id: "wet_mopping_no_incense",
      note: null,
      impact: {
        action_id: "wet_mopping_no_incense",
        exposure_reduction_pct: 18,
        co2_saved_kg_per_week: 0,
        pm25_saved_grams_per_week: 0,
        assumption: "Reduces resuspended dust.",
        source_reference: "WHO",
        summary_line: "~18% indoor dust reduction",
      },
    },
  ],
  alternatives: [
    {
      category: "Commute",
      title: "Take Metro",
      description: "Skip congested main roads.",
      community_level: false,
      action_id: "metro_or_carpool_commute",
      impact: {
        action_id: "metro_or_carpool_commute",
        exposure_reduction_pct: 35,
        co2_saved_kg_per_week: 12.6,
        pm25_saved_grams_per_week: 4.1,
        assumption: "Modal shift to transit.",
        source_reference: "ITDP",
        summary_line: "~35% commute exposure reduction",
      },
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
  citations: [],
  search_advisories: [],
  whatsapp_summary: "BreatheRoute Clean Air Plan",
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "gemini",
  cache_hit: false,
};

describe("BreatheRoute UI Polish Components", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-aqi-band");
    vi.restoreAllMocks();
  });

  it("renders semicircle AQI gauge, needle rotation, icon+band label, Updated time, and source badge", () => {
    const t = getTranslations("en");
    const fiveMinAgo = new Date(Date.now() - 5 * 60 * 1000).toISOString();
    const { container } = render(
      <AQIBanner aqi={{ ...BASE_AQI, observed_at: fiveMinAgo }} language="en" t={t} />
    );

    const gaugeImg = screen.getByRole("img", { name: /AQI gauge showing 348, Very Poor/i });
    expect(gaugeImg).toBeInTheDocument();
    expect(container.querySelector(".aqi-gauge-needle")?.getAttribute("transform")).toMatch(
      /^rotate\(/
    );
    expect(container.querySelector(".aqi-big-number")?.textContent).toBe("348");
    expect(screen.getByText(/AQI 348 · ⚠ Very Poor$/)).toBeInTheDocument();
    expect(screen.getByText("Updated 5 min ago")).toBeInTheDocument();
    expect(screen.getByText("Source: Live (OpenAQ)")).toBeInTheDocument();
  });

  it("renders At a glance 4 tiles derived strictly from AQI band, profile, and CADR", () => {
    const t = getTranslations("en");
    const { rerender } = render(
      <AtAGlanceCard
        aqi={BASE_AQI}
        profile={VULNERABLE_PROFILE}
        purifier={SAMPLE_PLAN.purifier_sizing}
        t={t}
      />
    );

    const list = screen.getByRole("list", { name: "At a glance" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(within(items[0]).getByText("Go outside?")).toBeInTheDocument();
    expect(within(items[0]).getByText("No")).toBeInTheDocument();
    expect(within(items[1]).getByText("Mask?")).toBeInTheDocument();
    expect(within(items[1]).getByText("Yes")).toBeInTheDocument();
    expect(within(items[2]).getByText("Open windows?")).toBeInTheDocument();
    expect(within(items[2]).getByText("No")).toBeInTheDocument();
    expect(within(items[3]).getByText("Run purifier?")).toBeInTheDocument();
    expect(within(items[3]).getByText("Yes")).toBeInTheDocument();
    expect(within(items[3]).getByText(/225 m³\/hr/)).toBeInTheDocument();

    rerender(
      <AtAGlanceCard
        aqi={{ ...BASE_AQI, aqi: 32, band: "good", band_label_en: "Good" }}
        profile={{ ...VULNERABLE_PROFILE, members: [] }}
        purifier={SAMPLE_PLAN.purifier_sizing}
        t={t}
      />
    );
    const cleanItems = within(screen.getByRole("list", { name: "At a glance" })).getAllByRole(
      "listitem"
    );
    expect(within(cleanItems[0]).getByText("Yes")).toBeInTheDocument();
    expect(within(cleanItems[1]).getByText("No")).toBeInTheDocument();
    expect(within(cleanItems[2]).getByText("Yes")).toBeInTheDocument();
    expect(within(cleanItems[3]).getByText("No")).toBeInTheDocument();
  });

  it("renders Family chips first when included and Before/After impact bars from calculator metrics", () => {
    const t = getTranslations("en");
    const { container, rerender } = render(
      <DailyPlanView
        plan={SAMPLE_PLAN}
        profile={VULNERABLE_PROFILE}
        language="en"
        t={t}
        onOpenShare={vi.fn()}
      />
    );

    const familyHeading = screen.getByRole("heading", { name: "Family priority tips" });
    const routineHeading = screen.getByRole("heading", { name: /Today's Low-Emission Routine/i });
    expect(
      familyHeading.compareDocumentPosition(routineHeading) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    const familyList = screen.getByRole("list", { name: "Family priority tips" });
    const chips = within(familyList).getAllByRole("listitem");
    expect(chips).toHaveLength(4);
    expect(within(chips[0]).getByText("Child")).toBeInTheDocument();
    expect(within(chips[1]).getByText("Elderly")).toBeInTheDocument();
    expect(within(chips[2]).getByText("Asthma")).toBeInTheDocument();
    expect(within(chips[3]).getByText("Pets")).toBeInTheDocument();

    // All three plan items show Before/After exposure bars derived from exact % metrics
    expect(container.querySelectorAll(".impact-bars")).toHaveLength(3);
    expect(screen.getAllByText("Before: 100%")).toHaveLength(3);
    expect(screen.getByText("After: 72% (-28%)")).toBeInTheDocument();
    expect(screen.getByText("After: 82% (-18%)")).toBeInTheDocument();
    expect(screen.getByText("After: 65% (-35%)")).toBeInTheDocument();

    rerender(
      <DailyPlanView
        plan={SAMPLE_PLAN}
        profile={{ ...VULNERABLE_PROFILE, members: [] }}
        language="en"
        t={t}
        onOpenShare={vi.fn()}
      />
    );
    expect(screen.queryByRole("heading", { name: "Family priority tips" })).toBeNull();
  });

  it("renders accessible skeleton loaders and Vayu typing indicator", () => {
    const t = getTranslations("en");
    const { rerender } = render(<AQISkeletonCard label={t.loading.checkingAir} />);
    const aqiSkeleton = screen.getByRole("status", { name: t.loading.checkingAir });
    expect(aqiSkeleton).toHaveAttribute("aria-busy", "true");

    rerender(<PlanSkeletonView label={t.loading.buildingPlan} />);
    const statuses = screen.getAllByRole("status");
    expect(statuses[0]).toHaveAttribute("aria-busy", "true");
    expect(statuses[0]).toHaveAttribute("aria-label", t.loading.buildingPlan);

    rerender(
      <ChatAssistant
        isOpen={true}
        onOpenChange={vi.fn()}
        currentStep="location"
        location="Bengaluru"
        validAqi={BASE_AQI}
        profile={VULNERABLE_PROFILE}
        messages={[
          { id: "u1", role: "user", text: "Hello Vayu" },
          { id: "a1", role: "assistant", text: "", streaming: true },
        ]}
        onMessagesChange={vi.fn()}
        t={t}
      />
    );
    expect(screen.getByRole("status", { name: t.vayu.typing })).toBeInTheDocument();
  });

  it("enforces Step X of 3 indicator, single primary CTA per step, and safe sticky bar offset vs Vayu FAB", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/v1/plan/weekly")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              tagline: "BreatheRoute: plan your family's cleaner-air day.",
              location_name: BASE_AQI.location_name,
              days: [],
              weekly_co2_saved_kg: 10,
              weekly_exposure_reduction_pct: 40,
              planner_steps: ["step 1"],
              medical_disclaimer: "Not medical advice.",
              generation_mode: "gemini",
            }),
          });
        }
        if (url.includes("/api/v1/plan")) {
          return Promise.resolve({ ok: true, json: async () => SAMPLE_PLAN });
        }
        return Promise.resolve({ ok: true, json: async () => BASE_AQI });
      })
    );

    saveLocation("Bengaluru");
    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText(/AQI 348 · ⚠ Very Poor/)).toBeInTheDocument());

    const mainEl = container.querySelector("main")!;
    expect(screen.getByText("Step 1 of 3")).toBeInTheDocument();
    expect(mainEl.querySelectorAll(".btn-primary")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: /Continue to 60s Family Setup/i }));
    expect(screen.getByText("Step 2 of 3")).toBeInTheDocument();
    expect(mainEl.querySelectorAll(".btn-primary")).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: /Build Today's Clean Air Plan/i }));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: /Limit morning outdoor exposure/i })
      ).toBeInTheDocument()
    );
    expect(screen.getByText("Step 3 of 3")).toBeInTheDocument();
    expect(mainEl.querySelectorAll(".btn-primary")).toHaveLength(1);

    fireEvent.click(screen.getByRole("tab", { name: /7-Day Planner/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Generate 7-Day Plan/i })).toBeInTheDocument()
    );
    expect(mainEl.querySelectorAll(".btn-primary")).toHaveLength(1);

    fireEvent.click(screen.getByRole("tab", { name: /Room \/ Sky Check/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Analyze Photo/i })).toBeInTheDocument()
    );
    expect(mainEl.querySelectorAll(".btn-primary")).toHaveLength(1);

    const loadCss = (entryPath: string): string => {
      const dir = dirname(entryPath);
      return readFileSync(entryPath, "utf-8").replace(/@import\s+"([^"]+)";/g, (_m, rel: string) =>
        loadCss(resolve(dir, rel))
      );
    };
    const css = loadCss("src/styles.css");
    expect(css).toContain("--radius: 16px;");
    expect(css).toMatch(/\.mobile-sticky-bar\s*\{[\s\S]*bottom:\s*0/);
    expect(css).toMatch(
      /\.vayu-fab\s*\{[\s\S]*bottom:\s*calc\(5\.5rem \+ env\(safe-area-inset-bottom\)\)/
    );
  });

  it("translates all new UI polish keys across all 6 languages while preserving brand and Vayu names", () => {
    for (const lang of SUPPORTED_LANGUAGES.map((l) => l.code) as Language[]) {
      const dict = getTranslations(lang);
      expect(dict.appName).toBe("BreatheRoute");
      expect(dict.vayu.typing).toContain("Vayu");
      expect(dict.steps.progressTemplate).toContain("{current}");
      expect(dict.steps.progressTemplate).toContain("{total}");
      expect(dict.aqi.gaugeAriaTemplate).toContain("{aqi}");
      expect(dict.glance.heading.trim().length).toBeGreaterThan(0);
      expect(dict.familyTips.heading.trim().length).toBeGreaterThan(0);
      expect(dict.loading.checkingAir.trim().length).toBeGreaterThan(0);
      expect(dict.loading.buildingPlan.trim().length).toBeGreaterThan(0);
      expect(dict.plan.impactBefore.trim().length).toBeGreaterThan(0);
      expect(dict.plan.impactAfterTemplate).toContain("{after}");
      expect(dict.plan.impactAfterTemplate).toContain("{pct}");
    }
  });

  it("rejects stale foreign Kochi, Japan cache entries and accepts Indian Kerala/near-Kochi matches", () => {
    const staleJapan: AQIData = {
      ...BASE_AQI,
      location_name: "Kera, Kochi, Kochi Prefecture, Japan (PIN 682001)",
      aqi: 17,
      band: "good",
      band_label_en: "Good",
    };
    expect(doesAqiMatchQuery(staleJapan, "682001", "682001")).toBe(false);
    expect(doesAqiMatchQuery(staleJapan, "Kochi", "Kochi")).toBe(false);

    const keralaIndia: AQIData = {
      ...BASE_AQI,
      location_name: "Corporation Ground, Thrissur, India (near Kochi) (PIN 682001)",
      aqi: 91,
      band: "satisfactory",
      band_label_en: "Satisfactory",
    };
    expect(doesAqiMatchQuery(keralaIndia, "682001")).toBe(true);
    expect(doesAqiMatchQuery(keralaIndia, "Kochi")).toBe(true);
  });
});
