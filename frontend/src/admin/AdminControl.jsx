import { useEffect, useState } from "react";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Stat } from "../components/Stat";
import { FilterChips } from "../components/FilterChips";
import { ResponsiveTable } from "../components/ResponsiveTable";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { formatApiError } from "../utils/errorHandler";
import { ugx } from "../utils/helpers";
import { useI18n } from "../context/I18nContext";

const mono = { fontFamily: "var(--font-monospace)" };
const muted = { textAlign: "center", color: "var(--color-slate)", padding: 24 };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };
const MONEY = new Set(["money_moved", "fees_earned"]);
const METRICS = ["signups", "active_users", "transactions", "money_moved", "fees_earned"];
const ACTIONS = ["warn", "suspend", "reactivate", "ban", "unban", "verify_user", "reject_user", "verify_org", "unverify_org", "resolve_dispute"];

// The platform owners' control room: the business, the product, each section in totals, and keeping order.
export default function AdminControl({ say }) {
  const { t } = useI18n();
  const [view, setView] = useState("business");
  return <>
    <Head title={t("control.title")} />
    <div style={{ marginBottom: 16 }}>
      <FilterChips
        options={["business", "product", "sections", "order"].map((id) => ({ id, label: t(`control.tab_${id}`) }))}
        activeId={view}
        onChange={setView}
      />
    </div>
    {view === "business" && <Business say={say} />}
    {view === "product" && <Product say={say} />}
    {view === "sections" && <Sections say={say} />}
    {view === "order" && <AuditLog say={say} />}
  </>;
}

function useLoad(url, say) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!url) return;
    setData(null);
    api.get(url).then(setData).catch((e) => { setData({ error: true }); say(formatApiError(e), "error"); });
  }, [url]);
  return data;
}

const card = (title, body) => <div className="card" style={{ marginTop: 16 }}>
  <h3 className="admin-look-h" style={{ marginTop: 0 }}>{title}</h3>{body}
</div>;

function regionName(t, r) {
  return r === "none" ? t("control.no_region") : t(`common.region_${r}`);
}

function Business({ say }) {
  const { t } = useI18n();
  const [metric, setMetric] = useState("signups");
  const data = useLoad(`${ENDPOINTS.controlBusiness}?months=12`, say);
  if (data === null) return <div style={muted}>{t("common.loading")}</div>;
  if (data.error) return null;
  const show = (v) => MONEY.has(metric) ? ugx(v || 0) : (v || 0).toLocaleString();
  const series = data.metrics[metric];
  const regions = data.regions.filter((r) => series.by_region[r]);
  const rows = [...data.months].reverse().map((m) => ({
    month: m, total: series.total[m] || 0, ...Object.fromEntries(regions.map((r) => [r, series.by_region[r]?.[m] || 0]))
  }));
  const columns = [
    { key: "month", label: t("control.col_month"), render: (r) => <span style={mono}>{r.month}</span> },
    { key: "total", label: t("control.col_total"), render: (r) => <strong style={mono}>{show(r.total)}</strong> },
    ...regions.map((reg) => ({ key: reg, label: regionName(t, reg), render: (r) => <span style={mono}>{show(r[reg])}</span> })),
  ];
  return <>
    <div className="grid g2">
      <Stat label={t("control.m_signups")} value={(data.totals.signups || 0).toLocaleString()} sub={t("control.last_12")} />
      <Stat label={t("control.m_transactions")} value={(data.totals.transactions || 0).toLocaleString()} sub={t("control.last_12")} />
      <Stat label={t("control.m_money_moved")} value={ugx(data.totals.money_moved || 0)} sub={t("control.last_12")} />
      <Stat label={t("control.m_fees_earned")} value={ugx(data.totals.fees_earned || 0)} sub={t("control.fee_note")} />
    </div>
    <div style={{ marginTop: 16 }}>
      <FilterChips options={METRICS.map((id) => ({ id, label: t(`control.m_${id}`) }))} activeId={metric} onChange={setMetric} />
    </div>
    {card(t(`control.m_${metric}`) + " · " + t("control.by_month_region"),
      <ResponsiveTable columns={columns} data={rows} keyField="month" />)}
  </>;
}

