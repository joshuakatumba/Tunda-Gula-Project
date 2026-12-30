import React, { useMemo, useState } from "react";
import { toast } from "sonner";
import { AlertCircle, Calendar, Lock, MapPin, Trash2, TrendingDown, TrendingUp, Users } from "../icons";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { REGIONS } from "../data/regions";
import { usePriceRegion } from "../data/regionalPrices";
import { PriceSource, RegionPicker } from "./RegionPicker";
import { openUpgrade } from "./UpgradeSheet";
import { FeeNote } from "./FeeNote";
import { FormModal } from "../workspace/ResourcePage";
import { Badge, Button, Card, Empty, ErrorNote, Field, Input, Select, Skeleton, Table, clean, date, num, plusDays, ugx, useFetch } from "../workspace/ui";
import "../workspace/workspace.css";
import "./insights.css";
import { Sheet } from "./Sheet";
import { TapCard, Facts } from "./TapCard";

const BASE = "/market/insights/";
const path = (p, params = {}, org) => {
  const qs = new URLSearchParams(clean({ ...params, org: org || "" })).toString();
  return `${BASE}${p}${qs ? `?${qs}` : ""}`;
};

/**
 * Where and when to sell (Premium). `org` is an organization slug for its workspace, or empty for a farmer.
 * Starter accounts see what it is and how to get it, never numbers.
 */
export default function Insights({ org = "" }) {
  const summary = useFetch(path("", {}, org));
  if (summary.loading && !summary.data) return <Skeleton rows={6} />;
  if (summary.error) return <ErrorNote error={summary.error} onRetry={summary.reload} />;
  const s = summary.data;
  if (!s?.allowed) return <Teaser org={org} />;
  return <Board s={s} org={org} />;
}

function Teaser({ org }) {
  const { t } = useI18n();
  const items = ["where", "when", "alerts", "trends", "forecast", "buyers"];
  return (
    <Card title={t("ins.title")}>
      <p className="ws-muted" style={{ marginTop: 0 }}>{t("ins.lead")}</p>
      <ul className="ins-teaser">
        {items.map((k) => <li key={k}><b>{t(k === "trends" ? "ins.trends_short" : `ins.${k}_title`)}</b> <span className="ws-muted">{t(`ins.${k}_teaser`)}</span></li>)}
      </ul>
      <div className="ws-alert warn">
        <Lock size={16} style={{ marginTop: 2 }} />
        <span>{t("ins.upgrade_note")}</span>
        <Button size="sm" onClick={() => openUpgrade({ code: "plan_feature_required", feature: "market_insights", scope: org ? "organization" : "account" })}>{t("ws.see_plans")}</Button>
      </div>
    </Card>
  );
}

function Board({ s, org }) {
  const { t, tp } = useI18n();
  const crops = useMemo(() => [...new Set([...(s.crops || []), ...(s.all_crops || [])])], [s]);
  const [crop, setCrop] = useState(s.crops?.[0] || crops[0] || "");
  const [region] = usePriceRegion();
  return (
    <div className="ws-stack ins" style={{ gap: 24 }}>
      <Card title={t("ins.title")} action={<RegionPicker className="ws-select" />}>
        <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("ins.lead")}</p>
        <Field label={t("prices.crop")}>
          <Select value={crop} onChange={(e) => setCrop(e.target.value)}
            options={crops.map((c) => [c, (s.crops || []).includes(c) ? `${tp(c)} · ${t("ins.in_stock")}` : tp(c)])} />
        </Field>
      </Card>
      {crop && <Where key={`w-${crop}`} crop={crop} org={org} stock={s.stock?.[crop]} home={region} />}
      {crop && <div className="ins-two">
        <When crop={crop} region={region} org={org} />
        <Forecast crop={crop} region={region} org={org} />
      </div>}
      <Trends region={region} org={org} />
      <Buyers org={org} />
      <Alerts org={org} crops={crops} crop={crop} unread={s.unread_alerts} />
    </div>
  );
}

