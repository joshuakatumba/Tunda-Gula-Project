import React, { useState } from "react";
import { Modal } from "../components/Modal";
import { Field } from "../components/Field";
import { Button } from "../components/ui/Button";
import { useI18n } from "../context/I18nContext";

/** The farmer gives the buyer 1 to 5 stars after delivery, with an optional note. */
export default function RateBuyerModal({ order, onClose, onSubmit }) {
  const { t, tp } = useI18n();
  const [stars, setStars] = useState(0);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    try {
      await onSubmit({ stars, comment: note.trim() });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={t("seller.rate_buyer_title")}
      onClose={onClose}
      footer={
        <Button variant="primary" block disabled={!stars || busy} onClick={submit}>
          {busy ? t("buyer.submitting") : t("seller.rate_buyer_submit")}
        </Button>
      }
    >
      <div style={{ fontSize: 14, fontWeight: 600, color: "var(--color-obsidian)" }}>
        {tp(order.item)} · {order.buyer}
      </div>
      <p style={{ fontSize: 14, color: "var(--color-slate)", margin: "8px 0 0" }}>{t("seller.rate_buyer_hint")}</p>
      <Field label={t("seller.rate_buyer_stars")}>
        <div className="row" style={{ gap: 4 }} role="radiogroup" aria-label={t("seller.rate_buyer_stars")}>
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n}
              type="button"
              role="radio"
              aria-checked={stars === n}
              aria-label={t(`seller.stars_${n}`)}
              title={t(`seller.stars_${n}`)}
              onClick={() => setStars(n)}
              style={{
                fontSize: 34, color: n <= stars ? "var(--color-forest-ink)" : "var(--color-pebble)", cursor: "pointer",
                background: "none", border: "none", padding: 8, lineHeight: 1, touchAction: "manipulation",
              }}
            >
              ★
            </button>
          ))}
        </div>
        {stars > 0 && <div style={{ fontSize: 14, marginTop: 4 }}>{t(`seller.stars_${stars}`)}</div>}
      </Field>
      <Field label={t("seller.rate_buyer_comment")}>
        <textarea rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <p style={{ fontSize: 13, color: "var(--color-slate)", margin: 0 }}>{t("seller.rate_buyer_private")}</p>
    </Modal>
  );
}