function Product({ say }) {
  const { t } = useI18n();
  const [start, setStart] = useState(daysAgo(29));
  const [end, setEnd] = useState(daysAgo(0));
  const data = useLoad(start && end ? `${ENDPOINTS.controlProduct}?start=${start}&end=${end}` : null, say);
  const versions = useLoad(ENDPOINTS.recVersions, say);
  const list = (rows) => rows.length === 0 ? <div style={muted}>{t("admin.activity_none")}</div> :
    <ul className="admin-look-list">{rows.map((r) => <li key={`${r.kind}-${r.name}`}><span style={mono}>{r.name}</span><span className="muted" style={mono}>{r.count}</span></li>)}</ul>;
  const pct = (x) => `${Math.round((x || 0) * 100)}%`;
  return <>
    <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
      <label>{t("admin.activity_from")} <input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></label>
      <label>{t("admin.activity_to")} <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} /></label>
    </div>
    {data === null ? <div style={muted}>{t("common.loading")}</div> : data.error ? null : <>
      {card(t("control.giving_up"), <>
        <div className="grid g2">
          <Stat label={t("control.f_viewed")} value={data.funnel.viewed} />
          <Stat label={t("control.f_cart")} value={data.funnel.added_to_cart} sub={t("control.f_cart_never", { n: data.funnel.cart_never_asked })} />
          <Stat label={t("control.f_asked")} value={data.funnel.asked_for_quote} sub={t("control.f_asked_never", { n: data.funnel.asked_never_bought })} />
          <Stat label={t("control.f_bought")} value={data.funnel.bought} />
        </div>
        <ul className="admin-look-list" style={{ marginTop: 16 }}>
          <li><span>{t("control.q_requests")}</span><span style={mono}>{data.quotes.requests}</span></li>
          <li><span>{t("control.q_never_answered")}</span><span style={mono}>{data.quotes.never_answered}</span></li>
          <li><span>{t("control.q_not_accepted")}</span><span style={mono}>{data.quotes.answered_not_accepted}</span></li>
          <li><span>{t("control.q_accepted")}</span><span style={mono}>{data.quotes.accepted}</span></li>
          <li><span>{t("control.stale_carts", { days: data.stale_carts.days })}</span><span style={mono}>{t("control.stale_carts_n", { items: data.stale_carts.items, people: data.stale_carts.people })}</span></li>
        </ul>
      </>)}
      <div className="grid g2">
        {card(t("control.most_used"), list(data.most_used))}
        {card(t("control.least_used"), list(data.least_used))}
      </div>
      {card(t("admin.activity_empty_searches"), <>
        <p className="muted" style={{ marginTop: 0 }}>{t("control.no_result_line", { n: data.no_result_count, share: pct(data.no_result_share), total: data.searches })}</p>
        {data.no_result_searches.length === 0 ? <div style={muted}>{t("admin.activity_none")}</div> :
          <ul className="admin-look-list">{data.no_result_searches.map((r, i) => <li key={i}><span>{r.query || t("admin.activity_filters_only")}{r.category ? ` · ${t(`cat.${r.category}`)}` : ""}</span><span className="muted" style={mono}>{r.count}</span></li>)}</ul>}
      </>)}
      {card(t("control.recs_title"), <>
        <p className="muted" style={{ marginTop: 0 }}>{t("control.recs_line", { shown: data.recommendations.shown, tapped: data.recommendations.tapped, share: pct(data.recommendations.tap_share) })}</p>
        {!versions || versions.error ? null : versions.length === 0 ? <div style={muted}>{t("control.recs_none")}</div> :
          <ResponsiveTable keyField="id" data={versions} columns={[
            { key: "created_at", label: t("admin.col_date"), render: (v) => <span style={mono}>{new Date(v.created_at).toLocaleDateString()}</span> },
            { key: "score", label: t("control.recs_score"), render: (v) => <span style={mono}>{v.score == null ? "—" : pct(v.score)} / {v.live_score == null ? "—" : pct(v.live_score)}</span> },
            { key: "holdout_people", label: t("control.recs_people"), render: (v) => <span style={mono}>{v.holdout_people}</span> },
            { key: "is_live", label: t("admin.col_status"), render: (v) => <Badge tone={v.is_live ? "b-green" : "default"}>{v.is_live ? t("control.recs_live") : t("control.recs_kept_aside")}</Badge> },
            { key: "verdict", label: t("control.recs_verdict"), render: (v) => <span className="muted">{v.verdict}</span> },
          ]} />}
      </>)}
    </>}
  </>;
}

