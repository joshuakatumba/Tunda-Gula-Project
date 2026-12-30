import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { recordingType } from "./useVoice";

const TICK = 50; // ms between level checks
const END_SILENCE = 1100; // quiet this long ends your turn
const MIN_SPEECH = 250; // shorter sounds are ignored
const MAX_TURN = 45000;
const FRESH = 8000; // without speech, start a new recording this often so it never carries long silence
const BARGE_IN = 350; // talking this long over an answer stops it
const QUIETEST = 0.006; // speech is never softer than this
const NO_SOUND = 0.0008; // a working microphone is always above this
const MAX_PARTS = 3;
const VOICE_WAIT = 20000; // the answer is on screen; do not hold the conversation for its sound

/** An answer in up to three parts, so the first words are heard while the rest is still being made. */
export function parts(text) {
  const out = [];
  for (const sentence of text.slice(0, 1500).match(/[^.!?]+(?:[.!?]+(?=\s|$)|[.!?](?=\S)|$)+/g) || [text]) {
    const last = out.length - 1;
    if (last >= 0 && (out[last].length < 25 || out.length === MAX_PARTS || /\d[.]$/.test(out[last]))) out[last] += sentence;
    else out.push(sentence);
  }
  return out.map((p) => p.trim()).filter(Boolean);
}

const YES = {
  en: ["yes", "yeah", "yep", "confirm", "confirmed", "okay", "ok", "correct", "save"],
  lg: ["yee", "ye", "kakasa", "kale", "weewaawo", "kituufu", "tereka"],
  sw: ["ndiyo", "ndio", "sawa", "thibitisha", "hifadhi", "sahihi"],
};
const NO = {
  en: ["no", "not", "don't", "dont", "cancel", "stop", "wrong", "wait", "change"],
  lg: ["nedda", "sazaamu", "lekera", "si", "kyusa", "linda"],
  sw: ["hapana", "ghairi", "acha", "sio", "si", "badilisha", "subiri"],
};

const UNDO = {
  en: ["undo", "take it back", "remove it", "delete it"],
  lg: ["kiggyewo", "kiggyeko", "ggyawo", "kizzeeyo", "kisazeemu", "sazaamu"],
  sw: ["tendua", "rudisha", "futa", "ondoa"],
  nyn: ["kiihemu", "kigarure", "sazamu"],
};

