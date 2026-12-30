import React, { useState, useMemo } from "react";
import { Loader2 } from "../icons";
import { ugx, STATUS_TONE } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { Select } from "../components/ui/Select";
import { FilterChips } from "../components/FilterChips";
import { useI18n } from "../context/I18nContext";
import QuoteRequests from "./QuoteRequests";
import RateBuyerModal from "./RateBuyerModal";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { formatApiError } from "../utils/errorHandler";

export default function SellerOrders({ myOrders, commission, setOrders, advance, say }) {
  const { t, tp, tu } = useI18n();
  const [filter, setFilter] = useState("All");
  const [busyId, setBusyId] = useState(null);
  const [rating, setRating] = useState(null);

  const rateBuyer = async ({ stars, comment }) => {
    const id = String(rating.id).replace("ORD-", "");
    try {
      await api.post(ENDPOINTS.orderRateBuyer(id), { stars, comment });
      setOrders((os) => os.map((x) => (x.id === rating.id ? { ...x, buyerStars: stars } : x)));
      setRating(null);
      say?.(t("seller.rate_buyer_saved"), "success");
    } catch (e) {
      say?.(formatApiError(e), "error");
    }
  };

  const filtered = useMemo(() => {
    if (filter === "All") return myOrders;
    if (filter === "Active") return myOrders.filter((o) => o.status !== "delivered");
    if (filter === "Delivered") return myOrders.filter((o) => o.status === "delivered");
    return myOrders;
  }, [myOrders, filter]);

  const handleAdvance = async (o) => {
    setBusyId(o.id);
    try {
      await advance(o);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Head title={t("seller.orders")} />
      <QuoteRequests say={say} />
      <div style={{ marginBottom: 16 }}>
        <FilterChips
          options={[
            { id: "All", label: t("common.all") },
            { id: "Active", label: t("common.active") },
            { id: "Delivered", label: t("common.delivered") },
          ]}
          activeId={filter}
          onChange={setFilter}
        />
      </div>

      <div className="stack" style={{ gap: 12 }}>
        {filtered.length === 0 ? (
          <div className="card" style={{ textAlign: "center", padding: "40px 20px" }}>
            <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0 }}>{t("buyer.no_orders")}</h2>
          </div>
        ) : (
          filtered.map((o) => (
            <div className="card" key={o.id} style={{ padding: 14 }}>
              <div className="between" style={{ alignItems: "center", marginBottom: 4 }}>
                <span style={{ fontFamily: "var(--font-monospace)", fontSize: 12, color: "var(--color-slate)" }}>{o.id}</span>
                <Badge tone={STATUS_TONE[o.status]}>{t(`status.${o.status}`)}</Badge>
              </div>
              <div className="between" style={{ alignItems: "center" }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15, fontWeight: 700 }}>{o.qty} {tu(o.unit)} · {tp(o.item)}</h3>
                  <div style={{ fontSize: 12, color: "var(--color-slate)" }}>{o.buyer}</div>
                </div>
                <strong style={{ fontSize: 15, color: "var(--color-forest-ink)" }}>
                  {ugx(o.qty * o.price * (1 - commission / 100))}
                </strong>
              </div>

              {o.type === "order" && o.status !== "delivered" && (
                <div className="row" style={{ marginTop: 12, gap: 8, alignItems: "center" }}>
                  <div style={{ flex: 1, minWidth: 140 }}>
                    <Select
                      value={o.mode}
                      onChange={(val) => setOrders((os) => os.map((x) => x.id === o.id ? { ...x, mode: val } : x))}
                      options={["Motorcycle", "Motor truck", "Pickup"].map((m) => ({ value: m, label: t(`delivery.${m}`) || m }))}
                      grid={false}
                    />
                  </div>
                  {o.status === "out_for_delivery" ? <span style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("seller.wait_confirm")}</span> : (
                    <Button variant="primary" size="sm" disabled={busyId === o.id} onClick={() => handleAdvance(o)}>
                      {busyId === o.id ? <Loader2 size={14} className="spin" /> : t(o.status === "placed" ? "seller.accept_order" : "seller.start_delivery")}
                    </Button>
                  )}
                </div>
              )}

              {o.type === "order" && o.status === "delivered" && (
                <div className="row" style={{ marginTop: 12, gap: 8, alignItems: "center" }}>
                  {o.buyerStars ? (
                    <span style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("seller.rate_buyer_done", { stars: o.buyerStars })}</span>
                  ) : (
                    <Button variant="outline" size="sm" onClick={() => setRating(o)}>{t("seller.rate_buyer")}</Button>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>
      {rating && <RateBuyerModal order={rating} onClose={() => setRating(null)} onSubmit={rateBuyer} />}
    </>
  );
}
