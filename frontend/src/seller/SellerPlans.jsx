import React, { useState } from "react";
import { Loader2 } from "../icons";
import { ugx, dshort } from "../utils/helpers";
import { Head } from "../components/Head";
import { Button } from "../components/ui/Button";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useFeatures } from "../api/features";
import { useI18n } from "../context/I18nContext";
import { Sheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";

export default function SellerPlans({ myPlans, setPlans, say, onCreatePlan }) {
  const { t, tp, tu } = useI18n();
  const { financing } = useFeatures();
  const [busyId, setBusyId] = useState(null);
  const [openId, setOpenId] = useState(null);
  const plan = myPlans.find((p) => p.id === openId);

  const handleDelete = async (id) => {
    if (!window.confirm(`${t("common.cancel")}?`)) return;
    const realId = id.replace("H-", "");
    try {
      await api.delete(ENDPOINTS.plan(realId));
    } catch {}
    setPlans((ps) => ps.filter((x) => x.id !== id));
  };

  const handleAdvance = async (p) => {
    const realId = p.id.replace("H-", "");
    setBusyId(p.id);
    try {
      const res = await api.post(ENDPOINTS.planAdvance(realId));
      say?.(`${t("seller.draw_advance")}: ${ugx(res.advance_sent)}`);
    } catch (err) {
      say?.(err.message || t("err.no_advance"));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Head
        title={t("seller.harvest_plans")}
        action={<Button variant="primary" onClick={onCreatePlan}>{t("seller.new_short")}</Button>}
      />
      <div className="stack" style={{ gap: 12 }}>
        {myPlans.length === 0 ? (
          <div className="card" style={{ textAlign: "center", padding: "40px 20px" }}>
            <h2 style={{ fontSize: 17, fontWeight: 700, margin: 0 }}>{t("seller.no_plans")}</h2>
          </div>
        ) : (
          myPlans.map((p) => (
            <TapCard key={p.id} title={tp(p.name)} onClick={() => setOpenId(p.id)} />
          ))
        )}
      </div>
      {plan && (
        <Sheet
          title={tp(plan.name)}
          onClose={() => setOpenId(null)}
          footer={(financing && plan.reserved > 0) || plan.reserved === 0 ? <>
            {financing && plan.reserved > 0 && (
              <Button variant="primary" disabled={busyId === plan.id} onClick={() => handleAdvance(plan)}>
                {busyId === plan.id ? <Loader2 size={13} className="spin" /> : t("seller.draw_advance")}
              </Button>
            )}
            {plan.reserved === 0 && (
              <Button variant="outline" style={{ color: "var(--color-alarm-red)", borderColor: "var(--color-alarm-red)" }}
                onClick={() => { const id = plan.id; setOpenId(null); handleDelete(id); }}>
                {t("common.cancel")}
              </Button>
            )}
          </> : null}
        >
          <Facts rows={[
            [t("stock.reason.harvest"), <span className="tg-num">{dshort(plan.harvest)}</span>],
            [t("admin.col_price"), <span className="tg-num">{ugx(plan.price)} {t("per", { unit: tu(plan.unit) })}</span>],
          ]} />
          <div style={{ marginTop: 16 }}>
            <div style={{ height: 5, backgroundColor: "var(--color-fog)", borderRadius: "var(--radius-full)", overflow: "hidden", marginBottom: 4 }}>
              <div style={{ width: `${plan.qty ? Math.min(100, Math.round((plan.reserved / plan.qty) * 100)) : 0}%`, height: "100%", backgroundColor: "var(--color-lime-voltage)" }} />
            </div>
            <div style={{ fontSize: 13, color: "var(--color-slate)" }}>
              {t("seller.reserved_progress", { reserved: plan.reserved, qty: plan.qty, unit: tu(plan.unit) })}
            </div>
          </div>
        </Sheet>
      )}
    </>
  );
}
