import React from "react";
import { Check, X } from "lucide-react";
import { useI18n } from "../../context/I18nContext";
import { Button } from "../ui";

/** Work Vici has prepared. Nothing is saved until the person confirms here or says yes. */
export function ActionCard({ action, onConfirm, onCancel }) {
  const { t } = useI18n();
  const { what, rows, status, error } = action;
  return (
    <div className="vici-card" role="group" aria-label={t(`vici.do_${what}`)}>
      <b>{t(`vici.do_${what}`)}</b>
      <dl>
        {rows.map(([key, value]) => (
          <div key={key} className={key === "to_pay" ? "sum" : undefined}><dt>{t(`vici.row_${key}`)}</dt><dd translate="no">{value}</dd></div>
        ))}
      </dl>
      {what === "farmer" && status !== "saved" && <p className="vici-note">{t("vici.consent_note")}</p>}
      {error && <div className="ws-alert danger" role="alert">{error}</div>}
      {status === "saved" && <div className="vici-done"><Check size={16} />{t("vici.saved")}</div>}
      {status === "cancelled" && <div className="ws-muted">{t("vici.cancelled")}</div>}
      {(!status || status === "saving") && (
        <div className="vici-card-acts">
          <Button variant="primary" icon={Check} loading={status === "saving"} onClick={onConfirm}>{t("vici.confirm")}</Button>
          <Button variant="ghost" icon={X} disabled={status === "saving"} onClick={onCancel}>{t("vici.cancel")}</Button>
        </div>
      )}
    </div>
  );
}
