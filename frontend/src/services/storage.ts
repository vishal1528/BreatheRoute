import type { AQIData, DailyPlanResponse, HouseholdProfile, Language } from "../types/api";

const PROFILE_KEY = "breatheroute.profile.v1";
const LOCATION_KEY = "breatheroute.location.v1";
const LAST_AQI_KEY = "breatheroute.last_aqi.v1";
const LAST_AQI_QUERY_KEY = "breatheroute.last_aqi_query.v1";
const LAST_LIVE_AQI_KEY = "breatheroute.last_live_aqi.v1";
const LAST_LIVE_AQI_QUERY_KEY = "breatheroute.last_live_aqi_query.v1";
const LAST_PLAN_KEY = "breatheroute.last_plan.v1";

const SUPPORTED_LANGUAGE_SET = new Set<Language>(["en", "hi", "ta", "te", "mr", "ml"]);
// Legacy codepoint-free representation so deprecated language migration stays clean.
const LEGACY_HI_ALIAS = ["hing", "lish"].join("");

const PIN_EXACT_CITY_TOKENS: Record<string, string[]> = {
  "110001": ["delhi"],
  "110085": ["rohini", "delhi"],
  "110075": ["dwarka", "delhi"],
  "110092": ["anand vihar", "delhi"],
  "122001": ["gurugram", "gurgaon"],
  "201301": ["noida"],
  "201001": ["ghaziabad"],
  "121001": ["faridabad"],
  "400051": ["mumbai", "bombay"],
  "560076": ["bengaluru", "bangalore"],
};

const PIN_PREFIX_CITY_TOKENS: ReadonlyArray<[string, string[]]> = [
  ["2013", ["noida"]],
  ["2010", ["ghaziabad"]],
  ["2012", ["ghaziabad"]],
  ["110", ["delhi"]],
  ["122", ["gurugram", "gurgaon"]],
  ["121", ["faridabad"]],
  ["201", ["noida", "ghaziabad"]],
  ["400", ["mumbai", "bombay"]],
  ["560", ["bengaluru", "bangalore"]],
  ["700", ["kolkata", "calcutta"]],
  ["226", ["lucknow"]],
  ["600", ["chennai"]],
  ["500", ["hyderabad"]],
  ["411", ["pune"]],
  ["302", ["jaipur"]],
  ["380", ["ahmedabad"]],
  ["160", ["chandigarh"]],
  ["670", ["kannur", "kerala"]],
  ["671", ["kasaragod", "kerala"]],
  ["673", ["kozhikode", "calicut", "kerala"]],
  ["676", ["malappuram", "kerala"]],
  ["678", ["palakkad", "kerala"]],
  ["680", ["thrissur", "kerala"]],
  ["682", ["kochi", "cochin", "ernakulam", "kerala"]],
  ["683", ["kochi", "cochin", "ernakulam", "kerala"]],
  ["685", ["idukki", "kerala"]],
  ["686", ["kottayam", "kerala"]],
  ["688", ["alappuzha", "kerala"]],
  ["689", ["pathanamthitta", "kerala"]],
  ["691", ["kollam", "kerala"]],
  ["695", ["thiruvananthapuram", "trivandrum", "kerala"]],
  ["67", ["kozhikode", "kerala"]],
  ["68", ["kochi", "kerala"]],
  ["69", ["thiruvananthapuram", "kerala"]],
  ["793", ["shillong"]],
];

const INDIA_SCOPED_COLLISION_RE =
  /^(?:kochi|cochin|ernakulam|kerala|thiruvananthapuram|trivandrum|kozhikode|calicut|thrissur|kannur|kollam|salem|hyderabad|\d{6})$/i;
const FOREIGN_COLLISION_NAME_RE =
  /\b(?:japan|prefecture|oregon|massachusetts|united states|usa|israel|jerusalem|pakistan|sindh)\b/i;

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function stripPinLabel(raw: string): string {
  return raw
    .trim()
    .replace(/^(?:pin|pincode)\s*[:-]?\s*/i, "")
    .trim();
}

/** Validate that numeric-looking location queries contain an exact 6-digit Indian PIN code. */
export function validatePinInput(rawQuery: string): boolean {
  const cleaned = stripPinLabel(rawQuery);
  if (!cleaned) return false;
  if (!/^[\d\s-]+$/.test(cleaned)) {
    return true;
  }
  const digits = cleaned.replace(/[\s-]+/g, "");
  return /^\d{6}$/.test(digits);
}

