import React, { useState } from "react";
import { useParams } from "react-router-dom";
import { Landmark, Banknote, Inbox, Package } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { FINANCE } from "../nav";
import ResourcePage, { FormModal } from "../ResourcePage";
import {
  asList, Badge, Button, Card, clean, Empty, ErrorNote, PageHeader, Pager, Seg, Skeleton, StatusBadge, Table, date,
  num, ugx, useFetch,
} from "../ui";

const KINDS = ["input_loan", "trade_finance", "invoice_discounting", "working_capital", "asset_finance"];

export default function Finance() {
  const { section } = useParams();
  if (section === "financiers") return <Financiers />;
  if (section === "products") return <FinProducts />;
  if (section === "received") return <Received />;
  return <Applications />;
}

function applicationFields(t, product) {
  return [
    ...(product ? [] : [
      { name: "product", label: t("ws.fin.product"), type: "ref", ref: "/org/financiers/", refLabel: (p) => `${p.financier_name} · ${p.name}`, full: true },
      { name: "partner_financier", label: t("ws.fin.partner"), hint: t("ws.fin.partner_hint"), full: true },
    ]),
    { name: "requested_amount", label: t("ws.fin.amount"), type: "number", required: true },
    { name: "tenor_months", label: t("ws.fin.tenor"), type: "number" },
    { name: "order_or_contract_ref", label: t("ws.fin.contract_ref"), hint: t("ws.fin.contract_ref_hint"), full: true },
    { name: "purpose", label: t("ws.fin.purpose"), type: "textarea", required: true },
  ];
}

function Applications() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="financing" title={t("ws.nav.applications")} description={t("ws.fin.apps_sub")} writeRoles={FINANCE} feature="financing"
      createLabel={t("ws.fin.apply")} emptyIcon={Landmark} emptyTitle={t("ws.fin.no_apps")} emptyText={t("ws.fin.no_apps_text")}
      editable={false} searchable={false} fields={applicationFields(t)}
      columns={[
        { key: "created_at", label: t("ws.date"), render: (a) => date(a.created_at) },
        { key: "product_name", label: t("ws.fin.product"), render: (a) => (<>{a.product_name || t("ws.fin.direct")}<span className="sub">{a.financier_name || a.partner_financier || "—"}</span></>) },
        { key: "requested_amount", label: t("ws.fin.amount"), num: true, render: (a) => ugx(a.requested_amount) },
        { key: "tenor_months", label: t("ws.fin.tenor"), num: true, render: (a) => (a.tenor_months ? t("ws.fin.months", { n: a.tenor_months }) : "—") },
        { key: "status", label: t("ws.status"), render: (a) => (<><StatusBadge status={a.status} />{a.decision_note && <span className="sub">{a.decision_note}</span>}</>) },
      ]} />
  );
}

