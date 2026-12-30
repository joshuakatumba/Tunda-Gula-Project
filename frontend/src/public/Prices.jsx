import React, { useMemo, useState } from "react";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { REGIONS } from "../data/regions";
import { usePriceRegion, useRegionalPrices } from "../data/regionalPrices";
import { PriceSource, RegionPicker } from "../components/RegionPicker";
import { PhotoHero } from "./PhotoHero";
import { Button, Card, Empty, ErrorNote, Field, Input, Select, Skeleton, Table, num, ugx, useFetch } from "../workspace/ui";
import "../workspace/workspace.css";

/** Every crop with its price in all four regions, side by side. */
export function RegionTable() {
  const { t, tp, tu } = useI18n();
  const rows = useRegionalPrices();
  const [region] = usePriceRegion();
  if (rows === null) return <Skeleton rows={6} />;
  if (!rows.length) return <Empty title={t("prices.none")} text={t("prices.none_d")} />;
  const cell = (r, g) => {
    const p = r.prices[g];
    if (!p) return <span className="ws-muted">—</span>;
    return (
      <div className={p.is_estimate ? "est" : ""}>
        <b style={g === region ? { color: "var(--color-forest-ink)" } : undefined}>{ugx(p.price)}</b>
        <PriceSource p={p} style={{ display: "block" }} />
      </div>
    );
  };
  return (
    <div className="prices-table">
      <Table rowKey="key" rows={rows.map((r) => ({ ...r, key: `${r.crop}-${r.unit}` }))} columns={[
        { key: "crop", label: t("prices.crop"), render: (r) => <><b>{tp(r.crop)}</b> <small className="ws-muted">{t("per", { unit: tu(r.unit) })}</small></> },
        ...REGIONS.map((g) => ({ key: g, label: t(`common.region_${g}`), render: (r) => cell(r, g) })),
      ]} />
    </div>
  );
}

/** The money left after transport, spoilage and our fee, at home and in another region. */
export function ProfitCalculator() {
  const { t, tp, tu } = useI18n();
  const rows = useRegionalPrices();
  const [home] = usePriceRegion();
  const crops = useMemo(() => [...new Set((rows || []).map((r) => r.crop))], [rows]);
  const [f, setF] = useState({ crop: "", quantity: "", from: "", to: "" });
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const from = f.from || home;
  const to = f.to || REGIONS.find((r) => r !== from);
  const crop = f.crop || crops[0] || "";
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setRes(null); };

  const run = async (e) => {
    e?.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const qs = new URLSearchParams({ crop, quantity: String(f.quantity || 0), from, to });
      setRes(await api.get(`/market/profit/?${qs}`));
    } catch (x) {
      setErr(x);
      setRes(null);
    } finally {
      setBusy(false);
    }
  };

  const regionOpts = REGIONS.map((r) => [r, t(`common.region_${r}`)]);
  const side = (o, title) => (
    <Card title={title}>
      {!o.available ? <p className="ws-muted">{t("prices.no_price_there")}</p> : (
        <dl className="ws-dl">
          <dt>{t("prices.price")}</dt><dd>{ugx(o.price)} {t("per", { unit: tu(res.unit) })} <PriceSource p={{ source_label: o.price_source, date: o.price_date, is_estimate: o.price_is_estimate }} /></dd>
          {o.spoilage_pct > 0 && <><dt>{t("prices.spoilage")}</dt><dd>{num(o.lost_quantity)} {tu(res.unit)} ({o.spoilage_pct}%)</dd></>}
          <dt>{t("prices.gross")}</dt><dd>{ugx(o.gross)}</dd>
          <dt>{t("prices.fee", { rate: res.fee_rate })}</dt><dd>− {ugx(o.fee)}</dd>
          <dt>{t("prices.transport")}</dt><dd>− {ugx(o.transport)}</dd>
          <dt><b>{t("prices.net")}</b></dt><dd className="big"><b>{ugx(o.net)}</b></dd>
        </dl>
      )}
    </Card>
  );

  return (
    <div className="ws-stack" style={{ gap: 16 }}>
      <form className="ws-row" onSubmit={run} style={{ alignItems: "end" }}>
        <Field label={t("prices.crop")}><Select value={crop} options={crops.map((c) => [c, tp(c)])} onChange={set("crop")} /></Field>
        <Field label={t("prices.quantity")}><Input type="number" min="1" inputMode="numeric" value={f.quantity} onChange={set("quantity")} placeholder="500" /></Field>
        <Field label={t("prices.from")}><Select value={from} options={regionOpts} onChange={set("from")} /></Field>
        <Field label={t("prices.to")}><Select value={to} options={regionOpts} onChange={set("to")} /></Field>
        <Button variant="primary" loading={busy} disabled={!crop || !(Number(f.quantity) > 0)} type="submit">{t("prices.work_out")}</Button>
      </form>
      {err && <ErrorNote error={err} />}
      {res && (
        <>
          {res.difference !== null && (
            <div className={`ws-alert ${res.difference >= 0 ? "profit-gain" : "profit-loss"}`}>
              <b>{t(res.difference >= 0 ? "prices.more_there" : "prices.less_there", {
                amount: ugx(Math.abs(res.difference)), region: t(`common.region_${res.to_region}`), home: t(`common.region_${res.from_region}`),
                n: num(res.quantity), unit: tu(res.unit), crop: tp(res.crop),
              })}</b>
            </div>
          )}
          <div className="profit-result">
            {side(res.home, t("prices.sell_home", { region: t(`common.region_${res.from_region}`) }))}
            {res.to_region !== res.from_region && side(res.there, t("prices.sell_there", { region: t(`common.region_${res.to_region}`) }))}
          </div>
          {res.there.costs_are_estimates && <p className="ws-small ws-muted">{t("prices.costs_estimates")}</p>}
        </>
      )}
    </div>
  );
}

