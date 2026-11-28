import { beforeEach, describe, expect, it } from "vitest";
import en from "../i18n/en.json";
import hi from "../i18n/hi.json";
import ml from "../i18n/ml.json";
import mr from "../i18n/mr.json";
import ta from "../i18n/ta.json";
import te from "../i18n/te.json";
import { ASSISTANT_NAME, BRAND_NAME, SUPPORTED_LANGUAGES } from "../i18n";
import { loadProfile, normalizeStoredLanguage } from "../services/storage";

function collectLeafEntries(obj: unknown, prefix = ""): Array<[string, string]> {
  if (Array.isArray(obj)) {
    return [[`${prefix}[] (len=${obj.length})`, JSON.stringify(obj)]];
  }
  if (obj && typeof obj === "object") {
    return Object.entries(obj as Record<string, unknown>).flatMap(([k, v]) =>
      collectLeafEntries(v, prefix ? `${prefix}.${k}` : k)
    );
  }
  return [[prefix, String(obj ?? "")]];
}

describe("6-language i18n parity and localStorage migration", () => {
  const enEntries = collectLeafEntries(en);
  const enPaths = enEntries.map(([k]) => k).sort();
  const locales = [
    ["hi", hi],
    ["ta", ta],
    ["te", te],
    ["mr", mr],
    ["ml", ml],
  ] as const;

  beforeEach(() => {
    localStorage.clear();
  });

  it.each(locales)("%s.json matches en.json keys with no missing or extra keys", (_code, dict) => {
    const entries = collectLeafEntries(dict);
    const paths = entries.map(([k]) => k).sort();
    expect(paths).toEqual(enPaths);
    for (const [, val] of entries) {
      expect(val.trim().length).toBeGreaterThan(0);
    }
    expect(dict.appName).toBe(BRAND_NAME);
    expect(dict.tagline).toContain(BRAND_NAME);
    expect(dict.vayu.askButton).toContain(ASSISTANT_NAME);
    expect(dict.vayu.title).toContain(ASSISTANT_NAME);
    expect(dict.vayu.title).toContain(BRAND_NAME);
    expect(dict.vayu.suggestions.step1a).toContain("AQI");
    for (const removedKey of ["detailLevel", "simple", "detailed", "kid_friendly"]) {
      expect(Object.prototype.hasOwnProperty.call(dict.controls, removedKey)).toBe(false);
    }
  });

  it("keeps Vayu and BreatheRoute unchanged and removes tone keys in en.json", () => {
    expect(en.appName).toBe(BRAND_NAME);
    expect(en.vayu.askButton).toContain(ASSISTANT_NAME);
    expect(en.vayu.title).toContain(BRAND_NAME);
    expect(en.vayu.suggestions.step1a).toContain("AQI");
    for (const removedKey of ["detailLevel", "simple", "detailed", "kid_friendly"]) {
      expect(Object.prototype.hasOwnProperty.call(en.controls, removedKey)).toBe(false);
    }
  });

  it("exposes all 6 languages in native script", () => {
    expect(SUPPORTED_LANGUAGES.map((l) => l.code)).toEqual(["en", "hi", "ta", "te", "mr", "ml"]);
    expect(SUPPORTED_LANGUAGES.map((l) => l.nativeLabel)).toEqual([
      "English",
      "हिन्दी",
      "தமிழ்",
      "తెలుగు",
      "मराठी",
      "മലയാളം",
    ]);
  });

  it("migrates legacy stored language values cleanly without crashing", () => {
    const legacyCode = ["hing", "lish"].join("");
    expect(normalizeStoredLanguage(legacyCode)).toBe("hi");
    expect(normalizeStoredLanguage("unknown_lang")).toBe("en");
    expect(normalizeStoredLanguage("ta")).toBe("ta");

    localStorage.setItem(
      "breatheroute.profile.v1",
      JSON.stringify({
        language: legacyCode,
        budget: "low",
        detail_level: "kid_friendly",
        tone: "simple",
      })
    );
    const migrated = loadProfile();
    expect(migrated.language).toBe("hi");
    expect(migrated.budget).toBe("low");
    expect("detail_level" in migrated).toBe(false);
    expect("tone" in migrated).toBe(false);
    const persistedAfterLoad = JSON.parse(localStorage.getItem("breatheroute.profile.v1") || "{}");
    expect("detail_level" in persistedAfterLoad).toBe(false);
    expect("tone" in persistedAfterLoad).toBe(false);

    localStorage.setItem("breatheroute.profile.v1", JSON.stringify({ language: "xx-bad" }));
    expect(loadProfile().language).toBe("en");
  });
});
