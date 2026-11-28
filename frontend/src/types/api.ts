export type Language = "en" | "hi" | "ta" | "te" | "mr" | "ml";
export type HouseholdMember = "kids" | "elderly" | "asthma_sensitive" | "pets";
export type CommuteMode =
  | "walk_cycle"
  | "two_wheeler"
  | "car"
  | "metro_bus"
  | "work_from_home";
export type HomeType = "apartment" | "independent_house";
export type CookingFuel = "lpg" | "induction" | "biomass";
export type BudgetLevel = "low" | "medium" | "high";
export type AQIBand =
  | "good"
  | "satisfactory"
  | "moderate"
  | "poor"
  | "very_poor"
  | "severe";
export type ThemeBand = AQIBand | "neutral";
export type VayuStep = "location" | "profile" | "plan" | "weekly" | "vision" | "share";
export type CostTier = "free" | "low" | "higher";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  kbCitations?: CitationItem[];
  searchCitations?: CitationItem[];
  escalateToDoctor?: boolean;
  streaming?: boolean;
}

export interface HouseholdProfile {
  members: HouseholdMember[];
  commute_mode: CommuteMode;
  home_type: HomeType;
  cooking_fuel: CookingFuel;
  budget: BudgetLevel;
  room_area_sqft: number;
  language: Language;
}

export interface AQIData {
  location_name: string;
  aqi: number;
  band: AQIBand;
  band_label_en: string;
  band_label_hi: string;
  band_labels?: Record<string, string>;
  pm25: number | null;
  pm10: number | null;
  dominant_pollutant: string;
  source: "waqi" | "openaq" | "cache" | "local_cache" | "demo";
  observed_at: string;
  is_fallback: boolean;
  advisory_summary: string;
  grid_lat: number | null;
  grid_lon: number | null;
}

export interface ImpactMetric {
  action_id: string;
  exposure_reduction_pct: number;
  co2_saved_kg_per_week: number;
  pm25_saved_grams_per_week: number;
  assumption: string;
  source_reference: string;
  summary_line: string;
}

export interface RoutineItem {
  slot: "morning" | "afternoon" | "evening";
  time_window: string;
  title: string;
  guidance: string;
  action_id: string;
  priority_for_vulnerable: boolean;
  impact: ImpactMetric | null;
}

export interface IndoorHack {
  title: string;
  cost_tier: CostTier;
  estimated_cost_inr: string;
  steps: string;
  action_id: string;
  note: string | null;
  impact: ImpactMetric | null;
}

export interface SustainableAlternative {
  category: string;
  title: string;
  description: string;
  community_level: boolean;
  action_id: string;
  impact: ImpactMetric | null;
}

export interface PurifierRecommendation {
  room_area_sqft: number;
  recommended_cadr_m3_per_hr: number;
  min_ach: number;
  guidance: string;
}

export interface DailyPlanResponse {
  tagline: string;
  aqi_data: AQIData;
  headline: string;
  vulnerable_alert: string | null;
  routine: RoutineItem[];
  indoor_hacks: IndoorHack[];
  alternatives: SustainableAlternative[];
  purifier_sizing: PurifierRecommendation;
  total_estimated_exposure_reduction_pct: number;
  total_co2_saved_kg_per_week: number;
  citations: string[];
  search_advisories: Array<{ title: string; snippet: string; url: string }>;
  whatsapp_summary: string;
  medical_disclaimer: string;
  generation_mode: string;
  cache_hit: boolean;
}

export interface WeeklyDayPlan {
  day_label: string;
  date: string;
  expected_aqi: number;
  band: AQIBand;
  key_focus: string;
  commute_plan: string;
  indoor_window: string;
  impact_summary: string;
}

export interface WeeklyPlanResponse {
  tagline: string;
  location_name: string;
  days: WeeklyDayPlan[];
  weekly_co2_saved_kg: number;
  weekly_exposure_reduction_pct: number;
  planner_steps: string[];
  medical_disclaimer: string;
  generation_mode: string;
}

export interface CitationItem {
  source_id: string;
  title: string;
  excerpt: string;
  source_type: "curated_kb" | "web_search";
  url?: string | null;
}

export interface VisionFinding {
  issue: string;
  fix: string;
  cost_tier: CostTier;
  action_id?: string | null;
}

export interface VisionAnalysisResponse {
  scene_type: string;
  summary: string;
  findings: VisionFinding[];
  exif_stripped: boolean;
  medical_disclaimer: string;
  generation_mode: string;
}

export interface PlanCardResponse {
  tagline: string;
  mime_type: string;
  image_base64: string;
  generation_mode: string;
}

export interface SpeakResponse {
  audio_base64: string | null;
  mime_type: string;
  use_browser_tts: boolean;
  language: Language;
  text: string;
  unavailable_reason: string | null;
  generation_mode: string;
}

export interface TranscribeResponse {
  transcript: string;
  detected_language: string;
  generation_mode: string;
}
