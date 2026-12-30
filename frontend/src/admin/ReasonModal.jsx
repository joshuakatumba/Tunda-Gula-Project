import React, { useState } from "react";
import { Modal } from "../components/Modal";
import { Field } from "../components/Field";
import { Button } from "../components/ui/Button";
import { useI18n } from "../context/I18nContext";

// Every admin action needs a reason. It is kept in the platform's log of admin actions.
export default function ReasonModal({ title, note, confirmLabel, onClose, onConfirm }) {
  const { t } = useI18n();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const ok = reason.trim().length >= 3;
  const submit = async () => {
    if (!ok || busy) return;
    setBusy(true);
    try {
      await onConfirm(reason.trim());
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose}>
      {note && <p className="muted" style={{ marginTop: 0 }}>{note}</p>}
      <Field label={t("admin.reason_label")}>
        <textarea rows={3} value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} placeholder={t("admin.reason_ph")} />
      </Field>
      <p className="muted" style={{ fontSize: 13 }}>{t("admin.reason_logged")}</p>
      <Button variant="primary" style={{ width: "100%", marginTop: 8 }} disabled={!ok || busy} onClick={submit}>
        {confirmLabel || t("common.confirm")}
      </Button>
    </Modal>
  );
}
