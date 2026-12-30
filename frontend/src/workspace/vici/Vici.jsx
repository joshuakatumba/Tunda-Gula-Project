import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ArrowUp, ThumbsDown } from "@phosphor-icons/react";
import { ArrowLeft, ArrowRight, AudioLines, GraduationCap, Mic, RotateCcw, Square, SquarePen, Volume2, X } from "../../icons";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { ActionCard } from "./ActionCard";
import { Lessons, TeachForm } from "./Lessons";
import Live from "./Live";
import { ViciMark } from "./Mark";
import { parseReply, plainReply } from "./reply";
import { MAX_CHARS, useChat } from "./useChat";
import { useViciStatus } from "./useVici";
import { canRecord, useRecorder, useSpeaker } from "./useVoice";
import "./vici.css";

const PHONE = "(max-width: 640px)";
const CLOSE_MS = 180;

/**
 * Vici, the workspace assistant: the buttons for talking and typing, kept in the corner of every page.
 * Renders nothing when the server has no assistant configured.
 */
export default function Vici({ org }) {
  const { t, lang, languages } = useI18n();
  const status = useViciStatus();
  const [open, setOpen] = useState(false);
  const [live, setLive] = useState(false);
  const chat = useChat(org);
  const button = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  const wasOpen = useRef(false);
  useEffect(() => { // after the button is visible again
    if (wasOpen.current && !open) button.current?.focus();
    wasOpen.current = open;
  }, [open]);

  useEffect(() => { if (open || live) api.post("/vici/wake/").catch(() => {}); }, [open, live]);

  const type = useCallback(() => { setLive(false); setOpen(true); }, []);
  const talk = useCallback(() => { setOpen(false); setLive(true); }, []);

  if (!status.chat) return null;
  const canTalk = status.voice && canRecord() && languages.find((l) => l.code === lang)?.hears;
  return (
    <div className="vici-ctls">
      {canTalk && (
        <button type="button" className="tb-ctl tb-icon vici-talk" onClick={() => (live ? setLive(false) : talk())} aria-pressed={live} aria-label={t("vici.live")} title={t("vici.live")}>
          <AudioLines size={19} />
        </button>
      )}
      <button ref={button} type="button" className="tb-ctl vici-btn" onClick={() => (open ? close() : setOpen(true))} aria-expanded={open} aria-label={t("vici.open")} title={t("vici.open")}>
        <ViciMark size={22} /><span>{t("vici.open")}</span>
      </button>
      {open && createPortal(<Panel org={org} voice={status.voice} chat={chat} onClose={close} onTalk={canTalk ? talk : null} />, document.body)}
      {live && canTalk && createPortal(<Live key={lang} org={org} chat={chat} onClose={() => setLive(false)} onType={type} />, document.body)}
    </div>
  );
}

/** A round 44px button with only an icon; the name is for screen readers and the tooltip. */
const Icon = ({ icon: I, label, size = 20, className = "", ...rest }) => (
  <button type="button" className={`vx-icon ${className}`} aria-label={label} title={label} {...rest}><I size={size} /></button>
);

/** The one next step Vici offers: a single tappable line. */
function NextStep({ step, onAsk }) {
  const { t } = useI18n();
  if (!step) return null;
  return (
    <button type="button" className="vx-next" onClick={() => onAsk(t(step.ask, step.ask_params || {}))}>
      <span translate="no">{t(step.key, step.params || {})}</span><ArrowRight size={16} />
    </button>
  );
}

