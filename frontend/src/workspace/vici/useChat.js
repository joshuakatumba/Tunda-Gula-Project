import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { DATA_CHANGED } from "../ui";
import { viciError } from "./useVici";

const CODES = ["refused", "empty", "too_long"];
export const MAX_CHARS = 4000;

/**
 * The conversation, shared by typing and talking. It lives above the panels, so
 * an answer still arrives while they are closed, and only in memory, so records
 * are never left in the browser's storage.
 */
export function useChat(org) {
  const { lang } = useI18n();
  const navigate = useNavigate();
  const [turns, setTurnsState] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const turnsRef = useRef([]);
  const working = useRef(false);
  const current = useRef(0); // bumped when the conversation is replaced, so late answers are dropped

  const setTurns = useCallback((next) => { turnsRef.current = next; setTurnsState(next); }, []);
  const patchAction = useCallback((change) => {
    const i = turnsRef.current.findLastIndex((m) => m.action);
    if (i >= 0) setTurns(turnsRef.current.map((m, j) => (j === i ? { ...m, action: { ...m.action, ...change } } : m)));
  }, [setTurns]);

  const request = async (history, spoken) => {
    const mine = current.current;
    working.current = true;
    setBusy(true);
    setError(null);
    try {
      const messages = history.filter((m) => !m.code && m.content).slice(-20)
        .map((m) => ({ role: m.role, content: m.content.slice(0, MAX_CHARS), ...(m.english ? { english: m.english.slice(0, MAX_CHARS) } : {}) }));
      const res = await api.post(`/vici/org/${org.slug}/chat/`, { messages, lang, spoken });
      if (mine !== current.current) return null;
      const code = res.reply ? undefined : CODES.includes(res.code) ? res.code : "empty";
      const asked = res.question_english ? [...history.slice(0, -1), { ...history.at(-1), english: res.question_english }] : history;
      const answer = { role: "assistant", content: res.reply, english: res.reply_english, code, action: res.action?.kind === "create" ? res.action : undefined, next: res.next || undefined };
      // A new card replaces one that was never confirmed.
      const settled = answer.action ? asked.map((m) => (m.action && !m.action.status ? { ...m, action: { ...m.action, status: "cancelled" } } : m)) : asked;
      setTurns([...settled, answer]);
      if (res.action?.kind === "open") navigate(`/app/${org.slug}/${res.action.to}`);
      return answer;
    } catch (err) {
      if (mine === current.current) setError(viciError(err));
      return null;
    } finally {
      if (mine === current.current) { working.current = false; setBusy(false); }
    }
  };

  /** Resolves to the answer, or null. `sent` is false when the question could not be sent. */
  const ask = (question, spoken = false) => {
    const content = question.trim();
    if (!content || working.current) return { sent: false, answer: Promise.resolve(null) };
    const history = [...turnsRef.current, { role: "user", content }];
    setTurns(history);
    return { sent: true, answer: request(history, spoken) };
  };

  const pending = () => {
    const action = turnsRef.current.findLast((m) => m.action)?.action;
    return action && !action.status ? action : null;
  };

  /** Save the prepared work through the normal endpoint, as if it had been typed into the form. */
  const confirm = async () => {
    const action = pending();
    if (!action) return false;
    patchAction({ status: "saving", error: null });
    try {
      await api.post(`/org/${org.slug}/${action.endpoint}`, action.payload);
      patchAction({ status: "saved" });
      navigate(`/app/${org.slug}/${action.page}`);
      window.dispatchEvent(new Event(DATA_CHANGED));
      return true;
    } catch (err) {
      patchAction({ status: undefined, error: err.message });
      return false;
    }
  };
  const cancel = () => pending() && patchAction({ status: "cancelled" });

  /** Thumbs down on answer i: noted for review, so Vici learns what it missed. */
  const flag = (i) => {
    const turns = turnsRef.current;
    const answer = turns[i];
    const question = turns.slice(0, i).findLast((m) => m.role === "user");
    if (!answer || answer.down || !question) return;
    setTurns(turns.map((m, j) => (j === i ? { ...m, down: true } : m)));
    api.post(`/vici/org/${org.slug}/feedback/`, {
      question: (question.english || question.content).slice(0, MAX_CHARS), reply: (answer.english || answer.content || "").slice(0, MAX_CHARS), lang,
    }).catch(() => {});
  };

  const retry = () => request(turnsRef.current, false);
  const reset = () => {
    current.current += 1;
    working.current = false;
    setTurns([]);
    setBusy(false);
    setError(null);
  };
  return { turns, busy, error, ask, retry, reset, pending, confirm, cancel, flag };
}