/* ── 1. where to sell ─────────────────────────────── */
function Where({ crop, org, stock, home }) {
  const { t, tp, tu } = useI18n();
  const inStock = Object.values(stock || {}).reduce((a, b) => a + b, 0);
  const [typed, setTyped] = useState("");
  const [qty, setQty] = useState("");
  const [rank, setRank] = useState(null);
  const asked = qty || inStock ? path("where/", { crop, quantity: qty, from: home }, org) : null;
  const res = useFetch(asked);
  const d = res.data;
  const ranked = d?.best?.find((o) => o.region === rank);
  return (
    <Card title={<><MapPin size={18} /> {t("ins.where_title")}</>}>
      <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("ins.where_d")}</p>
      <form className="ws-row" style={{ alignItems: "end" }} onSubmit={(e) => { e.preventDefault(); setQty(typed); }}>
        <Field label={t("prices.quantity")} hint={inStock ? t("ins.stock_hint", { n: num(inStock) }) : undefined}>
          <Input type="number" min="1" inputMode="numeric" value={typed} placeholder={inStock ? String(inStock) : "500"}
            onChange={(e) => setTyped(e.target.value)} />
        </Field>
        <Button type="submit" variant="primary" disabled={!(Number(typed) > 0) && !inStock}>{t("prices.work_out")}</Button>
      </form>
      {!asked && <p className="ws-muted">{t("ins.where_ask_qty")}</p>}
      {asked && res.loading && <Skeleton rows={3} />}
      {asked && res.error && <ErrorNote error={res.error} />}
      {d && !res.loading && (
        <>
          <p className="ws-small">{t(d.quantity_from_stock ? "ins.where_for_stock" : "ins.where_for", { n: num(d.quantity), unit: tu(d.unit), crop: tp(d.crop), home: t(`common.region_${d.home_region}`) })}</p>
          {!d.best.length ? <Empty title={t("ins.where_none")} text={t("ins.where_none_d", { days: d.fresh_days })} /> : (
            <div className="ws-stack" style={{ gap: 8 }}>
              {d.best.map((o) => (
                <TapCard key={o.region} title={`${o.rank}. ${t(`common.region_${o.region}`)}${o.region === d.home_region ? ` (${t("ins.home")})` : ""}`} onClick={() => setRank(o.region)} />
              ))}
            </div>
          )}
          {d.left_out.length > 0 && <p className="ws-small ws-muted">{t("ins.left_out", { regions: d.left_out.map((x) => t(`common.region_${x.region}`)).join(", ") })}</p>}
          {d.best.some((o) => o.costs_are_estimates) && <p className="ws-small ws-muted">{t("prices.costs_estimates")}</p>}
          {ranked && (
            <Sheet title={t(`common.region_${ranked.region}`)} onClose={() => setRank(null)}>
              <Facts rows={[
                [t("prices.net"), <span className="money">{ugx(ranked.net)}</span>],
                [t("admin.col_price"), <span className="ws-num">{ugx(ranked.price)} {t("per", { unit: tu(d.unit) })}</span>],
                ranked.more_than_home !== null && ranked.region !== d.home_region && [t("ins.home"), <span className={ranked.more_than_home >= 0 ? "money" : "loss"}>{t(ranked.more_than_home >= 0 ? "ins.more_than_home" : "ins.less_than_home", { amount: ugx(Math.abs(ranked.more_than_home)) })}</span>],
              ].filter(Boolean)} />
              <p className="ws-small ws-muted" style={{ margin: "16px 0 0" }}>{t("ins.costs_line", { fee: ugx(ranked.fee), transport: ugx(ranked.transport), lost: num(ranked.lost_quantity), unit: tu(d.unit) })}</p>
              <p className="ws-small ws-muted" style={{ margin: "8px 0 0" }}><PriceSource p={{ source_label: ranked.price_source, date: ranked.price_date, is_estimate: ranked.price_is_estimate }} /></p>
            </Sheet>
          )}
        </>
      )}
    </Card>
  );
}

