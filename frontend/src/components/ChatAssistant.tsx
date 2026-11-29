import { type Dispatch, type SetStateAction, useEffect, useRef, useState } from "react";
import { SUPPORTED_LANGUAGES, type TranslationDict } from "../i18n";
import { localizeApiError, streamChatQuestion } from "../services/api";
import {
  isSpeechRecognitionSupported,
  isVoiceInputSupported,
  onSpeechStopped,
  speakTextSmart,
  startVoiceRecognition,
  stopAllSpeech,
  transcribeUploadedOrRecordedBlob,
} from "../services/speech";
import type { AQIData, ChatMessage, HouseholdProfile, VayuStep } from "../types/api";

interface ChatAssistantProps {
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
  currentStep: VayuStep;
  location: string;
  validAqi: AQIData | null;
  profile: HouseholdProfile;
  messages: ChatMessage[];
  onMessagesChange: Dispatch<SetStateAction<ChatMessage[]>>;
  t: TranslationDict;
}

const FAMILY_KEYWORDS_RE =
  /kid|child|elder|asthma|pet|family|परिवार|बच्च|अरे|குடும்ப|குழந்தை|కుటుంబ|పిల్ల|कुटुंब|मुल|കുടുംബ|കുട്ടി/i;
const ROOM_KEYWORDS_RE = /room|purifier|hepa|cadr|sqft|कमरे|அறை|గది|खोली|മുറി/i;

export function getStepSuggestedQuestions(step: VayuStep, t: TranslationDict): string[] {
  if (step === "location") {
    return [t.vayu.suggestions.step1a, t.vayu.suggestions.step1b];
  }
  if (step === "profile") {
    return [t.vayu.suggestions.step2a, t.vayu.suggestions.step2b];
  }
  return [t.vayu.suggestions.step3a, t.vayu.suggestions.step3b];
}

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