function Financiers() {
  const { t } = useI18n();
  const { base, can, has } = useOrg();
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [applying, setApplying] = useState(null);
  const list = useFetch(`/org/financiers/?page=${page}${kind ? `&kind=${kind}` : ""}`);
  const rows = asList(list.data);
  const canApply = can(FINANCE) && has("financing");
  return (
    <>
      <PageHeader title={t("ws.nav.financiers")} description={t("ws.fin.dir_sub")} />
      <div style={{ marginBottom: 16 }}>
        <Seg value={kind} onChange={(v) => { setKind(v); setPage(1); }} options={[["", t("ws.all")], ...KINDS.map((k) => [k, t(`ws.fin.kind_${k}`)])]} />
      </div>
      {list.loading && !rows.length ? <Skeleton /> : list.error ? <ErrorNote error={list.error} onRetry={list.reload} /> : rows.length ? (
        <div className="ws-grid c3">
          {rows.map((p) => (
            <Card key={p.id}>
              <div className="ws-stack" style={{ gap: 8 }}>
                <div className="ws-label">{p.financier_name}</div>
                <div style={{ fontWeight: 600, fontSize: 16 }}>{p.name}</div>
                <div><Badge tone="info">{t(`ws.fin.kind_${p.kind}`)}</Badge></div>
                <dl className="ws-dl" style={{ gridTemplateColumns: "120px 1fr" }}>
                  <dt>{t("ws.fin.rate")}</dt><dd>{t("ws.fin.rate_v", { r: p.interest_rate_pct })}</dd>
                  <dt>{t("ws.fin.range")}</dt><dd className="ws-num">{ugx(p.min_amount)} – {ugx(p.max_amount)}</dd>
                  <dt>{t("ws.fin.tenor")}</dt><dd>{t("ws.fin.up_to_months", { n: p.max_tenor_months })}</dd>
                </dl>
                {p.description && <p className="ws-muted" style={{ margin: 0 }}>{p.description}</p>}
                {canApply && <div><Button variant="primary" size="sm" onClick={() => setApplying(p)}>{t("ws.fin.apply")}</Button></div>}
              </div>
            </Card>
          ))}
        </div>
      ) : <Card><Empty icon={Banknote} title={t("ws.fin.no_products")} text={t("ws.fin.no_products_text")} /></Card>}
      <Pager data={list.data} page={page} setPage={setPage} />
      {applying && <FormModal title={t("ws.fin.apply_to", { x: applying.name })} onClose={() => setApplying(null)} submitLabel={t("ws.fin.submit")}
        initial={{ requested_amount: "", tenor_months: applying.max_tenor_months, order_or_contract_ref: "", purpose: "" }}
        fields={applicationFields(t, applying)}
        onSubmit={async (v) => { await api.post(`${base}/financing/`, { ...clean(v), product: applying.id }); toast.success(t("ws.fin.submitted")); }} />}
    </>
  );
}

function FinProducts() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="financing-products" title={t("ws.nav.fin_products")} description={t("ws.fin.products_sub")} writeRoles={FINANCE}
      createLabel={t("ws.fin.new_product")} emptyIcon={Package} emptyTitle={t("ws.fin.no_own_products")} emptyText={t("ws.fin.no_own_products_text")}
      searchable={false} defaults={{ kind: "input_loan", is_active: true, max_tenor_months: 6 }}
      fields={[
        { name: "name", label: t("ws.f.name"), required: true, full: true },
        { name: "kind", label: t("ws.fin.kind"), type: "select", options: KINDS.map((k) => [k, t(`ws.fin.kind_${k}`)]), required: true },
        { name: "interest_rate_pct", label: t("ws.fin.rate_pct"), type: "number", step: "0.1", required: true },
        { name: "min_amount", label: t("ws.fin.min"), type: "number" },
        { name: "max_amount", label: t("ws.fin.max"), type: "number" },
        { name: "max_tenor_months", label: t("ws.fin.max_tenor"), type: "number" },
        { name: "is_active", label: t("ws.fin.accepting"), type: "check" },
        { name: "description", label: t("ws.f.description"), type: "textarea" },
      ]}
      columns={[
        { key: "name", label: t("ws.f.name"), render: (p) => (<>{p.name}<span className="sub">{t(`ws.fin.kind_${p.kind}`)}</span></>) },
        { key: "interest_rate_pct", label: t("ws.fin.rate"), num: true, render: (p) => `${p.interest_rate_pct}%` },
        { key: "range", label: t("ws.fin.range"), num: true, render: (p) => `${ugx(p.min_amount)} – ${ugx(p.max_amount)}` },
        { key: "is_active", label: t("ws.status"), render: (p) => (p.is_active ? <Badge tone="ok">{t("ws.fin.accepting")}</Badge> : <Badge>{t("ws.hidden")}</Badge>) },
      ]} />
  );
}

