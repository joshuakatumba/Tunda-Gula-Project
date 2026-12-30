import React, { useState, useMemo } from "react";
import { Loader2 } from "../icons";
import { ugx, STATUS_TONE } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { Select } from "../components/ui/Select";
import { FilterChips } from "../components/FilterChips";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";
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
  const [openId, setOpenId] = useState(null);
  const open = myOrders.find((o) => o.id === openId);
  const needsMe = (o) => o.type === "order" && (o.status === "placed" || o.status === "accepted" || (o.status === "delivered" && !o.buyerStars));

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
            <TapCard key={o.id} title={tp(o.item)} dot={needsMe(o)} dotLabel={t(`status.${o.status}`)} onClick={() => setOpenId(o.id)} />
          ))
        )}
      </div>

      {open && (
        <Sheet
          title={tp(open.item)}
          onClose={() => setOpenId(null)}
          footer={open.type === "order" && (open.status === "delivered" ? (
            !open.buyerStars && <Button variant="outline" onClick={() => { setOpenId(null); setRating(open); }}>{t("seller.rate_buyer")}</Button>
          ) : open.status !== "out_for_delivery" && (
            <Button variant="primary" disabled={busyId === open.id} onClick={() => handleAdvance(open)}>
              {busyId === open.id ? <Loader2 size={14} className="spin" /> : t(open.status === "placed" ? "seller.accept_order" : "seller.start_delivery")}
            </Button>
          ))}
        >
          <Facts rows={[
            [t("ws.status"), <Badge tone={STATUS_TONE[open.status]}>{t(`status.${open.status}`)}</Badge>],
            [t("form.quantity"), `${open.qty} ${tu(open.unit)}`],
            [t("auth.role.buyer"), open.buyer],
            [t("q.you_receive"), <span className="tg-num">{ugx(open.qty * open.price * (1 - commission / 100))}</span>],
            open.status === "delivered" && open.buyerStars && [t("seller.rate_buyer"), t("seller.rate_buyer_done", { stars: open.buyerStars })],
          ].filter(Boolean)} />
          {open.status === "out_for_delivery" && <p className="muted" style={{ margin: "16px 0 0", fontSize: 14 }}>{t("seller.wait_confirm")}</p>}
          {open.type === "order" && open.status !== "delivered" && open.status !== "out_for_delivery" && (
            <div style={{ marginTop: 16 }}>
              <Select
                value={open.mode}
                onChange={(val) => setOrders((os) => os.map((x) => x.id === open.id ? { ...x, mode: val } : x))}
                options={["Motorcycle", "Motor truck", "Pickup"].map((m) => ({ value: m, label: t(`delivery.${m}`) || m }))}
                grid={false}
              />
            </div>
          )}
        </Sheet>
      )}
      {rating && <RateBuyerModal order={rating} onClose={() => setRating(null)} onSubmit={rateBuyer} />}
    </>
  );
}
