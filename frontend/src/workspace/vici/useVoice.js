import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";

const MAX_MS = 60000;
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];

export const recordingType = () => TYPES.find((type) => MediaRecorder.isTypeSupported(type));

export const canRecord = () => typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && !!window.MediaRecorder;

/** Record up to a minute of speech and turn it into text. state: idle | recording | transcribing */
export function useRecorder({ lang, org, onText, onError }) {
  const [state, setState] = useState("idle");
  const rec = useRef(null);
  const alive = useRef(true);
  const starting = useRef(false);

  const stop = useCallback(() => {
    if (rec.current?.state === "recording") rec.current.stop();
  }, []);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; stop(); };
  }, [stop]);

  const start = async () => {
    if (starting.current) return;
    starting.current = true;
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      onError("vici.err_mic");
      return;
    } finally {
      starting.current = false;
    }
    const release = () => stream.getTracks().forEach((track) => track.stop());
    if (!alive.current) { release(); return; }

    const mimeType = recordingType();
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks = [];
    const timer = setTimeout(stop, MAX_MS);
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = async () => {
      clearTimeout(timer);
      release();
      if (!alive.current) return;
      setState("transcribing");
      try {
        const type = (recorder.mimeType || "audio/webm").split(";")[0];
        const form = new FormData();
        form.append("audio", new File(chunks, `speech.${type.split("/")[1]}`, { type }));
        form.append("lang", lang);
        form.append("org", org);
        const { text } = await api.upload("/vici/transcribe/", form);
        if (!alive.current) return;
        if (text) onText(text);
        else onError("vici.err_voice");
      } catch (err) {
        if (alive.current) onError(err.status === 429 ? "vici.err_busy" : "vici.err_voice");
      } finally {
        if (alive.current) setState("idle");
      }
    };
    rec.current = recorder;
    recorder.start();
    setState("recording");
  };

  return { state, start, stop };
}

/** Read one answer aloud at a time. `playing` is the id being loaded or played. */
export function useSpeaker({ org, onError }) {
  const [playing, setPlaying] = useState(null);
  const audio = useRef(null);
  const turn = useRef(0);

  const stop = useCallback(() => {
    turn.current += 1;
    if (audio.current) {
      audio.current.pause();
      URL.revokeObjectURL(audio.current.src);
      audio.current = null;
    }
    setPlaying(null);
  }, []);
  useEffect(() => stop, [stop]);

  const play = async (id, text, lang) => {
    stop();
    const mine = turn.current;
    setPlaying(id);
    try {
      const blob = await api.blob("/vici/speak/", { text: text.slice(0, 1500), lang, org });
      if (mine !== turn.current) return;
      const el = new Audio(URL.createObjectURL(blob));
      audio.current = el;
      el.onended = stop;
      await el.play();
    } catch (err) {
      if (mine !== turn.current) return;
      stop();
      onError(err.status === 429 ? "vici.err_busy" : "vici.err_speak");
    }
  };

  return { playing, play, stop };
}
