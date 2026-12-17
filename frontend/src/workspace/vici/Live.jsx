import React, { useState } from "react";
import { Hand, Keyboard, Mic, MicOff, X } from "lucide-react";
import { toast } from "sonner";
import { useI18n } from "../../context/I18nContext";
import { ActionCard } from "./ActionCard";
import { Curve } from "./Curve";
import { plainReply } from "./reply";
import { useLive, verdict } from "./useLive";

/**
 * Talking with Vici. A sheet that leaves the page in view, because Vici opens
 * pages and saves records there while you talk.
 */
export default function Live({ org, chat, onClose, onType }) {
  const { t, lang, languages } = useI18n();
  const language = languages.find((l) => l.code === lang);
  const [heard, setHeard] = useState("");
  const [said, setSaid] = useState("");

  const say = (text) => { setSaid(text); return text; };
  const save = async () => say((await chat.confirm()) ? t("vici.saved_say") : t("vici.not_saved_say"));
  const drop = () => { chat.cancel(); return say(t("vici.cancelled_say")); };

  const live = useLive({
    lang,
    org: org.slug,
    speaks: language?.speaks,
    onError: (key) => toast.error(t(key)),
    onHeard: async (text) => {
      setHeard(text);
      setSaid("");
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
  const tap = (work) => async () => live.speak(await work());
  const paused = live.state === "paused";

  return (
    <section className="live" role="dialog" aria-label={t("vici.live")}>
      <header>
        <b>{t(`vici.live_${live.state}`)}</b>
        <span translate="no">{language?.native}</span>
      </header>
      <Curve level={live.level} state={live.state} />
      <div className="live-words" aria-live="polite">
        {!heard && !said && <p className="live-hint">{t("vici.live_hint")}</p>}
        {heard && <p className="live-heard" translate="no">{heard}</p>}
        {said && <p translate="no">{said}</p>}
        {!language?.speaks && said && <p className="live-hint">{t("vici.live_no_voice")}</p>}
      </div>
      {action && action.status !== "cancelled" && <ActionCard action={action} onConfirm={tap(save)} onCancel={tap(drop)} />}
      <footer>
        <button type="button" onClick={onType}><Keyboard size={20} /><span>{t("vici.live_type")}</span></button>
        {live.state === "speaking"
          ? <button type="button" className="main" onClick={live.interrupt}><Hand size={22} /><span>{t("vici.live_interrupt")}</span></button>
          : <button type="button" className="main" onClick={paused ? live.resume : live.pause}>{paused ? <MicOff size={22} /> : <Mic size={22} />}<span>{t(paused ? "vici.live_resume" : "vici.live_pause")}</span></button>}
        <button type="button" onClick={onClose}><X size={20} /><span>{t("vici.live_end")}</span></button>
      </footer>
    </section>
  );
}
