import React, { useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Check as CheckIcon, FileUp, ShieldCheck, UserPlus, Wallet as WalletIcon, History, Landmark, Trash2, Upload } from "../../icons";
import { toast } from "sonner";
import { api } from "../../api/client";
import { PlanLimits } from "../../components/PlanLimits";
import { useI18n } from "../../context/I18nContext";
import { useOrg, OrgLogo } from "../Shell";
import { ADMIN, FINANCE } from "../nav";
import ResourcePage, { AutoForm, FormModal } from "../ResourcePage";
import {
  asList, Badge, Button, Card, Check, Confirm, Empty, ErrorNote, Field, Input, Kpi, Modal, PageHeader, Pager, Select, Skeleton,
  StatusBadge, Table, Tabs, date, dateTime, num, ugx, useFetch, useForm,
} from "../ui";

const CATEGORIES = ["Fruits", "Vegetables", "Cereals", "Legumes", "Tubers"];
const ORG_TYPES = ["cooperative", "exporter", "processor", "ngo", "input_supplier", "bulk_buyer", "transporter", "financier", "service_provider", "government"];
const ROLES = ["owner", "manager", "clerk", "field_officer", "accountant", "viewer"];

export default function Settings() {
  const { t } = useI18n();
  const { section } = useParams();
  const { can, to } = useOrg();
  const navigate = useNavigate();
  const tabs = [
    ["general", t("ws.st.general")], ["team", t("ws.st.team")], ["kyc", t("ws.st.kyc")],
    ...(can(FINANCE) ? [["settlement", t("ws.st.settlement")], ["wallet", t("ws.st.wallet")]] : []),
    ["billing", t("ws.st.billing")], ...(can(ADMIN) ? [["audit", t("ws.st.audit")]] : []),
  ];
  const Page = { general: General, team: Team, kyc: Kyc, settlement: Settlement, wallet: Wallet, billing: Billing, audit: Audit }[section] || General;
  return (
    <>
      <PageHeader title={t("ws.nav.settings")} description={t("ws.st.sub")} />
      <Tabs value={section} onChange={(v) => navigate(to(`settings/${v}`))} options={tabs} />
      <Page />
    </>
  );
}

function CategoryPicker({ label, hint, value, onChange }) {
  const { t } = useI18n();
  return (
    <div className="full ws-field">
      <span>{label}</span>
      <div className="ws-row">
        {CATEGORIES.map((c) => (
          <Check key={c} label={t(`cat.${c}`)} checked={value.includes(c)}
            onChange={() => onChange(value.includes(c) ? value.filter((x) => x !== c) : [...value, c])} />
        ))}
      </div>
      <small>{hint}</small>
    </div>
  );
}

function General() {
  const { t } = useI18n();
  const { org, base, can, has, reloadOrg } = useOrg();
  const fileRef = useRef(null);
  const editable = can(ADMIN);
  const form = useForm({
    name: org.name, org_type: org.org_type, district: org.district || "", tin_or_reg_no: org.tin_or_reg_no || "", phone: org.phone || "",
    email: org.email || "", website: org.website || "", address: org.address || "", description: org.description || "",
    brand_color: org.brand_color || "", buys_categories: org.buys_categories || [], sells_categories: org.sells_categories || [],
  });
  const save = async () => {
    try {
      await form.submit(async (v) => {
        const body = { ...v };
        if (!has("trace_branding")) delete body.brand_color;
        await api.patch(`${base}/`, body);
      });
      toast.success(t("ws.saved"));
      reloadOrg();
    } catch (e) { toast.error(e.message); }
  };
  const uploadLogo = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("logo", file);
    try { await api.upload(`${base}/`, fd, "PATCH"); toast.success(t("ws.photo_saved")); reloadOrg(); } catch (err) { toast.error(err.message); }
  };
  const fields = [
    { name: "name", label: t("ws.st.org_name"), required: true },
    { name: "org_type", label: t("ws.st.org_type"), type: "select", options: ORG_TYPES.map((o) => [o, t(`ws.orgtype.${o}`)]) },
    { name: "district", label: t("ws.f.district") },
    { name: "tin_or_reg_no", label: t("ws.st.tin") },
    { name: "phone", label: t("ws.f.phone"), type: "tel" },
    { name: "email", label: t("ws.f.email"), type: "email" },
    { name: "website", label: t("ws.st.website"), type: "url" },
    { name: "address", label: t("ws.st.address") },
    { name: "description", label: t("ws.st.about"), type: "textarea", hint: t("ws.st.about_hint") },
    ...(has("trace_branding") ? [{ name: "brand_color", label: t("ws.st.brand_color"), hint: t("ws.st.brand_color_hint") }] : []),
  ];
  return (
    <div className="ws-stack" style={{ gap: 24, maxWidth: 820 }}>
      <Card title={t("ws.st.logo")}>
        <div className="ws-row" style={{ gap: 16 }}>
          <div style={{ transform: "scale(1.5)", transformOrigin: "left center", marginRight: 16 }}><OrgLogo org={org} /></div>
          <div className="ws-stack" style={{ gap: 4 }}>
            <div className="ws-row">{org.is_verified ? <Badge tone="ok"><ShieldCheck size={12} /> {t("ws.verified")}</Badge> : <Badge tone="warn">{t("ws.st.not_verified")}</Badge>}</div>
            {editable && <div><input ref={fileRef} type="file" accept="image/png,image/jpeg" hidden onChange={uploadLogo} /><Button size="sm" icon={Upload} onClick={() => fileRef.current?.click()}>{t("ws.st.upload_logo")}</Button></div>}
          </div>
        </div>
      </Card>
      <Card title={t("ws.st.profile")}>
        <fieldset disabled={!editable} style={{ border: 0, padding: 0, margin: 0 }}>
          <AutoForm fields={fields} form={form} />
          <div className="ws-form" style={{ marginTop: 16 }}>
            <CategoryPicker label={t("ws.st.sells")} hint={t("ws.st.sells_hint")} value={form.values.sells_categories} onChange={form.set("sells_categories")} />
            <CategoryPicker label={t("ws.st.buys")} hint={t("ws.st.buys_hint")} value={form.values.buys_categories} onChange={form.set("buys_categories")} />
          </div>
        </fieldset>
        {editable && <div style={{ marginTop: 24 }}><Button variant="primary" loading={form.busy} onClick={save}>{t("ws.save")}</Button></div>}
      </Card>
    </div>
  );
}

