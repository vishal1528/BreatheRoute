import type { TranslationDict } from "../i18n";
import type {
  AQIData,
  CitationItem,
  DailyPlanResponse,
  HouseholdProfile,
  Language,
  PlanCardResponse,
  SpeakResponse,
  TranscribeResponse,
  VisionAnalysisResponse,
  WeeklyPlanResponse,
} from "../types/api";

/** Typed error wrapper distinguishing timeouts, network failures, and HTTP error payloads. */
export class ApiRequestError extends Error {
  readonly kind: "network" | "timeout" | "http";
  readonly status?: number;

  constructor(message: string, kind: "network" | "timeout" | "http", status?: number) {
    super(message);
    this.name = "ApiRequestError";
    this.kind = kind;
    this.status = status;
  }
}

/** Map raw fetch or HTTP exceptions into user-friendly localized UI strings. */
export function localizeApiError(err: unknown, t: TranslationDict): string {
  if (err instanceof ApiRequestError) {
    if (err.kind === "timeout") return t.location.timeoutError;
    if (err.kind === "network") return t.location.networkError;
    return err.message;
  }
  if (err instanceof Error) {
    if (/failed to fetch|networkerror|load failed|fetch/i.test(err.message)) {
      return t.location.networkError;
    }
    return err.message;
  }
  return t.location.networkError;
}

async function fetchJsonWithTimeout<T>(
  url: string,
  options: RequestInit = {},
  timeoutMs = 28000
): Promise<T> {
  const controller = new AbortController();
  let abortedByCaller = false;
  const externalSignal = options.signal;
  const onExternalAbort = () => {
    abortedByCaller = true;
    controller.abort();
  };
  if (externalSignal) {
    if (externalSignal.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }
    externalSignal.addEventListener("abort", onExternalAbort, { once: true });
  }
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let res: Response;
    try {
      res = await fetch(url, { ...options, signal: controller.signal });
    } catch (err) {
      if (abortedByCaller) {
        throw new DOMException("Aborted", "AbortError");
      }
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new ApiRequestError("Request timed out", "timeout");
      }
      throw new ApiRequestError("Network error while reaching BreatheRoute server", "network");
    }
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
      throw new ApiRequestError(
        (errBody as { detail?: string }).detail || `Request failed (${res.status})`,
        "http",
        res.status
      );
    }
    return (await res.json()) as T;
  } finally {
    window.clearTimeout(timer);
    externalSignal?.removeEventListener("abort", onExternalAbort);
  }
}

/** Fetch current AQI reading for a query or coarse GPS coordinates. */
export async function fetchAQI(params: {
  query?: string;
  lat?: number;
  lon?: number;
  refresh?: boolean;
}): Promise<AQIData> {
  const sp = new URLSearchParams();
  if (params.query) sp.set("query", params.query);
  if (params.lat !== undefined) sp.set("lat", String(params.lat));
  if (params.lon !== undefined) sp.set("lon", String(params.lon));
  if (params.refresh) sp.set("refresh", "true");
  return fetchJsonWithTimeout<AQIData>(`/api/v1/aqi?${sp.toString()}`);
}

/** Request personalized daily Clean Air Plan for the household profile. */
export async function generateDailyPlan(payload: {
  location: string;
  lat?: number;
  lon?: number;
  profile: HouseholdProfile;
}): Promise<DailyPlanResponse> {
  return fetchJsonWithTimeout<DailyPlanResponse>("/api/v1/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/** Request multi-step 7-day weekly air quality outlook and action plan. */
export async function generateWeeklyPlan(payload: {
  location: string;
  profile: HouseholdProfile;
}): Promise<WeeklyPlanResponse> {
  return fetchJsonWithTimeout<WeeklyPlanResponse>("/api/v1/plan/weekly", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/** Event callbacks invoked during Vayu SSE streaming responses. */
export interface StreamCallbacks {
  onMetadata: (meta: {
    kb_citations: CitationItem[];
    search_citations: CitationItem[];
    medical_disclaimer: string;
    escalate_to_doctor: boolean;
    blocked: boolean;
  }) => void;
  onChunk: (text: string) => void;
  onDone: (mode: string) => void;
}

/** Stream localized Vayu chat answer chunks over Server-Sent Events. */
export async function streamChatQuestion(
  payload: {
    question: string;
    location?: string | null;
    current_aqi?: number | null;
    current_step?: string;
    has_valid_aqi?: boolean;
    profile: Partial<HouseholdProfile> & { language: Language };
    include_web_grounding: boolean;
  },
  callbacks: StreamCallbacks,
  signal: AbortSignal
): Promise<void> {
  const res = await fetch("/api/v1/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`Chat stream error (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";

    for (const block of parts) {
      let eventName = "message";
      let dataLine = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        if (line.startsWith("data:")) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      const parsed = JSON.parse(dataLine) as Record<string, unknown>;
      if (eventName === "metadata") {
        callbacks.onMetadata(parsed as unknown as Parameters<StreamCallbacks["onMetadata"]>[0]);
      } else if (eventName === "chunk") {
        callbacks.onChunk(String(parsed.text || ""));
      } else if (eventName === "done") {
        callbacks.onDone(String(parsed.generation_mode || "demo"));
      }
    }
  }
}

/** Upload a room or outdoor photo for in-memory EXIF stripping and analysis. */
export async function analyzeRoomPhoto(params: {
  file: File;
  note: string;
  location: string;
  profile: HouseholdProfile;
}): Promise<VisionAnalysisResponse> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("note", params.note);
  form.append("location", params.location);
  form.append("language", params.profile.language);
  return fetchJsonWithTimeout<VisionAnalysisResponse>("/api/v1/vision/analyze", {
    method: "POST",
    body: form,
  });
}

/** Generate a shareable AQI-themed Clean Air Plan PNG card. */
export async function generatePlanCard(payload: {
  location: string;
  aqi: number;
  headline: string;
  top_actions: string[];
  impact_summary: string;
  language: Language;
}): Promise<PlanCardResponse> {
  return fetchJsonWithTimeout<PlanCardResponse>("/api/v1/plan/card", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/** Request backend-synthesized audio (Gemini TTS or gTTS fallback) for Read Aloud. */
export async function requestSpeechAudio(
  text: string,
  language: Language,
  signal?: AbortSignal
): Promise<SpeakResponse> {
  return fetchJsonWithTimeout<SpeakResponse>("/api/v1/voice/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, language }),
    ...(signal ? { signal } : {}),
  });
}

/** Upload recorded audio blob to transcribe spoken Vayu input. */
export async function transcribeAudioFile(
  file: Blob,
  language: Language
): Promise<TranscribeResponse> {
  const form = new FormData();
  const baseMime = (file.type || "audio/webm").split(";")[0].trim().toLowerCase();
  const ext = baseMime.includes("mp4")
    ? "mp4"
    : baseMime.includes("ogg")
      ? "ogg"
      : baseMime.includes("wav")
        ? "wav"
        : "webm";
  form.append("file", file, `voice.${ext}`);
  form.append("language_hint", language);
  return fetchJsonWithTimeout<TranscribeResponse>("/api/v1/voice/transcribe", {
    method: "POST",
    body: form,
  });
}
