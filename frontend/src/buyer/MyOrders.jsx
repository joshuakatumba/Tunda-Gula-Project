import React, { useState, useMemo } from "react";
import { Loader2 } from "../icons";
import { ugx, STATUS_TONE } from "../utils/helpers";

// Older reservations were saved as "Green peppers (harvest 15 Oct)"; show only the crop.
const crop = (name = "") => name.replace(/\s*\(harvest[^)]*\)\s*$/i, "");
const longDate = (d) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { DeliveryTrack } from "../components/DeliveryTrack";
import { Button } from "../components/ui/Button";
import { FilterChips } from "../components/FilterChips";
import { Modal } from "../components/Modal";
import { Field } from "../components/Field";
import { useI18n } from "../context/I18nContext";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";

export default function MyOrders({ orders, onConfirm, onRate, onDispute }) {
  const { t, tp, tu } = useI18n();
  const [filter, setFilter] = useState("All");
  const [busyId, setBusyId] = useState(null);
  const [disputing, setDisputing] = useState(null);
  const [disputeReason, setDisputeReason] = useState("");
  const [openId, setOpenId] = useState(null);
  const open = orders.find((o) => o.id === openId);
  const waiting = (o) => o.type === "order" && (o.status === "out_for_delivery" || (o.status === "delivered" && !o.rated));

  const filtered = useMemo(() => {
    if (filter === "All") return orders;
    if (filter === "Active") return orders.filter(o => o.status !== "delivered");
    if (filter === "Delivered") return orders.filter(o => o.status === "delivered");
    return orders;
  }, [orders, filter]);

  const handleConfirm = async (o) => {
    setBusyId(o.id);
    try {
      await onConfirm(o);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Head title={t("buyer.my_orders")} />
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
            <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0, color: "var(--color-obsidian)" }}>
              {t("buyer.no_orders")}
            </h2>
          </div>
        ) : (
          filtered.map(o => (
            <TapCard key={o.id} title={tp(crop(o.item))} dot={waiting(o)} dotLabel={t(`status.${o.status}`)} onClick={() => setOpenId(o.id)} />
          ))
        )}
      </div>

      {open && (
        <Sheet
          title={tp(crop(open.item))}
          onClose={() => setOpenId(null)}
          footer={open.type === "order" && (open.status !== "delivered" ? <>
            {onDispute && <Button variant="text" onClick={() => { const o = open; setOpenId(null); setDisputing(o); }}>{t("nav.disputes")}</Button>}
            <Button variant="outline" disabled={busyId === open.id} onClick={() => handleConfirm(open)}>
              {busyId === open.id ? <Loader2 size={14} className="spin" /> : t("buyer.confirm_receipt")}
            </Button>
          </> : !open.rated && (
            <Button variant="primary" onClick={() => { const o = open; setOpenId(null); onRate(o); }}>{t("buyer.rate")}</Button>
          ))}
        >
          <Facts rows={[
            [t("ws.status"), <Badge tone={STATUS_TONE[open.status]}>{t(`status.${open.status}`)}</Badge>],
            [t("form.quantity"), `${open.qty} ${tu(open.unit)}`],
            open.harvest && [t("stock.reason.harvest"), longDate(open.harvest)],
            [t("auth.role.seller"), open.seller],
            [t("mk.total"), <span className="tg-num">{ugx(open.qty * open.price)}</span>],
            open.type === "order" && open.mode && [t("buyer.delivery"), t(`delivery.${open.mode}`) || open.mode],
            open.type === "preorder" && [t("buyer.deposit_row", { pct: open.depositPct }), <span className="tg-num">{ugx(open.qty * open.price * open.depositPct / 100)}</span>],
            open.type === "preorder" && [t("buyer.balance_row"), <span className="tg-num">{ugx(open.qty * open.price * (1 - open.depositPct / 100))}</span>],
            open.rated && [t("seller.rating"), `${open.stars} ★`],
          ].filter(Boolean)} />
          {open.type === "order" && <div style={{ marginTop: 16 }}><DeliveryTrack status={open.status} /></div>}
        </Sheet>
      )}

      {disputing && (
        <Modal
          title={t("nav.disputes")}
          onClose={() => { setDisputing(null); setDisputeReason(""); }}
          footer={
            <Button
              variant="primary"
              block
              disabled={!disputeReason.trim()}
              onClick={async () => {
                await onDispute(disputing, disputeReason.trim());
                setDisputing(null);
                setDisputeReason("");
              }}
            >
              {t("common.submit")}
            </Button>
          }
        >
          <div style={{ fontSize: 13, color: "var(--color-slate)" }}>
            {disputing.id} · {tp(crop(disputing.item))}
          </div>
          <Field label={t("admin.reject_reason")}>
            <textarea
              rows={3}
              value={disputeReason}
              onChange={(e) => setDisputeReason(e.target.value)}
            />
          </Field>
        </Modal>
      )}
    </>
  );
}