function Team() {
  const { t } = useI18n();
  const { org, base, can, role } = useOrg();
  const list = useFetch(`${base}/members/`);
  const [inviting, setInviting] = useState(false);
  const [removing, setRemoving] = useState(null);
  const rows = asList(list.data);
  const assignable = role === "owner" ? ROLES : ROLES.filter((r) => r !== "owner");
  const changeRole = async (m, newRole) => {
    try { await api.patch(`${base}/members/${m.id}/`, { role: newRole }); toast.success(t("ws.updated")); list.reload(); } catch (e) { toast.error(e.message); list.reload(); }
  };
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <Card pad={false} title={t("ws.st.members", { n: rows.length, max: org.max_members })} action={can(ADMIN) && <Button size="sm" variant="primary" icon={UserPlus} onClick={() => setInviting(true)} style={{ marginLeft: "auto" }}>{t("ws.st.add_member")}</Button>}>
        <Table rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
          columns={[
            { key: "user_name", label: t("ws.f.name"), render: (m) => (<>{m.user_name}<span className="sub">{m.user_email || m.user_phone}</span></>) },
            { key: "role", label: t("org.role"), render: (m) => (can(ADMIN) && (role === "owner" || m.role !== "owner")
              ? <div style={{ width: 180 }}><Select value={m.role} options={assignable.map((r) => [r, t(`org.role_${r}`)])} onChange={(e) => changeRole(m, e.target.value)} aria-label={t("org.role")} /></div>
              : t(`org.role_${m.role}`)) },
            { key: "joined_at", label: t("ws.st.joined"), render: (m) => date(m.joined_at) },
            { key: "_actions", label: "", render: (m) => can(ADMIN) && (role === "owner" || m.role !== "owner") && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setRemoving(m)} aria-label={t("ws.st.remove")} title={t("ws.st.remove")} /> },
          ]}
          empty={<Empty icon={UserPlus} title={t("ws.st.no_members")} />} />
      </Card>
      <Card title={t("ws.st.roles_title")}>
        <dl className="ws-dl">
          {ROLES.map((r) => (<React.Fragment key={r}><dt>{t(`org.role_${r}`)}</dt><dd>{t(`ws.st.role_d_${r}`)}</dd></React.Fragment>))}
        </dl>
      </Card>
      {inviting && <FormModal title={t("ws.st.add_member")} onClose={() => setInviting(false)} submitLabel={t("ws.st.add")}
        initial={{ identifier: "", role: "clerk" }}
        intro={<p className="ws-muted" style={{ margin: 0 }}>{t("ws.st.invite_help")}</p>}
        fields={[
          { name: "identifier", label: t("ws.st.identifier"), required: true, full: true },
          { name: "role", label: t("org.role"), type: "select", options: assignable.map((r) => [r, t(`org.role_${r}`)]), full: true },
        ]}
        onSubmit={async (v) => { await api.post(`${base}/members/`, v); toast.success(t("ws.st.added")); list.reload(); }} />}
      {removing && <Confirm title={t("ws.st.remove")} text={t("ws.st.remove_confirm", { name: removing.user_name })} confirmLabel={t("ws.st.remove")} danger
        onConfirm={async () => { await api.delete(`${base}/members/${removing.id}/`); toast.success(t("ws.updated")); list.reload(); }} onClose={() => setRemoving(null)} />}
    </div>
  );
}