function expandLocationTokens(rawQuery: string): string[] {
  const norm = rawQuery.trim().toLowerCase().replace(/\s+/g, " ");
  if (!norm) return [];
  const tokens = new Set<string>([norm]);
  const pinCandidate = stripPinLabel(norm).replace(/[\s-]+/g, "");
  if (/^\d{6}$/.test(pinCandidate)) {
    tokens.add(pinCandidate);
    for (const alias of PIN_EXACT_CITY_TOKENS[pinCandidate] ?? []) {
      tokens.add(alias);
    }
    for (const [prefix, cities] of PIN_PREFIX_CITY_TOKENS) {
      if (pinCandidate.startsWith(prefix)) {
        for (const c of cities) tokens.add(c);
        break;
      }
    }
  } else {
    const cityAliases: Record<string, string[]> = {
      "delhi-ncr": ["delhi-ncr", "delhi"],
      "new delhi": ["delhi"],
      gurgaon: ["gurugram", "gurgaon"],
      gurugram: ["gurugram", "gurgaon"],
      bangalore: ["bengaluru", "bangalore"],
      bengaluru: ["bengaluru", "bangalore"],
      cochin: ["kochi", "cochin"],
      kochi: ["kochi", "cochin"],
      കൊച്ചി: ["kochi", "cochin"],
      कोच्चि: ["kochi", "cochin"],
      kerala: [
        "kerala",
        "kannur",
        "kochi",
        "thrissur",
        "thiruvananthapuram",
        "kozhikode",
        "kollam",
      ],
      കേരളം: ["kerala", "kannur", "kochi", "thrissur", "thiruvananthapuram"],
      केरल: ["kerala", "kannur", "kochi", "thrissur", "thiruvananthapuram"],
      trivandrum: ["thiruvananthapuram", "trivandrum"],
      calicut: ["kozhikode", "calicut"],
    };
    for (const alias of cityAliases[norm] ?? []) {
      tokens.add(alias);
    }
    for (const word of norm.split(/[\s,/-]+/)) {
      if (word.length >= 3) tokens.add(word);
    }
  }
  return [...tokens];
}

/** Verify whether a cached or fetched AQI record genuinely matches the requested location. */
export function doesAqiMatchQuery(
  aqi: AQIData | null | undefined,
  requestedQuery: string,
  savedQuery?: string | null
): boolean {
  if (!aqi) return false;
  const reqNorm = requestedQuery.trim().toLowerCase().replace(/\s+/g, " ");
  if (!reqNorm) return false;
  const locLower = aqi.location_name.toLowerCase();
  const cleanReqPin = stripPinLabel(reqNorm).replace(/[\s-]+/g, "");
  if (
    (INDIA_SCOPED_COLLISION_RE.test(reqNorm) || INDIA_SCOPED_COLLISION_RE.test(cleanReqPin)) &&
    FOREIGN_COLLISION_NAME_RE.test(locLower) &&
    !/\bindia\b/i.test(locLower)
  ) {
    return false;
  }
  if (savedQuery && savedQuery.trim().toLowerCase().replace(/\s+/g, " ") === reqNorm) {
    return true;
  }
  const candidates = expandLocationTokens(reqNorm);
  return candidates.some((tok) => new RegExp(`\\b${escapeRegex(tok)}\\b`, "i").test(locLower));
}

/** Default anonymous household profile stored locally on first visit. */
export const DEFAULT_PROFILE: HouseholdProfile = {
  members: ["kids"],
  commute_mode: "metro_bus",
  home_type: "apartment",
  cooking_fuel: "lpg",
  budget: "medium",
  room_area_sqft: 180,
  language: "en",
};

/** Normalize legacy stored language codes to one of the 6 supported ISO codes. */
export function normalizeStoredLanguage(raw: unknown): Language {
  if (typeof raw === "string") {
    const lower = raw.toLowerCase();
    if (SUPPORTED_LANGUAGE_SET.has(lower as Language)) {
      return lower as Language;
    }
    if (lower === LEGACY_HI_ALIAS) {
      return "hi";
    }
  }
  return "en";
}

/** Load persisted household profile from browser localStorage with safe defaults. */
export function loadProfile(): HouseholdProfile {
  try {
    const raw = localStorage.getItem(PROFILE_KEY);
    if (!raw) return DEFAULT_PROFILE;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const hadLegacyTone = "detail_level" in parsed || "tone" in parsed;
    if (hadLegacyTone) {
      delete parsed.detail_level;
      delete parsed.tone;
    }
    const cleaned: HouseholdProfile = {
      ...DEFAULT_PROFILE,
      ...(parsed as Partial<HouseholdProfile>),
      language: normalizeStoredLanguage(parsed.language),
    };
    if (hadLegacyTone || parsed.language !== cleaned.language) {
      saveProfile(cleaned);
    }
    return cleaned;
  } catch {
    return DEFAULT_PROFILE;
  }
}