/** "undo", said alone or nearly: take back the record just saved. */
export function isUndo(text, lang) {
  const said = text.toLowerCase().replace(/[^\p{L}' ]/gu, " ").replace(/\s+/g, " ").trim();
  if (!said || said.split(" ").length > 4) return false;
  return [...UNDO.en, ...(UNDO[lang] || [])].some((w) => ` ${said} `.includes(` ${w} `));
}

/** "yes", "no" or null. Only a short, plain reply counts, so money is never moved on a guess. */
export function verdict(text, lang) {
  const words = text.toLowerCase().replace(/[^\p{L}' ]/gu, " ").split(/\s+/).filter(Boolean);
  if (!words.length || words.length > 4) return null;
  const has = (lists) => words.some((w) => lists.en.includes(w) || (lists[lang] || []).includes(w));
  if (has(NO)) return "no";
  return has(YES) ? "yes" : null;
}

/**
 * A hands-free conversation: listen → write down → answer → speak → listen.
 * onHeard(text) returns the words to say back, or "" for none. onMissed(silent) is called when nothing was
 * understood; silent is true when the microphone gives no sound at all.
 * state: starting | listening | hearing | thinking | speaking | paused
 */
export function useLive({ lang, org, speaks, onHeard, onMissed, onError }) {
  const [state, setStateValue] = useState("starting");
  const level = useRef(0); // 0–1, read by the curve on every frame
  const at = useRef("starting");
  const io = useRef({});
  const handlers = useRef({});
  handlers.current = { lang, speaks, onHeard, onMissed, onError };

  const setState = useCallback((s) => { at.current = s; setStateValue(s); }, []);

  const hush = useCallback(() => {
    const { audio } = io.current;
    if (!audio) return;
    audio.pause();
    URL.revokeObjectURL(audio.src);
    io.current.audio = null;
  }, []);

  const dropRecording = useCallback(() => {
    const { recorder } = io.current;
    if (recorder) { recorder.onstop = null; if (recorder.state !== "inactive") recorder.stop(); }
    io.current.recorder = null;
  }, []);

  const listen = useCallback(() => {
    const x = io.current;
    if (!x.stream) return;
    hush();
    dropRecording();
    const type = recordingType();
    const recorder = new MediaRecorder(x.stream, type ? { mimeType: type } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => x.take?.(new Blob(chunks, { type: (recorder.mimeType || "audio/webm").split(";")[0] }));
    Object.assign(x, { recorder, speech: 0, quiet: 0, since: Date.now() });
    recorder.start();
    setState("listening");
  }, [dropRecording, hush, setState]);

  const speak = useCallback(async (text) => {
    const x = io.current;
    const { lang: language, speaks: hasVoice, onError: fail } = handlers.current;
    if (!text || !hasVoice) { listen(); return; }
    const turn = (x.turn = (x.turn || 0) + 1);
    const current = () => x.stream && x.turn === turn && at.current !== "paused";
    try {
      const made = parts(text).map((part) => api.blob("/vici/speak/", { text: part, lang: language, org }));
      made.forEach((m) => m.catch(() => {})); // a later part is awaited below, or never
      for (const part of made) {
        const late = new Promise((resolve) => { setTimeout(resolve, VOICE_WAIT); });
        const blob = await Promise.race([part, late]);
        if (!current()) return;
        if (!blob) { fail("vici.err_speak"); break; }
        hush();
        const audio = new Audio(URL.createObjectURL(blob));
        x.audio = audio;
        x.out = x.ctx.createAnalyser();
        x.ctx.createMediaElementSource(audio).connect(x.out);
        x.out.connect(x.ctx.destination);
        x.over = 0;
        setState("speaking");
        await new Promise((resolve, reject) => {
          audio.onended = resolve;
          audio.onpause = resolve; // interrupted
          audio.onerror = () => reject(new Error("audio"));
          audio.play().catch(reject);
        });
        if (!current()) return;
      }
      listen();
    } catch (err) {
      if (!current()) return;
      if (err.status !== 403) fail("vici.err_speak"); // a plan limit shows its own screen
      listen();
    }
  }, [hush, listen, org, setState]);

  useEffect(() => {
    const x = io.current;
    let alive = true;
    let timer;

    x.take = async (blob) => {
      setState("thinking");
      const { lang: language, onHeard: heard, onError: fail } = handlers.current;
      try {
        const form = new FormData();
        form.append("audio", new File([blob], `speech.${blob.type.split("/")[1] || "webm"}`, { type: blob.type }));
        form.append("lang", language);
        form.append("org", org);
        const { text } = await api.upload("/vici/transcribe/", form);
        if (!alive || at.current === "paused") return;
        if (!text) { handlers.current.onMissed(false); listen(); return; }
        const answer = await heard(text);
        if (alive && at.current !== "paused") speak(answer);
      } catch (err) {
        if (!alive) return;
        if (err.status === 403) { setState("paused"); return; }
        fail(err.status === 429 ? "vici.err_busy" : "vici.err_voice");
        listen();
      }
    };

    const samples = new Float32Array(1024);
    const loudness = (analyser) => {
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const v of samples) sum += v * v;
      return Math.sqrt(sum / samples.length);
    };
    let floor = 0.002; // the room without speech
    let peak = 0;
    const tick = () => {
      const mic = loudness(x.mic);
      const threshold = Math.max(QUIETEST, floor * 3);
      floor += (mic - floor) * (mic < floor ? 0.2 : mic > threshold ? 0.002 : 0.02); // a fan that starts up is learned slowly
      peak = Math.max(peak, mic);
      const loud = mic > threshold;
      if (at.current === "speaking" && x.out) {
        level.current = Math.min(1, loudness(x.out) * 5);
        x.over = mic > threshold * 2 ? (x.over || 0) + TICK : 0;
        if (x.over >= BARGE_IN) { x.turn += 1; listen(); }
        return;
      }
      if (at.current !== "listening" && at.current !== "hearing") { level.current = 0; return; }
      level.current = Math.min(1, mic * 8);
      if (loud) {
        x.speech += TICK;
        x.quiet = 0;
        if (at.current === "listening" && x.speech >= MIN_SPEECH) setState("hearing");
      } else {
        x.quiet += TICK;
      }
      const length = Date.now() - x.since;
      if (at.current === "hearing" && (x.quiet >= END_SILENCE || length > MAX_TURN)) {
        setState("thinking");
        x.recorder?.stop();
        x.recorder = null;
      } else if (at.current === "listening" && x.quiet >= END_SILENCE && (x.speech > 0 || length > FRESH)) {
        if (length > FRESH && peak < NO_SOUND) handlers.current.onMissed(true);
        listen();
      }
    };

    (async () => {
      let stream;
      const ctx = new (window.AudioContext || window.webkitAudioContext)(); // before waiting, while the tap still counts
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      } catch {
        ctx.close();
        if (alive) { handlers.current.onError("vici.err_mic"); setState("paused"); }
        return;
      }
      if (!alive) { stream.getTracks().forEach((track) => track.stop()); ctx.close(); return; }
      x.stream = stream;
      x.ctx = ctx;
      ctx.resume?.();
      x.mic = x.ctx.createAnalyser();
      x.ctx.createMediaStreamSource(stream).connect(x.mic);
      listen();
      timer = setInterval(tick, TICK);
    })();

    return () => {
      alive = false;
      clearInterval(timer);
      x.turn = (x.turn || 0) + 1;
      hush();
      dropRecording();
      x.stream?.getTracks().forEach((track) => track.stop());
      x.ctx?.close();
      io.current = {};
    };
  }, [dropRecording, hush, listen, org, setState, speak]);

  const pause = useCallback(() => { io.current.turn = (io.current.turn || 0) + 1; hush(); dropRecording(); setState("paused"); }, [dropRecording, hush, setState]);
  const resume = useCallback(() => { if (io.current.stream) { io.current.ctx?.resume?.(); listen(); } }, [listen]);
  return { state, level, pause, resume, speak, interrupt: listen };
}
