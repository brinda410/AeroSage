import { useCallback, useEffect, useRef, useState } from "react";

// Web Speech API: recognition is Chrome/Edge/Safari only; synthesis works everywhere.

export type VoiceState = "idle" | "listening" | "speaking" | "error";

interface RecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type RecognitionCtor = new () => RecognitionLike;

function recognitionCtor(): RecognitionCtor | null {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

const ERROR_TEXT: Record<string, string> = {
  "not-allowed": "Microphone access was blocked. Allow it in the browser's site settings, or type your question.",
  "service-not-allowed": "Speech recognition is disabled in this browser. Type your question instead.",
  "no-speech": "No speech was detected. Try again closer to the microphone.",
  "audio-capture": "No microphone was found.",
  network: "Speech recognition needs a network connection in this browser.",
};

/** Make aviation identifiers sound right when read aloud. */
export function speakable(text: string): string {
  return text
    .replace(/\b14 CFR\b/g, "14 C F R")
    .replace(/§\s*/g, "section ")
    .replace(/\bAD (\d{4})-(\d{2})-(\d{2})\b/g, "A D $1 dash $2 dash $3")
    .replace(/\bN(\d{1,5}[A-Z]{0,2})\b/g, (_, s: string) => `November ${s.split("").join(" ")}`);
}

export function useVoice(opts: { onTranscript: (text: string, final: boolean) => void }) {
  const [state, setState] = useState<VoiceState>("idle");
  const [error, setError] = useState<string | null>(null);
  const recRef = useRef<RecognitionLike | null>(null);
  const onTranscript = useRef(opts.onTranscript);
  onTranscript.current = opts.onTranscript;

  const sttSupported = recognitionCtor() !== null;
  const ttsSupported = typeof window !== "undefined" && "speechSynthesis" in window;

  const stopSpeaking = useCallback(() => {
    if (ttsSupported) window.speechSynthesis.cancel();
    setState((s) => (s === "speaking" ? "idle" : s));
  }, [ttsSupported]);

  const stopListening = useCallback(() => {
    recRef.current?.stop();
  }, []);

  const startListening = useCallback(() => {
    const Ctor = recognitionCtor();
    if (!Ctor) {
      setError("Voice input is not supported in this browser. Use Chrome or Edge, or type your question.");
      setState("error");
      return;
    }
    stopSpeaking();
    setError(null);
    const rec = new Ctor();
    rec.lang = "en-US";
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (e) => {
      let text = "";
      let final = false;
      for (let i = 0; i < e.results.length; i++) {
        text += e.results[i][0].transcript;
        final = e.results[i].isFinal;
      }
      onTranscript.current(text.trim(), final);
    };
    rec.onerror = (e) => {
      if (e.error === "aborted") return;
      setError(ERROR_TEXT[e.error] ?? `Voice input failed (${e.error}).`);
      setState("error");
    };
    rec.onend = () => setState((s) => (s === "listening" ? "idle" : s));
    recRef.current = rec;
    setState("listening");
    rec.start();
  }, [stopSpeaking]);

  const speak = useCallback(
    (text: string, rate = 1) => {
      if (!ttsSupported || !text) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(speakable(text));
      u.rate = rate;
      u.onend = () => setState("idle");
      u.onerror = () => setState("idle");
      setState("speaking");
      window.speechSynthesis.speak(u);
    },
    [ttsSupported],
  );

  useEffect(() => () => {
    recRef.current?.abort();
    if (ttsSupported) window.speechSynthesis.cancel();
  }, [ttsSupported]);

  return { state, error, sttSupported, ttsSupported, startListening, stopListening, speak, stopSpeaking, clearError: () => setError(null) };
}
