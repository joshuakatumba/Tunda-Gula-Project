import React, { useEffect, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { Check, ArrowRight, ShieldCheck, Truck, ClipboardCheck, Search } from "lucide-react";
import { toast } from "sonner";
import QRCode from "qrcode";
import { PlanLimits } from "../components/PlanLimits";
import { useI18n } from "../context/I18nContext";
import { useAuth } from "../context/AuthContext";
import { api } from "../api/client";
import { useSite, SOLUTIONS } from "./SiteLayout";
import { Badge, Button, Card, Empty, ErrorNote, Kpi, Seg, Skeleton, StatusBadge, Table, date, dateTime, num, today, ugx, useFetch } from "../workspace/ui";

const FEATURE_ORDER = ["supply_chain", "traceability", "financing", "projects_join", "analytics", "exports", "marketplace_selling", "projects_create", "featured_products", "trace_branding"];

/* ── pricing ──────────────────────────────────────────── */
export function Pricing() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { requireAuth } = useSite();
  const plans = useFetch("/public/plans/");
  const [period, setPeriod] = useState("monthly");
  return (
    <section className="site-sec">
      <div className="site-eyebrow">{t("site.pricing")}</div>
      <h1 className="site-h1" style={{ marginTop: 8 }}>{t("site.pricing_title")}</h1>
      <p className="site-lead">{t("site.pricing_lead")}</p>
      <div style={{ margin: "32px 0 24px" }}><Seg value={period} onChange={setPeriod} options={[["monthly", t("ws.st.monthly")], ["yearly", t("ws.st.yearly")]]} /></div>
      {plans.loading ? <Skeleton /> : plans.error ? <ErrorNote error={plans.error} onRetry={plans.reload} /> : (
        <div className="ws-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
          {plans.data.map((p) => {
            const price = period === "monthly" ? p.monthly_ugx : p.yearly_ugx;
            return (
              <div key={p.plan} className={`price-card ${p.plan === "growth" ? "hl" : ""}`}>
                <div className="ws-row" style={{ justifyContent: "space-between" }}>
                  <div style={{ fontWeight: 700, fontSize: 18 }}>{t(`org.plan_${p.plan}`)}</div>
                  {p.plan === "growth" && <Badge tone="brand">{t("site.popular")}</Badge>}
                </div>
                <div className="ws-muted">{t(`ws.plan_d.${p.plan}`)}</div>
                <div className="amt">{price ? ugx(price) : t("ws.st.contact_us")}{price ? <span className="ws-small ws-muted" style={{ fontWeight: 500 }}> / {t(period === "monthly" ? "ws.st.mo" : "ws.st.yr")}</span> : null}</div>
                {p.trial_days ? <div className="ws-small ws-muted">{t("site.trial", { n: p.trial_days })}</div> : null}
                <PlanLimits limits={p.limits} />
                <ul>{FEATURE_ORDER.filter((f) => p.features.includes(f)).map((f) => <li key={f}><Check size={16} /> {t(`ws.feature.${f}`)}</li>)}</ul>
                <div style={{ marginTop: "auto" }}>
                  {price ? <Button variant={p.plan === "growth" ? "primary" : "secondary"} style={{ width: "100%" }} onClick={() => requireAuth(() => navigate("/app"), "join")}>{t("site.start_with", { plan: t(`org.plan_${p.plan}`) })}</Button>
                    : <a href="/#demo" className="ws-btn secondary" style={{ width: "100%" }}>{t("site.talk_to_us")}</a>}
                </div>
              </div>
            );
          })}
        </div>
      )}
      <p className="ws-small ws-muted" style={{ marginTop: 24 }}>{t("site.pricing_note")}</p>
    </section>
  );
}

