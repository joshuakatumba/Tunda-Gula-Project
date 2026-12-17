import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ArrowLeft, GraduationCap, MessageCircleQuestionMark, Mic, RotateCcw, Send, Square, SquarePen, Volume2, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { FINANCE } from "../nav";
import { Button } from "../ui";
import { Lessons, TeachForm } from "./Lessons";
import { parseReply, plainReply } from "./reply";
import { useViciStatus, viciError } from "./useVici";
import { canRecord, useRecorder, useSpeaker } from "./useVoice";

const CODES = ["refused", "empty", "too_long"];
const MAX_CHARS = 4000;

/** The conversation. Lives above the panel, so an answer still arrives while the panel is closed. */
function useChat(org) {
  const { lang } = useI18n();
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const current = useRef(0); // bumped when the conversation is replaced, so late answers are dropped

  const request = async (history) => {
    const mine = current.current;
    setBusy(true);
    setError(null);
    try {
      const messages = history.filter((m) => !m.code).slice(-20).map((m) => ({ role: m.role, content: m.content.slice(0, MAX_CHARS) }));
      const res = await api.post(`/vici/org/${org.slug}/chat/`, { messages, lang });
      if (mine !== current.current) return;
      const code = res.reply ? undefined : CODES.includes(res.code) ? res.code : "empty";
      setTurns([...history, { role: "assistant", content: res.reply, code }]);
    } catch (err) {
      if (mine === current.current) setError(viciError(err));
    } finally {
      if (mine === current.current) setBusy(false);
    }
  };

  /** Returns false when the question was not sent. */
  const ask = (question) => {
    const content = question.trim();
    if (!content || busy) return false;
    const history = [...turns, { role: "user", content }];
    setTurns(history);
    request(history);
    return true;
  };
  const retry = () => request(turns);
  const reset = () => {
    current.current += 1;
    setTurns([]);
    setBusy(false);
    setError(null);
  };
  return { turns, busy, error, ask, retry, reset };
}

/**
 * Vici, the workspace assistant: the top bar button and its side panel. Renders
 * nothing when the server has no assistant configured. The conversation lives in
 * memory only, so organization records are never left in the browser's storage.
 */
export default function Vici({ org }) {
  const { t } = useI18n();
  const status = useViciStatus();
  const [open, setOpen] = useState(false);
  const chat = useChat(org);
  const button = useRef(null);
  const close = useCallback(() => { setOpen(false); button.current?.focus(); }, []);

  if (!status.chat) return null;
  return (
    <>
      <button ref={button} type="button" className="tb-ctl vici-btn" onClick={() => (open ? close() : setOpen(true))} aria-expanded={open} aria-label={t("vici.open")} title={t("vici.open")}>
        <MessageCircleQuestionMark size={18} /><span className="ws-desk-only">Vici</span>
      </button>
      {open && createPortal(<Panel org={org} voice={status.voice} chat={chat} onClose={close} />, document.body)}
    </>
  );
}

