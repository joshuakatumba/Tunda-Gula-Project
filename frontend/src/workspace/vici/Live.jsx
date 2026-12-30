import React, { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Hand, Keyboard, Mic, MicOff, X } from "../../icons";
import { toast } from "sonner";
import { useI18n } from "../../context/I18nContext";
import { ActionCard } from "./ActionCard";
import { Curve } from "./Curve";
import { missingOf, productOf, recordLine, savedLine } from "./record";
import { plainReply } from "./reply";
import { isUndo, useLive, verdict } from "./useLive";

/**
 * Talking with Vici. A small bar that leaves the page in view, because Vici opens
 * pages and saves records there while you talk. It can shrink to one line.
 *
 * A record, hands-free: "Leero nkungudde ennyaanya 20" → the card and "Harvest: 20 kg Tomatoes, today.
 * Say yes to save." → "yes" → "Saved. Tomatoes in stock: 140 kg." and the next step → "undo" within 10 seconds.
 */
export default function Live({ org, chat, onClose, onType }) {
  const i18n = useI18n();
  const { t, lang, setLang, languages } = i18n;
  const language = languages.find((l) => l.code === lang);
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState("");
  const [missed, setMissed] = useState("");
  const [small, setSmall] = useState(false);

  const offer = useRef(null); // the next step offered after a save, answered with yes or no

  const say = (text) => { setSaid(text); return text; };
  const save = async () => {
    const action = chat.pending();
    if (chat.incomplete(action)) return say(t("vici.rec_missing"));
    const done = await chat.confirm();
    if (!done) return say(t("vici.not_saved_say"));
    if (action?.kind !== "record") return say(t("vici.saved_say"));
    offer.current = done.next || null;
    return say([savedLine(done, i18n), done.next && t(done.next.key, done.next.params || {})].filter(Boolean).join(" "));
  };
  const drop = () => { chat.cancel(); return say(t("vici.cancelled_say")); };
  const takeBack = async () => { offer.current = null; return say((await chat.undo()) ? t("vici.rec_undone") : t("vici.rec_undo_failed")); };
  const readOut = (action) => `${recordLine(action.record, productOf(action), i18n)}. ${t(missingOf(action.record).length ? "vici.rec_missing" : "vici.rec_say_yes")}`;

  const live = useLive({
    lang,
    org: org.slug,
    speaks: language?.speaks,
    onError: (key) => toast.error(t(key)),
    onMissed: (silent) => setMissed(silent ? "vici.live_silent" : "vici.live_missed"),
    onHeard: async (text) => {
      setHeard(text);
      setSaid("");
      setMissed("");
      if (chat.pending()) {
        const decision = verdict(text, lang);
        if (decision === "yes") return save();
        if (decision === "no") return drop();
      } else if (chat.undoable() && isUndo(text, lang)) {
        return takeBack();
      } else if (offer.current) {
        const step = offer.current;
        offer.current = null;
        const decision = verdict(text, lang);
        if (decision === "no") return say(t("vici.cancelled_say"));
        if (decision === "yes") text = t(step.ask, step.ask_params || {}); // "Which buyers want Tomatoes?"
      }
      const answer = await chat.ask(text, true).answer;
      if (!answer) return "";
      if (answer.action?.kind === "record") return say(readOut(answer.action));
      return say(answer.code ? t(`vici.${answer.code}`) : plainReply(answer.content, t));
    },
  });

  const action = chat.turns.findLast((m) => m.action)?.action;
  const waiting = action && !action.status;
  useEffect(() => { if (waiting) setSmall(false); }, [waiting]); // something to check and confirm
  const tap = (work) => async () => live.speak(await work());
  const paused = live.state === "paused";
  const Resize = small ? ChevronUp : ChevronDown;
  const button = (Icon, label, onClick, className) => (
    <button type="button" className={className} onClick={onClick} aria-label={t(label)} title={t(label)}><Icon size={20} /></button>
  );

  return (
    <section className={`live ${small ? "small" : ""}`} role="dialog" aria-label={t("vici.live")}>
      <div className="live-bar">
        {live.state === "speaking"
          ? button(Hand, "vici.live_interrupt", live.interrupt, "main")
          : button(paused ? MicOff : Mic, paused ? "vici.live_resume" : "vici.live_pause", paused ? live.resume : live.pause, "main")}
        <Curve level={live.level} state={live.state} />
        {button(Resize, small ? "vici.live_larger" : "vici.live_smaller", () => setSmall(!small))}
        {button(X, "vici.live_end", onClose)}
      </div>
      {!small && (
        <>
          <div className="live-words" aria-live="polite">
            <p className="live-state">{t(`vici.live_${live.state}`)}</p>
            {heard && <p className="live-heard" translate="no">{heard}</p>}
            {said && <p translate="no">{said}</p>}
            {chat.error && live.state !== "thinking" && <p className="live-error" role="alert">{t(chat.error)}</p>}
            {missed && !chat.error && <p className="live-error">{t(missed)}</p>}
          </div>
          {action && action.status !== "cancelled" && (
            <ActionCard action={action} onConfirm={tap(save)} onCancel={tap(drop)} onUndo={tap(takeBack)} onEdit={chat.edit} />
          )}
          <footer>
            <label>
              <select value={lang} onChange={(e) => setLang(e.target.value)} translate="no" aria-label={t("vici.live_language")}>
                {languages.filter((l) => l.hears).map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}
              </select>
            </label>
            <button type="button" onClick={onType} aria-label={t("vici.live_type")} title={t("vici.live_type")}><Keyboard size={18} /></button>
          </footer>
        </>
      )}
    </section>
  );
}
