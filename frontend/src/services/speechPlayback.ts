/** Speech synthesis and pipelined audio playback utilities for Read Aloud. */

import { requestSpeechAudio } from "./api";
import { getSpeechLocale, type SpeechLocale } from "./speechRecognition";
import { findVoiceForLocale, loadSpeechVoices, splitSpeechSegments } from "./speechUtils";
import type { Language } from "../types/api";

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

function closeUnlockedCtx(ctx: AudioContext | null): void {
  if (ctx && activeAudioCtx === ctx) {
    void ctx.close()?.catch?.(() => undefined);
    activeAudioCtx = null;
  }
}

function unlockAudioContext(): AudioContext | null {
  const AudioCtxCtor =
    typeof window !== "undefined"
      ? window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      : undefined;
  if (!AudioCtxCtor) return null;
  try {
    const ctx = new AudioCtxCtor();
    if (ctx.state === "suspended") {
      void ctx.resume()?.catch?.(() => undefined);
    }
    activeAudioCtx = ctx;
    return ctx;
  } catch {
    return null;
  }
}

/** Cancel all active browser or backend audio playback and abort pending TTS fetches. */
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
      // Ignore already-stopped buffer source.
    }
    activeAudioSource = null;
  }
  if (activeAudioCtx) {
    void activeAudioCtx.close()?.catch?.(() => undefined);
    activeAudioCtx = null;
  }
  speechStopListeners.forEach((cb) => cb());
}

/** Subscribe to global speech-stop notifications and return an unsubscribe callback. */
export function onSpeechStopped(listener: () => void): () => void {
  speechStopListeners.add(listener);
  return () => speechStopListeners.delete(listener);
}

async function playViaAudioContext(params: {
  audioBase64: string;
  reqSeq: number;
  unlockedCtx: AudioContext;
  closeCtxOnEnd: boolean;
  onStart: () => void;
  onEnded: () => void;
}): Promise<void> {
  const { audioBase64, reqSeq, unlockedCtx, closeCtxOnEnd, onStart, onEnded } = params;
  const decoded = await unlockedCtx.decodeAudioData(base64ToArrayBuffer(audioBase64));
  if (reqSeq !== speechRequestSeq) return;
  const srcNode = unlockedCtx.createBufferSource();
  srcNode.buffer = decoded;
  srcNode.connect(unlockedCtx.destination);
  activeAudioSource = srcNode;
  srcNode.onended = () => {
    if (activeAudioSource === srcNode) activeAudioSource = null;
    if (closeCtxOnEnd) closeUnlockedCtx(unlockedCtx);
    if (reqSeq === speechRequestSeq) onEnded();
  };
  onStart();
  srcNode.start(0);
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

  const audio = new Audio(`data:${mimeType};base64,${audioBase64}`);
  activeAudio = audio;
  let playStarted = false;
  audio.onended = () => {
    if (activeAudio === audio) activeAudio = null;
    if (closeCtxOnEnd) closeUnlockedCtx(unlockedCtx);
    if (reqSeq === speechRequestSeq) onEnded();
  };
  audio.onerror = () => {
    if (activeAudio === audio) activeAudio = null;
    if (playStarted && reqSeq === speechRequestSeq) {
      if (closeCtxOnEnd) closeUnlockedCtx(unlockedCtx);
      onPlaybackError();
    }
  };

  try {
    await audio.play();
    playStarted = true;
    onStart();
    if (closeCtxOnEnd) closeUnlockedCtx(unlockedCtx);
  } catch (playErr) {
    if (activeAudio === audio) activeAudio = null;
    if (reqSeq !== speechRequestSeq) return;
    if (unlockedCtx) {
      try {
        await playViaAudioContext({
          audioBase64,
          reqSeq,
          unlockedCtx,
          closeCtxOnEnd,
          onStart,
          onEnded,
        });
        return;
      } catch {
        // Fall through to throw original playErr.
      }
    }
    if (closeCtxOnEnd) closeUnlockedCtx(unlockedCtx);
    throw playErr;
  }
}

