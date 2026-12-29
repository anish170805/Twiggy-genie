"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

export type VoiceLang = "en-IN" | "hi-IN";

type SpeechResultItem = { transcript: string; isFinal?: boolean };
type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<SpeechResultItem> & { isFinal?: boolean }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const DEVANAGARI_RE = /[\u0900-\u097F]/;
const INDIAN_VOICE_NAMES = /neerja|prabhat|swara|madhur|heera|ravi|rishi|veena|lekha|aditi|kajal|ananya|aarti|arjun|kalpana|hemant|india|hindi|हिन्दी/i;
const NATURAL_VOICE_NAMES = /natural|neural|online|google/i;

function recognitionClass() {
  const w = window as SpeechWindow;
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

function getVoices(): SpeechSynthesisVoice[] {
  if (!("speechSynthesis" in window)) return [];
  return window.speechSynthesis.getVoices();
}

function scoreVoice(voice: SpeechSynthesisVoice, preferHindi: boolean): number {
  const lang = voice.lang.toLowerCase();
  const name = voice.name;
  let score = 0;

  if (preferHindi) {
    if (lang === "hi-in" || lang.startsWith("hi-")) score += 100;
    else if (lang === "en-in") score += 70;
    else if (INDIAN_VOICE_NAMES.test(name)) score += 50;
  } else {
    if (lang === "en-in") score += 100;
    else if (lang === "hi-in" || lang.startsWith("hi-")) score += 75;
    else if (INDIAN_VOICE_NAMES.test(name)) score += 60;
    else if (lang.startsWith("en-gb")) score += 20;
    else if (lang.startsWith("en-")) score += 10;
  }

  if (score > 0 && NATURAL_VOICE_NAMES.test(name)) score += 30;
  if (score > 0 && /neerja|swara|prabhat|madhur|google हिन्दी/i.test(name)) score += 15;
  if (score > 0 && !voice.localService) score += 5;

  return score;
}

function pickIndianVoice(text: string): SpeechSynthesisVoice | null {
  const voices = getVoices();
  if (!voices.length) return null;
  // Match TTS voice to the actual script of the reply: mobile hi-IN voices
  // often mangle Latin/Hinglish text, whereas en-IN handles English & Hinglish cleanly.
  const preferHindi = DEVANAGARI_RE.test(text);

  let best: SpeechSynthesisVoice | null = null;
  let bestScore = 0;
  for (const voice of voices) {
    const score = scoreVoice(voice, preferHindi);
    if (score > bestScore) {
      best = voice;
      bestScore = score;
    }
  }
  return best;
}

function formatForSpeech(answer: string, preferHindi: boolean): string {
  const currency = preferHindi ? "rupay" : "rupees";
  return answer
    .replace(/[0-9a-f]{8}-[0-9a-f-]{27}/gi, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}✅❌]/gu, "")
    .replace(/₹\s?(\d[\d,]*)/g, `$1 ${currency}`)
    .replace(/₹\s?/g, `${currency} `)
    .replace(/\bETA\b/g, preferHindi ? "delivery time" : "estimated delivery")
    .replace(/\s*×\s*/g, " ")
    .replace(/\s*·\s*/g, ", ")
    .replace(/\s*\|\s*/g, ", ")
    .replace(/\n+/g, ". ")
    .replace(/\.\s*\./g, ".")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function speakNow(answer: string) {
  const hasDevanagari = DEVANAGARI_RE.test(answer);
  const text = formatForSpeech(answer, hasDevanagari);
  if (!text) return;

  const utterance = new SpeechSynthesisUtterance(text);
  const voice = pickIndianVoice(answer);
  if (voice) {
    utterance.voice = voice;
    utterance.lang = voice.lang;
  } else {
    utterance.lang = hasDevanagari ? "hi-IN" : "en-IN";
  }
  utterance.rate = 0.96;
  utterance.pitch = 1.0;
  utterance.volume = 1;

  const synth = window.speechSynthesis;
  if (synth.speaking || synth.pending) {
    synth.cancel();
    window.setTimeout(() => synth.speak(utterance), 60);
  } else {
    synth.speak(utterance);
  }
}

export function speak(answer: string) {
  if (!("speechSynthesis" in window)) return;
  if (getVoices().length > 0) {
    speakNow(answer);
    return;
  }
  // Voices often load asynchronously on first page load.
  const handleVoicesChanged = () => {
    window.speechSynthesis.removeEventListener("voiceschanged", handleVoicesChanged);
    speakNow(answer);
  };
  window.speechSynthesis.addEventListener("voiceschanged", handleVoicesChanged, { once: true });
  window.setTimeout(() => {
    window.speechSynthesis.removeEventListener("voiceschanged", handleVoicesChanged);
    if (!window.speechSynthesis.speaking) speakNow(answer);
  }, 300);
}

const subscribe = () => () => {};

export function useVoice(onError: (message: string) => void) {
  const supported = useSyncExternalStore(subscribe, () => Boolean(recognitionClass()), () => false);
  const [listening, setListening] = useState(false);
  const [lang, setLang] = useState<VoiceLang>("en-IN");
  const active = useRef<Recognition | null>(null);

  useEffect(() => {
    // Warm up voices early so the first spoken reply picks an Indian voice.
    if ("speechSynthesis" in window) {
      window.speechSynthesis.getVoices();
    }
    return () => {
      active.current?.abort();
      window.speechSynthesis?.cancel();
    };
  }, []);

  function toggleLang() {
    setLang((current) => (current === "en-IN" ? "hi-IN" : "en-IN"));
  }

  function toggle(onText: (text: string) => void) {
    if (active.current) {
      active.current.abort();
      return;
    }
    const Recognizer = recognitionClass();
    if (!Recognizer) return;
    // Stop speech first so the mic never hears the assistant.
    const wasSpeaking = Boolean(window.speechSynthesis?.speaking || window.speechSynthesis?.pending);
    window.speechSynthesis?.cancel();

    const recognition = new Recognizer();
    let delivered = false;
    recognition.lang = lang;
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      if (delivered) return;
      const firstResult = event.results[0];
      if (firstResult && firstResult.isFinal === false) return;
      delivered = true;
      const transcript = firstResult?.[0]?.transcript?.trim() ?? "";
      active.current = null;
      setListening(false);
      try {
        recognition.stop();
      } catch {
        // Ignore if already stopped.
      }
      if (transcript) onText(transcript);
    };
    recognition.onerror = (event) => {
      if (event.error !== "aborted") onError("Couldn’t hear you. Check mic permission and try again.");
    };
    recognition.onend = () => {
      if (active.current === recognition) {
        active.current = null;
        setListening(false);
      }
    };
    active.current = recognition;
    setListening(true);
    if (wasSpeaking) {
      window.setTimeout(() => {
        if (active.current === recognition) recognition.start();
      }, 150);
    } else {
      recognition.start();
    }
  }

  return { supported, listening, lang, toggleLang, toggle };
}
