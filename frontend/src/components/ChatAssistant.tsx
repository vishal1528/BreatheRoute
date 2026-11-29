import { type Dispatch, type SetStateAction, useEffect, useRef, useState } from "react";
import {
  buildMinimalChatProfile,
  createChatMessageIds,
  getStepSuggestedQuestions,
} from "../hooks/chatPromptHelpers";
import { useDialogFocusTrap } from "../hooks/useDialogFocusTrap";
import { useVayuVoice } from "../hooks/useVayuVoice";
import { SUPPORTED_LANGUAGES, type TranslationDict } from "../i18n";
import { localizeApiError, streamChatQuestion } from "../services/api";
import {
  isVoiceInputSupported,
  onSpeechStopped,
  speakTextSmart,
  stopAllSpeech,
} from "../services/speech";
import type { AQIData, ChatMessage, HouseholdProfile, VayuStep } from "../types/api";
import { ChatMessageList } from "./ChatMessageList";

export { buildMinimalChatProfile, getStepSuggestedQuestions };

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
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const [includeWeb, setIncludeWeb] = useState(false);
  const [disclaimer, setDisclaimer] = useState(
    "This is general guidance, not medical advice. Consult a doctor for respiratory symptoms."
  );
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const fabRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const { listening, voiceMessage, setVoiceMessage, handleVoice } = useVayuVoice({
    language: profile.language,
    unavailableMessage: t.voice.ttsUnavailable,
    onTranscript: setQuestion,
  });

  useEffect(() => onSpeechStopped(() => setSpeakingMsgId(null)), [profile.language]);

  useDialogFocusTrap({
    isOpen,
    panelRef,
    initialFocusRef: inputRef,
    returnFocusRef: fabRef,
    onClose: () => onOpenChange(false),
  });

  const askQuestion = async (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed) return;
    abortRef.current?.abort();
    stopAllSpeech();
    const controller = new AbortController();
    abortRef.current = controller;

    const [userMsgId, assistantMsgId] = createChatMessageIds();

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
        <div className="vayu-backdrop no-print">
          <button
            type="button"
            className="vayu-backdrop-scrim"
            aria-label={t.vayu.closeBtn}
            tabIndex={-1}
            onClick={() => onOpenChange(false)}
          />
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
                  style={{ minHeight: "44px", padding: "0.35rem 0.75rem", fontSize: "0.84rem" }}
                  onClick={handleClearChat}
                  disabled={messages.length === 0 && !streaming}
                >
                  {t.vayu.clearBtn}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: "44px", padding: "0.35rem 0.75rem", fontSize: "0.84rem" }}
                  aria-label={t.vayu.closeBtn}
                  onClick={() => onOpenChange(false)}
                >
                  {t.vayu.closeBtn}
                </button>
              </div>
            </div>

            {!validAqi && (
              <div
                role="status"
                className="alert-box"
                style={{ marginBottom: "0.65rem", fontSize: "0.85rem" }}
              >
                {t.vayu.noAqiNotice}
              </div>
            )}

            <ChatMessageList
              messages={messages}
              speakingMsgId={speakingMsgId}
              t={t}
              onReadReply={(msg) => void handleReadReply(msg)}
            />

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
                aria-invalid={Boolean(error)}
                aria-describedby={error ? "chat-error-alert" : undefined}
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
              <div
                id="chat-error-alert"
                role="alert"
                className="alert-box"
                style={{ marginTop: "0.55rem" }}
              >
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
