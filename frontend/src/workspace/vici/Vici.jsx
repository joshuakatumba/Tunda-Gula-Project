import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ArrowLeft, GraduationCap, AudioLines, Mic, RotateCcw, Send, Square, SquarePen, Volume2, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { FINANCE } from "../nav";
import { Button } from "../ui";
import { ActionCard } from "./ActionCard";
import { Lessons, TeachForm } from "./Lessons";
import Live from "./Live";
import { ViciMark } from "./Mark";
import { parseReply, plainReply } from "./reply";
import { MAX_CHARS, useChat } from "./useChat";
import { useViciStatus } from "./useVici";
import { canRecord, useRecorder, useSpeaker } from "./useVoice";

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

function Panel({ org, voice, chat, onClose, onTalk }) {
  const { t, lang, languages } = useI18n();
  const language = languages.find((l) => l.code === lang);
  const { turns, busy, error } = chat;
  const [text, setText] = useState("");
  const [lessons, setLessons] = useState(false);
  const [teaching, setTeaching] = useState(null); // index of the answer being corrected
  const input = useRef(null);
  const end = useRef(null);

  const fail = (key) => toast.error(t(key));
  const recorder = useRecorder({
    lang,
    org: org.slug,
    onError: fail,
    onText: (heard) => {
      setText((s) => (s.trim() ? `${s.trim()} ${heard}` : heard).slice(0, MAX_CHARS));
      input.current?.focus();
    },
  });
  const speaker = useSpeaker({ org: org.slug, onError: fail });

  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [turns, busy, error]);
  useEffect(() => {
    const h = (e) => e.key === "Escape" && !e.defaultPrevented && !document.querySelector(".ws-overlay, .ws-drawer-overlay") && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);

  const submit = (question) => { if (chat.ask(question).sent) setText(""); };
  const reset = () => { speaker.stop(); chat.reset(); setTeaching(null); input.current?.focus(); };

  const starters = ["vici.ask_overview", FINANCE.includes(org.my_role) && "vici.ask_unpaid", "vici.ask_shipments", "vici.ask_howto"].filter(Boolean);
  const recording = recorder.state === "recording";

  return (
    <section className="ws-drawer vici" role="dialog" aria-label="Vici">
      <header className="ws-modal-h">
        {lessons && <Button variant="ghost" size="sm" icon={ArrowLeft} onClick={() => setLessons(false)} aria-label={t("vici.back")} title={t("vici.back")} style={{ marginLeft: 0 }} />}
        <h2>{lessons ? t("vici.lessons") : <><ViciMark size={24} />Vici</>}</h2>
        <div className="vici-tools">
          {!lessons && <Button variant="ghost" size="sm" icon={GraduationCap} onClick={() => setLessons(true)} aria-label={t("vici.lessons")} title={t("vici.lessons")} />}
          {!lessons && onTalk && <Button variant="ghost" size="sm" icon={AudioLines} onClick={onTalk} aria-label={t("vici.live")} title={t("vici.live")} />}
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
          ? <div key={i} className="vici-q" translate="no">{m.content}</div>
          : (
            <div key={i} className="vici-a">
              <span translate={m.code ? undefined : "no"}>{m.code ? t(`vici.${m.code}`) : parseReply(m.content, t).map((p, j) => (p.to
                ? <Link key={j} to={`/app/${org.slug}/${p.to}`} onClick={() => window.matchMedia("(max-width: 900px)").matches && onClose()}>{p.text}</Link>
                : <React.Fragment key={j}>{p.text}</React.Fragment>))}</span>
              {m.action && <ActionCard action={m.action} onConfirm={chat.confirm} onCancel={chat.cancel} />}
              <div className="vici-acts">
              {voice && language?.speaks && !m.code && (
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
          {voice && language?.hears && canRecord() && (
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