const DOC_TYPES = ["incorporation", "tin", "trading_licence", "export_licence", "unbs", "organic", "director_id", "contract", "other"];

function Kyc() {
  const { t } = useI18n();
  const { base, can } = useOrg();
  const list = useFetch(`${base}/documents/`);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const form = useForm({ doc_type: "incorporation", title: "", expires_at: "", file: null });
  const upload = async () => {
    try {
      await form.submit(async (v) => {
        const fd = new FormData();
        fd.append("doc_type", v.doc_type);
        fd.append("title", v.title || t(`ws.doc.${v.doc_type}`));
        if (v.expires_at) fd.append("expires_at", v.expires_at);
        if (v.file) fd.append("file", v.file);
        await api.upload(`${base}/documents/`, fd);
      });
      toast.success(t("ws.st.uploaded"));
      setUploading(false);
      form.setValues({ doc_type: "incorporation", title: "", expires_at: "", file: null });
      list.reload();
    } catch (e) { toast.error(e.message); }
  };
  return (
    <>
      <div className="ws-alert" style={{ marginBottom: 16 }}><ShieldCheck size={16} style={{ marginTop: 2 }} /><span>{t("ws.st.kyc_help")}</span></div>
      <Card pad={false} title={t("ws.st.documents")} action={can(ADMIN) && <Button size="sm" variant="primary" icon={FileUp} onClick={() => setUploading(true)} style={{ marginLeft: "auto" }}>{t("ws.st.upload")}</Button>}>
        <Table rows={asList(list.data)} loading={list.loading} error={list.error} onRetry={list.reload}
          columns={[
            { key: "title", label: t("ws.st.document"), render: (d) => (<><a href={d.file} target="_blank" rel="noreferrer" className="ws-link-btn">{d.title}</a><span className="sub">{t(`ws.doc.${d.doc_type}`)}{d.is_kyc ? ` · KYC` : ""}</span></>) },
            { key: "status", label: t("ws.status"), render: (d) => (<><StatusBadge status={d.status} />{d.review_note && <span className="sub">{d.review_note}</span>}</>) },
            { key: "expires_at", label: t("ws.st.expires"), render: (d) => date(d.expires_at) },
            { key: "created_at", label: t("ws.st.uploaded_on"), render: (d) => (<>{date(d.created_at)}<span className="sub">{d.uploaded_by_name}</span></>) },
            { key: "_actions", label: "", render: (d) => can(ADMIN) && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setDeleting(d)} aria-label={t("ws.delete")} /> },
          ]}
          empty={<Empty icon={FileUp} title={t("ws.st.no_docs")} text={t("ws.st.no_docs_text")} action={can(ADMIN) && <Button size="sm" variant="primary" onClick={() => setUploading(true)}>{t("ws.st.upload")}</Button>} />} />
      </Card>
      {uploading && (
        <FormModalUpload form={form} onClose={() => setUploading(false)} onSave={upload} />
      )}
      {deleting && <Confirm title={t("ws.delete")} text={t("ws.delete_confirm")} confirmLabel={t("ws.delete")} danger
        onConfirm={async () => { await api.delete(`${base}/documents/${deleting.id}/`); list.reload(); }} onClose={() => setDeleting(null)} />}
    </>
  );
}

function FormModalUpload({ form, onClose, onSave }) {
  const { t } = useI18n();
  const { values, set, errors, busy } = form;
  return (
    <Modal title={t("ws.st.upload")} onClose={onClose} footer={<><Button onClick={onClose}>{t("ws.cancel")}</Button><Button variant="primary" loading={busy} onClick={onSave}>{t("ws.st.upload")}</Button></>}>
      <div className="ws-form">
        <Field label={t("ws.st.doc_type")} error={errors.doc_type} full><Select value={values.doc_type} onChange={set("doc_type")} options={DOC_TYPES.map((d) => [d, t(`ws.doc.${d}`)])} /></Field>
        <Field label={t("ws.st.doc_title")} error={errors.title} hint={t("ws.st.doc_title_hint")}><Input value={values.title} onChange={set("title")} /></Field>
        <Field label={t("ws.st.expires")} error={errors.expires_at}><Input type="date" value={values.expires_at} onChange={set("expires_at")} /></Field>
        <Field label={t("ws.st.file")} error={errors.file} hint={t("ws.st.file_hint")} full><input type="file" accept="application/pdf,image/jpeg,image/png" onChange={(e) => set("file")(e.target.files?.[0] || null)} /></Field>
      </div>
    </Modal>
  );
}

