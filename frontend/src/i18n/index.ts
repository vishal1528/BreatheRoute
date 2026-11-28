import en from "./en.json";
import hi from "./hi.json";
import ml from "./ml.json";
import mr from "./mr.json";
import ta from "./ta.json";
import te from "./te.json";
import type { Language } from "../types/api";

export const BRAND_NAME = "BreatheRoute";
export const ASSISTANT_NAME = "Vayu";

export type TranslationDict = typeof en;

export const SUPPORTED_LANGUAGES: Array<{
  code: Language;
  nativeLabel: string;
  speechLocale: string;
}> = [
  { code: "en", nativeLabel: "English", speechLocale: "en-IN" },
  { code: "hi", nativeLabel: "हिन्दी", speechLocale: "hi-IN" },
  { code: "ta", nativeLabel: "தமிழ்", speechLocale: "ta-IN" },
  { code: "te", nativeLabel: "తెలుగు", speechLocale: "te-IN" },
  { code: "mr", nativeLabel: "मराठी", speechLocale: "mr-IN" },
  { code: "ml", nativeLabel: "മലയാളം", speechLocale: "ml-IN" },
];

const DICTIONARIES: Record<Language, TranslationDict> = {
  en,
  hi,
  ta,
  te,
  mr,
  ml,
};

export function getTranslations(language: Language): TranslationDict {
  return DICTIONARIES[language] ?? en;
}