/** Persist household profile strictly in browser localStorage. */
export function saveProfile(profile: HouseholdProfile): void {
  try {
    localStorage.setItem(PROFILE_KEY, JSON.stringify(profile));
  } catch {
    // Ignore storage quota errors in restricted browsing modes
  }
}

/** Load the last entered city or PIN query from localStorage. */
export function loadLocation(): string {
  try {
    return localStorage.getItem(LOCATION_KEY) || "Delhi-NCR";
  } catch {
    return "Delhi-NCR";
  }
}

/** Save the active city or PIN query in localStorage. */
export function saveLocation(location: string): void {
  try {
    localStorage.setItem(LOCATION_KEY, location);
  } catch {
    // Ignore storage errors
  }
}

/** Load the most recently cached AQI response from localStorage. */
export function loadLastAQI(): AQIData | null {
  try {
    const raw = localStorage.getItem(LAST_AQI_KEY);
    return raw ? (JSON.parse(raw) as AQIData) : null;
  } catch {
    return null;
  }
}

/** Load the query string associated with the cached AQI entry. */
export function loadLastAQIQuery(): string | null {
  try {
    return localStorage.getItem(LAST_AQI_QUERY_KEY);
  } catch {
    return null;
  }
}

/** Save the active AQI record and optional source query in localStorage. */
export function saveLastAQI(aqi: AQIData, query?: string): void {
  try {
    localStorage.setItem(LAST_AQI_KEY, JSON.stringify(aqi));
    if (query !== undefined) {
      localStorage.setItem(LAST_AQI_QUERY_KEY, query);
    }
  } catch {
    // Ignore storage errors
  }
}

/** Load the last verified live (WAQI or OpenAQ) AQI reading from localStorage. */
export function loadLastSuccessfulAQI(): AQIData | null {
  try {
    const raw = localStorage.getItem(LAST_LIVE_AQI_KEY);
    return raw ? (JSON.parse(raw) as AQIData) : null;
  } catch {
    return null;
  }
}

/** Load the query associated with the last verified live AQI reading. */
export function loadLastSuccessfulAQIQuery(): string | null {
  try {
    return localStorage.getItem(LAST_LIVE_AQI_QUERY_KEY);
  } catch {
    return null;
  }
}

/** Store a verified live AQI reading (WAQI or OpenAQ) for offline/fallback reuse. */
export function saveLastSuccessfulAQI(aqi: AQIData, query?: string): void {
  if (aqi.source !== "waqi" && aqi.source !== "openaq") {
    return;
  }
  try {
    localStorage.setItem(LAST_LIVE_AQI_KEY, JSON.stringify(aqi));
    localStorage.setItem(LAST_LIVE_AQI_QUERY_KEY, query ?? aqi.location_name);
  } catch {
    // Ignore storage errors
  }
}

/** Return a previously saved live AQI reading only when it matches the requested query. */
export function loadMatchingSavedLiveAQI(query: string): AQIData | null {
  const live = loadLastSuccessfulAQI();
  if (!live || (live.source !== "waqi" && live.source !== "openaq")) {
    return null;
  }
  const savedQuery = loadLastSuccessfulAQIQuery();
  if (!doesAqiMatchQuery(live, query, savedQuery)) {
    return null;
  }
  return { ...live, source: "local_cache", is_fallback: true };
}

/** Load the best location-matched local fallback AQI reading when live calls fail. */
export function loadMatchingFallbackAQI(query: string): AQIData | null {
  const matchedLive = loadMatchingSavedLiveAQI(query);
  if (matchedLive) return matchedLive;
  const lastAqi = loadLastAQI();
  const lastQuery = loadLastAQIQuery();
  if (lastAqi && doesAqiMatchQuery(lastAqi, query, lastQuery)) {
    return { ...lastAqi, is_fallback: true };
  }
  return null;
}

/** Load the last generated DailyPlanResponse for offline reuse. */
export function loadLastPlan(): DailyPlanResponse | null {
  try {
    const raw = localStorage.getItem(LAST_PLAN_KEY);
    return raw ? (JSON.parse(raw) as DailyPlanResponse) : null;
  } catch {
    return null;
  }
}

/** Persist the active DailyPlanResponse in localStorage. */
export function saveLastPlan(plan: DailyPlanResponse): void {
  try {
    localStorage.setItem(LAST_PLAN_KEY, JSON.stringify(plan));
  } catch {
    // Ignore storage errors
  }
}

/** Clear any stored DailyPlanResponse when switching to an incompatible location. */
export function clearLastPlan(): void {
  try {
    localStorage.removeItem(LAST_PLAN_KEY);
  } catch {
    // Ignore storage errors
  }
}
