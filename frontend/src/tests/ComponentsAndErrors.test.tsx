import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AQIBanner, formatRelativeUpdated } from "../components/AQIBanner";
import { AtAGlanceCard } from "../components/AtAGlanceCard";
import {
  ChatAssistant,
  buildMinimalChatProfile,
  getStepSuggestedQuestions,
} from "../components/ChatAssistant";
import { ChatMessageList } from "../components/ChatMessageList";
import { DailyPlanView } from "../components/DailyPlanView";
import { LocationPicker } from "../components/LocationPicker";
import { OnboardingForm } from "../components/OnboardingForm";
import { SharePlanModal } from "../components/SharePlanModal";
import { VisionCheck } from "../components/VisionCheck";
import { WeeklyPlanView } from "../components/WeeklyPlanView";
import { getTranslations } from "../i18n";
import {
  ApiRequestError,
  fetchAQI,
  localizeApiError,
  streamChatQuestion,
  transcribeAudioFile,
} from "../services/api";
import { clearLastPlan, loadLastPlan, saveLastPlan } from "../services/storage";
import type {
  AQIData,
  ChatMessage,
  DailyPlanResponse,
  HouseholdProfile,
  WeeklyPlanResponse,
} from "../types/api";

const SAMPLE_AQI: AQIData = {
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
  observed_at: "2026-11-29T11:55:00.000Z",
  is_fallback: false,
  advisory_summary: "Keep outdoor exertion brief.",
  grid_lat: 12.97,
  grid_lon: 77.64,
};

const BASE_PROFILE: HouseholdProfile = {
  members: ["kids", "asthma_sensitive"],
  commute_mode: "two_wheeler",
  home_type: "apartment",
  cooking_fuel: "lpg",
  budget: "low",
  room_area_sqft: 180,
  language: "en",
};

