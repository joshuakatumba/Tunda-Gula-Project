import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { viciError } from "./useVici";

/** A received message with a "Translate" action into the app's current language. */
export default function Translatable({ text, enabled, className, style }) {
  const { t, lang } = useI18n();
  const [translated, setTranslated] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setTranslated(null), [lang, text]);

  const toggle = async () => {
    if (translated) { setTranslated(null); return; }
    setBusy(true);
    try {
      const res = await api.post("/vici/translate/", { texts: [text], target: lang });
      setTranslated(res.translations[0]);
    } catch (err) {
      toast.error(t(viciError(err, "vici.err_translate")));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className={className} style={style}>{translated || text}</div>
      {enabled && (
        <button type="button" className="ws-link-btn ws-small" onClick={toggle} disabled={busy} aria-busy={busy}>
          {t(translated ? "vici.show_original" : "vici.translate")}
        </button>
      )}
    </>
  );
}
