import React, { useState } from "react";
import { FileDown, ShoppingBasket, Banknote, Boxes, Sprout, ShoppingCart, Users, Receipt } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { PlanLock } from "../ResourcePage";
import { Button, Card, Field, Input, PageHeader, today } from "../ui";

const REPORTS = [
  ["purchases", ShoppingBasket], ["payouts", Banknote], ["batches", Boxes], ["inputs", Sprout], ["sales", ShoppingCart], ["farmers", Users],
];
const monthAgo = () => new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);

export default function Reports() {
  const { t } = useI18n();
  const { base, slug, has } = useOrg();
  const [from, setFrom] = useState(monthAgo());
  const [to, setTo] = useState(today());
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7));
  const [busy, setBusy] = useState("");

  const get = async (key, path, filename) => {
    setBusy(key);
    try { await api.download(path, filename); } catch (e) { toast.error(e.message); } finally { setBusy(""); }
  };
  const locked = !has("exports");

  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.nav.reports")} description={t("ws.rp.sub")} />
      {locked && <PlanLock feature="exports" whole />}
      <Card title={t("ws.rp.period")}>
        <div className="ws-row" style={{ gap: 16, alignItems: "flex-end" }}>
          <Field label={t("ws.rp.from")}><Input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label={t("ws.rp.to")}><Input type="date" value={to} min={from} max={today()} onChange={(e) => setTo(e.target.value)} /></Field>
          <span className="ws-small ws-muted" style={{ paddingBottom: 8 }}>{t("ws.rp.max_year")}</span>
        </div>
      </Card>
      <div className="ws-grid c3">
        {REPORTS.map(([kind, Icon]) => (
          <Card key={kind}>
            <div className="ws-stack" style={{ gap: 8 }}>
              <div className="ws-empty" style={{ padding: 0 }}><div className="ic"><Icon size={20} /></div>
                <div><h3>{t(`ws.rp.${kind}`)}</h3><p style={{ marginBottom: 0 }}>{t(`ws.rp.${kind}_d`)}</p></div>
              </div>
              <div><Button icon={FileDown} disabled={locked} loading={busy === kind}
                onClick={() => get(kind, `${base}/reports/${kind}.csv?from=${from}&to=${to}`, `${slug}-${kind}-${from}-${to}.csv`)}>{t("ws.rp.download")}</Button></div>
            </div>
          </Card>
        ))}
      </div>
      <Card title={t("finance.invoice_csv")}>
        <p className="ws-muted" style={{ marginTop: 0 }}>{t("ws.rp.statement_d")}</p>
        <div className="ws-row" style={{ alignItems: "flex-end", gap: 16 }}>
          <Field label={t("ws.rp.month")}><Input type="month" value={month} max={new Date().toISOString().slice(0, 7)} onChange={(e) => setMonth(e.target.value)} /></Field>
          <Button icon={Receipt} loading={busy === "statement"} onClick={() => get("statement", `${base}/invoice.csv?month=${month}`, `${slug}-statement-${month}.csv`)}>{t("ws.rp.download")}</Button>
        </div>
      </Card>
    </div>
  );
}