/* ── 2. when to sell ──────────────────────────────── */
function When({ crop, region, org }) {
  const { t, tp } = useI18n();
  const { data: d, loading, error } = useFetch(path("when/", { crop, region }, org));
  const month = (m) => t(`ins.m${m}`);
  const vars = { crop: tp(crop), region: t(`common.region_${region}`) };
  return (
    <Card title={<><Calendar size={18} /> {t("ins.when_title")}</>}>
      {loading && !d ? <Skeleton rows={3} /> : error ? <ErrorNote error={error} /> : !d?.enough_history ? (
        <p className="ws-muted">{t("ins.when_none", { ...vars, years: d?.min_years || 2 })}</p>
      ) : (
        <>
          {d.rise_month && <p className="ins-say info">{t("ins.when_rises", { ...vars, month: month(d.rise_month) })}</p>}
          <p className="ws-small">{t("ins.when_high_low", { ...vars, high: month(d.high_month), low: month(d.low_month) })}</p>
          <div className="ins-months" role="list">
            {d.months.map((m) => (
              <div key={m.month} role="listitem" className={`ins-month ${m.month === d.high_month ? "hi" : ""} ${m.month === d.low_month ? "lo" : ""}`}
                title={m.median === null ? t("ins.when_month_none", { years: m.years }) : t("ins.when_month_years", { years: m.years })}>
                <small>{month(m.month).slice(0, 3)}</small>
                <b>{m.median === null ? "—" : num(m.median)}</b>
              </div>
            ))}
          </div>
          <p className="ws-small ws-muted">{t("ins.when_how", { years: d.min_years })}</p>
        </>
      )}
    </Card>
  );
}

/* ── 5. forecast ──────────────────────────────────── */
function Forecast({ crop, region, org }) {
  const { t, tp, tu } = useI18n();
  const { data, loading, error } = useFetch(path("forecast/", { crop, region }, org));
  const f = (data?.forecasts || []).find((x) => x.region === region);
  const vars = { crop: tp(crop), region: t(`common.region_${region}`) };
  return (
    <Card title={<><TrendingUp size={18} /> {t("ins.forecast_title")}</>}>
      {loading && !data ? <Skeleton rows={3} /> : error ? <ErrorNote error={error} /> : !f?.shown ? (
        <p className="ws-muted">{t("ins.forecast_none", vars)} {f?.reason ? t(`ins.why_${f.reason}`) : t("ins.why_no_data")}</p>
      ) : (
        <>
          <p className="ins-say info">{t("ins.forecast_say", { ...vars, month: t(`ins.m${f.month}`), price: ugx(f.forecast), unit: tu(f.unit), low: ugx(f.low), high: ugx(f.high) })}</p>
          <p className="ws-small ws-muted">{t("ins.forecast_check", { n: f.backtest.points, ours: ugx(f.backtest.mae_model), naive: ugx(f.backtest.mae_naive) })}</p>
        </>
      )}
    </Card>
  );
}

/* ── 4. trends ────────────────────────────────────── */
function Trends({ region, org }) {
  const { t, tp, tu } = useI18n();
  const { data, loading, error } = useFetch(path("trends/", { region }, org));
  const rows = data?.trends || [];
  const [picked, setPicked] = useState(null);
  return (
    <Card title={t("ins.trends_title", { region: t(`common.region_${region}`) })}>
      <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("ins.trends_d")}</p>
      {loading && !data ? <Skeleton rows={3} /> : error ? <ErrorNote error={error} /> : !rows.length ? (
        <p className="ws-muted">{t("ins.trends_none")}</p>
      ) : (
        <div className="ws-stack" style={{ gap: 8 }}>
          {rows.map((r) => (
            <TapCard key={`${r.crop}-${r.unit}`} onClick={() => setPicked(r)}
              title={<span className={`ins-trend-t ${r.direction}`}>{r.direction === "rising" ? <TrendingUp size={18} /> : <TrendingDown size={18} />} {tp(r.crop)}</span>} />
          ))}
        </div>
      )}
      {picked && (
        <Sheet title={tp(picked.crop)} onClose={() => setPicked(null)}>
          <Facts rows={[
            [t("ws.status"), t(picked.direction === "rising" ? "ins.trend_up" : "ins.trend_down", { pct: Math.abs(picked.change_pct) })],
            [t("admin.col_price"), <span className="ws-num">{ugx(picked.price_now)} {t("per", { unit: tu(picked.unit) })}</span>],
          ]} />
        </Sheet>
      )}
    </Card>
  );
}

