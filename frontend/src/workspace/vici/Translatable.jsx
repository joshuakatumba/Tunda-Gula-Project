import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { Button } from "../ui";
import { viciError } from "./useVici";

/**
 * A received message that can be translated into the app's current language.
 * Readers can correct the translation; staff review corrections before use.
 */
export default function Translatable({ text, enabled, className, style }) {
  const { t, lang } = useI18n();
  const [result, setResult] = useState(null); // { text, engine, target }
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setResult(null); setDraft(null); }, [lang, text]);

  const toggle = async () => {
    if (result) { setResult(null); setDraft(null); return; }
    setBusy(true);
    try {
      const res = await api.post("/vici/translate/", { texts: [text], target: lang });
      setResult({ text: res.translations[0], engine: res.engine, target: lang });
    } catch (err) {
      toast.error(t(viciError(err, "vici.err_translate")));
    } finally {
      setBusy(false);
    }
  };

  const send = async (e) => {
    e.preventDefault();
    const corrected = draft.trim();
    if (!corrected || corrected === result.text.trim()) return;
    setBusy(true);
    try {
      await api.post("/vici/translate/correct/", {
        source_text: text, target: result.target, machine_text: result.text, corrected_text: corrected, engine: result.engine,
      });
      setResult({ ...result, text: corrected });
      setDraft(null);
      toast.success(t("vici.correction_sent"));
    } catch (err) {
      toast.error(t(viciError(err, "vici.err_save")));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className={className} style={style}>{result?.text || text}</div>
      {enabled && draft === null && (
        <div className="ws-row">
          <button type="button" className="ws-link-btn ws-small" onClick={toggle} disabled={busy} aria-busy={busy}>
            {t(result ? "vici.show_original" : "vici.translate")}
          </button>
          {result && result.engine !== "none" && <button type="button" className="ws-link-btn ws-small" onClick={() => setDraft(result.text)}>{t("vici.correct_translation")}</button>}
        </div>
      )}
      {draft !== null && (
        <form className="vici-teach" style={{ marginTop: 8 }} onSubmit={send}>
          <label className="ws-field">
            <span>{t("vici.correction_label")}</span>
            <textarea className="ws-textarea" rows={3} maxLength={4000} value={draft} autoFocus onChange={(e) => setDraft(e.target.value)} />
            <small>{t("vici.correction_note")}</small>
          </label>
          <div className="ws-row">
            <Button type="submit" variant="primary" size="sm" loading={busy} disabled={!draft.trim() || draft.trim() === result.text.trim()}>{t("vici.correction_send")}</Button>
            <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>{t("vici.cancel")}</Button>
          </div>
        </form>
      )}
    </>
  );
}