function Panel({ org, voice, chat, onClose, onTalk }) {
  const { t, lang, languages } = useI18n();
  const language = languages.find((l) => l.code === lang);
  const { turns, busy, error } = chat;
  const [text, setText] = useState("");
  const textRef = useRef("");
  textRef.current = text;
  const [lessons, setLessons] = useState(false);
  const [teaching, setTeaching] = useState(null); // index of the answer being corrected
  const [opening, setOpening] = useState(null); // the next step offered when Vici opens
  const [closing, setClosing] = useState(false);
  const [drag, setDrag] = useState(0);
  const dragStart = useRef(null);
  const input = useRef(null);
  const end = useRef(null);

  const leave = useCallback(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return onClose();
    setClosing(true);
    setTimeout(onClose, CLOSE_MS);
  }, [onClose]);

  const fail = (key) => toast.error(t(key));
  const recorder = useRecorder({
    lang,
    org: org.slug,
    onError: fail,
    onText: (heard) => {
      // Spoken into an empty box: send it at once, so a record's card shows right after speaking.
      if (!textRef.current.trim() && heard.trim() && chat.ask(heard.slice(0, MAX_CHARS)).sent) return;
      setText((s) => (s.trim() ? `${s.trim()} ${heard}` : heard).slice(0, MAX_CHARS));
      input.current?.focus();
    },
  });
  const speaker = useSpeaker({ org: org.slug, onError: fail });

  useEffect(() => { if (!window.matchMedia(PHONE).matches) input.current?.focus(); }, []);
  useEffect(() => {
    let alive = true;
    api.get(`/vici/org/${org.slug}/next/`).then((r) => alive && setOpening(r.next)).catch(() => {});
    return () => { alive = false; };
  }, [org.slug]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [turns, busy, error]);
  useEffect(() => {
    const h = (e) => e.key === "Escape" && !e.defaultPrevented && !document.querySelector(".ws-overlay, .ws-drawer-overlay") && leave();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [leave]);
  useEffect(() => { // the box grows with what is written, up to five lines
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [text]);

  const submit = (question) => { if (chat.ask(question).sent) setText(""); };
  const reset = () => { speaker.stop(); chat.reset(); setTeaching(null); input.current?.focus(); };
  const recording = recorder.state === "recording";

  // Phones: pull the sheet down by its top to close it.
  const onDown = (e) => {
    if (!window.matchMedia(PHONE).matches || e.target.closest("button")) return;
    dragStart.current = { y: e.clientY, at: performance.now() };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onMove = (e) => { if (dragStart.current) setDrag(Math.max(0, e.clientY - dragStart.current.y)); };
  const onUp = (e) => {
    if (!dragStart.current) return;
    const dy = e.clientY - dragStart.current.y;
    const fast = dy / Math.max(1, performance.now() - dragStart.current.at) > 0.6;
    dragStart.current = null;
    if (dy > 120 || (fast && dy > 30)) leave();
    else setDrag(0);
  };

  const lastAnswer = turns.findLastIndex((m) => m.role === "assistant");

  return (
    <>
      <div className={`vx-scrim${closing ? " out" : ""}`} onClick={leave} aria-hidden="true" />
      <section
        className={`vx-panel${closing ? " out" : ""}${drag ? " dragging" : ""}`} role="dialog" aria-modal="true" aria-label="Vici"
        style={drag ? { transform: `translateY(${drag}px)` } : undefined}
      >
        <header className="vx-head" onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}>
          <span className="vx-grab" aria-hidden="true" />
          {lessons
            ? <Icon icon={ArrowLeft} label={t("vici.back")} onClick={() => setLessons(false)} />
            : <span className="vx-mark"><ViciMark size={22} /></span>}
          <h2>{lessons ? t("vici.lessons") : "Vici"}</h2>
          <div className="vx-tools">
            {!lessons && turns.length > 0 && <Icon icon={SquarePen} label={t("vici.new")} onClick={reset} />}
            {!lessons && onTalk && <Icon icon={AudioLines} label={t("vici.live")} onClick={onTalk} />}
            {!lessons && <Icon icon={GraduationCap} label={t("vici.lessons")} onClick={() => setLessons(true)} />}
            <Icon icon={X} label={t("vici.close")} onClick={leave} />
          </div>
        </header>

        {lessons && <div className="vx-body"><Lessons org={org} /></div>}
        <div className="vx-body" hidden={lessons} role="log" aria-live="polite" aria-busy={busy}>
          {turns.length === 0 && (
            <div className="vx-empty">
              <span className="vx-mark big"><ViciMark size={30} /></span>
              <p>{t("vici.hello_short")}</p>
              <NextStep step={opening} onAsk={submit} />
            </div>
          )}
          {turns.map((m, i) => (m.role === "user"
            ? <div key={i} className="vx-q" translate="no">{m.content}</div>
            : (
              <div key={i} className="vx-a">
                <div className="vx-text" translate={m.code ? undefined : "no"}>{m.code ? t(`vici.${m.code}`) : parseReply(m.content, t).map((p, j) => (p.to
                  ? <Link key={j} to={`/app/${org.slug}/${p.to}`} onClick={leave}>{p.text}</Link>
                  : <React.Fragment key={j}>{p.text}</React.Fragment>))}</div>
                {m.action && <ActionCard action={m.action} onConfirm={chat.confirm} onCancel={chat.cancel} onUndo={chat.undo} onEdit={chat.edit} />}
                {!m.code && (
                  <div className="vx-acts">
                    {voice && language?.speaks && (
                      <Icon icon={speaker.playing === i ? Square : Volume2} size={16} label={t(speaker.playing === i ? "vici.stop_audio" : "vici.listen")}
                        onClick={() => (speaker.playing === i ? speaker.stop() : speaker.play(i, plainReply(m.content, t), lang))} />
                    )}
                    <Icon icon={GraduationCap} size={16} label={t("vici.teach")} aria-pressed={teaching === i} onClick={() => setTeaching(teaching === i ? null : i)} />
                    <Icon icon={ThumbsDown} size={16} label={t("vici.bad_answer")} className={m.down ? "on" : ""} aria-pressed={!!m.down}
                      onClick={() => { if (!m.down) { chat.flag(i); toast(t("vici.thanks")); } }} />
                  </div>
                )}
                {teaching === i && <TeachForm org={org} autoFocus onSaved={() => setTeaching(null)} onCancel={() => setTeaching(null)} />}
                {i === lastAnswer && !busy && <NextStep step={m.next} onAsk={submit} />}
              </div>
            )))}
          {busy && <div className="vx-typing" role="status" aria-label={t("vici.thinking")}><span /><span /><span /></div>}
          {error && (
            <div className="vx-error" role="alert">
              <span>{t(error)}</span>
              <Icon icon={RotateCcw} size={18} label={t("vici.retry")} onClick={chat.retry} />
            </div>
          )}
          <div ref={end} />
        </div>

        <form className="vx-form" hidden={lessons} onSubmit={(e) => { e.preventDefault(); submit(text); }}>
          <div className="vx-input">
            <textarea
              ref={input} rows={1} maxLength={MAX_CHARS} value={text} enterKeyHint="send"
              placeholder={t(recorder.state === "transcribing" ? "vici.transcribing" : "vici.placeholder")} aria-label={t("vici.placeholder")}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(text); }
              }}
            />
            {voice && language?.hears && canRecord() && (
              <Icon icon={recording ? Square : Mic} className={recording ? "rec" : ""} disabled={recorder.state === "transcribing"}
                label={t(recording ? "vici.stop" : "vici.record")} onClick={recording ? recorder.stop : recorder.start} />
            )}
            <button type="submit" className="vx-send" disabled={busy || !text.trim()} aria-label={t("vici.send")} title={t("vici.send")}>
              <ArrowUp size={20} weight="bold" />
            </button>
          </div>
          <p className="vx-note">{t("vici.note")}</p>
        </form>
      </section>
    </>
  );
}