/* ── 6. buyers waiting ────────────────────────────── */
function Buyers({ org }) {
  const { t, tp } = useI18n();
  const { data, loading, error, reload } = useFetch(path("buyers/", {}, org));
  const [open, setOpen] = useState(null);
  const [quoting, setQuoting] = useState(null);
  const groups = data?.groups || [];
  const openGroup = groups.find((g) => `${g.crop}-${g.region}` === open);
  return (
    <Card title={<><Users size={18} /> {t("ins.buyers_title")}</>}>
      {loading && !data ? <Skeleton rows={3} /> : error ? <ErrorNote error={error} onRetry={reload} /> : !data?.crops?.length ? (
        <p className="ws-muted">{t("ins.buyers_no_stock")}</p>
      ) : !groups.length ? <p className="ws-muted">{t("ins.buyers_none")}</p> : (
        <div className="ws-stack" style={{ gap: 12 }}>
          {groups.map((g) => {
            const key = `${g.crop}-${g.region}`;
            const place = g.districts[0] || (g.region ? t(`common.region_${g.region}`) : t("ins.somewhere"));
            return <TapCard key={key} title={t(g.buyers === 1 ? "ins.buyers_one" : "ins.buyers_say", { n: g.buyers, place, crop: tp(g.crop) })} dot dotLabel={t("ins.waiting")} onClick={() => setOpen(key)} />;
          })}
        </div>
      )}
      {openGroup && (
        <Sheet wide title={tp(openGroup.crop)} onClose={() => setOpen(null)}>
          <Table rows={openGroup.requests} columns={[
            { key: "product_name", label: t("ws.f.product_name") },
            { key: "quantity", label: t("ws.f.quantity"), num: true, render: (r) => `${num(r.quantity)} ${r.unit}` },
            { key: "target_price", label: t("ws.f.target_price"), num: true, render: (r) => (r.target_price ? ugx(r.target_price) : "—") },
            { key: "district", label: t("ws.f.delivery_district"), render: (r) => r.district || "—" },
            { key: "deadline", label: t("ws.f.deadline"), render: (r) => date(r.deadline) },
            { key: "_actions", label: "", render: (r) => (r.quoted ? <Badge tone="info">{t("ins.quote_sent")}</Badge>
              : <Button size="sm" variant="primary" onClick={() => { setOpen(null); setQuoting(r); }}>{t("ws.send_quote")}</Button>) },
          ]} />
        </Sheet>
      )}
      {quoting && <FormModal title={t("ws.quote_for", { x: quoting.product_name })} onClose={() => setQuoting(null)} submitLabel={t("ws.send_quote")}
        initial={{ unit_price: "", quantity: quoting.quantity, valid_until: plusDays(14), incoterm: "EXW", notes: "" }}
        fields={[
          { name: "unit_price", label: t("ws.f.price_per_unit"), type: "number", required: true },
          { name: "quantity", label: t("ws.f.quantity"), type: "number" },
          { name: "valid_until", label: t("ws.f.valid_until"), type: "date", required: true },
          { name: "notes", label: t("ws.f.notes"), type: "textarea" },
        ]}
        note={(v) => <FeeNote total={(Number(v.unit_price) || 0) * (Number(v.quantity) || quoting.quantity)} />}
        onSubmit={async (v) => {
          await api.post(`/trade/buyer-requests/${quoting.id}/respond/`, clean({ ...v, seller_org: org || "" }));
          toast.success(t("ws.quote_sent"));
          reload();
        }} />}
    </Card>
  );
}