function Panel({ org, voice, chat, onClose }) {
  const { t, lang } = useI18n();
  const { turns, busy, error } = chat;
  const [text, setText] = useState("");
  const [lessons, setLessons] = useState(false);
  const [teaching, setTeaching] = useState(null); // index of the answer being corrected
  const input = useRef(null);
  const end = useRef(null);

  const fail = (key) => toast.error(t(key));
  const recorder = useRecorder({
    lang,
    onError: fail,
    onText: (heard) => {
      setText((s) => (s.trim() ? `${s.trim()} ${heard}` : heard).slice(0, MAX_CHARS));
      input.current?.focus();
    },
  });
  const speaker = useSpeaker({ onError: fail });

  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns, busy, error]);
  useEffect(() => {
    const h = (e) => e.key === "Escape" && !e.defaultPrevented && !document.querySelector(".ws-overlay, .ws-drawer-overlay") && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);

  const submit = (question) => { if (chat.ask(question)) setText(""); };
  const reset = () => { speaker.stop(); chat.reset(); setTeaching(null); input.current?.focus(); };

  const starters = ["vici.ask_overview", FINANCE.includes(org.my_role) && "vici.ask_unpaid", "vici.ask_shipments", "vici.ask_howto"].filter(Boolean);
  const recording = recorder.state === "recording";

  return (
    <section className="ws-drawer vici" role="dialog" aria-label="Vici">
      <header className="ws-modal-h">
        {lessons && <Button variant="ghost" size="sm" icon={ArrowLeft} onClick={() => setLessons(false)} aria-label={t("vici.back")} title={t("vici.back")} style={{ marginLeft: 0 }} />}
        <h2>{lessons ? t("vici.lessons") : "Vici"}</h2>
        <div className="vici-tools">
          {!lessons && <Button variant="ghost" size="sm" icon={GraduationCap} onClick={() => setLessons(true)} aria-label={t("vici.lessons")} title={t("vici.lessons")} />}
          {!lessons && turns.length > 0 && <Button variant="ghost" size="sm" icon={SquarePen} onClick={reset} aria-label={t("vici.new")} title={t("vici.new")} />}
          <Button variant="ghost" size="sm" icon={X} onClick={onClose} aria-label={t("vici.close")} title={t("vici.close")} />
        </div>
      </header>

      {lessons && <div className="vici-log"><Lessons org={org} /></div>}
      <div className="vici-log" hidden={lessons} role="log" aria-live="polite" aria-busy={busy}>
        {turns.length === 0 && (
          <>
            <p className="vici-hello">{t("vici.hello", { org: org.name })}</p>
            <div className="vici-starters">
              {starters.map((key) => <button key={key} type="button" onClick={() => submit(t(key))}>{t(key)}</button>)}
            </div>
          </>
        )}
        {turns.map((m, i) => (m.role === "user"
          ? <div key={i} className="vici-q">{m.content}</div>
          : (
            <div key={i} className="vici-a">
              {m.code ? t(`vici.${m.code}`) : parseReply(m.content, t).map((p, j) => (p.to
                ? <Link key={j} to={`/app/${org.slug}/${p.to}`} onClick={() => window.matchMedia("(max-width: 900px)").matches && onClose()}>{p.text}</Link>
                : <React.Fragment key={j}>{p.text}</React.Fragment>))}
              <div className="vici-acts">
              {voice && !m.code && (
                <button type="button" className="vici-listen" onClick={() => (speaker.playing === i ? speaker.stop() : speaker.play(i, plainReply(m.content, t), lang))}>
                  {speaker.playing === i ? <Square size={14} /> : <Volume2 size={14} />}
                  {t(speaker.playing === i ? "vici.stop_audio" : "vici.listen")}
                </button>
              )}
              {teaching !== i && (
                <button type="button" className="vici-listen" onClick={() => setTeaching(i)}><GraduationCap size={14} />{t("vici.teach")}</button>
              )}
              </div>
              {teaching === i && <TeachForm org={org} autoFocus onSaved={() => setTeaching(null)} onCancel={() => setTeaching(null)} />}
            </div>
          )))}
        {busy && <div className="ws-muted">{t("vici.thinking")}</div>}
        {error && (
          <div className="ws-alert danger" role="alert">
            <span>{t(error)}</span>
            <Button size="sm" icon={RotateCcw} onClick={chat.retry}>{t("vici.retry")}</Button>
          </div>
        )}
        <div ref={end} />
      </div>

      <form className="vici-form" hidden={lessons} onSubmit={(e) => { e.preventDefault(); submit(text); }}>
        <div className="vici-row">
          <textarea
            ref={input} className="ws-textarea" rows={2} maxLength={MAX_CHARS} value={text}
            placeholder={t(recorder.state === "transcribing" ? "vici.transcribing" : "vici.placeholder")} aria-label={t("vici.placeholder")}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(text); }
            }}
          />
          {voice && canRecord() && (
            <Button variant={recording ? "danger" : "secondary"} icon={recording ? Square : Mic} loading={recorder.state === "transcribing"}
              onClick={recording ? recorder.stop : recorder.start} aria-label={t(recording ? "vici.stop" : "vici.record")} title={t(recording ? "vici.stop" : "vici.record")} />
          )}
          <Button type="submit" variant="primary" icon={Send} disabled={busy || !text.trim()} aria-label={t("vici.send")} title={t("vici.send")} />
        </div>
        <p className="vici-note">{t("vici.note")}{voice && ` ${t("vici.note_voice")}`}</p>
      </form>
    </section>
  );
}