function Sections({ say }) {
  const { t } = useI18n();
  const data = useLoad(ENDPOINTS.controlSections, say);
  if (data === null) return <div style={muted}>{t("common.loading")}</div>;
  if (data.error) return null;
  const mover = (s) => s.mover ? t(s.mover.change < 0 ? "control.region_down" : "control.region_up",
    { region: regionName(t, s.mover.region), pct: Math.abs(s.mover.change) }) : "";
  const change = (now, before) => before ? `${now >= before ? "+" : "−"}${Math.abs(Math.round((now - before) * 100 / before))}%` : "—";
  const block = (key, line, stats) => card(t(`control.sec_${key}`), <>
    <p style={{ marginTop: 0, fontSize: 16 }}>{line}{data[key].mover ? `, ${mover(data[key])}` : ""}.</p>
    <div className="grid g2">{stats}</div>
  </>);
  const s = data.supply, tr = data.traceability, mk = data.marketplace, fi = data.financing, pr = data.projects;
  return <>
    <p className="muted" style={{ marginTop: 0 }}>{t("control.sections_note")}</p>
    {block("supply", t("control.line_supply", { chains: s.active_chains, n: s.now }), <>
      <Stat label={t("control.collections_month")} value={s.now} sub={`${t("control.vs_last_month")} ${change(s.now, s.before)}`} />
      <Stat label={t("control.kg_month")} value={`${(s.kg_now || 0).toLocaleString()} kg`} />
      <Stat label={t("control.paid_farmers_month")} value={ugx(s.paid_to_farmers_now || 0)} />
    </>)}
    {block("traceability", t("control.line_trace", { n: tr.now, lookups: tr.lookups_now }), <>
      <Stat label={t("control.batches_month")} value={tr.now} sub={`${t("control.vs_last_month")} ${change(tr.now, tr.before)}`} />
      <Stat label={t("control.batch_events_month")} value={tr.batch_events_now} />
      <Stat label={t("control.lookups_month")} value={tr.lookups_now} sub={`${t("control.vs_last_month")} ${change(tr.lookups_now, tr.lookups_before)}`} />
    </>)}
    {block("marketplace", t("control.line_market", { listings: mk.listings_on_sale, n: mk.now }), <>
      <Stat label={t("control.quote_requests_month")} value={mk.now} sub={`${t("control.vs_last_month")} ${change(mk.now, mk.before)}`} />
      <Stat label={t("control.orders_month")} value={mk.orders_now} sub={`${t("control.vs_last_month")} ${change(mk.orders_now, mk.orders_before)}`} />
      <Stat label={t("control.order_value_month")} value={ugx(mk.order_value_now || 0)} />
    </>)}
    {block("financing", t("control.line_finance", { open: fi.open, n: fi.now }), <>
      <Stat label={t("control.fin_open")} value={fi.open} sub={ugx(fi.open_amount || 0)} />
      <Stat label={t("control.fin_new_month")} value={fi.now} sub={`${t("control.vs_last_month")} ${change(fi.now, fi.before)}`} />
      <Stat label={t("control.fin_approved_month")} value={fi.approved_now} sub={ugx(fi.approved_amount_now || 0)} />
    </>)}
    {block("projects", t("control.line_projects", { n: pr.active, farmers: pr.farmers }), <>
      <Stat label={t("control.proj_active")} value={pr.active} sub={t("control.proj_new", { n: pr.new_now })} />
      <Stat label={t("control.proj_farmers")} value={pr.farmers} />
      <Stat label={t("control.proj_activities_month")} value={pr.now} sub={`${t("control.vs_last_month")} ${change(pr.now, pr.before)}`} />
    </>)}
  </>;
}

function AuditLog({ say }) {
  const { t } = useI18n();
  const [action, setAction] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => { const id = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(id); }, [q]);
  const params = new URLSearchParams({ ...(action ? { action } : {}), ...(query ? { q: query } : {}) }).toString();
  const rows = useLoad(ENDPOINTS.controlAudit + (params ? `?${params}` : ""), say);
  const columns = [
    { key: "at", label: t("admin.col_date"), render: (r) => <span style={mono}>{new Date(r.at).toLocaleString()}</span> },
    { key: "action", label: t("control.col_action"), render: (r) => <Badge tone={["ban", "suspend", "warn", "reject_user", "unverify_org"].includes(r.action) ? "b-red" : "b-green"}>{t(`control.action_${r.action}`)}</Badge> },
    { key: "target", label: t("control.col_target"), render: (r) => <strong>{r.target}</strong> },
    { key: "reason", label: t("control.col_reason") },
    { key: "who", label: t("control.col_who") },
  ];
  return <>
    <p className="muted" style={{ marginTop: 0 }}>{t("control.order_note")}</p>
    <div className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("control.audit_search")}
        aria-label={t("control.audit_search")} style={{ flex: "1 1 240px", maxWidth: 360 }} />
      <select value={action} onChange={(e) => setAction(e.target.value)} aria-label={t("control.col_action")} style={{ maxWidth: 240 }}>
        <option value="">{t("control.any_action")}</option>
        {ACTIONS.map((a) => <option key={a} value={a}>{t(`control.action_${a}`)}</option>)}
      </select>
    </div>
    <div className="card" style={{ padding: 0 }}>
      {rows === null ? <div style={muted}>{t("common.loading")}</div>
        : rows.error ? null
        : rows.length === 0 ? <div style={muted}>{t("control.audit_none")}</div>
        : <ResponsiveTable columns={columns} data={rows} keyField="id" />}
    </div>
  </>;
}