function Settlement() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="settlement-accounts" title={t("ws.st.settlement")} description={t("ws.st.settlement_sub")} writeRoles={FINANCE} deletable searchable={false}
      createLabel={t("ws.st.add_account")} emptyIcon={Landmark} emptyTitle={t("ws.st.no_accounts")} emptyText={t("ws.st.no_accounts_text")}
      defaults={{ kind: "mobile_money", is_default: false }}
      fields={[
        { name: "kind", label: t("ws.st.acct_kind"), type: "select", options: [["mobile_money", t("collection.method_mobile_money")], ["bank", t("collection.method_bank")]], required: true },
        { name: "provider", label: t("ws.st.provider"), required: true, hint: t("ws.st.provider_hint") },
        { name: "account_name", label: t("ws.st.acct_name"), required: true },
        { name: "account_number", label: t("ws.st.acct_number"), required: true },
        { name: "branch", label: t("ws.st.branch") },
        { name: "is_default", label: t("ws.st.default"), type: "check", full: true },
      ]}
      columns={[
        { key: "provider", label: t("ws.st.provider"), render: (a) => (<>{a.provider}<span className="sub">{t(`collection.method_${a.kind}`)}</span></>) },
        { key: "account_name", label: t("ws.st.acct_name"), render: (a) => (<>{a.account_name}<span className="sub">{a.account_number}{a.branch ? ` · ${a.branch}` : ""}</span></>) },
        { key: "is_default", label: "", render: (a) => a.is_default && <Badge tone="brand">{t("ws.st.default")}</Badge> },
      ]} />
  );
}

function Wallet() {
  const { t } = useI18n();
  const { base, to } = useOrg();
  const { data, loading, error, reload } = useFetch(`${base}/wallet/`);
  if (loading && !data) return <Skeleton />;
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <div className="ws-grid k4">
        <Kpi label={t("ws.st.w_pending")} value={ugx(data.pending_ugx)} tone="wait" />
        <Kpi label={t("ws.st.w_paid")} value={ugx(data.paid_out_ugx)} />
        <Kpi label={t("ws.st.w_failed")} value={ugx(data.failed_ugx)} tone={Number(data.failed_ugx) > 0 ? "loss" : undefined} />
      </div>
      {!data.settlement_account && <div className="ws-alert warn"><span>{t("ws.st.w_no_account")}</span><a className="ws-btn secondary sm" href={to("settings/settlement")}>{t("ws.st.add_account")}</a></div>}
      <Card pad={false} title={t("ws.st.w_recent")}>
        <Table rows={data.recent} columns={[
          { key: "created_at", label: t("ws.date"), render: (p) => date(p.created_at) },
          { key: "order", label: t("ws.nav.orders"), render: (p) => (<>{p.order}<span className="sub">{p.item}</span></>) },
          { key: "gross", label: t("ws.st.w_gross"), num: true, render: (p) => ugx(p.gross) },
          { key: "commission", label: t("ws.st.w_commission"), num: true, render: (p) => ugx(p.commission) },
          { key: "net", label: t("ws.st.w_net"), num: true, render: (p) => <b>{ugx(p.net)}</b> },
          { key: "status", label: t("ws.status"), render: (p) => <StatusBadge status={p.status} /> },
        ]} empty={<Empty icon={WalletIcon} title={t("ws.st.w_none")} text={t("ws.st.w_none_text")} />} />
      </Card>
    </div>
  );
}

const FEATURE_ORDER = ["supply_chain", "traceability", "financing", "projects_join", "analytics", "exports", "marketplace_selling", "projects_create", "featured_products", "voice_records", "market_insights", "trace_branding"];