/* ── solutions ────────────────────────────────────────── */
export function Solution() {
  const { t } = useI18n();
  const { slug } = useParams();
  const navigate = useNavigate();
  const { requireAuth } = useSite();
  const sol = SOLUTIONS.find((s) => s.slug === slug);
  if (!sol) return <Navigate to="/" replace />;
  return (
    <>
      <section className="site-hero">
        <div className="site-sec">
          <div className="ws-row" style={{ gap: 12 }}><div className="site-feature" style={{ padding: 0, border: 0, background: "none" }}><div className="ic"><sol.icon size={20} /></div></div><div className="site-eyebrow">{t(`site.sol.${slug}.name`)}</div></div>
          <h1 className="site-h1" style={{ marginTop: 16 }}>{t(`site.sol.${slug}.title`)}</h1>
          <p className="site-lead">{t(`site.sol.${slug}.lead`)}</p>
          <div className="ws-row">
            <Button variant="primary" className="site-btn-lg" onClick={() => requireAuth(() => navigate("/app"), "join")}>{t("site.cta_workspace")} <ArrowRight size={18} /></Button>
            <a href="/#demo" className="ws-btn secondary site-btn-lg">{t("site.book_demo")}</a>
          </div>
        </div>
      </section>
      <section className="site-sec">
        <div className="ws-grid c2">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="site-feature">
              <h3>{t(`site.sol.${slug}.f${n}`)}</h3>
              <p>{t(`site.sol.${slug}.f${n}_d`)}</p>
            </div>
          ))}
        </div>
        <div className="ws-card" style={{ marginTop: 32, padding: 24 }}>
          <div className="ws-label">{t("site.who_for")}</div>
          <p style={{ margin: "8px 0 0", fontSize: 16 }}>{t(`site.sol.${slug}.who`)}</p>
        </div>
      </section>
    </>
  );
}