const FULL_PLAN: DailyPlanResponse = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  aqi_data: SAMPLE_AQI,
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
      note: "Do not sweep dry dust.",
      impact: null,
    },
  ],
  alternatives: [
    {
      category: "Commute",
      title: "Take Metro",
      description: "Skip congested roads.",
      community_level: true,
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
  citations: ["CPCB GRAP Guidelines (kb-grap-01)"],
  search_advisories: [
    {
      title: "CAQM Portal",
      url: "https://caqm.nic.in/",
      snippet: "Latest air quality circulars.",
    },
  ],
  whatsapp_summary: "BreatheRoute Clean Air Plan",
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "gemini",
  cache_hit: true,
};

const SAMPLE_WEEKLY: WeeklyPlanResponse = {
  tagline: "BreatheRoute: plan your family's cleaner-air day.",
  location_name: "Bengaluru (Indiranagar)",
  days: [
    {
      day_label: "Mon",
      date: "2026-11-30",
      expected_aqi: 260,
      band: "poor",
      key_focus: "Keep doors closed in morning rush.",
      commute_plan: "Use metro transit.",
      indoor_window: "14:00 - 16:00",
      impact_summary: "32% indoor PM2.5 reduction (Sealed windows)",
    },
  ],
  weekly_co2_saved_kg: 12.6,
  weekly_exposure_reduction_pct: 58.0,
  planner_steps: ["get_forecast('Bengaluru') -> 7-day AQI outlook"],
  medical_disclaimer: "This is general guidance, not medical advice.",
  generation_mode: "demo",
};

describe("BreatheRoute Component Coverage & Error States", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("handles OnboardingForm member toggles, field selects, and callbacks", () => {
    const t = getTranslations("en");
    const onChange = vi.fn();
    const onBack = vi.fn();
    const onSubmit = vi.fn();
    render(
      <OnboardingForm
        profile={BASE_PROFILE}
        loading={false}
        t={t}
        onChange={onChange}
        onBack={onBack}
        onSubmit={onSubmit}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: t.profile.members.kids }));
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ members: ["asthma_sensitive"] })
    );

    fireEvent.click(screen.getByRole("button", { name: t.profile.members.pets }));
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ members: ["kids", "asthma_sensitive", "pets"] })
    );

    fireEvent.change(screen.getByLabelText(t.profile.commuteLabel), { target: { value: "car" } });
    fireEvent.change(screen.getByLabelText(t.profile.homeLabel), {
      target: { value: "independent_house" },
    });
    fireEvent.change(screen.getByLabelText(t.profile.cookingLabel), {
      target: { value: "biomass" },
    });
    fireEvent.change(screen.getByLabelText(t.profile.budgetLabel), { target: { value: "high" } });
    fireEvent.change(screen.getByRole("slider"), { target: { value: "320" } });

    expect(onChange).toHaveBeenCalledTimes(7);

    fireEvent.click(screen.getByRole("button", { name: t.profile.backBtn }));
    fireEvent.click(screen.getByRole("button", { name: t.profile.generateBtn }));
    expect(onBack).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("renders WeeklyPlanView generate trigger, loading state, and 7-day forecast cards", () => {
    const t = getTranslations("en");
    const onGenerate = vi.fn();
    const { rerender } = render(
      <WeeklyPlanView weekly={null} loading={true} t={t} onGenerate={onGenerate} />
    );
    expect(screen.getByRole("button", { name: "..." })).toBeDisabled();

    rerender(
      <WeeklyPlanView weekly={SAMPLE_WEEKLY} loading={false} t={t} onGenerate={onGenerate} />
    );
    fireEvent.click(screen.getByRole("button", { name: t.weekly.loadBtn }));
    expect(onGenerate).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Mon \(2026-11-30\)/)).toBeInTheDocument();
    expect(screen.getByText(/AQI 260/)).toBeInTheDocument();
    expect(screen.getByText(/14:00 - 16:00/)).toBeInTheDocument();
  });

  it("validates VisionCheck missing file, shows API failure alerts, and renders findings", async () => {
    const t = getTranslations("en");
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(<VisionCheck location="Bengaluru" profile={BASE_PROFILE} t={t} />);

    fireEvent.click(screen.getByRole("button", { name: t.vision.uploadBtn }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /select a JPEG, PNG, or WebP photo/i
    );

    const file = new File([new Uint8Array([1, 2, 3])], "room.jpg", { type: "image/jpeg" });
    fireEvent.change(screen.getByLabelText(t.vision.heading, { selector: "input" }), {
      target: { files: [file] },
    });
    fireEvent.change(screen.getByPlaceholderText(t.vision.notePlaceholder), {
      target: { value: "Balcony window" },
    });

    fetchSpy.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Unsupported photo" }), { status: 400 })
    );
    fireEvent.click(screen.getByRole("button", { name: t.vision.uploadBtn }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unsupported photo");

    fetchSpy.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          scene_type: "bedroom",
          summary: "Seal gap under wooden balcony door.",
          findings: [
            {
              issue: "Gap at balcony frame",
              severity: "high",
              fix: "Apply foam weather-strip.",
              cost_tier: "low",
            },
          ],
          exif_stripped: true,
          medical_disclaimer: "General guidance only.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    fireEvent.click(screen.getByRole("button", { name: t.vision.uploadBtn }));
    await waitFor(() => {
      expect(screen.getByText("Seal gap under wooden balcony door.")).toBeInTheDocument();
    });
    expect(screen.getByText(t.vision.exifBadge)).toBeInTheDocument();
    expect(screen.getByText("Gap at balcony frame")).toBeInTheDocument();
  });

  it("handles SharePlanModal print, clipboard copy/failure, and PNG card download", async () => {
    const t = getTranslations("en");
    const onClose = vi.fn();
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const writeTextSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextSpy },
      configurable: true,
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ image_base64: "AQID", mime_type: "image/png" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(<SharePlanModal plan={FULL_PLAN} language="en" t={t} onClose={onClose} />);

    fireEvent.click(screen.getByRole("button", { name: t.share.printBtn }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: t.share.copyWaBtn }));
    expect(await screen.findByRole("button", { name: t.share.copied })).toBeInTheDocument();
    expect(writeTextSpy).toHaveBeenCalledWith(FULL_PLAN.whatsapp_summary);

    fireEvent.click(screen.getByRole("button", { name: t.share.downloadCardBtn }));
    expect(
      await screen.findByAltText("BreatheRoute Clean Air Plan Shareable Card")
    ).toBeInTheDocument();
    expect(clickSpy).toHaveBeenCalledTimes(1);

    writeTextSpy.mockRejectedValueOnce(new Error("Clipboard denied"));
    fireEvent.click(screen.getByRole("button", { name: t.share.copied }));
    await waitFor(() => {
      expect(writeTextSpy).toHaveBeenCalledTimes(2);
    });

    fireEvent.click(screen.getByRole("button", { name: t.share.closeBtn }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders DailyPlanView Read Aloud unavailable fallback, alerts, citations, and Share action", async () => {
    const t = getTranslations("en");
    const onOpenShare = vi.fn();
    Object.defineProperty(window, "speechSynthesis", {
      value: {
        getVoices: () => [],
        speak: vi.fn(),
        cancel: vi.fn(),
      },
      configurable: true,
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          audio_base64: null,
          mime_type: "audio/wav",
          use_browser_tts: false,
          language: "en",
          text: "",
          unavailable_reason: "Voice synthesis temporarily offline.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <DailyPlanView
        plan={FULL_PLAN}
        profile={BASE_PROFILE}
        language="en"
        t={t}
        onOpenShare={onOpenShare}
      />
    );

    expect(screen.getByText(t.plan.cachedBadge)).toBeInTheDocument();
    expect(screen.getByText(/Keep rescue inhalers ready/)).toBeInTheDocument();
    expect(screen.getByText("CAQM Portal")).toBeInTheDocument();
    expect(screen.getByText(/CPCB GRAP Guidelines/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.plan.readAloudBtn }));
    expect(await screen.findByText("Voice synthesis temporarily offline.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.plan.shareBtn }));
    expect(onOpenShare).toHaveBeenCalledTimes(1);
  });

  it("covers ChatMessageList typing dots, emergency alert, Read Reply, and citations", () => {
    const t = getTranslations("en");
    const onReadReply = vi.fn();
    const { rerender } = render(
      <ChatMessageList messages={[]} speakingMsgId={null} t={t} onReadReply={onReadReply} />
    );
    expect(screen.getByText(t.vayu.emptyHistory)).toBeInTheDocument();

    const messages: ChatMessage[] = [
      { id: "u-1", role: "user", text: "What filter helps?" },
      { id: "a-1", role: "assistant", text: "", streaming: true },
      {
        id: "a-2",
        role: "assistant",
        text: "Run a HEPA H13 purifier continuously.",
        escalateToDoctor: true,
        kbCitations: [
          {
            source_id: "kb-hepa-01",
            title: "HEPA CADR Sizing",
            excerpt: "Target 4.8 ACH.",
            source_type: "curated_kb",
          },
        ],
        searchCitations: [
          {
            source_id: "web-1",
            title: "CPCB Advisory",
            excerpt: "Daily bulletin.",
            source_type: "web_search",
            url: "https://airquality.cpcb.gov.in/",
          },
        ],
      },
    ];
    rerender(
      <ChatMessageList messages={messages} speakingMsgId="a-2" t={t} onReadReply={onReadReply} />
    );

    expect(screen.getByRole("status", { name: t.vayu.typing })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(t.chat.emergencyBanner);
    expect(screen.getByText("CPCB Advisory")).toHaveAttribute(
      "href",
      "https://airquality.cpcb.gov.in/"
    );
    fireEvent.click(screen.getByRole("button", { name: t.chat.stopReplyBtn }));
    expect(onReadReply).toHaveBeenCalledWith(messages[2]);
  });

  it("covers LocationPicker GPS errors, relative timestamps, and App GPS flow deterministically", async () => {
    const t = getTranslations("en");
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-29T12:00:00.000Z"));
    expect(formatRelativeUpdated("2026-11-29T11:59:45.000Z", t)).toBe(t.aqi.updatedJustNow);
    expect(formatRelativeUpdated("2026-11-29T09:50:00.000Z", t)).toBe(
      t.aqi.updatedHoursAgo.replace("{n}", "2")
    );
    expect(formatRelativeUpdated("not-a-timestamp", t)).toContain("not-a-timestamp");
    vi.useRealTimers();

    const onFetch = vi.fn();
    const onUseOther = vi.fn();
    render(
      <LocationPicker
        location="Bengaluru"
        aqi={null}
        lastCheckedOther={{ ...SAMPLE_AQI, location_name: "Delhi", band: "good", aqi: 42 }}
        lastCheckedOtherQuery="Delhi"
        loading={false}
        error="Lookup failed"
        language="en"
        t={t}
        onLocationChange={vi.fn()}
        onFetchLocation={onFetch}
        onUseOtherLocation={onUseOther}
        onUseGps={vi.fn()}
        onNext={vi.fn()}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: t.location.retryBtn }));
    expect(onFetch).toHaveBeenCalledWith("Bengaluru", true);
    fireEvent.click(
      screen.getByRole("button", {
        name: t.location.useOtherTemplate.replace("{location}", "Delhi"),
      })
    );
    expect(onUseOther).toHaveBeenCalledTimes(1);

    render(
      <AtAGlanceCard
        aqi={{ ...SAMPLE_AQI, band: "good", aqi: 42 }}
        profile={BASE_PROFILE}
        purifier={FULL_PLAN.purifier_sizing}
        t={t}
      />
    );
    expect(screen.getAllByText(t.glance.status.yes).length).toBeGreaterThan(0);

    render(<AQIBanner aqi={{ ...SAMPLE_AQI, source: "cache" }} language="en" t={t} />);
    expect(screen.getByText(new RegExp(t.aqi.sources.cache))).toBeInTheDocument();
  });

  it("handles App GPS denied state cleanly", async () => {
    const t = getTranslations("en");
    Object.defineProperty(navigator, "geolocation", {
      value: {
        getCurrentPosition: (_ok: PositionCallback, err: PositionErrorCallback) =>
          err({
            code: 1,
            message: "Denied",
            PERMISSION_DENIED: 1,
            POSITION_UNAVAILABLE: 2,
            TIMEOUT: 3,
          } as GeolocationPositionError),
      },
      configurable: true,
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_AQI), { status: 200 })
    );
    render(<App />);
    await screen.findByText("Bengaluru (Indiranagar)");
    fireEvent.click(screen.getByRole("button", { name: t.location.gpsBtn }));
    expect(await screen.findByText(t.location.gpsDenied)).toBeInTheDocument();
  });

  it("covers AtAGlanceCard bands, API MIME/error paths, storage guards, and chat prompt helpers", async () => {
    const t = getTranslations("en");
    const adultProfile: HouseholdProfile = {
      ...BASE_PROFILE,
      members: [],
      commute_mode: "work_from_home",
    };

    render(
      <AtAGlanceCard
        aqi={{ ...SAMPLE_AQI, band: "satisfactory", aqi: 75 }}
        profile={adultProfile}
        purifier={FULL_PLAN.purifier_sizing}
        t={t}
      />
    );
    render(
      <AtAGlanceCard
        aqi={{ ...SAMPLE_AQI, band: "moderate", aqi: 155 }}
        profile={adultProfile}
        purifier={FULL_PLAN.purifier_sizing}
        t={t}
      />
    );
    render(
      <AtAGlanceCard
        aqi={{ ...SAMPLE_AQI, band: "poor", aqi: 245 }}
        profile={BASE_PROFILE}
        purifier={FULL_PLAN.purifier_sizing}
        t={t}
      />
    );
    expect(screen.getAllByText(t.glance.status.careful).length).toBeGreaterThan(0);

    expect(getStepSuggestedQuestions("location", t)).toHaveLength(2);
    expect(getStepSuggestedQuestions("profile", t)).toHaveLength(2);
    expect(getStepSuggestedQuestions("plan", t)).toHaveLength(2);
    const locMin = buildMinimalChatProfile(BASE_PROFILE, "location", "Can kids stay in room?");
    expect(locMin.members).toEqual(BASE_PROFILE.members);
    expect(locMin.room_area_sqft).toBe(BASE_PROFILE.room_area_sqft);
    const profMin = buildMinimalChatProfile(BASE_PROFILE, "profile", "Commute tips?");
    expect(profMin.commute_mode).toBe(BASE_PROFILE.commute_mode);

    saveLastPlan(FULL_PLAN);
    expect(loadLastPlan()?.aqi_data.aqi).toBe(FULL_PLAN.aqi_data.aqi);
    clearLastPlan();
    expect(loadLastPlan()).toBeNull();
    localStorage.setItem("breatheroute_last_plan_v1", "{bad-json");
    expect(loadLastPlan()).toBeNull();

    const setSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });
    const rmSpy = vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });
    saveLastPlan(FULL_PLAN);
    clearLastPlan();
    setSpy.mockRestore();
    rmSpy.mockRestore();

    const fetchSpy = vi.spyOn(globalThis, "fetch");
    for (const mime of ["audio/mp4", "audio/ogg", "audio/wav", ""]) {
      fetchSpy.mockResolvedValueOnce(
        new Response(JSON.stringify({ transcript: "ok", detected_language: "en" }), { status: 200 })
      );
      const tr = await transcribeAudioFile(new Blob(["abc"], { type: mime }), "en");
      expect(tr.transcript).toBe("ok");
    }

    fetchSpy.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Bad coordinates" }), { status: 422 })
    );
    await expect(fetchAQI({ lat: 28.61, lon: 77.21 })).rejects.toThrow("Bad coordinates");

    fetchSpy.mockResolvedValueOnce(new Response("Gateway down", { status: 502 }));
    await expect(fetchAQI({ query: "Delhi", refresh: true })).rejects.toThrow("HTTP 502");

    fetchSpy.mockResolvedValueOnce(new Response("Unavailable", { status: 503 }));
    await expect(
      streamChatQuestion(
        {
          question: "Hi",
          location: "Delhi",
          current_aqi: 300,
          current_step: "plan",
          has_valid_aqi: true,
          profile: { language: "en" },
          include_web_grounding: false,
        },
        { onMetadata: vi.fn(), onChunk: vi.fn(), onDone: vi.fn() },
        new AbortController().signal
      )
    ).rejects.toThrow("Chat stream error (503)");

    const abortErr = new ApiRequestError("Timed out", "timeout");
    expect(localizeApiError(abortErr, t)).toBe(t.location.timeoutError);
    expect(localizeApiError(new TypeError("Failed to fetch"), t)).toBe(t.location.networkError);
  });

  it("covers ChatAssistant stop streaming, error alert, clear chat, backdrop close, and Read Reply", async () => {
    const t = getTranslations("en");
    const onOpenChange = vi.fn();

    let chatCall = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).includes("/api/v1/voice/speak")) {
        return new Response(
          JSON.stringify({
            audio_base64: null,
            mime_type: "audio/wav",
            use_browser_tts: false,
            language: "en",
            text: "",
            unavailable_reason: "No audio",
          }),
          { status: 200 }
        );
      }
      chatCall += 1;
      if (chatCall === 1) {
        return await new Promise<Response>(() => {
          // Leave first stream pending until Stop is clicked.
        });
      }
      return new Response("Internal error", { status: 500 });
    });

    function StatefulChat() {
      const [messages, setMessages] = useState<ChatMessage[]>([
        { id: "a-init", role: "assistant", text: "Keep windows closed." },
      ]);
      return (
        <ChatAssistant
          isOpen
          onOpenChange={onOpenChange}
          currentStep="plan"
          location="Bengaluru"
          validAqi={SAMPLE_AQI}
          profile={BASE_PROFILE}
          messages={messages}
          onMessagesChange={setMessages}
          t={t}
        />
      );
    }

    render(<StatefulChat />);

    fireEvent.click(screen.getByRole("button", { name: t.chat.readReplyBtn }));
    fireEvent.click(screen.getByRole("checkbox", { name: t.chat.webToggle }));

    const input = screen.getByPlaceholderText(t.chat.placeholder);
    fireEvent.change(input, { target: { value: "Stay indoors?" } });
    fireEvent.click(screen.getByRole("button", { name: t.chat.sendBtn }));
    fireEvent.click(await screen.findByRole("button", { name: t.chat.stopBtn }));

    fireEvent.change(input, { target: { value: "Second question?" } });
    fireEvent.click(screen.getByRole("button", { name: t.chat.sendBtn }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.vayu.clearBtn }));
    expect(screen.getByText(t.vayu.emptyHistory)).toBeInTheDocument();

    const scrim = document.querySelector(".vayu-backdrop-scrim");
    expect(scrim).not.toBeNull();
    fireEvent.click(scrim as HTMLElement);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("covers App Step 3 language refresh, retry AQI, Weekly error, and GPS success", async () => {
    const t = getTranslations("en");
    Object.defineProperty(navigator, "geolocation", {
      value: {
        getCurrentPosition: (ok: PositionCallback) =>
          ok({
            coords: { latitude: 12.9716, longitude: 77.5946 },
          } as GeolocationPosition),
      },
      configurable: true,
    });
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      const u = String(url);
      if (u.includes("/api/v1/aqi")) {
        return new Response(JSON.stringify({ ...SAMPLE_AQI, is_fallback: true }), { status: 200 });
      }
      if (u.includes("/api/v1/plan/weekly")) {
        return new Response(JSON.stringify({ detail: "Weekly failed" }), { status: 500 });
      }
      if (u.includes("/api/v1/plan")) {
        return new Response(
          JSON.stringify({ ...FULL_PLAN, aqi_data: { ...SAMPLE_AQI, is_fallback: true } }),
          { status: 200 }
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(<App />);
    await screen.findByText("Bengaluru (Indiranagar)");
    fireEvent.click(screen.getByRole("button", { name: t.location.gpsBtn }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("lat=12.97"),
        expect.anything()
      )
    );

    fireEvent.click(screen.getByRole("button", { name: t.location.nextBtn }));
    fireEvent.click(screen.getByRole("button", { name: t.profile.generateBtn }));
    await screen.findByText(FULL_PLAN.headline);

    fireEvent.click(screen.getByRole("button", { name: t.aqi.retryBtn }));
    fireEvent.change(screen.getByLabelText(t.controls.language), { target: { value: "hi" } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    const hiT = getTranslations("hi");
    fireEvent.click(screen.getByRole("tab", { name: hiT.tabs.weekly }));
    fireEvent.click(await screen.findByRole("button", { name: hiT.weekly.loadBtn }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
