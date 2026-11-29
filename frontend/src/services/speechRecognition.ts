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

export type SpeechLocale = "en-IN" | "hi-IN" | "ta-IN" | "te-IN" | "mr-IN" | "ml-IN";

const LOCALE_BY_LANGUAGE: Record<Language, SpeechLocale> = {
  en: "en-IN",
  hi: "hi-IN",
  ta: "ta-IN",
  te: "te-IN",
  mr: "mr-IN",
  ml: "ml-IN",
};

export function getSpeechLocale(language: Language): SpeechLocale {
  return LOCALE_BY_LANGUAGE[language] ?? "en-IN";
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
      // Ignore already-stopped recognition instances.
    }
  };
}