/* ── public trace page ────────────────────────────────── */
export function TracePage() {
  const { t } = useI18n();
  const { code } = useParams();
  const navigate = useNavigate();
  const [input, setInput] = useState(code || "");
  const { data, loading, error } = useFetch(code ? `/org/trace/${encodeURIComponent(code)}/` : null);
  const [qr, setQr] = useState("");
  useEffect(() => {
    if (code) QRCode.toDataURL(window.location.href, { width: 160, margin: 1, color: { dark: "#163300", light: "#ffffff" } }).then(setQr).catch(() => {});
  }, [code]);

  const lookup = (
    <form className="ws-row" style={{ flexWrap: "nowrap", maxWidth: 520 }} onSubmit={(e) => { e.preventDefault(); if (input.trim()) navigate(`/trace/${encodeURIComponent(input.trim())}`); }}>
      <input className="ws-input" value={input} onChange={(e) => setInput(e.target.value.toUpperCase())} placeholder="TG-XXXX-XXXX" aria-label={t("site.trace_code")} style={{ fontFamily: "ui-monospace, monospace" }} />
      <Button variant="primary" icon={Search} onClick={() => input.trim() && navigate(`/trace/${encodeURIComponent(input.trim())}`)}>{t("site.trace_btn")}</Button>
    </form>
  );

  if (!code) {
    return (
      <section className="site-sec">
        <div className="site-eyebrow">{t("site.trace")}</div>
        <h1 className="site-h1" style={{ marginTop: 8 }}>{t("site.trace_title")}</h1>
        <p className="site-lead">{t("site.trace_lead")}</p>
        <div style={{ marginTop: 32 }}>{lookup}</div>
      </section>
    );
  }
  if (loading) return <section className="site-sec"><Skeleton rows={6} /></section>;
  if (error || !data) {
    return (
      <section className="site-sec">
        <h1 className="site-h2">{t("site.trace_not_found")}</h1>
        <p className="site-lead">{t("site.trace_not_found_d", { code })}</p>
        <div style={{ marginTop: 24 }}>{lookup}</div>
      </section>
    );
  }
  const brand = data.branding?.color;
  return (
    <section className="site-sec">
      <div className="ws-row" style={{ gap: 16, alignItems: "flex-start" }}>
        {data.branding?.logo && <img src={data.branding.logo} alt="" width={56} height={56} style={{ borderRadius: 12, objectFit: "cover" }} />}
        <div style={{ flex: 1, minWidth: 240 }}>
          <div className="site-eyebrow" style={brand ? { color: brand } : undefined}>{t("site.trace_verified_batch")}</div>
          <h1 className="site-h1" style={{ marginTop: 8 }}>{data.crop_name}</h1>
          <div className="ws-row" style={{ marginTop: 12 }}>
            <code style={{ fontSize: 16 }}>{data.batch_code}</code>
            <Badge>{t("ws.f.grade")} {data.grade}</Badge>
            {data.organization_verified && <Badge tone="ok"><ShieldCheck size={12} /> {t("site.org_verified")}</Badge>}
          </div>
          <p className="site-lead" style={{ fontSize: 16 }}>{t("site.trace_by", { org: data.organization, type: t(`ws.orgtype.${data.org_type}`) })}</p>
        </div>
        {qr && <img src={qr} alt="" width={120} height={120} className="ws-qr" />}
      </div>
      <div className="ws-grid k4" style={{ marginTop: 32 }}>
        <Kpi label={t("site.trace_volume")} value={`${num(data.total_kg)} kg`} />
        <Kpi label={t("site.trace_farmers")} value={num(data.farmer_count)} sub={(data.source_districts || []).join(", ")} />
        <Kpi label={t("site.trace_collected")} value={date(data.first_collected_at)} sub={data.last_collected_at && data.last_collected_at !== data.first_collected_at ? t("site.trace_to", { d: date(data.last_collected_at) }) : ""} />
        <Kpi label={t("site.trace_centre")} value={data.centre || "—"} sub={data.district} />
      </div>
      <div className="ws-grid c2" style={{ marginTop: 32, alignItems: "start" }}>
        <Card title={t("ws.tr.timeline")}>
          {data.events.length ? (
            <ul className="ws-timeline">
              {data.events.map((e, i) => <li key={i}><div className="t">{t(`ws.event.${e.kind}`)}</div><div>{e.summary}</div><div className="s">{dateTime(e.created_at)}</div></li>)}
            </ul>
          ) : <p className="ws-muted" style={{ margin: 0 }}>{t("site.trace_no_events")}</p>}
        </Card>
        <div className="ws-stack">
          <Card title={t("ws.nav.inspections")}>
            {data.inspections.length ? data.inspections.map((i, k) => (
              <div key={k} className="ws-row" style={{ padding: "8px 0", borderTop: k ? "1px solid var(--g-100)" : 0 }}>
                <ClipboardCheck size={16} color="var(--g-500)" /><StatusBadge status={i.result} />
                <span>{t("ws.f.grade")} {i.grade}{i.moisture_pct ? ` · ${i.moisture_pct}% ${t("ws.tr.moisture")}` : ""}{i.foreign_matter_pct ? ` · ${i.foreign_matter_pct}% ${t("site.foreign")}` : ""}</span>
                <span className="ws-spacer" /><span className="ws-small ws-muted">{date(i.inspected_at)}</span>
              </div>
            )) : <p className="ws-muted" style={{ margin: 0 }}>{t("ws.tr.no_inspections")}</p>}
          </Card>
          <Card title={t("ws.nav.shipments")}>
            {data.shipments.length ? data.shipments.map((s, k) => (
              <div key={k} className="ws-row" style={{ padding: "8px 0", borderTop: k ? "1px solid var(--g-100)" : 0 }}>
                <Truck size={16} color="var(--g-500)" /><span>{s.origin} → {s.destination}</span>
                <span className="ws-spacer" /><StatusBadge status={s.status} label={t(`logistics.status_${s.status}`)} />
              </div>
            )) : <p className="ws-muted" style={{ margin: 0 }}>{t("site.trace_no_shipments")}</p>}
          </Card>
        </div>
      </div>
      <p className="ws-small ws-muted" style={{ marginTop: 32 }}>{t("site.trace_privacy")}</p>
    </section>
  );
}

