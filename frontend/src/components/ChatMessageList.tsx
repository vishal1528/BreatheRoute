/** Renders Vayu conversation bubbles, typing state, TTS replay controls, and citations. */

import type { TranslationDict } from "../i18n";
import type { ChatMessage } from "../types/api";

interface ChatMessageListProps {
  messages: ChatMessage[];
  speakingMsgId: string | null;
  t: TranslationDict;
  onReadReply: (msg: ChatMessage) => void;
}

export function ChatMessageList({ messages, speakingMsgId, t, onReadReply }: ChatMessageListProps) {
  if (messages.length === 0) {
    return (
      <div className="vayu-messages">
        <div className="vayu-empty">
          <p style={{ margin: "0 0 0.35rem", fontWeight: 700 }}>{t.vayu.intro}</p>
          <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--theme-muted)" }}>
            {t.vayu.emptyHistory}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="vayu-messages">
      {messages.map((msg) => (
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
                style={{ minHeight: "44px", padding: "0.35rem 0.75rem", fontSize: "0.84rem" }}
                onClick={() => onReadReply(msg)}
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
      ))}
    </div>
  );
}