/* ── 3. price alerts ──────────────────────────────── */
function Alerts({ org, crops, crop, unread }) {
  const { t, tp, tu } = useI18n();
  const watches = useFetch(path("alerts/", {}, org));
  const sent = useFetch(`${BASE}alerts/sent/`);
  const [f, setF] = useState({ crop: "", region: "", threshold_pct: "15" });
  const [busy, setBusy] = useState(false);
  const pick = f.crop || crop;
  const regionName = (r) => (r ? t(`common.region_${r}`) : t("ins.all_regions"));
  const add = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post(path("alerts/", {}, org), { crop: pick, region: f.region || null, threshold_pct: Number(f.threshold_pct) || 15 });
      toast.success(t("ins.alert_on", { crop: tp(pick) }));
      watches.reload();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };
  const toggle = async (w) => {
    try { await api.patch(path(`alerts/${w.id}/`, {}, org), { is_active: !w.is_active }); watches.reload(); } catch (err) { toast.error(err.message); }
  };
  const remove = async (w) => {
    try { await api.delete(path(`alerts/${w.id}/`, {}, org)); watches.reload(); } catch (err) { toast.error(err.message); }
  };
  const markRead = async () => {
    try { await api.post(`${BASE}alerts/sent/read/`); sent.reload(); } catch (err) { toast.error(err.message); }
  };
  const list = watches.data || [];
  const got = sent.data || [];
  const unseen = got.filter((a) => !a.read).length || 0;
  const [watchId, setWatchId] = useState(null);
  const [alertId, setAlertId] = useState(null);
  const watch = list.find((w) => w.id === watchId);
  const alert = got.find((a) => a.id === alertId);
  return (
    <Card title={<><AlertCircle size={18} /> {t("ins.alerts_title")}{unread ? ` (${unread})` : ""}</>}>
      <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("ins.alerts_d")}</p>
      <form className="ws-row" style={{ alignItems: "end" }} onSubmit={add}>
        <Field label={t("prices.crop")}><Select value={pick} options={crops.map((c) => [c, tp(c)])} onChange={(e) => setF({ ...f, crop: e.target.value })} /></Field>
        <Field label={t("common.region")}><Select value={f.region} options={[["", t("ins.all_regions")], ...REGIONS.map((r) => [r, t(`common.region_${r}`)])]} onChange={(e) => setF({ ...f, region: e.target.value })} /></Field>
        <Field label={t("ins.threshold")}><Input type="number" min="1" max="100" inputMode="numeric" value={f.threshold_pct} onChange={(e) => setF({ ...f, threshold_pct: e.target.value })} /></Field>
        <Button type="submit" variant="primary" loading={busy} disabled={!pick}>{t("ins.alert_add")}</Button>
      </form>
      {watches.error && <ErrorNote error={watches.error} onRetry={watches.reload} />}
      {list.length > 0 && (
        <div className="ws-stack" style={{ gap: 8 }}>
          {list.map((w) => <TapCard key={w.id} title={tp(w.crop)} style={w.is_active ? undefined : { opacity: 0.6 }} onClick={() => setWatchId(w.id)} />)}
        </div>
      )}
      <div className="ws-row" style={{ justifyContent: "space-between", alignItems: "center", marginTop: 16 }}>
        <h4 style={{ margin: 0 }}>{t("ins.alerts_sent")}</h4>
        {unseen > 0 && <Button size="sm" variant="ghost" onClick={markRead}>{t("ins.mark_seen")}</Button>}
      </div>
      {!got.length ? <p className="ws-muted">{t("ins.alerts_none")}</p> : (
        <div className="ws-stack" style={{ gap: 8 }}>
          {got.map((a) => <TapCard key={a.id} title={tp(a.crop)} dot={!a.read} onClick={() => setAlertId(a.id)} />)}
        </div>
      )}
      {watch && (
        <Sheet title={tp(watch.crop)} onClose={() => setWatchId(null)}
          footer={<>
            <Button variant="ghost" icon={Trash2} onClick={() => { setWatchId(null); remove(watch); }}>{t("common.delete")}</Button>
            <Button variant="primary" onClick={() => toggle(watch)}>{watch.is_active ? t("ins.turn_off") : t("ins.turn_on")}</Button>
          </>}>
          <Facts rows={[[t("common.region"), regionName(watch.region)], [t("ins.threshold"), `${watch.threshold_pct}%`]]} />
        </Sheet>
      )}
      {alert && (
        <Sheet title={tp(alert.crop)} onClose={() => setAlertId(null)}>
          <p style={{ margin: 0 }}>
            {t(alert.change_pct > 0 ? "ins.alert_up" : "ins.alert_down", { crop: tp(alert.crop), region: t(`common.region_${alert.region}`), pct: Math.abs(alert.change_pct), price: ugx(alert.price), unit: tu(alert.unit) })}
            {alert.stock_quantity ? ` ${t("ins.alert_stock", { n: num(alert.stock_quantity), unit: tu(alert.unit) })}` : ""}
          </p>
          <p className="ws-small ws-muted" style={{ margin: "12px 0 0" }}>{date(alert.sent_on)}</p>
        </Sheet>
      )}
    </Card>
  );
}
