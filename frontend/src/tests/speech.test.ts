import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  findVoiceForLocale,
  getSpeechLocale,
  isVoiceInputSupported,
  loadSpeechVoices,
  onSpeechStopped,
  speakTextSmart,
  splitSpeechSegments,
  startVoiceRecognition,
  stopAllSpeech,
  transcribeUploadedOrRecordedBlob,
} from "../services/speech";
import type { Language } from "../types/api";

describe("6-Language Speech Locale & Fallback Behavior", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    stopAllSpeech();
  });

  it("maps all 6 languages to exact BCP-47 Indian speech locales", () => {
    const expected: Array<[Language, string]> = [
      ["en", "en-IN"],
      ["hi", "hi-IN"],
      ["ta", "ta-IN"],
      ["te", "te-IN"],
      ["mr", "mr-IN"],
      ["ml", "ml-IN"],
    ];
    for (const [lang, locale] of expected) {
      expect(getSpeechLocale(lang)).toBe(locale);
    }
  });

  it("selects installed Hindi voice when available", async () => {
    const speakSpy = vi.fn();
    const cancelSpy = vi.fn();
    const mockHindiVoice = { lang: "hi-IN", name: "Google हिन्दी" } as SpeechSynthesisVoice;
    const mockEnVoice = { lang: "en-IN", name: "Google English" } as SpeechSynthesisVoice;

    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      function (this: Record<string, unknown>, text: string) {
        this.text = text;
        this.lang = "";
        this.voice = null;
      }
    );
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [mockEnVoice, mockHindiVoice],
      speak: speakSpy,
      cancel: cancelSpy,
    });

    const onUnavailable = vi.fn();
    await speakTextSmart({
      text: "सुबह बाहर न जाएं।",
      language: "hi",
      unavailableMessage: "Voice unavailable",
      onStart: vi.fn(),
      onEnd: vi.fn(),
      onUnavailable,
    });

    expect(speakSpy).toHaveBeenCalledTimes(1);
    const spoken = speakSpy.mock.calls[0][0] as { lang: string; voice: SpeechSynthesisVoice };
    expect(spoken.lang).toBe("hi-IN");
    expect(spoken.voice).toBe(mockHindiVoice);
    expect(onUnavailable).not.toHaveBeenCalled();
  });

  it.each(["hi", "ta", "te", "mr", "ml"] as Language[])(
    "never falls back to English browser voice for %s when no matching voice exists, and hits /api/v1/voice/speak",
    async (lang) => {
      const speakSpy = vi.fn();
      const mockEnVoice = { lang: "en-US", name: "English Only" } as SpeechSynthesisVoice;

      vi.stubGlobal("speechSynthesis", {
        getVoices: () => [mockEnVoice],
        speak: speakSpy,
        cancel: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      });

      const fetchMock = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          audio_base64: null,
          mime_type: "audio/wav",
          use_browser_tts: false,
          language: lang,
          text: "sample",
          unavailable_reason: `Cloud voice unavailable for ${lang}`,
          generation_mode: "demo_unavailable",
        }),
      });
      vi.stubGlobal("fetch", fetchMock);

      const onUnavailable = vi.fn();
      await speakTextSmart({
        text: "sample",
        language: lang,
        unavailableMessage: "Local unavailable",
        onEnd: vi.fn(),
        onUnavailable,
      });

      expect(speakSpy).not.toHaveBeenCalled();
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/voice/speak",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ text: "sample", language: lang }),
        })
      );
      expect(onUnavailable).toHaveBeenCalledWith(`Cloud voice unavailable for ${lang}`);
    }
  );

  it("findVoiceForLocale handles exact and prefix matching", () => {
    const voices = [{ lang: "ta", name: "Tamil Voice" }] as SpeechSynthesisVoice[];
    expect(findVoiceForLocale(voices, "ta-IN")?.name).toBe("Tamil Voice");
    expect(findVoiceForLocale(voices, "ml-IN")).toBeNull();
  });

  it("plays backend audio/mpeg base64 payload for Tamil when browser lacks local voice", async () => {
    const playSpy = vi.fn().mockResolvedValue(undefined);
    const pauseSpy = vi.fn();
    let createdSrc = "";

    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [{ lang: "en-IN", name: "English Only" } as SpeechSynthesisVoice],
      speak: vi.fn(),
      cancel: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
    vi.stubGlobal("Audio", function (this: Record<string, unknown>, src: string) {
      createdSrc = src;
      this.play = playSpy;
      this.pause = pauseSpy;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          audio_base64: "SUQzZmFrZW1wMw==",
          mime_type: "audio/mpeg",
          use_browser_tts: false,
          language: "ta",
          text: "வணக்கம்",
          unavailable_reason: null,
          generation_mode: "gtts",
        }),
      })
    );

    const onStart = vi.fn();
    const onUnavailable = vi.fn();
    await speakTextSmart({
      text: "வணக்கம்",
      language: "ta",
      unavailableMessage: "Voice unavailable",
      onStart,
      onEnd: vi.fn(),
      onUnavailable,
    });

    expect(createdSrc).toBe("data:audio/mpeg;base64,SUQzZmFrZW1wMw==");
    expect(onStart).toHaveBeenCalledTimes(1);
    expect(playSpy).toHaveBeenCalledTimes(1);
    expect(onUnavailable).not.toHaveBeenCalled();

    stopAllSpeech();
    expect(pauseSpy).toHaveBeenCalledTimes(1);
  });

  it("sets SpeechRecognition.lang for all 6 languages and sends language_hint to /voice/transcribe", async () => {
    let capturedLang = "";
    vi.stubGlobal("SpeechRecognition", function (this: Record<string, unknown>) {
      this.start = () => {
        capturedLang = String(this.lang);
      };
      this.stop = vi.fn();
    });

    startVoiceRecognition("ta", vi.fn(), vi.fn());
    expect(capturedLang).toBe("ta-IN");

    startVoiceRecognition("ml", vi.fn(), vi.fn());
    expect(capturedLang).toBe("ml-IN");

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        transcript: "இன்று வெளியே விளையாடலாமா?",
        detected_language: "ta",
        generation_mode: "demo",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const transcript = await transcribeUploadedOrRecordedBlob(
      new Blob(["audio"], { type: "audio/webm" }),
      "ta"
    );
    expect(transcript).toContain("விளையாடலாமா");
    const callArgs = fetchMock.mock.calls[0];
    expect(callArgs[0]).toBe("/api/v1/voice/transcribe");
    const sentForm = (callArgs[1] as { body: FormData }).body;
    expect(sentForm.get("language_hint")).toBe("ta");

    // MP4 codec blobs upload as .mp4 instead of hardcoded .webm
    await transcribeUploadedOrRecordedBlob(
      new Blob(["m4a"], { type: "audio/mp4;codecs=mp4a.40.2" }),
      "te"
    );
    const secondForm = (fetchMock.mock.calls[1][1] as { body: FormData }).body;
    const uploadedFile = secondForm.get("file") as File;
    expect(uploadedFile.name).toBe("voice.mp4");
    expect(secondForm.get("language_hint")).toBe("te");
  });

  it("ignores stale in-flight speech error after stopAllSpeech / language switch", async () => {
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [{ lang: "en-IN", name: "English Only" } as SpeechSynthesisVoice],
      speak: vi.fn(),
      cancel: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });

    let resolvePending!: (val: unknown) => void;
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(
        () =>
          new Promise((resolve) => {
            resolvePending = resolve;
          })
      )
    );

    const onUnavailableMr = vi.fn();
    const pendingPromise = speakTextSmart({
      text: "सकाळी बाहेर जाऊ नका.",
      language: "mr",
      unavailableMessage: "या डिव्हाइसवर मराठी आवाज उपलब्ध नाही.",
      onEnd: vi.fn(),
      onUnavailable: onUnavailableMr,
    });

    // User switches language to Tamil before Marathi request finishes
    await vi.waitFor(() => expect(resolvePending).toBeDefined());
    stopAllSpeech();
    resolvePending({
      ok: true,
      json: async () => ({
        audio_base64: null,
        mime_type: "audio/wav",
        use_browser_tts: false,
        language: "mr",
        text: "सकाळी बाहेर जाऊ नका.",
        unavailable_reason: "या डिव्हाइसवर मराठी आवाज उपलब्ध नाही.",
        generation_mode: "gemini_tts_unavailable",
      }),
    });
    await pendingPromise;
    expect(onUnavailableMr).not.toHaveBeenCalled();
  });

  it("reports SpeechRecognition errors so UI can fall back to MediaRecorder STT", () => {
    const onError = vi.fn();
    const onEnd = vi.fn();
    let triggerError!: (ev: { error: string }) => void;

    vi.stubGlobal("SpeechRecognition", function (this: Record<string, unknown>) {
      this.start = () => {
        triggerError = this.onerror as (ev: { error: string }) => void;
      };
      this.stop = vi.fn();
    });

    startVoiceRecognition("ml", vi.fn(), onEnd, onError);
    triggerError({ error: "language-not-supported" });
    expect(onError).toHaveBeenCalledWith("language-not-supported");
    expect(onEnd).toHaveBeenCalled();
  });

  it("falls back to click-unlocked AudioContext if delayed HTMLAudioElement.play hits NotAllowedError", async () => {
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [{ lang: "en-IN", name: "English Only" } as SpeechSynthesisVoice],
      speak: vi.fn(),
      cancel: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });
    vi.stubGlobal("Audio", function (this: Record<string, unknown>) {
      this.play = vi.fn().mockRejectedValue(new DOMException("Blocked", "NotAllowedError"));
      this.pause = vi.fn();
    });

    const startSpy = vi.fn();
    const stopSpy = vi.fn();
    const closeSpy = vi.fn().mockResolvedValue(undefined);
    let capturedNode = { onended: null as (() => void) | null };
    vi.stubGlobal("AudioContext", function (this: Record<string, unknown>) {
      this.state = "running";
      this.destination = {};
      this.resume = vi.fn().mockResolvedValue(undefined);
      this.close = closeSpy;
      this.decodeAudioData = vi.fn().mockResolvedValue({ duration: 1.5 });
      this.createBufferSource = () => {
        const node = {
          buffer: null,
          connect: vi.fn(),
          start: startSpy,
          stop: stopSpy,
          onended: null as (() => void) | null,
        };
        capturedNode = node;
        return node;
      };
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          audio_base64: "SUQzZmFrZW1wMw==",
          mime_type: "audio/mpeg",
          use_browser_tts: false,
          language: "ml",
          text: "വന്ദനം",
          unavailable_reason: null,
          generation_mode: "gtts",
        }),
      })
    );

    const onStart = vi.fn();
    const onEnd = vi.fn();
    const onUnavailable = vi.fn();
    await speakTextSmart({
      text: "വന്ദനം",
      language: "ml",
      unavailableMessage: "Unavailable",
      onStart,
      onEnd,
      onUnavailable,
    });

    expect(onStart).toHaveBeenCalledTimes(1);
    expect(startSpy).toHaveBeenCalledWith(0);
    expect(onUnavailable).not.toHaveBeenCalled();

    capturedNode.onended?.();
    expect(onEnd).toHaveBeenCalledTimes(1);
    expect(closeSpy).toHaveBeenCalled();
  });

  it("starts reading first segment immediately while prefetching long plan segments", async () => {
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [{ lang: "en-IN", name: "English Only" } as SpeechSynthesisVoice],
      speak: vi.fn(),
      cancel: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });

    const audioInstances: Array<{ onended: (() => void) | null; play: ReturnType<typeof vi.fn> }> =
      [];
    vi.stubGlobal("Audio", function (this: Record<string, unknown>) {
      const inst = {
        onended: null as (() => void) | null,
        onerror: null as (() => void) | null,
        play: vi.fn().mockResolvedValue(undefined),
        pause: vi.fn(),
      };
      Object.assign(this, inst);
      audioInstances.push(
        this as unknown as { onended: (() => void) | null; play: ReturnType<typeof vi.fn> }
      );
    });

    let resolveSeg2!: (val: unknown) => void;
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          audio_base64: "c2VnMQ==",
          mime_type: "audio/mpeg",
          use_browser_tts: false,
          language: "ml",
          text: "seg1",
          unavailable_reason: null,
          generation_mode: "gtts",
        }),
      })
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSeg2 = resolve;
          })
      );
    vi.stubGlobal("fetch", fetchMock);

    const longMalayalam = "ഇന്ന് രാവിലെ ആറുമുതൽ ഒൻപതു വരെ വീടിനുള്ളിൽ തുടരുക. ".repeat(7);
    const onStart = vi.fn();
    const onEnd = vi.fn();

    await speakTextSmart({
      text: longMalayalam,
      language: "ml",
      unavailableMessage: "Unavailable",
      onStart,
      onEnd,
      onUnavailable: vi.fn(),
    });

    // Segment 1 started immediately BEFORE Segment 2 fetch even resolved!
    expect(onStart).toHaveBeenCalledTimes(1);
    expect(audioInstances).toHaveLength(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(onEnd).not.toHaveBeenCalled();

    // Now Segment 2 finishes downloading and Segment 1 ends -> chains seamlessly
    resolveSeg2({
      ok: true,
      json: async () => ({
        audio_base64: "c2VnMg==",
        mime_type: "audio/mpeg",
        use_browser_tts: false,
        language: "ml",
        text: "seg2",
        unavailable_reason: null,
        generation_mode: "gtts",
      }),
    });
    audioInstances[0].onended?.();
    await vi.waitFor(() => expect(audioInstances).toHaveLength(2));
    audioInstances[1].onended?.();
    expect(onEnd).toHaveBeenCalledTimes(1);
  });

  it("handles missing speechSynthesis, async voiceschanged, and long word-wrapped segments", async () => {
    const winRecord = window as unknown as Record<string, unknown>;
    const hadSynth = "speechSynthesis" in winRecord;
    const originalSynth = winRecord.speechSynthesis;
    delete winRecord.speechSynthesis;
    try {
      expect(await loadSpeechVoices(10)).toEqual([]);
    } finally {
      if (hadSynth) {
        winRecord.speechSynthesis = originalSynth;
      } else {
        delete winRecord.speechSynthesis;
      }
    }

    const voicesHolder: { listener: (() => void) | null } = { listener: null };
    const asyncVoice = { lang: "te-IN", name: "Telugu" } as SpeechSynthesisVoice;
    let voicesNow: SpeechSynthesisVoice[] = [];
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => voicesNow,
      addEventListener: (_ev: string, fn: () => void) => {
        voicesHolder.listener = fn;
      },
      removeEventListener: vi.fn(),
    });
    const pending = loadSpeechVoices(500);
    voicesNow = [asyncVoice];
    voicesHolder.listener?.();
    expect(await pending).toEqual([asyncVoice]);

    const longUnpunctuated = Array.from({ length: 40 }, () => "airfilterword").join(" ");
    const segs = splitSpeechSegments(longUnpunctuated, 40, 60);
    expect(segs.length).toBeGreaterThan(3);
    expect(splitSpeechSegments("   ")).toEqual([]);
  });

  it("handles unsupported, start-failed, error, stop-throw, and voice support detection", () => {
    const onStopSub = vi.fn();
    const unsub = onSpeechStopped(onStopSub);
    stopAllSpeech();
    expect(onStopSub).toHaveBeenCalled();
    unsub();

    expect(typeof isVoiceInputSupported()).toBe("boolean");

    const onErrorMissing = vi.fn();
    const onEndMissing = vi.fn();
    const stopMissing = startVoiceRecognition("en", vi.fn(), onEndMissing, onErrorMissing);
    stopMissing();
    expect(onErrorMissing).toHaveBeenCalledWith("unsupported");
    expect(onEndMissing).toHaveBeenCalled();

    function ThrowingStartRecognition(this: Record<string, unknown>) {
      this.start = () => {
        throw new Error("Mic busy");
      };
      this.stop = vi.fn();
    }
    vi.stubGlobal("SpeechRecognition", ThrowingStartRecognition);
    const onErrorStart = vi.fn();
    startVoiceRecognition("hi", vi.fn(), vi.fn(), onErrorStart)();
    expect(onErrorStart).toHaveBeenCalledWith("start-failed");

    function ErroringRecognition(this: Record<string, unknown>) {
      this.onerror = null as ((ev?: { error?: string }) => void) | null;
      this.start = () => {
        (this.onerror as ((ev?: { error?: string }) => void) | null)?.({ error: "network" });
      };
      this.stop = () => {
        throw new Error("Already stopped");
      };
    }
    vi.stubGlobal("SpeechRecognition", ErroringRecognition);
    const onErrorNet = vi.fn();
    const stopNet = startVoiceRecognition("ta", vi.fn(), vi.fn(), onErrorNet);
    stopNet();
    expect(onErrorNet).toHaveBeenCalledWith("network");
  });

  it("handles backend TTS segment 2 empty payload and segment 1 playback exception gracefully", async () => {
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => [],
      speak: vi.fn(),
      cancel: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    });

    const audioInstances: Array<{ onended: (() => void) | null }> = [];
    vi.stubGlobal("Audio", function (this: Record<string, unknown>) {
      Object.assign(this, {
        onended: null as (() => void) | null,
        onerror: null as (() => void) | null,
        play: vi.fn().mockResolvedValue(undefined),
        pause: vi.fn(),
      });
      audioInstances.push(this as unknown as { onended: (() => void) | null });
    });

    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          json: async () => ({
            audio_base64: "c2VnMQ==",
            mime_type: "audio/mpeg",
            use_browser_tts: false,
            language: "ta",
            text: "seg1",
            unavailable_reason: null,
          }),
        })
        .mockResolvedValueOnce({
          ok: true,
          json: async () => ({
            audio_base64: null,
            mime_type: "audio/mpeg",
            use_browser_tts: false,
            language: "ta",
            text: "seg2",
            unavailable_reason: "Done",
          }),
        })
    );

    const onEnd = vi.fn();
    const longTamil = "காலை நேரத்தில் வெளியில் செல்வதை தவிர்க்கவும். ".repeat(8);
    await speakTextSmart({
      text: longTamil,
      language: "ta",
      unavailableMessage: "Unavailable",
      onEnd,
      onUnavailable: vi.fn(),
    });
    audioInstances[0].onended?.();
    await vi.waitFor(() => expect(onEnd).toHaveBeenCalledTimes(1));

    // Fetch failure triggers onUnavailable
    vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(new Error("Network down")));
    const onUnavailable = vi.fn();
    await speakTextSmart({
      text: "வணக்கம்.",
      language: "ta",
      unavailableMessage: "Voice unavailable right now",
      onEnd: vi.fn(),
      onUnavailable,
    });
    expect(onUnavailable).toHaveBeenCalledWith("Voice unavailable right now");
  });
});
