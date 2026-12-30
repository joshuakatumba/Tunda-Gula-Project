import React, { useState } from "react";
import { ugx } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { Sheet } from "../components/Sheet";
import { useI18n } from "../context/I18nContext";

/* Each dispute shows only its reason. Tap it to see the number, status and amount. */
export default function AdminDisputes({ disputes, onResolve }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(null);
  const status = (d) => (d.status === "open" ? t("common.open") : t("common.resolved"));

  return (
    <>
      <Head title={t("admin.disputes")} />
      <div className="stack" style={{ gap: 12 }}>
        {disputes.length === 0 ? (
          <div className="card" style={{ textAlign: "center", padding: "40px 20px" }}>
            <h2 style={{ fontSize: 17, margin: 0 }}>{t("admin.no_disputes")}</h2>
          </div>
        ) : (
          disputes.map((d) => (
            <button type="button" className="card tg-tap-card" key={d.id} onClick={() => setOpen(d)}>
              <span className="tg-tap-title">{d.reason}</span>
              {d.status === "open" && <span className="tg-tap-dot" aria-label={status(d)} />}
            </button>
          ))
        )}
      </div>

      {open && (
        <Sheet
          title={open.reason}
          onClose={() => setOpen(null)}
          footer={open.status === "open" && (
            <Button variant="primary" onClick={() => { const d = open; setOpen(null); onResolve(d); }}>{t("common.resolve")}</Button>
          )}
        >
          <dl className="tg-facts">
            <div><dt>#</dt><dd className="tg-num">{open.id}</dd></div>
            <div><dt>{t("admin.col_status")}</dt><dd><Badge tone={open.status === "open" ? "b-red" : "b-green"}>{status(open)}</Badge></dd></div>
            <div><dt>{t("admin.col_amount")}</dt><dd className="tg-num">{ugx(open.value)}</dd></div>
          </dl>
        </Sheet>
      )}
    </>
  );
}
