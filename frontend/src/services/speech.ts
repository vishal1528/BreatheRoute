import { requestSpeechAudio, transcribeAudioFile } from "./api";
import type { Language } from "../types/api";

interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export type SpeechLocale = "en-IN" | "hi-IN" | "ta-IN" | "te-IN" | "mr-IN" | "ml-IN";

const LOCALE_BY_LANGUAGE: Record<Language, SpeechLocale> = {
  en: "en-IN",
  hi: "hi-IN",
  ta: "ta-IN",
  te: "te-IN",
  mr: "mr-IN",
  ml: "ml-IN",
};

let activeAudio: HTMLAudioElement | null = null;
const speechStopListeners = new Set<() => void>();

export function getSpeechLocale(language: Language): SpeechLocale {
  return LOCALE_BY_LANGUAGE[language] ?? "en-IN";
}

export function stopAllSpeech(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  if (activeAudio) {
    activeAudio.pause();
    activeAudio = null;
  }
  speechStopListeners.forEach((cb) => cb());
}

export function onSpeechStopped(listener: () => void): () => void {
  speechStopListeners.add(listener);
  return () => speechStopListeners.delete(listener);
}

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

export function findVoiceForLocale(
  voices: SpeechSynthesisVoice[],
  locale: SpeechLocale
): SpeechSynthesisVoice | null {
  const lowerLocale = locale.toLowerCase();
  const baseLang = lowerLocale.split("-")[0];

  const exact = voices.find((v) => v.lang.toLowerCase() === lowerLocale);
  if (exact) return exact;

  const prefix = voices.find((v) => v.lang.toLowerCase().startsWith(baseLang));
  return prefix ?? null;
}

export async function speakTextSmart(params: {
  text: string;
  language: Language;
  unavailableMessage: string;
  onStart?: () => void;
  onEnd: () => void;
  onUnavailable: (msg: string) => void;
}): Promise<void> {
  const { text, language, unavailableMessage, onStart, onEnd, onUnavailable } = params;
  stopAllSpeech();

  const locale = getSpeechLocale(language);
  const voices = await loadSpeechVoices();
  const matchedVoice = findVoiceForLocale(voices, locale);

  // Never read Indic scripts (hi, ta, te, mr, ml) with a voice from a different language.
  const canUseBrowser =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    (matchedVoice !== null || (language === "en" && voices.length > 0));

  if (canUseBrowser) {
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = locale;
    if (matchedVoice) {
      utterance.voice = matchedVoice;
    }
    utterance.rate = 0.96;
    utterance.onend = () => onEnd();
    utterance.onerror = () => onEnd();
    onStart?.();
    window.speechSynthesis.speak(utterance);
    return;
  }

  // Fallback to backend /api/v1/voice/speak (Gemini TTS / gTTS) with exact language parameter.
  try {
    const res = await requestSpeechAudio(text, language);
    if (res.audio_base64) {
      const audio = new Audio(`data:${res.mime_type};base64,${res.audio_base64}`);
      activeAudio = audio;
      audio.onended = () => {
        if (activeAudio === audio) activeAudio = null;
        onEnd();
      };
      audio.onerror = () => {
        if (activeAudio === audio) activeAudio = null;
        onEnd();
        onUnavailable(unavailableMessage);
      };
      onStart?.();
      await audio.play();
      return;
    }
    onEnd();
    onUnavailable(res.unavailable_reason || unavailableMessage);
  } catch {
    if (activeAudio) {
      activeAudio = null;
    }
    onEnd();
    onUnavailable(unavailableMessage);
  }
}

export function isSpeechRecognitionSupported(): boolean {
  const win = window as unknown as Record<string, unknown>;
  return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
}

export function isVoiceInputSupported(): boolean {
  return isSpeechRecognitionSupported() || typeof MediaRecorder !== "undefined";
}

export async function transcribeUploadedOrRecordedBlob(
  blob: Blob,
  language: Language
): Promise<string> {
  const res = await transcribeAudioFile(blob, language);
  return res.transcript;
}

export function startVoiceRecognition(
  language: Language,
  onTranscript: (text: string) => void,
  onEnd: () => void
): () => void {
  const win = window as unknown as Record<string, new () => BrowserSpeechRecognition>;
  const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
  if (!Ctor) {
    onEnd();
    return () => undefined;
  }
  const recognition = new Ctor();
  recognition.lang = getSpeechLocale(language);
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  recognition.onresult = (event) => {
    const first = event.results?.[0]?.[0]?.transcript;
    if (first) onTranscript(first);
  };
  recognition.onerror = () => onEnd();
  recognition.onend = () => onEnd();
  recognition.start();
  return () => recognition.stop();
}
