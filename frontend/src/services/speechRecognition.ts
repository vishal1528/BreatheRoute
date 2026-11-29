/** Speech recognition and audio transcription utilities for multi-language voice input. */

import { transcribeAudioFile } from "./api";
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

/** BCP-47 Indian locale identifiers supported by speech I/O. */
export type SpeechLocale = "en-IN" | "hi-IN" | "ta-IN" | "te-IN" | "mr-IN" | "ml-IN";

const LOCALE_BY_LANGUAGE: Record<Language, SpeechLocale> = {
  en: "en-IN",
  hi: "hi-IN",
  ta: "ta-IN",
  te: "te-IN",
  mr: "mr-IN",
  ml: "ml-IN",
};

/** Resolve the Indian Web Speech locale for a selected app language. */
export function getSpeechLocale(language: Language): SpeechLocale {
  return LOCALE_BY_LANGUAGE[language] ?? "en-IN";
}

/** Return true if browser-native SpeechRecognition or webkitSpeechRecognition exists. */
export function isSpeechRecognitionSupported(): boolean {
  const win = window as unknown as Record<string, unknown>;
  return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
}

/** Return true if either browser speech recognition or MediaRecorder microphone capture exists. */
export function isVoiceInputSupported(): boolean {
  return isSpeechRecognitionSupported() || typeof MediaRecorder !== "undefined";
}

/** Upload an audio recording to the backend STT endpoint and return the transcript. */
export async function transcribeUploadedOrRecordedBlob(
  blob: Blob,
  language: Language
): Promise<string> {
  const res = await transcribeAudioFile(blob, language);
  return res.transcript;
}

/** Start one-shot browser SpeechRecognition for a target language and return a stop callback. */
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
      // Ignore already-stopped recognition instances.
    }
  };
}
