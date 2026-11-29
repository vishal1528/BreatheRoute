/** Voice discovery, locale matching, and text segmentation helpers for TTS. */

import type { SpeechLocale } from "./speechRecognition";

/** Load browser speech synthesis voices, waiting briefly for async voice discovery. */
export function loadSpeechVoices(timeoutMs = 750): Promise<SpeechSynthesisVoice[]> {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return Promise.resolve([]);
  }
  const synth = window.speechSynthesis;
  const immediate = synth.getVoices();
  if (immediate.length > 0) {
    return Promise.resolve(immediate);
  }

  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      synth.removeEventListener?.("voiceschanged", onVoicesChanged);
      window.clearTimeout(timer);
      resolve(synth.getVoices());
    };
    const onVoicesChanged = () => finish();
    const timer = window.setTimeout(finish, timeoutMs);
    synth.addEventListener?.("voiceschanged", onVoicesChanged);
  });
}

/** Select exact or language-matched SpeechSynthesisVoice for a target Indian locale. */
export function findVoiceForLocale(
  voices: SpeechSynthesisVoice[],
  locale: SpeechLocale
): SpeechSynthesisVoice | null {
  const lowerLocale = locale.toLowerCase();
  const baseLang = lowerLocale.split("-")[0];
  return (
    voices.find((v) => v.lang.toLowerCase() === lowerLocale) ??
    voices.find((v) => v.lang.toLowerCase().startsWith(baseLang)) ??
    null
  );
}

/** Split long text along sentence boundaries for fast pipelined audio segment streaming. */
export function splitSpeechSegments(
  text: string,
  firstMaxChars = 160,
  restMaxChars = 320
): string[] {
  const cleaned = text.replace(/\s+/g, " ").trim();
  if (!cleaned) return [];
  if (cleaned.length <= 280) return [cleaned];

  const sentences = cleaned
    .split(/(?<=[.!?।\n])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const segments: string[] = [];
  let current = "";
  const pushCurrent = () => {
    if (current) {
      segments.push(current);
      current = "";
    }
  };

  for (const sent of sentences) {
    const limit = segments.length === 0 ? firstMaxChars : restMaxChars;
    if (sent.length > limit) {
      pushCurrent();
      for (const word of sent.split(" ")) {
        const curLimit = segments.length === 0 ? firstMaxChars : restMaxChars;
        if (`${current} ${word}`.trim().length <= curLimit) {
          current = `${current} ${word}`.trim();
        } else {
          pushCurrent();
          current = word.slice(0, restMaxChars);
        }
      }
      pushCurrent();
      continue;
    }
    if (`${current} ${sent}`.trim().length <= limit) {
      current = `${current} ${sent}`.trim();
    } else {
      pushCurrent();
      current = sent;
    }
  }
  pushCurrent();
  return segments;
}