function speakWithBrowserSynthesis(params: {
  text: string;
  locale: SpeechLocale;
  matchedVoice: SpeechSynthesisVoice | null;
  reqSeq: number;
  onStart?: () => void;
  onEnd: () => void;
}): void {
  const { text, locale, matchedVoice, reqSeq, onStart, onEnd } = params;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = locale;
  if (matchedVoice) utterance.voice = matchedVoice;
  utterance.rate = 0.96;
  utterance.onend = () => {
    if (reqSeq === speechRequestSeq) onEnd();
  };
  utterance.onerror = () => {
    if (reqSeq === speechRequestSeq) onEnd();
  };
  onStart?.();
  window.speechSynthesis.speak(utterance);
}

/** Read text aloud using a matching local browser voice or pipelined backend TTS audio. */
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
  const unlockedCtx = unlockAudioContext();

  const locale = getSpeechLocale(language);
  const voices = await loadSpeechVoices();
  if (reqSeq !== speechRequestSeq) return;
  const matchedVoice = findVoiceForLocale(voices, locale);

  // Never read Indic scripts (hi, ta, te, mr, ml) with a mismatched language voice.
  const canUseBrowser =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    (matchedVoice !== null || (language === "en" && voices.length > 0));

  if (canUseBrowser) {
    activeSpeechAbort = null;
    closeUnlockedCtx(unlockedCtx);
    speakWithBrowserSynthesis({ text, locale, matchedVoice, reqSeq, onStart, onEnd });
    return;
  }

  await speakWithBackendPipeline({
    text,
    language,
    unavailableMessage,
    reqSeq,
    controller,
    unlockedCtx,
    onStart,
    onEnd,
    onUnavailable,
  });
}

async function speakWithBackendPipeline(params: {
  text: string;
  language: Language;
  unavailableMessage: string;
  reqSeq: number;
  controller: AbortController;
  unlockedCtx: AudioContext | null;
  onStart?: () => void;
  onEnd: () => void;
  onUnavailable: (msg: string) => void;
}): Promise<void> {
  const {
    text,
    language,
    unavailableMessage,
    reqSeq,
    controller,
    unlockedCtx,
    onStart,
    onEnd,
    onUnavailable,
  } = params;

  const segments = splitSpeechSegments(text);
  if (segments.length === 0) {
    onEnd();
    return;
  }

  let notifiedStart = false;
  const notifyStartedOnce = () => {
    if (!notifiedStart) {
      notifiedStart = true;
      onStart?.();
    }
  };
  const failPlayback = () => {
    if (reqSeq === speechRequestSeq) {
      onEnd();
      onUnavailable(unavailableMessage);
    }
  };

  try {
    const firstRes = await requestSpeechAudio(segments[0], language, controller.signal);
    if (reqSeq !== speechRequestSeq) return;
    if (!firstRes.audio_base64) {
      onEnd();
      onUnavailable(firstRes.unavailable_reason || unavailableMessage);
      return;
    }

    const restPromises = segments
      .slice(1)
      .map((seg) => requestSpeechAudio(seg, language, controller.signal).catch(() => null));

    const playSegmentAt = async (restIdx: number): Promise<void> => {
      if (reqSeq !== speechRequestSeq) return;
      if (restIdx >= restPromises.length) {
        closeUnlockedCtx(unlockedCtx);
        onEnd();
        return;
      }
      const nextRes = await restPromises[restIdx];
      if (reqSeq !== speechRequestSeq) return;
      if (!nextRes?.audio_base64) {
        closeUnlockedCtx(unlockedCtx);
        onEnd();
        return;
      }
      try {
        await startSingleAudioPlayback({
          audioBase64: nextRes.audio_base64,
          mimeType: nextRes.mime_type,
          reqSeq,
          unlockedCtx,
          closeCtxOnEnd: restIdx === restPromises.length - 1,
          onStart: notifyStartedOnce,
          onEnded: () => void playSegmentAt(restIdx + 1),
          onPlaybackError: failPlayback,
        });
      } catch {
        failPlayback();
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
      onPlaybackError: failPlayback,
    });
  } catch (err) {
    if (activeAudio) activeAudio = null;
    closeUnlockedCtx(unlockedCtx);
    if (err instanceof DOMException && err.name === "AbortError") return;
    failPlayback();
  } finally {
    if (activeSpeechAbort === controller) {
      activeSpeechAbort = null;
    }
  }
}
