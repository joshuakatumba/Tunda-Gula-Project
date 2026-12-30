import React, { useState } from "react";
import { Sheet } from "../../components/Sheet";
import { Facts } from "../../components/TapCard";
import { Link } from "react-router-dom";
import { AlertCircle, CheckCircle2, Circle, Megaphone, ShoppingBag } from "../../icons";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { Card, Empty, ErrorNote, Kpi, PageHeader, Skeleton, date, num, ugx, useFetch } from "../ui";

export default function Dashboard() {
  const { t } = useI18n();
  const { org, base, to } = useOrg();
  const { data, loading, error, reload } = useFetch(`${base}/dashboard/`);
  const [sheet, setSheet] = useState(null);
  const show = (title, facts, path, action) => setSheet({ title, facts, path, action });
  if (loading && !data) return <Skeleton rows={8} />;
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  const { checklist, kpis, attention, buyer_interest: interest, sourcing } = data;
  const steps = [
    ["profile", "settings/general"], ["first_purchase", "scm/collections?new=1"], ["first_batch", "trace/batches"],
  ];
  const done = steps.filter(([k]) => checklist[k]).length;

  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.dash.hello", { name: org.name })} />

      {done < steps.length && (
        <Card title={t("ws.dash.setup", { done, total: steps.length })}>
          <div className="ws-list">
            {steps.map(([k, path]) => (
              <Link key={k} to={to(path)} className="ws-list-item click" style={{ paddingLeft: 0 }}>
                {checklist[k] ? <CheckCircle2 size={18} color="var(--ok)" /> : <Circle size={18} color="var(--g-400)" />}
                <div className="main"><div className="t" style={checklist[k] ? { color: "var(--g-500)", textDecoration: "line-through" } : undefined}>{t(`ws.dash.step_${k}`)}</div></div>
              </Link>
            ))}
          </div>
        </Card>
      )}

      <div className="ws-grid k4">
        <Kpi label={t("ws.dash.farmers")} value={num(kpis.farmers)} />
        <Kpi label={t("ws.dash.collected")} value={`${num(kpis.collected_kg_30d)} kg`} />
        <Kpi label={t("ws.dash.unpaid")} value={ugx(kpis.unpaid_ugx)} tone="wait" />
        <Kpi label={t("ws.dash.open_batches")} value={num(kpis.open_batches)} />
      </div>

      <div className="ws-grid c2">
        <Card title={t("ws.dash.attention")} pad={false}>
          {attention.length ? (
            <div className="ws-list">
              {attention.map((a) => a.amount ? (
                <Row key={a.kind} icon={<AlertCircle size={18} color="var(--warn)" />} title={t(`ws.dash.att_${a.kind}`, { n: num(a.count) })} dot
                  onClick={() => show(t(`ws.dash.att_${a.kind}`, { n: num(a.count) }), [[t("ws.total"), ugx(a.amount)]], to(a.path))} />
              ) : (
                <Link key={a.kind} to={to(a.path)} className="ws-list-item click">
                  <AlertCircle size={18} color="var(--warn)" />
                  <div className="main"><div className="t">{t(`ws.dash.att_${a.kind}`, { n: num(a.count) })}</div></div>
                  <span className="tg-tap-dot" />
                </Link>
              ))}
            </div>
          ) : <Empty icon={CheckCircle2} title={t("ws.dash.all_clear")} />}
        </Card>

        <Card title={t("ws.dash.interest")} pad={false}>
          {interest.inquiries.length || interest.buyer_requests.length ? (
            <div className="ws-list">
              {interest.inquiries.map((i) => (
                <Row key={`i${i.id}`} icon={<ShoppingBag size={18} color="var(--g-500)" />} title={i.buyer}
                  onClick={() => show(i.buyer, [[t("ws.f.product_name"), i.product], [t("ws.date"), date(i.created_at)]], to("messages"))} />
              ))}
              {interest.buyer_requests.map((r) => (
                <Row key={`r${r.id}`} icon={<Megaphone size={18} color="var(--g-500)" />} title={r.product} dot
                  onClick={() => show(r.product, [[t("ws.f.quantity"), `${num(r.quantity)} ${r.unit}`], [t("auth.role.buyer"), r.buyer]], to("marketplace/requests"), t("ws.quote"))} />
              ))}
            </div>
          ) : <Empty icon={Megaphone} title={t("ws.dash.no_interest")} />}
        </Card>
      </div>

      <div className="ws-grid c2">
        <Card title={t("ws.dash.suppliers")} pad={false}>
          {sourcing.suppliers.length ? (
            <div className="ws-list">
              {sourcing.suppliers.map((s) => (
                <Row key={s.id} title={s.product}
                  onClick={() => show(s.product, [[t("ws.f.price"), `${ugx(s.price)} ${t("per", { unit: s.unit })}`]], `/market/p/${s.slug}`)} />
              ))}
            </div>
          ) : <Empty title={t("ws.dash.no_suppliers")}
            action={<Link className="ws-btn secondary sm" to={to("settings/general")}>{t("ws.dash.set_categories")}</Link>} />}
        </Card>
        <Card title={t("ws.dash.my_requests")} pad={false}>
          {sourcing.my_requests.length ? (
            <div className="ws-list">
              {sourcing.my_requests.map((r) => (
                <Row key={r.id} title={r.product} dot={r.quotes > 0}
                  onClick={() => show(r.product, [[t("ws.f.quantity"), `${num(r.quantity)} ${r.unit}`], [t("q.tab_quotes"), t("ws.n_quotes", { n: r.quotes })]], to("marketplace/requests"))} />
              ))}
            </div>
          ) : <Empty icon={Megaphone} title={t("ws.dash.no_requests")}
            action={<Link className="ws-btn primary sm" to={to("marketplace/requests?new=1")}>{t("ws.quick.request")}</Link>} />}
        </Card>
      </div>

      {sheet && (
        <Sheet title={sheet.title} onClose={() => setSheet(null)}
          footer={<Link className="ws-btn primary" to={sheet.path} onClick={() => setSheet(null)}>{sheet.action || t("ws.open")}</Link>}>
          <Facts rows={sheet.facts} />
        </Sheet>
      )}
    </div>
  );
}

/* One line of a dashboard list; tapping it opens its details. */
function Row({ icon, title, dot, onClick }) {
  return (
    <button type="button" className="ws-list-item click" onClick={onClick} style={{ width: "100%", background: "none", border: 0, borderTop: "1px solid var(--g-100)", font: "inherit", color: "inherit", textAlign: "left" }}>
      {icon}
      <div className="main"><div className="t tg-tap-title" style={{ display: "block" }}>{title}</div></div>
      {dot && <span className="tg-tap-dot" />}
    </button>
  );
}