function Evidence({ snap }) {
  const { t } = useI18n();
  if (!snap || !Object.keys(snap).length) return <p className="ws-muted">{t("ws.fin.no_evidence")}</p>;
  return (
    <dl className="ws-dl">
      {Object.entries(snap).map(([k, v]) => (
        <React.Fragment key={k}>
          <dt>{t(`ws.fin.ev_${k}`) !== `ws.fin.ev_${k}` ? t(`ws.fin.ev_${k}`) : k.replaceAll("_", " ")}</dt>
          <dd className="ws-num">{typeof v === "number" ? num(v) : typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

function Received() {
  const { t } = useI18n();
  const { base } = useOrg();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [deciding, setDeciding] = useState(null);
  const list = useFetch(`${base}/financing-received/?page=${page}${status ? `&status=${status}` : ""}`);
  return (
    <>
      <PageHeader title={t("ws.nav.fin_received")} description={t("ws.fin.received_sub")} />
      <div style={{ marginBottom: 16 }}>
        <Seg value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={[["", t("ws.all")], ["submitted", t("ws.status.submitted")], ["under_review", t("ws.status.under_review")], ["approved", t("ws.status.approved")], ["declined", t("ws.status.declined")]]} />
      </div>
      <Card pad={false}>
        <Table rows={asList(list.data)} loading={list.loading} error={list.error} onRetry={list.reload} onRowClick={setDeciding}
          columns={[
            { key: "created_at", label: t("ws.date"), render: (a) => date(a.created_at) },
            { key: "applicant_name", label: t("ws.fin.applicant"), render: (a) => (<>{a.applicant_name}<span className="sub">{a.product_name}</span></>) },
            { key: "requested_amount", label: t("ws.fin.amount"), num: true, render: (a) => ugx(a.requested_amount) },
            { key: "tenor_months", label: t("ws.fin.tenor"), num: true, render: (a) => (a.tenor_months ? t("ws.fin.months", { n: a.tenor_months }) : "—") },
            { key: "status", label: t("ws.status"), render: (a) => <StatusBadge status={a.status} /> },
          ]}
          empty={<Empty icon={Inbox} title={t("ws.fin.no_received")} text={t("ws.fin.no_received_text")} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>
      {deciding && (
        <FormModal wide title={t("ws.fin.review", { x: deciding.applicant_name })} onClose={() => setDeciding(null)} submitLabel={t("ws.fin.record_decision")}
          initial={{ status: deciding.status === "submitted" ? "under_review" : deciding.status, decision_note: deciding.decision_note || "" }}
          fields={[
            { name: "status", label: t("ws.fin.decision"), type: "select", options: [["under_review", t("ws.status.under_review")], ["approved", t("ws.status.approved")], ["declined", t("ws.status.declined")]], required: true, full: true },
            { name: "decision_note", label: t("ws.fin.decision_note"), type: "textarea", hint: t("ws.fin.decision_note_hint") },
          ]}
          onSubmit={async (v) => { await api.post(`${base}/financing-received/${deciding.id}/decide/`, v); toast.success(t("ws.updated")); list.reload(); }}
          intro={<div className="ws-stack">
            <dl className="ws-dl">
              <dt>{t("ws.fin.amount")}</dt><dd className="ws-num">{ugx(deciding.requested_amount)}</dd>
              <dt>{t("ws.fin.tenor")}</dt><dd>{deciding.tenor_months ? t("ws.fin.months", { n: deciding.tenor_months }) : "—"}</dd>
              <dt>{t("ws.fin.contract_ref")}</dt><dd>{deciding.order_or_contract_ref || "—"}</dd>
              <dt>{t("ws.fin.purpose")}</dt><dd>{deciding.purpose}</dd>
            </dl>
            <h3 className="ws-h2" style={{ margin: 0 }}>{t("ws.fin.evidence")}</h3>
            <p className="ws-small ws-muted" style={{ margin: 0 }}>{t("ws.fin.evidence_hint")}</p>
            <Evidence snap={deciding.evidence_snapshot} />
          </div>}
        />
      )}
    </>
  );
}
