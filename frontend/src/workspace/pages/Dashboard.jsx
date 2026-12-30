import React from "react";
import { Link } from "react-router-dom";
import { AlertCircle, CheckCircle2, Circle, Megaphone, ShoppingBag } from "../../icons";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { Card, Empty, ErrorNote, Kpi, PageHeader, Skeleton, date, num, ugx, useFetch } from "../ui";

export default function Dashboard() {
  const { t } = useI18n();
  const { org, base, to } = useOrg();
  const { data, loading, error, reload } = useFetch(`${base}/dashboard/`);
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
              {attention.map((a) => (
                <Link key={a.kind} to={to(a.path)} className="ws-list-item click">
                  <AlertCircle size={18} color="var(--warn)" />
                  <div className="main">
                    <div className="t">{t(`ws.dash.att_${a.kind}`, { n: num(a.count) })}</div>
                    {a.amount ? <div className="s">{ugx(a.amount)}</div> : null}
                  </div>
                </Link>
              ))}
            </div>
          ) : <Empty icon={CheckCircle2} title={t("ws.dash.all_clear")} />}
        </Card>

        <Card title={t("ws.dash.interest")} pad={false}>
          {interest.inquiries.length || interest.buyer_requests.length ? (
            <div className="ws-list">
              {interest.inquiries.map((i) => (
                <Link key={`i${i.id}`} to={to("messages")} className="ws-list-item click">
                  <ShoppingBag size={18} color="var(--g-500)" />
                  <div className="main"><div className="t">{i.buyer}</div><div className="s">{i.product}</div></div>
                  <span className="ws-small ws-muted">{date(i.created_at)}</span>
                </Link>
              ))}
              {interest.buyer_requests.map((r) => (
                <Link key={`r${r.id}`} to={to("marketplace/requests")} className="ws-list-item click">
                  <Megaphone size={18} color="var(--g-500)" />
                  <div className="main"><div className="t">{r.product} · {num(r.quantity)} {r.unit}</div><div className="s">{r.buyer}</div></div>
                  <span className="ws-link-btn">{t("ws.quote")}</span>
                </Link>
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
                <Link key={s.id} to={`/market/p/${s.slug}`} className="ws-list-item click">
                  <div className="main"><div className="t">{s.product}</div></div>
                  <span className="ws-num">{ugx(s.price)} {t("per", { unit: s.unit })}</span>
                </Link>
              ))}
            </div>
          ) : <Empty title={t("ws.dash.no_suppliers")}
            action={<Link className="ws-btn secondary sm" to={to("settings/general")}>{t("ws.dash.set_categories")}</Link>} />}
        </Card>
        <Card title={t("ws.dash.my_requests")} pad={false}>
          {sourcing.my_requests.length ? (
            <div className="ws-list">
              {sourcing.my_requests.map((r) => (
                <Link key={r.id} to={to("marketplace/requests")} className="ws-list-item click">
                  <div className="main"><div className="t">{r.product} · {num(r.quantity)} {r.unit}</div></div>
                  <span className="ws-badge brand">{t("ws.n_quotes", { n: r.quotes })}</span>
                </Link>
              ))}
            </div>
          ) : <Empty icon={Megaphone} title={t("ws.dash.no_requests")}
            action={<Link className="ws-btn primary sm" to={to("marketplace/requests?new=1")}>{t("ws.quick.request")}</Link>} />}
        </Card>
      </div>
    </div>
  );
}
