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
    void activeAudioCtx.close()?.catch?.(() => undefined);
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

async function startSingleAudioPlayback(params: {
  audioBase64: string;
  mimeType: string;
  reqSeq: number;
  unlockedCtx: AudioContext | null;
  closeCtxOnEnd: boolean;
  onStart: () => void;
  onEnded: () => void;
  onPlaybackError: () => void;
}): Promise<void> {
  const {
    audioBase64,
    mimeType,
    reqSeq,
    unlockedCtx,
    closeCtxOnEnd,
    onStart,
    onEnded,
    onPlaybackError,
  } = params;
  if (reqSeq !== speechRequestSeq) return;

  const cleanupCtx = () => {
    if (closeCtxOnEnd && unlockedCtx && activeAudioCtx === unlockedCtx) {
      void unlockedCtx.close()?.catch?.(() => undefined);
      activeAudioCtx = null;
    }
  };

  const audio = new Audio(`data:${mimeType};base64,${audioBase64}`);
  activeAudio = audio;
  let playStarted = false;

  audio.onended = () => {
    if (activeAudio === audio) activeAudio = null;
    cleanupCtx();
    if (reqSeq === speechRequestSeq) onEnded();
  };
  audio.onerror = () => {
    if (activeAudio === audio) activeAudio = null;
    if (playStarted && reqSeq === speechRequestSeq) {
      cleanupCtx();
      onPlaybackError();
    }
  };

  try {
    await audio.play();
    playStarted = true;
    onStart();
    if (closeCtxOnEnd && unlockedCtx && activeAudioCtx === unlockedCtx) {
      void unlockedCtx.close()?.catch?.(() => undefined);
      activeAudioCtx = null;
    }
  } catch (playErr) {
    if (activeAudio === audio) activeAudio = null;
    if (reqSeq !== speechRequestSeq) return;
    if (unlockedCtx) {
      try {
        const decoded = await unlockedCtx.decodeAudioData(base64ToArrayBuffer(audioBase64));
        if (reqSeq !== speechRequestSeq) return;
        const srcNode = unlockedCtx.createBufferSource();
        srcNode.buffer = decoded;
        srcNode.connect(unlockedCtx.destination);
        activeAudioSource = srcNode;
        srcNode.onended = () => {
          if (activeAudioSource === srcNode) activeAudioSource = null;
          cleanupCtx();
          if (reqSeq === speechRequestSeq) onEnded();
        };
        onStart();
        srcNode.start(0);
        return;
      } catch {
        // Fall through to throw playErr
      }
    }
    cleanupCtx();
    throw playErr;
  }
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

  // Unlock an AudioContext synchronously during the user click gesture so sequential segments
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
        void unlockedCtx.resume()?.catch?.(() => undefined);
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
      void unlockedCtx.close()?.catch?.(() => undefined);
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

  // Pipelined backend TTS: fetch short first segment immediately (~1s startup),
  // start speaking right away, and prefetch remaining segments in parallel.
  const segments = splitSpeechSegments(text);
  if (segments.length === 0) {
    onEnd();
    return;
  }

  try {
    let notifiedStart = false;
    const notifyStartedOnce = () => {
      if (!notifiedStart) {
        notifiedStart = true;
        onStart?.();
      }
    };

    const firstRes = await requestSpeechAudio(segments[0], language, controller.signal);
    if (reqSeq !== speechRequestSeq) {
      return;
    }
    if (!firstRes.audio_base64) {
      onEnd();
      onUnavailable(firstRes.unavailable_reason || unavailableMessage);
      return;
    }

    // Prefetch remaining segments while Segment 0 begins speaking immediately (~1s startup).
    const restPromises = segments
      .slice(1)
      .map((seg) =>
        requestSpeechAudio(seg, language, controller.signal).catch(() => null)
      );

    const playSegmentAt = async (restIdx: number): Promise<void> => {
      if (reqSeq !== speechRequestSeq) return;
      if (restIdx >= restPromises.length) {
        if (unlockedCtx && activeAudioCtx === unlockedCtx) {
          void unlockedCtx.close()?.catch?.(() => undefined);
          activeAudioCtx = null;
        }
        onEnd();
        return;
      }
      const nextRes = await restPromises[restIdx];
      if (reqSeq !== speechRequestSeq) return;
      if (!nextRes?.audio_base64) {
        if (unlockedCtx && activeAudioCtx === unlockedCtx) {
          void unlockedCtx.close()?.catch?.(() => undefined);
          activeAudioCtx = null;
        }
        onEnd();
        return;
      }
      const isLast = restIdx === restPromises.length - 1;
      try {
        await startSingleAudioPlayback({
          audioBase64: nextRes.audio_base64,
          mimeType: nextRes.mime_type,
          reqSeq,
          unlockedCtx,
          closeCtxOnEnd: isLast,
          onStart: notifyStartedOnce,
          onEnded: () => {
            void playSegmentAt(restIdx + 1);
          },
          onPlaybackError: () => {
            if (reqSeq === speechRequestSeq) {
              onEnd();
              onUnavailable(unavailableMessage);
            }
          },
        });
      } catch {
        if (reqSeq === speechRequestSeq) {
          onEnd();
          onUnavailable(unavailableMessage);
        }
      }
    };

    const singleSegment = restPromises.length === 0;
    await startSingleAudioPlayback({
      audioBase64: firstRes.audio_base64,
      mimeType: firstRes.mime_type,
      reqSeq,
      unlockedCtx,
      closeCtxOnEnd: singleSegment,
      onStart: notifyStartedOnce,
      onEnded: () => {
        if (singleSegment) {
          if (reqSeq === speechRequestSeq) onEnd();
          return;
        }
        void playSegmentAt(0);
      },
      onPlaybackError: () => {
        if (reqSeq === speechRequestSeq) {
          onEnd();
          onUnavailable(unavailableMessage);
        }
      },
    });
  } catch (err) {
    if (activeAudio) {
      activeAudio = null;
    }
    if (unlockedCtx && activeAudioCtx === unlockedCtx) {
      void unlockedCtx.close()?.catch?.(() => undefined);
      activeAudioCtx = null;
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