/* ── national dashboard (platform staff) ──────────────── */
export function National() {
  const { t } = useI18n();
  const { user } = useAuth();
  const [from, setFrom] = useState(new Date(Date.now() - 365 * 864e5 + 864e5).toISOString().slice(0, 10));
  const [to, setTo] = useState(today());
  const { data, loading, error, reload } = useFetch(user ? `/org/national/summary/?from=${from}&to=${to}` : null);
  if (!user) return <section className="site-sec"><Empty title={t("site.nat_signin")} text={t("site.nat_signin_d")} /></section>;
  const download = () => api.download(`/org/national/summary/?from=${from}&to=${to}&format=csv`, `national-summary-${from}-${to}.csv`).catch((e) => toast.error(e.message));
  return (
    <section className="site-sec">
      <div className="site-eyebrow">{t("site.sol.government.name")}</div>
      <h1 className="site-h1" style={{ marginTop: 8 }}>{t("site.nat_title")}</h1>
      <p className="site-lead">{t("site.nat_lead")}</p>
      <div className="ws-row" style={{ gap: 16, alignItems: "flex-end", margin: "24px 0" }}>
        <label className="ws-field"><span>{t("ws.rp.from")}</span><input className="ws-input" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="ws-field"><span>{t("ws.rp.to")}</span><input className="ws-input" type="date" value={to} max={today()} onChange={(e) => setTo(e.target.value)} /></label>
        <Button onClick={download} disabled={!data}>{t("ws.rp.download")}</Button>
      </div>
      {loading ? <Skeleton rows={8} /> : error ? <ErrorNote error={error.status === 403 ? { message: t("site.nat_forbidden") } : error} onRetry={reload} /> : data && (
        <div className="ws-stack" style={{ gap: 24 }}>
          <div className="ws-grid k4">
            <Kpi label={t("site.nat_farmers")} value={num(data.totals.farmers)} sub={t("site.nat_women", { n: num(data.totals.female_farmers) })} />
            <Kpi label={t("site.nat_kg")} value={`${num(data.totals.kg_purchased)} kg`} sub={ugx(data.totals.purchases_ugx)} />
            <Kpi label={t("site.nat_paid")} value={ugx(data.totals.paid_to_farmers_ugx)} />
            <Kpi label={t("site.nat_trained")} value={num(data.totals.farmers_trained)} />
            <Kpi label={t("site.nat_orgs")} value={num(data.totals.organizations)} sub={t("site.nat_verified", { n: num(data.verified_organizations) })} />
            <Kpi label={t("site.nat_batches")} value={num(data.batches_created)} />
            <Kpi label={t("site.nat_credit")} value={ugx(data.inputs_on_credit_ugx)} />
            <Kpi label={t("site.nat_finance")} value={ugx(data.financing.approved_ugx)} sub={t("site.nat_finance_sub", { n: data.financing.applications, v: ugx(data.financing.requested_ugx) })} />
          </div>
          <Card title={t("site.nat_by_district")} pad={false}>
            <Table rowKey="district" rows={data.districts} columns={[
              { key: "district", label: t("ws.f.district") },
              { key: "organizations", label: t("site.nat_orgs"), num: true },
              { key: "farmers", label: t("site.nat_farmers"), num: true, render: (d) => num(d.farmers) },
              { key: "female_farmers", label: t("site.nat_women_col"), num: true, render: (d) => num(d.female_farmers) },
              { key: "consented_farmers", label: t("site.nat_consent"), num: true, render: (d) => num(d.consented_farmers) },
              { key: "kg_purchased", label: t("site.nat_kg"), num: true, render: (d) => num(d.kg_purchased) },
              { key: "paid_to_farmers_ugx", label: t("site.nat_paid"), num: true, render: (d) => ugx(d.paid_to_farmers_ugx) },
              { key: "farmers_trained", label: t("site.nat_trained"), num: true, render: (d) => num(d.farmers_trained) },
            ]} empty={<Empty title={t("site.nat_empty")} />} />
          </Card>
          <p className="ws-small ws-muted" style={{ margin: 0 }}>{t("site.nat_note")}</p>
        </div>
      )}
    </section>
  );
}