function Billing() {
  const { t } = useI18n();
  const { org, base, role, reloadOrg } = useOrg();
  const plans = useFetch("/public/plans/");
  const usage = useFetch(`${base}/usage/`, [org.plan]);
  const [period, setPeriod] = useState("monthly");
  const [confirming, setConfirming] = useState(null);
  if (plans.loading && !plans.data) return <Skeleton />;
  if (plans.error) return <ErrorNote error={plans.error} onRetry={plans.reload} />;
  const order = plans.data.map((p) => p.plan);
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <div className="ws-row">
        <span>{t("ws.st.current_plan")} <b>{t(`org.plan_${org.plan}`)}</b></span>
        {org.plan_status === "pending_payment" && <Badge tone="warn">{t("ws.st.requested", { plan: t(`org.plan_${org.requested_plan}`) })}</Badge>}
        <span className="ws-spacer" />
        <div className="ws-seg">{[["monthly", t("ws.st.monthly")], ["yearly", t("ws.st.yearly")]].map(([v, l]) => <button key={v} className={period === v ? "on" : ""} onClick={() => setPeriod(v)}>{l}</button>)}</div>
      </div>
      {usage.data && (
        <Card title={t("limit.usage")}>
          <div className="ws-usage">
            {Object.entries(usage.data.usage).filter(([, u]) => u.limit > 0).map(([metric, u]) => (
              <div key={metric} className={`plan-meter ${u.used >= u.limit ? "full" : ""}`}>
                <span>{t(`limit.${metric}`)} <b>{t("limit.of", { used: num(u.used), limit: num(u.limit) })}</b></span>
                <progress value={Math.min(u.used, u.limit)} max={u.limit} aria-label={t(`limit.${metric}`)} />
              </div>
            ))}
          </div>
        </Card>
      )}
      <div className="ws-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
        {plans.data.map((p) => {
          const price = period === "monthly" ? p.monthly_ugx : p.yearly_ugx;
            const free = p.plan === "starter"; // Starter is free
          const current = p.plan === org.plan;
          const up = order.indexOf(p.plan) > order.indexOf(org.plan);
          return (
            <div key={p.plan} className={`price-card ${current ? "hl" : ""}`}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 16 }}>{t(`org.plan_${p.plan}`)}</div>
                <div className="ws-small ws-muted">{t(`ws.plan_d.${p.plan}`)}</div>
              </div>
              <div className="amt">{free ? t("site.free") : price ? ugx(price) : t("ws.st.contact_us")}{price && !free ? <span className="ws-small ws-muted" style={{ fontWeight: 500 }}> / {t(period === "monthly" ? "ws.st.mo" : "ws.st.yr")}</span> : null}</div>
              <PlanLimits limits={p.limits} />
              <ul>{FEATURE_ORDER.filter((f) => p.features.includes(f)).map((f) => <li key={f}><CheckIcon size={16} /> {t(`ws.feature.${f}`)}</li>)}</ul>
              <div style={{ marginTop: "auto" }}>
                {current ? <Button disabled style={{ width: "100%" }}>{t("ws.st.your_plan")}</Button>
                  : role !== "owner" ? <span className="ws-small ws-muted">{t("ws.st.owner_only")}</span>
                  : <Button variant={up ? "primary" : "secondary"} style={{ width: "100%" }} onClick={() => setConfirming(p)}>{up ? t("ws.st.upgrade") : t("ws.st.switch")}</Button>}
              </div>
            </div>
          );
        })}
      </div>
      <p className="ws-small ws-muted" style={{ margin: 0 }}>{t("ws.st.billing_note")}</p>
      {confirming && <Confirm title={t("ws.st.change_to", { plan: t(`org.plan_${confirming.plan}`) })}
        text={order.indexOf(confirming.plan) > order.indexOf(org.plan) ? t("ws.st.upgrade_text") : t("ws.st.downgrade_text")}
        confirmLabel={t("ws.confirm")} onClose={() => setConfirming(null)}
        onConfirm={async () => {
          const res = await api.post(`${base}/subscribe/`, { plan: confirming.plan });
          toast.success(res?.plan_status === "pending_payment" ? t("org.upgrade_requested") : t("ws.updated"));
          reloadOrg();
        }} />}
    </div>
  );
}

function Audit() {
  const { t } = useI18n();
  const { base } = useOrg();
  const [page, setPage] = useState(1);
  const list = useFetch(`${base}/audit/?page=${page}`);
  return (
    <Card pad={false}>
      <Table rows={asList(list.data)} loading={list.loading} error={list.error} onRetry={list.reload}
        columns={[
          { key: "created_at", label: t("ws.date"), render: (a) => dateTime(a.created_at) },
          { key: "actor_name", label: t("ws.by"), render: (a) => a.actor_name || t("ws.st.system") },
          { key: "action", label: t("ws.st.action"), render: (a) => <code style={{ fontSize: 12 }}>{a.action}</code> },
          { key: "summary", label: t("ws.st.details") },
        ]}
        empty={<Empty icon={History} title={t("ws.st.no_audit")} />} />
      <Pager data={list.data} page={page} setPage={setPage} />
    </Card>
  );
}
