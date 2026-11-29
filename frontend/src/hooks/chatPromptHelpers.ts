/** Step-specific suggested questions and minimal household profile slicing for Vayu. */

import type { TranslationDict } from "../i18n";
import type { HouseholdProfile, VayuStep } from "../types/api";

const FAMILY_KEYWORDS_RE =
  /kid|child|elder|asthma|pet|family|परिवार|बच्च|अरे|குடும்ப|குழந்தை|కుటుంబ|పిల్ల|कुटुंब|मुल|കുടുംബ|കുട്ടി/i;
const ROOM_KEYWORDS_RE = /room|purifier|hepa|cadr|sqft|कमरे|அறை|గది|खोली|മുറി/i;

let _msgSeq = 0;

/** Generate deterministic unique IDs for paired Vayu user and assistant messages. */
export function createChatMessageIds(): [string, string] {
  _msgSeq += 1;
  return [`u-${_msgSeq}`, `a-${_msgSeq}`];
}

/** Return contextual suggested questions matching the current planner step. */
export function getStepSuggestedQuestions(step: VayuStep, t: TranslationDict): string[] {
  if (step === "location") {
    return [t.vayu.suggestions.step1a, t.vayu.suggestions.step1b];
  }
  if (step === "profile") {
    return [t.vayu.suggestions.step2a, t.vayu.suggestions.step2b];
  }
  return [t.vayu.suggestions.step3a, t.vayu.suggestions.step3b];
}

/** Build a minimal household profile payload scoped to the user's current question and step. */
export function buildMinimalChatProfile(
  profile: HouseholdProfile,
  step: VayuStep,
  question: string
): Partial<HouseholdProfile> & { language: HouseholdProfile["language"] } {
  const minimal: Partial<HouseholdProfile> & { language: HouseholdProfile["language"] } = {
    language: profile.language,
  };
  if (step !== "location" || FAMILY_KEYWORDS_RE.test(question)) {
    minimal.members = profile.members;
  }
  if (step === "plan" || ROOM_KEYWORDS_RE.test(question)) {
    minimal.room_area_sqft = profile.room_area_sqft;
  }
  if (step === "profile" || step === "plan") {
    minimal.commute_mode = profile.commute_mode;
    minimal.cooking_fuel = profile.cooking_fuel;
  }
  return minimal;
}
