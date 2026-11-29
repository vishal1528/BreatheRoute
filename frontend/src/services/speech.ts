import { requestSpeechAudio, transcribeAudioFile } from "./api";
import type { Language } from "../types/api";

interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event?: { error?: string }) => void) | null;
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
let activeAudioCtx: AudioContext | null = null;
let activeAudioSource: AudioBufferSourceNode | null = null;
let activeSpeechAbort: AbortController | null = null;
let speechRequestSeq = 0;
const speechStopListeners = new Set<() => void>();

function base64ToArrayBuffer(b64: string): ArrayBuffer {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

export function getSpeechLocale(language: Language): SpeechLocale {
  return LOCALE_BY_LANGUAGE[language] ?? "en-IN";
}

export function stopAllSpeech(): void {
  speechRequestSeq += 1;
  if (activeSpeechAbort) {
    activeSpeechAbort.abort();
    activeSpeechAbort = null;
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  if (activeAudio) {
    activeAudio.pause();
    activeAudio = null;
  }
  if (activeAudioSource) {
    try {
      activeAudioSource.stop();
    } catch {
      // ignore if already stopped
    }
    activeAudioSource = null;
  }
  if (activeAudioCtx) {
    void activeAudioCtx.close().catch(() => undefined);
    activeAudioCtx = null;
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
  const reqSeq = speechRequestSeq;
  const controller = new AbortController();
  activeSpeechAbort = controller;

  // Unlock an AudioContext synchronously during the user click gesture so long MP3 responses
  // never hit browser autoplay expiration (NotAllowedError).
  const AudioCtxCtor =
    typeof window !== "undefined"
      ? (window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext)
      : undefined;
  let unlockedCtx: AudioContext | null = null;
  if (AudioCtxCtor) {
    try {
      unlockedCtx = new AudioCtxCtor();
      if (unlockedCtx.state === "suspended") {
        void unlockedCtx.resume().catch(() => undefined);
      }
      activeAudioCtx = unlockedCtx;
    } catch {
      unlockedCtx = null;
    }
  }

  const locale = getSpeechLocale(language);
  const voices = await loadSpeechVoices();
  if (reqSeq !== speechRequestSeq) {
    return;
  }
  const matchedVoice = findVoiceForLocale(voices, locale);

  // Never read Indic scripts (hi, ta, te, mr, ml) with a voice from a different language.
  const canUseBrowser =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    (matchedVoice !== null || (language === "en" && voices.length > 0));

  if (canUseBrowser) {
    activeSpeechAbort = null;
    if (unlockedCtx && activeAudioCtx === unlockedCtx) {
      void unlockedCtx.close().catch(() => undefined);
      activeAudioCtx = null;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = locale;
    if (matchedVoice) {
      utterance.voice = matchedVoice;
    }
    utterance.rate = 0.96;
    utterance.onend = () => {
      if (reqSeq === speechRequestSeq) onEnd();
    };
    utterance.onerror = () => {
      if (reqSeq === speechRequestSeq) onEnd();
    };
    onStart?.();
    window.speechSynthesis.speak(utterance);
    return;
  }

  // Fallback to backend /api/v1/voice/speak (Gemini TTS / gTTS) with exact language parameter.
  try {
    const res = await requestSpeechAudio(text, language, controller.signal);
    if (reqSeq !== speechRequestSeq) {
      return;
    }
    if (res.audio_base64) {
      const audio = new Audio(`data:${res.mime_type};base64,${res.audio_base64}`);
      activeAudio = audio;
      audio.onended = () => {
        if (activeAudio === audio) activeAudio = null;
        if (reqSeq === speechRequestSeq) onEnd();
      };
      audio.onerror = () => {
        if (activeAudio === audio) activeAudio = null;
        if (reqSeq === speechRequestSeq) {
          onEnd();
          onUnavailable(unavailableMessage);
        }
      };
      onStart?.();
      try {
        await audio.play();
        if (unlockedCtx && activeAudioCtx === unlockedCtx) {
          void unlockedCtx.close().catch(() => undefined);
          activeAudioCtx = null;
        }
        return;
      } catch (playErr) {
        if (activeAudio === audio) activeAudio = null;
        if (
          unlockedCtx &&
          playErr instanceof DOMException &&
          playErr.name === "NotAllowedError"
        ) {
          const decoded = await unlockedCtx.decodeAudioData(base64ToArrayBuffer(res.audio_base64));
          if (reqSeq !== speechRequestSeq) return;
          const srcNode = unlockedCtx.createBufferSource();
          srcNode.buffer = decoded;
          srcNode.connect(unlockedCtx.destination);
          activeAudioSource = srcNode;
          srcNode.onended = () => {
            if (activeAudioSource === srcNode) activeAudioSource = null;
            if (activeAudioCtx === unlockedCtx) {
              void unlockedCtx.close().catch(() => undefined);
              activeAudioCtx = null;
            }
            if (reqSeq === speechRequestSeq) onEnd();
          };
          srcNode.start(0);
          return;
        }
        throw playErr;
      }
    }
    if (reqSeq === speechRequestSeq) {
      onEnd();
      onUnavailable(res.unavailable_reason || unavailableMessage);
    }
  } catch (err) {
    if (activeAudio) {
      activeAudio = null;
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      return;
    }
    if (reqSeq === speechRequestSeq) {
      onEnd();
      onUnavailable(unavailableMessage);
    }
  } finally {
    if (activeSpeechAbort === controller) {
      activeSpeechAbort = null;
    }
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
  onEnd: () => void,
  onError?: (errorCode: string) => void
): () => void {
  const win = window as unknown as Record<string, new () => BrowserSpeechRecognition>;
  const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
  if (!Ctor) {
    onError?.("unsupported");
    onEnd();
    return () => undefined;
  }
  const recognition = new Ctor();
  recognition.lang = getSpeechLocale(language);
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  let hadResult = false;
  recognition.onresult = (event) => {
    const first = event.results?.[0]?.[0]?.transcript;
    if (first) {
      hadResult = true;
      onTranscript(first);
    }
  };
  recognition.onerror = (event) => {
    if (!hadResult) {
      onError?.(String(event?.error || "speech-error"));
    }
    onEnd();
  };
  recognition.onend = () => onEnd();
  try {
    recognition.start();
  } catch {
    onError?.("start-failed");
    onEnd();
    return () => undefined;
  }
  return () => {
    try {
      recognition.stop();
    } catch {
      // ignore double-stop error
    }
  };
}
