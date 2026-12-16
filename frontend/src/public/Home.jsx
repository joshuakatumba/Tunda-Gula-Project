import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, QrCode, Scale, Wallet, Store, ShieldCheck, BarChart3 } from "lucide-react";
import { toast } from "sonner";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { useSite, SOLUTIONS } from "./SiteLayout";
import { AutoForm } from "../workspace/ResourcePage";
import { Button, clean, num, useFetch, useForm } from "../workspace/ui";

const ORG_TYPES = ["cooperative", "exporter", "processor", "ngo", "input_supplier", "bulk_buyer", "financier", "government"];

export default function Home() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { requireAuth } = useSite();
  const stats = useFetch("/public/stats/");
  const [code, setCode] = useState("");
  const s = stats.data;

  return (
    <>
      <section className="site-hero">
        <div className="site-sec">
          <div className="site-eyebrow">{t("site.hero_eyebrow")}</div>
          <h1 className="site-h1" style={{ marginTop: 12 }}>{t("site.hero_title")}</h1>
          <p className="site-lead">{t("site.hero_lead")}</p>
          <div className="ws-row">
            <Button variant="primary" className="site-btn-lg" onClick={() => requireAuth(() => navigate("/app"), "join")}>{t("site.cta_workspace")} <ArrowRight size={18} /></Button>
            <Link to="/market" className="ws-btn secondary site-btn-lg">{t("site.cta_market")}</Link>
          </div>
          <p className="ws-small ws-muted" style={{ marginTop: 16 }}>{t("site.hero_note")}</p>
        </div>
      </section>

      {s && (s.farmers > 0 || s.organizations > 0) && (
        <section className="site-sec tight">
          <div className="ws-grid k4">
            <div className="site-stat"><div className="v">{num(s.organizations)}</div><div className="l">{t("site.stat_orgs")}</div></div>
            <div className="site-stat"><div className="v">{num(s.farmers)}</div><div className="l">{t("site.stat_farmers", { women: num(s.women_farmers) })}</div></div>
            <div className="site-stat"><div className="v">{num(s.tonnes_collected)} t</div><div className="l">{t("site.stat_tonnes")}</div></div>
            <div className="site-stat"><div className="v">{num(s.districts)}</div><div className="l">{t("site.stat_districts")}</div></div>
          </div>
        </section>
      )}

      <section className="site-sec">
        <div className="site-eyebrow">{t("site.solutions")}</div>
        <h2 className="site-h2" style={{ marginTop: 8 }}>{t("site.sol_title")}</h2>
        <div className="ws-grid c3" style={{ marginTop: 32 }}>
          {SOLUTIONS.map((sol) => (
            <Link key={sol.slug} to={`/solutions/${sol.slug}`} className="site-feature">
              <div className="ic"><sol.icon size={20} /></div>
              <h3>{t(`site.sol.${sol.slug}.name`)}</h3>
              <p>{t(`site.sol.${sol.slug}.short`)}</p>
              <span className="ws-link-btn" style={{ marginTop: "auto" }}>{t("site.learn_more")} →</span>
            </Link>
          ))}
        </div>
      </section>

      <section className="site-sec" style={{ background: "var(--g-50)", maxWidth: "none" }}>
        <div style={{ maxWidth: 1152, margin: "0 auto" }}>
          <div className="site-eyebrow">{t("site.how")}</div>
          <h2 className="site-h2" style={{ marginTop: 8 }}>{t("site.how_title")}</h2>
          <div className="ws-grid c3" style={{ marginTop: 32 }}>
            {[[Scale, "1"], [Wallet, "2"], [QrCode, "3"], [Store, "4"], [ShieldCheck, "5"], [BarChart3, "6"]].map(([Icon, n]) => (
              <div key={n} className="site-feature">
                <div className="ic"><Icon size={20} /></div>
                <h3>{t(`site.how_${n}`)}</h3>
                <p>{t(`site.how_${n}_d`)}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="site-sec">
        <div className="ws-grid c2" style={{ alignItems: "center", gap: 48 }}>
          <div>
            <div className="site-eyebrow">{t("site.trace")}</div>
            <h2 className="site-h2" style={{ marginTop: 8 }}>{t("site.trace_title")}</h2>
            <p className="site-lead">{t("site.trace_lead")}</p>
          </div>
          <form className="ws-card" style={{ padding: 24 }} onSubmit={(e) => { e.preventDefault(); if (code.trim()) navigate(`/trace/${encodeURIComponent(code.trim())}`); }}>
            <label className="ws-field">
              <span>{t("site.trace_code")}</span>
              <input className="ws-input" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="TG-XXXX-XXXX" style={{ fontFamily: "ui-monospace, monospace" }} />
              <small>{t("site.trace_code_hint")}</small>
            </label>
            <Button variant="primary" style={{ marginTop: 16 }} onClick={() => code.trim() && navigate(`/trace/${encodeURIComponent(code.trim())}`)}>{t("site.trace_btn")}</Button>
          </form>
        </div>
      </section>

      <section className="site-band">
        <div className="site-sec" id="demo">
          <div className="ws-grid c2" style={{ gap: 48, alignItems: "start" }}>
            <div>
              <h2 className="site-h2">{t("site.demo_title")}</h2>
              <p className="site-lead" style={{ color: "rgba(255,255,255,.85)" }}>{t("site.demo_lead")}</p>
              <div className="ws-row" style={{ marginTop: 24 }}>
                <Link to="/pricing" className="ws-btn accent">{t("site.see_pricing")}</Link>
              </div>
            </div>
            <DemoForm />
          </div>
        </div>
      </section>
    </>
  );
}

function DemoForm() {
  const { t } = useI18n();
  const form = useForm({ name: "", organization_name: "", org_type: "cooperative", email: "", phone: "", message: "" });
  const [done, setDone] = useState(false);
  const submit = async () => {
    try {
      await form.submit((v) => api.post("/public/demo-request/", clean(v)));
      setDone(true);
    } catch (e) { toast.error(e.message); }
  };
  if (done) return <div className="ws-card" style={{ color: "var(--g-900)" }}><h3 className="ws-h2">{t("site.demo_thanks")}</h3><p className="ws-muted" style={{ margin: 0 }}>{t("site.demo_thanks_d")}</p></div>;
  return (
    <div className="ws-card" style={{ color: "var(--g-900)", padding: 24 }}>
      <AutoForm form={form} fields={[
        { name: "name", label: t("site.f_name"), required: true },
        { name: "organization_name", label: t("site.f_org"), required: true },
        { name: "org_type", label: t("ws.st.org_type"), type: "select", options: ORG_TYPES.map((o) => [o, t(`ws.orgtype.${o}`)]) },
        { name: "phone", label: t("ws.f.phone"), type: "tel" },
        { name: "email", label: t("ws.f.email"), type: "email", required: true, full: true },
        { name: "message", label: t("site.f_message"), type: "textarea" },
      ]} />
      <Button variant="primary" loading={form.busy} style={{ marginTop: 16 }} onClick={submit}>{t("site.book_demo")}</Button>
    </div>
  );
}
