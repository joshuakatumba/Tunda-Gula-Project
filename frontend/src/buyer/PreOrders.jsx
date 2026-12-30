import React, { useState } from "react";
import { EMOJI } from "../data/categories";
import { ugx, dshort } from "../utils/helpers";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Button } from "../components/ui/Button";
import { useI18n } from "../context/I18nContext";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";

export default function PreOrders({ plans, onPreorder }) {
  const { t, tp, tu } = useI18n();
  const [openId, setOpenId] = useState(null);
  const plan = plans.find((p) => p.id === openId);
  return (
    <>
      <Head title={t("buyer.preorders")} />
      <div className="grid g3">
        {plans.length === 0 ? (
          <div className="card" style={{ gridColumn: "1 / -1", textAlign: "center", padding: "40px 20px" }}>
            <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0, color: "var(--color-obsidian)" }}>
              {t("buyer.no_plans")}
            </h2>
          </div>
        ) : (
          plans.map((p) => (
            <button type="button" className="listing tg-tap-tile" key={p.id} onClick={() => setOpenId(p.id)}>
              <div style={{ background: "var(--color-fog)", height: 110, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 40 }}>
                <span>{EMOJI[p.cat]}</span>
              </div>
              <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 6 }}>
                <h3 style={{ margin: 0, fontSize: 16, fontWeight: 700, color: "var(--color-obsidian)" }}>{tp(p.name)}</h3>
                <div style={{ fontSize: 17, fontWeight: 700, color: "var(--color-forest-ink)" }}>
                  {ugx(p.price)} <span style={{ fontSize: 12, fontWeight: 400, color: "var(--color-pebble)" }}> {t("per", { unit: tu(p.unit) })}</span>
                </div>
              </div>
            </button>
          ))
        )}
      </div>
      {plan && (() => {
        const left = Math.max(0, plan.qty - plan.reserved);
        const pct = plan.qty ? Math.min(100, Math.round((plan.reserved / plan.qty) * 100)) : 0;
        return (
          <Sheet
            title={tp(plan.name)}
            onClose={() => setOpenId(null)}
            footer={<Button variant="primary" block disabled={left === 0} onClick={() => { const x = plan; setOpenId(null); onPreorder(x); }}>
              {left === 0 ? t("buyer.sold_out") : t("buyer.reserve")}
            </Button>}
          >
            <Facts rows={[
              [t("buyer.district"), plan.district],
              [t("stock.reason.harvest"), <span className="tg-num">{dshort(plan.harvest)}</span>],
              [t("admin.col_price"), <span className="tg-num">{ugx(plan.price)} {t("per", { unit: tu(plan.unit) })}</span>],
            ]} />
            <p style={{ margin: "14px 0 0" }}><Badge tone="b-gold">{t("buyer.deposit_badge", { pct: plan.deposit })}</Badge></p>
            <div style={{ marginTop: 16 }}>
              <div style={{ height: 5, backgroundColor: "var(--color-fog)", borderRadius: "var(--radius-full)", overflow: "hidden", marginBottom: 4 }}>
                <div style={{ width: `${pct}%`, height: "100%", backgroundColor: "var(--color-obsidian)" }} />
              </div>
              <div style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("buyer.left", { qty: left, unit: tu(plan.unit) })}</div>
            </div>
          </Sheet>
        );
      })()}
    </>
  );
}
