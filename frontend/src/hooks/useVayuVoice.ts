/** Hook encapsulating multi-language Web Speech and MediaRecorder microphone input for Vayu. */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  isSpeechRecognitionSupported,
  startVoiceRecognition,
  transcribeUploadedOrRecordedBlob,
} from "../services/speech";
import type { Language } from "../types/api";

interface UseVayuVoiceParams {
  language: Language;
  unavailableMessage: string;
  onTranscript: (text: string) => void;
}

/** Manage Vayu microphone recording across Web Speech API and MediaRecorder fallback. */
export function useVayuVoice({ language, unavailableMessage, onTranscript }: UseVayuVoiceParams) {
  const [listening, setListening] = useState(false);
  const [voiceMessage, setVoiceMessage] = useState<string | null>(null);
  const [prevLanguage, setPrevLanguage] = useState(language);
  const recognitionStopRef = useRef<(() => void) | null>(null);

  if (language !== prevLanguage) {
    setPrevLanguage(language);
    setVoiceMessage(null);
    setListening(false);
  }

  const stopVoiceCapture = useCallback(() => {
    recognitionStopRef.current?.();
    recognitionStopRef.current = null;
    setListening(false);
  }, []);

  useEffect(() => {
    return () => {
      recognitionStopRef.current?.();
      recognitionStopRef.current = null;
    };
  }, [language]);

  const startMediaRecorderVoice = useCallback(() => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setListening(false);
      setVoiceMessage(unavailableMessage);
      return;
    }
    const captureLang = language;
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
              if (text) onTranscript(text);
            })
            .catch(() => setVoiceMessage(unavailableMessage))
            .finally(() => setListening(false));
        };
        recorder.start();
        recognitionStopRef.current = () => {
          if (recorder.state !== "inactive") recorder.stop();
        };
      })
      .catch(() => {
        setListening(false);
        setVoiceMessage(unavailableMessage);
      });
  }, [language, onTranscript, unavailableMessage]);

  const handleVoice = useCallback(() => {
    if (listening) {
      stopVoiceCapture();
      return;
    }
    setVoiceMessage(null);
    if (isSpeechRecognitionSupported()) {
      setListening(true);
      let fellBackToRecorder = false;
      recognitionStopRef.current = startVoiceRecognition(
        language,
        onTranscript,
        () => {
          if (!fellBackToRecorder) setListening(false);
        },
        (errorCode) => {
          const canRecord =
            typeof navigator !== "undefined" &&
            Boolean(navigator.mediaDevices?.getUserMedia) &&
            typeof MediaRecorder !== "undefined";
          const recoverable =
            errorCode === "language-not-supported" ||
            errorCode === "service-not-allowed" ||
            errorCode === "network" ||
            errorCode === "start-failed";
          if (recoverable && canRecord) {
            fellBackToRecorder = true;
            startMediaRecorderVoice();
          } else if (errorCode !== "aborted" && errorCode !== "no-speech") {
            setVoiceMessage(unavailableMessage);
          }
        }
      );
      return;
    }
    startMediaRecorderVoice();
  }, [
    language,
    listening,
    onTranscript,
    startMediaRecorderVoice,
    stopVoiceCapture,
    unavailableMessage,
  ]);

  return {
    listening,
    voiceMessage,
    setVoiceMessage,
    handleVoice,
  };
}
