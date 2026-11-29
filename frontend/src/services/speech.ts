/** Speech synthesis and voice recognition facade preserving stable imports. */

export { onSpeechStopped, speakTextSmart, stopAllSpeech } from "./speechPlayback";
export { findVoiceForLocale, loadSpeechVoices, splitSpeechSegments } from "./speechUtils";
export {
  getSpeechLocale,
  isSpeechRecognitionSupported,
  isVoiceInputSupported,
  startVoiceRecognition,
  transcribeUploadedOrRecordedBlob,
  type SpeechLocale,
} from "./speechRecognition";