/** What moving produce between regions costs, and how much of each crop is lost on the way. */
export function TransportTable() {
  const { t, tp } = useI18n();
  const { data, loading, error, reload } = useFetch("/market/transport/");
  if (loading && !data) return <Skeleton rows={4} />;
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  const routes = (data?.routes || []).filter((r) => r.from_region < r.to_region);
  return (
    <div className="ws-grid c2" style={{ gap: 16, alignItems: "start" }}>
      <Table rowKey="key" rows={routes.map((r) => ({ ...r, key: `${r.from_region}-${r.to_region}` }))} columns={[
        { key: "route", label: t("prices.route"), render: (r) => `${t(`common.region_${r.from_region}`)} ↔ ${t(`common.region_${r.to_region}`)}` },
        { key: "cost_per_kg", label: t("prices.per_kg"), num: true, render: (r) => <span className={r.is_estimate ? "est" : ""}>{ugx(r.cost_per_kg)}{r.is_estimate ? ` (${t("prices.estimate")})` : ""}</span> },
      ]} />
      <Table rowKey="crop" rows={data?.spoilage || []} columns={[
        { key: "crop", label: t("prices.crop"), render: (r) => tp(r.crop) },
        { key: "spoilage_pct", label: t("prices.lost_on_trip"), num: true, render: (r) => <span className={r.is_estimate ? "est" : ""}>{Number(r.spoilage_pct)}%{r.is_estimate ? ` (${t("prices.estimate")})` : ""}</span> },
      ]} />
    </div>
  );
}

/** The whole board: used on the public page and in the farmer app. */
export function PricesBoard() {
  const { t } = useI18n();
  return (
    <div className="ws-stack" style={{ gap: 32 }}>
      <Card title={t("prices.by_region")} action={<RegionPicker className="ws-select" />}>
        <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("prices.by_region_d")}</p>
        <RegionTable />
      </Card>
      <Card title={t("prices.calc")}>
        <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("prices.calc_d")}</p>
        <ProfitCalculator />
      </Card>
      <Card title={t("prices.transport_title")}>
        <p className="ws-small ws-muted" style={{ marginTop: 0 }}>{t("prices.transport_d")}</p>
        <TransportTable />
      </Card>
    </div>
  );
}

export default function PricesPage() {
  const { t } = useI18n();
  return (
    <>
      <PhotoHero img="/images/market.jpg" size="sm" title={t("prices.title")} text={t("prices.lead")} />
      <section className="site-sec" style={{ paddingTop: 32 }}><PricesBoard /></section>
    </>
  );
}
