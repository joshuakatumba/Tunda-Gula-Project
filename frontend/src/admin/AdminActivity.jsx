import { useEffect, useState } from "react";
import { Head } from "../components/Head";
import { Stat } from "../components/Stat";
import { ResponsiveTable } from "../components/ResponsiveTable";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { formatApiError } from "../utils/errorHandler";
import { useI18n } from "../context/I18nContext";

const mono = { fontVariantNumeric: "tabular-nums" }; // numbers line up, same font as the text
const muted = { textAlign: "center", color: "var(--color-slate)", padding: 24 };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };

// What customers do on the platform, counted: searches, pages, and when they use it.
export default function AdminActivity({ say }) {
  const { t } = useI18n();
  const [start, setStart] = useState(daysAgo(29));
  const [end, setEnd] = useState(daysAgo(0));
  const [data, setData] = useState(null);

  useEffect(() => {
    if (!start || !end) return;
    setData(null);
    api.get(`${ENDPOINTS.activitySummary}?start=${start}&end=${end}`)
      .then(setData)
      .catch((e) => { setData({ error: true }); say(formatApiError(e), "error"); });
  }, [start, end]);

  const card = (title, body) => <div className="card" style={{ marginTop: 16 }}>
    <h3 className="admin-look-h" style={{ marginTop: 0 }}>{title}</h3>{body}
  </div>;
  const times = (r) => <span style={mono}>{r.count}</span>;
  const table = (rows, columns, key, title) => rows.length === 0 ? <div style={muted}>{t("admin.activity_none")}</div>
    : <ResponsiveTable columns={columns} data={rows.map((r, i) => ({ ...r, _k: `${key}-${i}` }))} keyField="_k" title={title} />;

  return <>
    <Head title={t("admin.activity_title")} />
    
    <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
      <label>{t("admin.activity_from")} <input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></label>
      <label>{t("admin.activity_to")} <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} /></label>
    </div>
    {data === null ? <div style={muted}>{t("common.loading")}</div> : data.error ? null : <>
      <div className="grid g2">
        <Stat label={t("admin.activity_searches")} value={data.totals.search}
          sub={`${t("admin.activity_found_nothing")}: ${Math.round(data.no_result_share * 100)}%`} />
        <Stat label={t("admin.activity_views")} value={data.totals.view} />
        <Stat label={t("admin.activity_quotes")} value={data.totals.quote_request} />
        <Stat label={t("admin.activity_purchases")} value={data.totals.purchase} />
      </div>
      {card(t("admin.activity_top_searches"), table(data.top_searches, [
        { key: "query", label: t("admin.activity_col_search"), render: (r) => <strong>{r.query}</strong> },
        { key: "count", label: t("admin.activity_col_times"), render: times },
        { key: "avg_results", label: t("admin.activity_col_found"), render: (r) => <span style={mono}>{r.avg_results}</span> },
      ], "top", (r) => r.query))}
      {card(t("admin.activity_empty_searches"), table(data.no_result_searches, [
        { key: "query", label: t("admin.activity_col_search"), render: (r) => r.query ? <strong>{r.query}</strong> : <span className="muted">{t("admin.activity_filters_only")}</span> },
        { key: "category", label: t("admin.activity_col_category"), render: (r) => r.category ? t(`cat.${r.category}`) : "—" },
        { key: "count", label: t("admin.activity_col_times"), render: times },
      ], "empty", (r) => r.query || t("admin.activity_filters_only")))}
      {card(t("admin.activity_pages"), table(data.pages, [
        { key: "name", label: t("admin.activity_col_page"), render: (r) => <span style={mono}>{r.name}</span> },
        { key: "kind", label: t("admin.col_type"), render: (r) => t(`admin.activity_kind_${r.kind}`) },
        { key: "count", label: t("admin.activity_col_times"), render: times },
      ], "pages", (r) => r.name))}
      {card(t("admin.activity_by_hour"), <Bars rows={data.by_hour.map((r) => ({ label: String(r.hour).padStart(2, "0"), count: r.count }))} />)}
      {card(t("admin.activity_by_weekday"), <Bars rows={data.by_weekday.map((r) => ({ label: t(`admin.activity_day_${r.weekday}`), count: r.count }))} />)}
    </>}
  </>;
}

function Bars({ rows }) {
  const top = Math.max(1, ...rows.map((r) => r.count));
  return <div style={{ display: "flex", alignItems: "flex-end", gap: 3, height: 140, overflowX: "auto", paddingBottom: 4 }}>
    {rows.map((r) => <div key={r.label} title={`${r.label}: ${r.count}`}
      style={{ flex: "1 0 18px", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "flex-end", height: "100%" }}>
      <span style={{ ...mono, fontSize: 11 }}>{r.count || ""}</span>
      <div style={{ width: "100%", height: `${(r.count / top) * 100}px`, minHeight: r.count ? 2 : 0, background: "var(--color-forest-ink, #1f4d3a)", borderRadius: 3 }} />
      <span style={{ fontSize: 11, color: "var(--color-slate)", whiteSpace: "nowrap" }}>{r.label}</span>
    </div>)}
  </div>;
}
