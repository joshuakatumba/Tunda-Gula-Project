import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Hand, Keyboard, Mic, MicOff, X } from "lucide-react";
import { toast } from "sonner";
import { useI18n } from "../../context/I18nContext";
import { ActionCard } from "./ActionCard";
import { Curve } from "./Curve";
import { plainReply } from "./reply";
import { useLive, verdict } from "./useLive";

/**
 * Talking with Vici. A small bar that leaves the page in view, because Vici opens
 * pages and saves records there while you talk. It can shrink to one line.
 */
export default function Live({ org, chat, onClose, onType }) {
  const { t, lang, setLang, languages } = useI18n();
  const language = languages.find((l) => l.code === lang);
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState("");
  const [missed, setMissed] = useState("");
  const [small, setSmall] = useState(false);

  const say = (text) => { setSaid(text); return text; };
  const save = async () => say((await chat.confirm()) ? t("vici.saved_say") : t("vici.not_saved_say"));
  const drop = () => { chat.cancel(); return say(t("vici.cancelled_say")); };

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
      }
      const answer = await chat.ask(text, true).answer;
      if (!answer) return "";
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
            {!heard && !said && !missed && <p className="live-hint">{t("vici.live_hint")}</p>}
            {!language?.speaks && said && <p className="live-hint">{t("vici.live_no_voice")}</p>}
          </div>
          {action && action.status !== "cancelled" && <ActionCard action={action} onConfirm={tap(save)} onCancel={tap(drop)} />}
          <footer>
            <label>
              <span>{t("vici.live_language")}</span>
              <select value={lang} onChange={(e) => setLang(e.target.value)} translate="no">
                {languages.filter((l) => l.hears).map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}
              </select>
            </label>
            <button type="button" onClick={onType}><Keyboard size={18} />{t("vici.live_type")}</button>
          </footer>
        </>
      )}
    </section>
  );
}
