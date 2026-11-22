"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

// The Web Speech API isn't in TypeScript's DOM types yet; this is the part we use.
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult:
    ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  start(): void;
  stop(): void;
}
type RecognitionCtor = new () => Recognition;

const noop = () => () => {};

function ctor(): RecognitionCtor | undefined {
  if (typeof window === "undefined") return undefined;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

/** Dictation through the browser's speech recognition, where it exists. Each final phrase
 * is passed to `onText`; nothing is sent anywhere by this app. */
export function useDictation(onText: (text: string) => void) {
  // False on the server and in browsers without the API.
  const supported = useSyncExternalStore(
    noop,
    () => !!ctor(),
    () => false,
  );
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string>();
  const rec = useRef<Recognition | null>(null);
  const cb = useRef(onText);
  useEffect(() => {
    cb.current = onText;
  });

  useEffect(() => () => rec.current?.stop(), []);

  const start = () => {
    const C = ctor();
    if (!C) return;
    const r = new C();
    r.lang = navigator.language || "en-IN";
    r.continuous = true;
    r.interimResults = false;
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]!;
        if (res.isFinal) cb.current(res[0].transcript.trim());
      }
    };
    r.onend = () => setListening(false);
    r.onerror = (e) => {
      setError(e.error === "not-allowed" ? "Microphone access was blocked." : "Dictation stopped.");
      setListening(false);
    };
    rec.current = r;
    setError(undefined);
    r.start();
    setListening(true);
  };
  const stop = () => rec.current?.stop();

  return { supported, listening, error, start, stop };
}
