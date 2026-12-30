import React from "react";
import { ugx } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Stat } from "../components/Stat";
import { ResponsiveTable } from "../components/ResponsiveTable";
import { useI18n } from "../context/I18nContext";

export default function SellerPayouts({ myOrders, gross, paidOut, commission }) {
  const { t, tp, tu } = useI18n();
  return (
    <>
      <Head title={t("seller.payouts")} />
      <div className="grid g2 kpi-strip">
        <Stat label={t("seller.net_payout")} value={ugx(paidOut)} />
        <Stat label={t("seller.gross")} value={ugx(gross)} />
      </div>

      <div className="card" style={{ marginTop: 16, padding: myOrders.length ? 0 : undefined }}>
        {myOrders.length === 0 ? (
          <div style={{ textAlign: "center", color: "var(--color-slate)", padding: 24 }}>{t("seller.no_payouts")}</div>
        ) : (
          <ResponsiveTable
            data={myOrders}
            title={(o) => tp(o.item)}
            columns={[
              { key: "item", label: t("seller.listings"), render: (o) => `${o.qty} ${tu(o.unit)} ${tp(o.item)}` },
              { key: "net", label: t("seller.net_payout"), render: (o) => <span className="tg-num" style={{ fontWeight: 600, color: "var(--color-gold)" }}>{ugx(o.qty * o.price * (1 - commission / 100))}</span> },
              { key: "status", label: t("ws.status"), render: (o) => <Badge tone={o.status === "delivered" ? "b-green" : "b-maize"}>{t(`status.${o.status}`)}</Badge> },
            ]}
          />
        )}
      </div>
    </>
  );
}
