import { useState } from "react";
import { api } from "../api/client";
import { Button } from "../components/ui/Button";
import { formatApiError } from "../utils/errorHandler";
import { useI18n } from "../context/I18nContext";

/** The platform team uploads our own price sheet (CSV). Each line becomes a regional price. */
export default function PriceSheetUpload({ say }) {
  const { t } = useI18n();
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const send = async () => {
    if (!file) return;
    setBusy(true);
    setRes(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await api.upload("/market/regional/import/", fd);
      setRes(r);
      say?.(t("prices.sheet_done", { created: r.created, updated: r.updated, skipped: r.skipped }));
    } catch (err) {
      say?.(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="card" style={{ marginBottom: 32 }}>
      <h3 style={{ margin: 0, fontSize: "16px", fontWeight: 700, color: "var(--color-obsidian)" }}>{t("prices.sheet_title")}</h3>
      <p style={{ margin: "6px 0 16px", fontSize: "13px", color: "var(--color-slate)" }}>{t("prices.sheet_help")}</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setRes(null); }} aria-label={t("prices.sheet_title")} />
        <Button variant="primary" onClick={send} disabled={!file || busy}>{busy ? t("prices.sheet_sending") : t("prices.sheet_send")}</Button>
      </div>
      {res && (
        <div style={{ marginTop: 12, fontSize: "13px" }}>
          <b>{t("prices.sheet_done", { created: res.created, updated: res.updated, skipped: res.skipped })}</b>
          {res.errors?.length > 0 && <ul style={{ margin: "8px 0 0", paddingLeft: 18, color: "var(--color-slate)" }}>{res.errors.map((e) => <li key={e}>{e}</li>)}</ul>}
        </div>
      )}
    </div>
  );
}