export function ChatAssistant({
  isOpen,
  onOpenChange,
  currentStep,
  location,
  validAqi,
  profile,
  messages,
  onMessagesChange,
  t,
}: ChatAssistantProps) {
  const [question, setQuestion] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [listening, setListening] = useState(false);
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const [voiceMessage, setVoiceMessage] = useState<string | null>(null);
  const [includeWeb, setIncludeWeb] = useState(false);
  const [disclaimer, setDisclaimer] = useState(
    "This is general guidance, not medical advice. Consult a doctor for respiratory symptoms."
  );
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const recognitionStopRef = useRef<(() => void) | null>(null);
  const fabRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const wasOpenRef = useRef<boolean>(false);

  // Stop speech and active mic capture when language changes while preserving chat history
  useEffect(() => {
    setVoiceMessage(null);
    recognitionStopRef.current?.();
    recognitionStopRef.current = null;
    setListening(false);
    return onSpeechStopped(() => setSpeakingMsgId(null));
  }, [profile.language]);

  useEffect(() => {
    return () => {
      recognitionStopRef.current?.();
      recognitionStopRef.current = null;
    };
  }, []);

  // Focus panel input on open, return focus to Ask Vayu trigger on close, handle Escape & Tab trap
  useEffect(() => {
    if (isOpen) {
      wasOpenRef.current = true;
      window.setTimeout(() => {
        inputRef.current?.focus();
      }, 0);
    } else if (wasOpenRef.current) {
      wasOpenRef.current = false;
      fabRef.current?.focus();
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onOpenChange(false);
        return;
      }
      if (e.key === "Tab" && panelRef.current) {
        const focusable = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), input:not([disabled]), select:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
          )
        ).filter((el) => !el.closest('[hidden], [aria-hidden="true"]'));
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onOpenChange]);

  const askQuestion = async (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed) return;
    abortRef.current?.abort();
    stopAllSpeech();
    const controller = new AbortController();
    abortRef.current = controller;

    const userMsgId = `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const assistantMsgId = `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;

    setStreaming(true);
    setError(null);
    setVoiceMessage(null);
    setQuestion("");

    onMessagesChange((prev) => [
      ...prev,
      { id: userMsgId, role: "user", text: trimmed },
      { id: assistantMsgId, role: "assistant", text: "", streaming: true },
    ]);

    try {
      await streamChatQuestion(
        {
          question: trimmed,
          location: location.trim() || null,
          current_aqi: validAqi ? validAqi.aqi : null,
          current_step: currentStep,
          has_valid_aqi: Boolean(validAqi),
          profile: buildMinimalChatProfile(profile, currentStep, trimmed),
          include_web_grounding: includeWeb,
        },
        {
          onMetadata: (meta) => {
            if (meta.medical_disclaimer) setDisclaimer(meta.medical_disclaimer);
            onMessagesChange((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      kbCitations: meta.kb_citations || [],
                      searchCitations: meta.search_citations || [],
                      escalateToDoctor: Boolean(meta.escalate_to_doctor),
                    }
                  : m
              )
            );
          },
          onChunk: (chunkText) => {
            onMessagesChange((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, text: `${m.text}${chunkText}` } : m
              )
            );
          },
          onDone: () => {
            onMessagesChange((prev) =>
              prev.map((m) => (m.id === assistantMsgId ? { ...m, streaming: false } : m))
            );
            setStreaming(false);
          },
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError(localizeApiError(err, t));
      }
      onMessagesChange((prev) =>
        prev
          .map((m) => (m.id === assistantMsgId ? { ...m, streaming: false } : m))
          .filter((m) => m.id !== assistantMsgId || m.text.length > 0)
      );
      setStreaming(false);
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const handleClearChat = () => {
    abortRef.current?.abort();
    stopAllSpeech();
    setStreaming(false);
    setSpeakingMsgId(null);
    setError(null);
    setVoiceMessage(null);
    onMessagesChange([]);
  };

  const startMediaRecorderVoice = () => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setListening(false);
      setVoiceMessage(t.voice.ttsUnavailable);
      return;
    }
    const captureLang = profile.language;
    setListening(true);
    void navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then((stream) => {
        const preferredMime =
          typeof MediaRecorder.isTypeSupported === "function"
            ? ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((m) =>
                MediaRecorder.isTypeSupported(m)
              )
            : undefined;
        const recorder = preferredMime
          ? new MediaRecorder(stream, { mimeType: preferredMime })
          : new MediaRecorder(stream);
        const chunks: BlobPart[] = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data.size > 0) chunks.push(ev.data);
        };
        recorder.onstop = () => {
          stream.getTracks().forEach((tr) => tr.stop());
          const mimeType = recorder.mimeType || preferredMime || "audio/webm";
          const blob = new Blob(chunks, { type: mimeType });
          void transcribeUploadedOrRecordedBlob(blob, captureLang)
            .then((text) => {
              if (text) setQuestion(text);
            })
            .catch(() => setVoiceMessage(t.voice.ttsUnavailable))
            .finally(() => setListening(false));
        };
        recorder.start();
        recognitionStopRef.current = () => {
          if (recorder.state !== "inactive") recorder.stop();
        };
      })
      .catch(() => {
        setListening(false);
        setVoiceMessage(t.voice.ttsUnavailable);
      });
  };

  const handleVoice = () => {
    if (listening) {
      recognitionStopRef.current?.();
      recognitionStopRef.current = null;
      setListening(false);
      return;
    }
    setVoiceMessage(null);
    if (isSpeechRecognitionSupported()) {
      setListening(true);
      let fellBackToRecorder = false;
      recognitionStopRef.current = startVoiceRecognition(
        profile.language,
        (transcript) => setQuestion(transcript),
        () => {
          if (!fellBackToRecorder) {
            setListening(false);
          }
        },
        (errorCode) => {
          if (
            (errorCode === "language-not-supported" ||
              errorCode === "service-not-allowed" ||
              errorCode === "network" ||
              errorCode === "start-failed") &&
            typeof navigator !== "undefined" &&
            Boolean(navigator.mediaDevices?.getUserMedia) &&
            typeof MediaRecorder !== "undefined"
          ) {
            fellBackToRecorder = true;
            startMediaRecorderVoice();
          } else if (errorCode !== "aborted" && errorCode !== "no-speech") {
            setVoiceMessage(t.voice.ttsUnavailable);
          }
        }
      );
      return;
    }

    startMediaRecorderVoice();
  };

  const handleReadReply = async (msg: ChatMessage) => {
    if (!msg.text) return;
    if (speakingMsgId === msg.id) {
      stopAllSpeech();
      setSpeakingMsgId(null);
      return;
    }
    setVoiceMessage(null);
    await speakTextSmart({
      text: msg.text,
      language: profile.language,
      unavailableMessage: t.voice.voiceUnavailable,
      onStart: () => setSpeakingMsgId(msg.id),
      onEnd: () => setSpeakingMsgId(null),
      onUnavailable: (msgErr) => {
        setSpeakingMsgId(null);
        setVoiceMessage(msgErr);
      },
    });
  };

  const suggestions = getStepSuggestedQuestions(currentStep, t);
  const stepLabel = t.vayu.stepNames[currentStep];
  const currentLanguageLabel =
    SUPPORTED_LANGUAGES.find((item) => item.code === profile.language)?.nativeLabel ??
    profile.language;

  return (
    <>
      <button
        ref={fabRef}
        type="button"
        className="vayu-fab no-print"
        aria-label={t.vayu.askButton}
        aria-expanded={isOpen}
        aria-controls="vayu-drawer-panel"
        onClick={() => onOpenChange(!isOpen)}
      >
        <span aria-hidden="true">💬</span> {t.vayu.askButton}
      </button>

      {isOpen && (
        <div
          className="vayu-backdrop no-print"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              onOpenChange(false);
            }
          }}
        >
          <section
            ref={panelRef}
            id="vayu-drawer-panel"
            className="vayu-drawer"
            role="dialog"
            aria-modal="true"
            aria-labelledby="vayu-panel-title"
          >
            <div className="vayu-drawer-header">
              <div>
                <h2 id="vayu-panel-title" style={{ margin: 0, fontSize: "1.12rem" }}>
                  {t.vayu.title}
                </h2>
                <div className="vayu-context-row">
                  <span className="badge">
                    {t.vayu.aqiContextPrefix} {stepLabel}
                  </span>
                  {validAqi ? (
                    <span className="badge">
                      {validAqi.location_name} · AQI {validAqi.aqi}
                    </span>
                  ) : (
                    <span className="badge">{location || t.vayu.stepNames.location}</span>
                  )}
                </div>
              </div>
              <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: "36px", padding: "0.25rem 0.65rem", fontSize: "0.82rem" }}
                  onClick={handleClearChat}
                  disabled={messages.length === 0 && !streaming}
                >
                  {t.vayu.clearBtn}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: "36px", padding: "0.25rem 0.65rem", fontSize: "0.82rem" }}
                  aria-label={t.vayu.closeBtn}
                  onClick={() => onOpenChange(false)}
                >
                  {t.vayu.closeBtn}
                </button>
              </div>
            </div>

            {!validAqi && (
              <div role="status" className="alert-box" style={{ marginBottom: "0.65rem", fontSize: "0.85rem" }}>
                {t.vayu.noAqiNotice}
              </div>
            )}

            <div className="vayu-messages">
              {messages.length === 0 ? (
                <div className="vayu-empty">
                  <p style={{ margin: "0 0 0.35rem", fontWeight: 700 }}>{t.vayu.intro}</p>
                  <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--theme-muted)" }}>
                    {t.vayu.emptyHistory}
                  </p>
                </div>
              ) : (
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`vayu-msg ${msg.role === "user" ? "vayu-msg-user" : "vayu-msg-assistant"}`}
                  >
                    <div
                      style={{
                        fontSize: "0.75rem",
                        fontWeight: 700,
                        marginBottom: "0.2rem",
                        color: "var(--theme-muted)",
                      }}
                    >
                      {msg.role === "user" ? "You" : "Vayu"}
                    </div>

                    {msg.escalateToDoctor && (
                      <div role="alert" className="alert-box" style={{ marginBottom: "0.45rem" }}>
                        {t.chat.emergencyBanner}
                      </div>
                    )}

                    {msg.streaming && !msg.text ? (
                      <div className="vayu-typing" role="status" aria-label={t.vayu.typing}>
                        <span className="sr-only">{t.vayu.typing}</span>
                        <span className="vayu-typing-dot" aria-hidden="true" />
                        <span className="vayu-typing-dot" aria-hidden="true" />
                        <span className="vayu-typing-dot" aria-hidden="true" />
                      </div>
                    ) : (
                      <div style={{ whiteSpace: "pre-wrap" }}>{msg.text}</div>
                    )}

                    {msg.role === "assistant" && !msg.streaming && msg.text && (
                      <div style={{ marginTop: "0.5rem" }}>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{
                            minHeight: "34px",
                            padding: "0.25rem 0.6rem",
                            fontSize: "0.82rem",
                          }}
                          onClick={() => void handleReadReply(msg)}
                        >
                          {speakingMsgId === msg.id ? t.chat.stopReplyBtn : t.chat.readReplyBtn}
                        </button>
                      </div>
                    )}

                    {msg.kbCitations && msg.kbCitations.length > 0 && (
                      <div className="citation-box citation-kb">
                        <strong>{t.chat.kbCitations}</strong>
                        <ul style={{ margin: "0.3rem 0 0", paddingLeft: "1.1rem" }}>
                          {msg.kbCitations.map((c) => (
                            <li key={c.source_id}>
                              <strong>{c.title}</strong> ({c.source_id}): {c.excerpt}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {msg.searchCitations && msg.searchCitations.length > 0 && (
                      <div className="citation-box citation-web">
                        <strong>{t.chat.searchCitations}</strong>
                        <ul style={{ margin: "0.3rem 0 0", paddingLeft: "1.1rem" }}>
                          {msg.searchCitations.map((c) => (
                            <li key={c.source_id}>
                              {c.url ? (
                                <a href={c.url} target="_blank" rel="noreferrer">
                                  {c.title}
                                </a>
                              ) : (
                                c.title
                              )}{" "}
                              — {c.excerpt}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <div className="chip-row" role="group" aria-label="Suggested questions for Vayu">
              {suggestions.map((sug) => (
                <button
                  key={sug}
                  type="button"
                  className="chip"
                  disabled={streaming}
                  onClick={() => void askQuestion(sug)}
                >
                  {sug}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void askQuestion(question);
              }}
              className="input-row"
              style={{ marginBottom: "0.45rem" }}
            >
              <label htmlFor="chat-question-input" className="skip-link">
                {t.vayu.title}
              </label>
              <input
                ref={inputRef}
                id="chat-question-input"
                className="text-input"
                type="text"
                maxLength={500}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={t.chat.placeholder}
              />
              {isVoiceInputSupported() && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  aria-pressed={listening}
                  aria-label={`${listening ? t.chat.listening : t.chat.voiceBtn} (${currentLanguageLabel})`}
                  title={`${t.chat.voiceBtn} (${currentLanguageLabel})`}
                  onClick={handleVoice}
                  disabled={streaming}
                >
                  {listening ? t.chat.listening : t.chat.voiceBtn}
                </button>
              )}
              {!streaming ? (
                <button type="submit" className="btn btn-primary">
                  {t.chat.sendBtn}
                </button>
              ) : (
                <button type="button" className="btn btn-danger" onClick={handleStop}>
                  {t.chat.stopBtn}
                </button>
              )}
            </form>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.45rem",
                fontSize: "0.84rem",
              }}
            >
              <input
                type="checkbox"
                checked={includeWeb}
                onChange={(e) => setIncludeWeb(e.target.checked)}
              />
              {t.chat.webToggle}
            </label>

            {error && (
              <div role="alert" className="alert-box" style={{ marginTop: "0.55rem" }}>
                {error}
              </div>
            )}

            {voiceMessage && (
              <div role="status" className="alert-box" style={{ marginTop: "0.55rem" }}>
                {voiceMessage}
              </div>
            )}

            <p className="disclaimer" style={{ marginTop: "0.65rem", marginBottom: 0 }}>
              {disclaimer}
            </p>
          </section>
        </div>
      )}
    </>
  );
}
