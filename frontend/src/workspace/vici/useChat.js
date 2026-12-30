import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { DATA_CHANGED } from "../ui";
import { missingOf, tooMuch } from "./record";
import { viciError } from "./useVici";

const CODES = ["refused", "empty", "too_long", "record", "record_plan", "record_role"];
const ACTIONS = ["create", "record"]; // work shown as a card; "open" only moves the page
export const MAX_CHARS = 4000;
const MONEY = ["sale", "expense"];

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
  const patchAction = useCallback((change, turn = {}) => {
    const i = turnsRef.current.findLastIndex((m) => m.action);
    if (i >= 0) setTurns(turnsRef.current.map((m, j) => (j === i ? { ...m, ...turn, action: { ...m.action, ...change } } : m)));
  }, [setTurns]);
  const lastAction = () => turnsRef.current.findLast((m) => m.action)?.action;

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
      const answer = { role: "assistant", content: res.reply, english: res.reply_english, code, action: ACTIONS.includes(res.action?.kind) ? res.action : undefined, next: res.next || undefined };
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
    const action = lastAction();
    return action && !action.status ? action : null;
  };

  /** A record that cannot be saved yet: something is missing, or stock would go below zero. */
  const incomplete = (action) => action?.kind === "record"
    && (missingOf(action.record).length > 0 || tooMuch(action.record, (action.products || []).find((p) => p.id === action.record.listing)));

  /** One tap: the record goes through /vici/records/save/ (stock through the stock book). Resolves to what was saved. */
  const saveRecord = async (action) => {
    const r = action.record;
    try {
      const res = await api.post("/vici/records/save/", {
        org: org.slug, kind: r.kind, date: r.date, amount: MONEY.includes(r.kind) && r.amount ? r.amount : null,
        quantity: r.quantity || null, listing: r.listing || null, product: r.product || "", unit: r.unit || "",
        category: r.kind === "expense" ? r.category || "other" : "",
      });
      patchAction({ status: "saved", result: res, undoUntil: Date.now() + (res.undo_seconds || 10) * 1000 }, { next: res.next || undefined });
      window.dispatchEvent(new Event(DATA_CHANGED));
      return res;
    } catch (err) {
      patchAction({ status: undefined, error: err.message });
      return false;
    }
  };

  /** Change the record on the card before it is saved. */
  const edit = (change) => {
    const action = pending();
    if (action?.kind === "record") patchAction({ record: { ...action.record, ...change }, error: null });
  };

  /** Take back the record just saved, while the card still offers it. */
  const undo = async () => {
    const action = lastAction();
    if (action?.kind !== "record" || action.status !== "saved" || !action.result?.undo) return false;
    patchAction({ status: "undoing", error: null });
    try {
      const res = await api.post("/vici/records/undo/", { undo: action.result.undo, org: org.slug });
      patchAction({ status: "undone", undone: res }, { next: undefined });
      window.dispatchEvent(new Event(DATA_CHANGED));
      return res;
    } catch (err) {
      patchAction({ status: "saved", undoUntil: 0, error: err.message });
      return false;
    }
  };

  /** The record saved last, while it can still be undone. */
  const undoable = () => {
    const action = lastAction();
    return action?.kind === "record" && action.status === "saved" && action.undoUntil > Date.now() ? action : null;
  };

  /** Save the prepared work through the normal endpoint, as if it had been typed into the form. */
  const confirm = async () => {
    const action = pending();
    if (!action || incomplete(action)) return false;
    patchAction({ status: "saving", error: null });
    if (action.kind === "record") return saveRecord(action);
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
  return { turns, busy, error, ask, retry, reset, pending, incomplete, confirm, cancel, edit, undo, undoable, flag };
}
