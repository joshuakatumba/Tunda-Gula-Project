import React, { useState } from "react";
import { Loader2 } from "../icons";
import { typeLabel } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";
import { useI18n } from "../context/I18nContext";

export default function AdminVerify({ pending, onApprove, onReview }) {
  const { t } = useI18n();
  const [busyId, setBusyId] = useState(null);
  const [open, setOpen] = useState(null);

  const handleApprove = async (s) => {
    setBusyId(s.id);
    try {
      await onApprove(s);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Head title={t("admin.verifications")} />
      {pending.length === 0 ? (
        <div className="card" style={{ textAlign: "center", padding: "40px 20px" }}>
          <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0 }}>{t("admin.queue_clear")}</h2>
        </div>
      ) : (
        <div className="stack" style={{ gap: 12 }}>
          {pending.map((s) => (
            <TapCard key={s.id} title={s.name} dot dotLabel={t("admin.verifications")} onClick={() => setOpen(s)} />
          ))}
        </div>
      )}

      {open && (
        <Sheet
          title={open.name}
          onClose={() => setOpen(null)}
          footer={<>
            <Button variant="outline" disabled={busyId === open.id} onClick={() => { const s = open; setOpen(null); onReview(s); }}>{t("common.reject")}</Button>
            <Button variant="primary" disabled={busyId === open.id} onClick={() => { const s = open; handleApprove(s).then(() => setOpen(null), () => {}); }}>
              {busyId === open.id ? <Loader2 size={14} className="spin" /> : t("common.approve")}
            </Button>
          </>}
        >
          <Facts rows={[
            [t("admin.col_type"), <Badge>{typeLabel(open.type)}</Badge>],
            [t("auth.nin"), <span className="tg-num">{open.nin}</span>],
            [t("auth.phone"), <span className="tg-num">{open.phone}</span>],
            [t("auth.district"), open.district],
          ]} />
        </Sheet>
      )}
    </>
  );
}
