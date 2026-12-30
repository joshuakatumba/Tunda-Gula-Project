import React, { useState, useEffect } from "react";
import { ugx, STATUS_TONE } from "../utils/helpers";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { Head } from "../components/Head";
import { Stat } from "../components/Stat";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";

export default function SellerHome({ session, mine, myOrders, gross, advance, onTabChange }) {
  const { t, tp, tu } = useI18n();
  const [stats, setStats] = useState(null);
  const [contracts, setContracts] = useState([]);

  useEffect(() => {
    api.get(ENDPOINTS.sellerDashboard).then(setStats).catch(() => {});
    api.get(ENDPOINTS.subscriptions).then((d) => setContracts(Array.isArray(d) ? d : d?.results || [])).catch(() => {});
  }, [session?.id]);

  const activeCount = stats?.active_listings ?? mine.filter((l) => l.qty > 0).length;
  const ordersCount = stats?.orders_this_month ?? myOrders.length;
  const grossRevenue = stats?.gross_revenue ?? gross;
  const ratingCount = stats?.rating_count ?? 0;
  const avgRating = stats && ratingCount > 0 ? `${stats.avg_rating} ★` : "—";
  const pending = myOrders.filter((o) => o.status !== "delivered");
  const [contract, setContract] = useState(null);
  const [orderId, setOrderId] = useState(null);
  const order = pending.find((o) => o.id === orderId);

  return (
    <>
      <Head title={t("seller.overview")} />
      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 12 }}>
        <Stat label={t("seller.listings")} value={activeCount} />
        <Stat label={t("seller.orders")} value={ordersCount} />
        <Stat label={t("seller.revenue")} value={ugx(grossRevenue)} />
        <Stat label={t("seller.rating")} value={avgRating} />
      </div>

      {onTabChange && (
        <div className="row" style={{ marginTop: 12, gap: 8 }}>
          <button className="btn-sm" onClick={() => onTabChange("sratings")}>{t("nav.ratings")}</button>
          <button className="btn-sm" onClick={() => onTabChange("plans")}>{t("nav.harvest")}</button>
        </div>
      )}

      {contracts.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <h2 style={{ fontSize: 15, fontWeight: 700, margin: "0 0 10px" }}>{t("seller.recurring_buyers")}</h2>
          <div className="stack" style={{ gap: 8 }}>
            {contracts.map((c) => (
              <TapCard key={c.id} title={c.buyer_name} onClick={() => setContract(c)} />
            ))}
          </div>
        </div>
      )}

      <div style={{ marginTop: 14 }}>
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 12px", color: "var(--color-obsidian)" }}>
          {t("seller.pending_orders")}
        </h2>
        <div className="stack" style={{ gap: 8 }}>
          {pending.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("seller.no_pending")}</div>
          ) : (
            pending.map((o) => (
              <TapCard key={o.id} title={tp(o.item)} dot={o.type === "order" && o.status !== "out_for_delivery"} dotLabel={t(`status.${o.status}`)} onClick={() => setOrderId(o.id)} />
            ))
          )}
        </div>
      </div>

      {contract && (
        <Sheet title={contract.buyer_name} onClose={() => setContract(null)}>
          <Facts rows={[
            [t("stock.speak_product"), tp(contract.listing_name)],
            [t("form.quantity"), `${contract.quantity} ${tu(contract.unit)}`],
          ]} />
        </Sheet>
      )}

      {order && (
        <Sheet
          title={tp(order.item)}
          onClose={() => setOrderId(null)}
          footer={order.type === "order" && order.status !== "out_for_delivery" && (
            <Button variant="primary" onClick={() => { const o = order; setOrderId(null); advance(o); }}>
              {t(order.status === "placed" ? "seller.accept_order" : "seller.start_delivery")}
            </Button>
          )}
        >
          <Facts rows={[
            [t("ws.status"), <Badge tone={STATUS_TONE[order.status]}>{t(`status.${order.status}`)}</Badge>],
            [t("form.quantity"), `${order.qty} ${tu(order.unit)}`],
            [t("auth.role.buyer"), order.buyer],
          ]} />
        </Sheet>
      )}
    </>
  );
}
