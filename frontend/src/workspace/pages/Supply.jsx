import React, { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Users, Scale, ClipboardList, Wallet, Warehouse, Building2, Truck, ShieldCheck, Sprout, CreditCard, Upload, Banknote,
  FileDown, MapPin,
} from "../../icons";
import { toast } from "sonner";
import { MapContainer, TileLayer, Marker, Popup } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { REGIONS } from "../../data/regions";
import { useOrg } from "../Shell";
import { ADMIN, FIELD, FINANCE } from "../nav";
import ResourcePage, { FormModal } from "../ResourcePage";
import { useFeatures } from "../../api/features";
import {
  asList, Badge, Bar, Button, Card, Check, clean, Empty, ErrorNote, Field, Kpi, Modal, PageHeader, Pager, Select,
  Skeleton, StatusBadge, Table, Tabs, date, dateTime, num, plusDays, ugx, useFetch,
} from "../ui";

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png",
  iconUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png",
  shadowUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png",
});

const CATEGORIES = ["Fruits", "Vegetables", "Cereals", "Legumes", "Tubers"];
const PAY_METHODS = (t) => [["mobile_money", t("collection.method_mobile_money")], ["bank", t("collection.method_bank")], ["cash", t("collection.method_cash")]];
const PAYERS = FINANCE.concat("clerk");
const farmerLabel = (r) => `${r.full_name} · ${r.phone}`;

export default function Supply() {
  const { section } = useParams();
  const map = {
    farmers: Farmers, collections: Collections, procurement: Procurement, payouts: Payouts, centres: Centres,
    customers: Customers, transporters: Transporters, inspections: Inspections, inputs: Inputs,
    "input-credit": InputCredit, map: FarmerMap,
  };
  const { financing } = useFeatures();
  if (section === "input-credit" && !financing) return <Farmers />;
  const Page = map[section] || Farmers;
  return <Page />;
}

/* ── farmers ──────────────────────────────────────────── */
function Farmers() {
  const { t } = useI18n();
  const { can } = useOrg();
  const [importing, setImporting] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  return (
    <>
      <ResourcePage key={reloadKey}
        endpoint="outgrowers" title={t("ws.nav.farmers")} description={t("ws.scm.farmers_sub")} writeRoles={FIELD}
        createLabel={t("ws.quick.farmer")} emptyIcon={Users} emptyTitle={t("ws.scm.no_farmers")} emptyText={t("ws.scm.no_farmers_text")} deletable
        headerExtra={can(FIELD) && <Button icon={Upload} onClick={() => setImporting(true)}>{t("ws.scm.import")}</Button>}
        defaults={{ consent_given: false }}
        filters={[{ name: "region", label: t("common.any_region"), options: REGIONS.map((r) => [r, t(`common.region_${r}`)]) }]}
        fields={[
          { name: "full_name", label: t("ws.f.full_name"), required: true },
          { name: "phone", label: t("ws.f.phone"), type: "tel", required: true, hint: t("ws.f.phone_hint") },
          { name: "gender", label: t("ws.f.gender"), type: "select", options: [["female", t("ws.female")], ["male", t("ws.male")]] },
          { name: "nin", label: t("ws.f.nin") },
          { name: "district", label: t("ws.f.district") },
          { name: "village", label: t("ws.f.village") },
          { name: "primary_crop", label: t("ws.f.primary_crop") },
          { name: "acreage", label: t("ws.f.acreage"), type: "number", step: "0.1" },
          { name: "gps_lat", label: t("ws.f.gps_lat"), type: "number", step: "0.000001" },
          { name: "gps_lng", label: t("ws.f.gps_lng"), type: "number", step: "0.000001" },
          { name: "consent_given", label: t("ws.f.consent"), type: "check", full: true },
        ]}
        columns={[
          { key: "full_name", label: t("ws.f.full_name"), render: (r) => (<>{r.full_name}<span className="sub">{r.phone}</span></>) },
          { key: "district", label: t("ws.f.district"), render: (r) => (<>{r.district}<span className="sub">{r.village}</span></>) },
          { key: "primary_crop", label: t("ws.f.primary_crop"), render: (r) => (<>{r.primary_crop || "—"}{r.acreage ? <span className="sub">{r.acreage} {t("ws.acres")}</span> : null}</>) },
          { key: "consent_given", label: t("ws.f.consent_short"), render: (r) => (r.consent_given ? <Badge tone="ok">{t("ws.yes")}</Badge> : <Badge tone="warn">{t("ws.missing")}</Badge>) },
        ]}
      />
      {importing && <ImportModal onClose={() => setImporting(false)} onDone={() => setReloadKey((k) => k + 1)} />}
    </>
  );
}

function ImportModal({ onClose, onDone }) {
  const { t } = useI18n();
  const { base } = useOrg();
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (commit) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("commit", commit ? "1" : "0");
    setBusy(true);
    try {
      const res = await api.upload(`${base}/outgrowers/import/`, fd);
      setResult(res);
      if (commit && res.imported) { toast.success(t("ws.scm.imported", { n: res.imported })); onDone(); onClose(); }
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };
  const template = () => {
    const csv = "\ufefffull_name,phone,gender,nin,district,village,primary_crop,acreage,gps_lat,gps_lng,consent_given\nSarah Nambi,0772000000,female,,Wakiso,Kira,Maize,2.5,,,yes\n";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "farmers-template.csv";
    a.click();
  };
  return (
    <Modal title={t("ws.scm.import_title")} onClose={onClose} wide footer={<>
      <Button onClick={onClose}>{t("ws.cancel")}</Button>
      <Button loading={busy} disabled={!file} onClick={() => run(false)}>{t("ws.scm.check_file")}</Button>
      <Button variant="primary" loading={busy} disabled={!result || result.error_count > 0 || !result.valid} onClick={() => run(true)}>
        {t("ws.scm.import_n", { n: result?.valid || 0 })}
      </Button>
    </>}>
      <div className="ws-stack">
        <p className="ws-muted" style={{ margin: 0 }}>{t("ws.scm.import_help")}</p>
        <div><Button size="sm" icon={FileDown} onClick={template}>{t("ws.scm.template")}</Button></div>
        <Field label={t("ws.scm.csv_file")}><input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setResult(null); }} /></Field>
        {result && (result.error_count ? (
          <div className="ws-alert danger" style={{ flexDirection: "column" }}>
            <b>{t("ws.scm.import_errors", { n: result.error_count, ok: result.valid })}</b>
            <ul style={{ margin: 0, paddingLeft: 16 }}>
              {result.errors.slice(0, 20).map((e) => <li key={e.row}>{t("ws.scm.row", { n: e.row })}: {Object.entries(e.errors).map(([k, v]) => `${k} — ${v}`).join("; ")}</li>)}
            </ul>
          </div>
        ) : <div className="ws-alert ok">{t("ws.scm.import_ready", { n: result.valid })}</div>)}
      </div>
    </Modal>
  );
}

/* ── collections (produce aggregation) ────────────────── */
function PayModal({ record, onClose, onDone }) {
  const { t } = useI18n();
  const { base } = useOrg();
  return (
    <FormModal title={t("ws.scm.record_payment", { name: record.outgrower_name })} onClose={onClose} submitLabel={t("collection.pay_momo")}
      initial={{ payment_method: "mobile_money", payment_reference: "" }}
      fields={[
        { name: "payment_method", label: t("collection.payment_method"), type: "select", options: PAY_METHODS(t), required: true, full: true },
        { name: "payment_reference", label: t("collection.payment_reference"), hint: t("collection.payment_hint"), full: true },
      ]}
      onSubmit={async (v) => { await api.post(`${base}/collections/${record.id}/pay/`, clean(v)); toast.success(t("collection.paid_toast")); onDone(); }} />
  );
}

function Collections() {
  const { t } = useI18n();
  const { can } = useOrg();
  const [paying, setPaying] = useState(null);
  const [key, setKey] = useState(0);
  return (
    <>
      <ResourcePage key={key}
        endpoint="collections" title={t("ws.nav.collections")} description={t("ws.scm.collections_sub")} writeRoles={FIELD}
        createLabel={t("ws.quick.purchase")} emptyIcon={Scale} emptyTitle={t("ws.scm.no_collections")} emptyText={t("ws.scm.no_collections_text")}
        editable={false}
        defaults={{ category: "Cereals", grade: "A", advance_deducted: 0 }}
        filters={[{ name: "payout_status", label: t("ws.all_statuses"), options: [["pending", t("collection.unpaid")], ["paid", t("collection.paid")]] }]}
        fields={[
          { name: "outgrower", label: t("ws.f.farmer"), type: "ref", ref: "outgrowers", refLabel: farmerLabel, required: true, full: true },
          { name: "centre", label: t("ws.f.centre"), type: "ref", ref: "centres", required: true },
          { name: "procurement_order", label: t("ws.f.procurement_order"), type: "ref", ref: "procurement?status=open", refLabel: (r) => `${r.crop_name} · ${num(r.target_kg)} kg` },
          { name: "crop_name", label: t("ws.f.crop"), required: true },
          { name: "category", label: t("ws.f.category"), type: "select", options: CATEGORIES },
          { name: "grade", label: t("ws.f.grade"), type: "select", options: ["A", "B", "C"] },
          { name: "weight_kg", label: t("ws.f.weight_kg"), type: "number", required: true },
          { name: "moisture_pct", label: t("ws.f.moisture"), type: "number", step: "0.1" },
          { name: "price_per_kg", label: t("ws.f.price_per_kg"), type: "number", required: true },
          { name: "advance_deducted", label: t("ws.f.advance"), type: "number", hint: t("ws.f.advance_hint") },
        ]}
        columns={[
          { key: "collected_at", label: t("ws.date"), render: (r) => dateTime(r.collected_at) },
          { key: "outgrower_name", label: t("ws.f.farmer"), render: (r) => (<>{r.outgrower_name}<span className="sub">{r.centre_name}</span></>) },
          { key: "crop_name", label: t("ws.f.crop"), render: (r) => (<>{r.crop_name}<span className="sub">{t("ws.f.grade")} {r.grade}{r.batch_code ? ` · ${r.batch_code}` : ""}</span></>) },
          { key: "weight_kg", label: t("ws.f.weight_kg"), num: true, render: (r) => num(r.weight_kg) },
          { key: "net_payable", label: t("ws.f.net_payable"), num: true, render: (r) => ugx(r.net_payable) },
          { key: "payout_status", label: t("ws.status"), render: (r) => (r.payout_status === "paid" ? <Badge tone="ok">{t("collection.paid")}</Badge> : <Badge tone="warn">{t("collection.unpaid")}</Badge>) },
        ]}
        rowActions={(r) => r.payout_status !== "paid" && can(PAYERS) && <Button size="sm" onClick={() => setPaying(r)}>{t("collection.pay_momo")}</Button>}
      />
      {paying && <PayModal record={paying} onClose={() => setPaying(null)} onDone={() => setKey((k) => k + 1)} />}
    </>
  );
}

/* ── payouts (bulk payment runs) ──────────────────────── */
function Payouts() {
  const { t } = useI18n();
  const { base } = useOrg();
  const pending = useFetch(`${base}/collections/?payout_status=pending&page_size=200`);
  const runs = useFetch(`${base}/payout-runs/`);
  const rows = asList(pending.data);
  const [sel, setSel] = useState([]);
  const [paying, setPaying] = useState(false);
  const total = rows.filter((r) => sel.includes(r.id)).reduce((s, r) => s + r.net_payable, 0);
  const all = rows.length > 0 && sel.length === rows.length;

  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.nav.payouts")} description={t("ws.scm.payouts_sub")}
        actions={<Button variant="primary" icon={Banknote} disabled={!sel.length} onClick={() => setPaying(true)}>{t("ws.scm.pay_selected", { n: sel.length, total: ugx(total) })}</Button>} />
      <Card title={t("ws.scm.awaiting_payment")} pad={false}>
        <Table rows={rows} loading={pending.loading} error={pending.error} onRetry={pending.reload}
          columns={[
            { key: "_sel", label: <input type="checkbox" checked={all} onChange={() => setSel(all ? [] : rows.map((r) => r.id))} aria-label={t("ws.select_all")} />, render: (r) => <input type="checkbox" checked={sel.includes(r.id)} onChange={() => setSel((s) => (s.includes(r.id) ? s.filter((x) => x !== r.id) : [...s, r.id]))} aria-label={r.outgrower_name} /> },
            { key: "outgrower_name", label: t("ws.f.farmer"), render: (r) => (<>{r.outgrower_name}<span className="sub">{r.outgrower_phone}</span></>) },
            { key: "crop_name", label: t("ws.f.crop"), render: (r) => `${r.crop_name} · ${num(r.weight_kg)} kg` },
            { key: "collected_at", label: t("ws.date"), render: (r) => date(r.collected_at) },
            { key: "net_payable", label: t("ws.f.net_payable"), num: true, render: (r) => ugx(r.net_payable) },
          ]}
          empty={<Empty icon={Wallet} title={t("ws.scm.no_pending")} text={t("ws.scm.no_pending_text")} />} />
      </Card>
      <Card title={t("ws.scm.payout_history")} pad={false}>
        <Table rows={asList(runs.data)} loading={runs.loading} error={runs.error} onRetry={runs.reload}
          columns={[
            { key: "created_at", label: t("ws.date"), render: (r) => dateTime(r.created_at) },
            { key: "payment_method", label: t("collection.payment_method"), render: (r) => t(`collection.method_${r.payment_method}`) },
            { key: "reference", label: t("collection.payment_reference"), render: (r) => r.reference || "—" },
            { key: "record_count", label: t("ws.scm.records"), num: true },
            { key: "total_amount", label: t("ws.total"), num: true, render: (r) => ugx(r.total_amount) },
            { key: "created_by_name", label: t("ws.by") },
          ]}
          empty={<Empty icon={Banknote} title={t("ws.scm.no_runs")} text={t("ws.scm.no_runs_text")} />} />
      </Card>
      {paying && <FormModal title={t("ws.scm.pay_selected", { n: sel.length, total: ugx(total) })} onClose={() => setPaying(false)} submitLabel={t("ws.scm.confirm_paid")}
        initial={{ payment_method: "mobile_money", reference: "" }}
        fields={[
          { name: "payment_method", label: t("collection.payment_method"), type: "select", options: PAY_METHODS(t), required: true, full: true },
          { name: "reference", label: t("collection.payment_reference"), hint: t("ws.scm.run_ref_hint"), full: true },
        ]}
        onSubmit={async (v) => {
          await api.post(`${base}/payout-runs/`, { ...clean(v), records: sel });
          toast.success(t("ws.scm.run_done", { n: sel.length }));
          setSel([]); pending.reload(); runs.reload();
        }} />}
    </div>
  );
}

/* ── simple registers ─────────────────────────────────── */
function Procurement() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="procurement" title={t("ws.nav.procurement")} description={t("ws.scm.procurement_sub")} writeRoles={ADMIN}
      createLabel={t("ws.scm.new_po")} emptyIcon={ClipboardList} emptyTitle={t("ws.scm.no_po")} emptyText={t("ws.scm.no_po_text")}
      defaults={{ category: "Cereals", status: "open", deadline: plusDays(30) }}
      filters={[{ name: "status", label: t("ws.all_statuses"), options: [["open", t("ws.status.open")], ["closed", t("ws.status.closed")], ["cancelled", t("ws.status.cancelled")]] }]}
      fields={[
        { name: "crop_name", label: t("ws.f.crop"), required: true },
        { name: "category", label: t("ws.f.category"), type: "select", options: CATEGORIES },
        { name: "target_kg", label: t("ws.f.target_kg"), type: "number", required: true },
        { name: "price_per_kg", label: t("ws.f.price_per_kg"), type: "number", required: true },
        { name: "centre", label: t("ws.f.centre"), type: "ref", ref: "centres" },
        { name: "deadline", label: t("ws.f.deadline"), type: "date", required: true },
        { name: "status", label: t("ws.status"), type: "select", options: [["open", t("ws.status.open")], ["closed", t("ws.status.closed")], ["cancelled", t("ws.status.cancelled")]] },
        { name: "notes", label: t("ws.f.notes"), type: "textarea" },
      ]}
      columns={[
        { key: "crop_name", label: t("ws.f.crop"), render: (r) => (<>{r.crop_name}<span className="sub">{r.centre_name || t("ws.any_centre")}</span></>) },
        { key: "progress", label: t("ws.scm.progress"), render: (r) => (<div style={{ minWidth: 140 }}><Bar value={r.fulfilled_kg} max={r.target_kg} /><span className="sub">{num(r.fulfilled_kg)} / {num(r.target_kg)} kg</span></div>) },
        { key: "price_per_kg", label: t("ws.f.price_per_kg"), num: true, render: (r) => ugx(r.price_per_kg) },
        { key: "deadline", label: t("ws.f.deadline"), render: (r) => date(r.deadline) },
        { key: "status", label: t("ws.status"), render: (r) => <StatusBadge status={r.status} /> },
      ]} />
  );
}

function Centres() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="centres" title={t("ws.nav.centres")} description={t("ws.scm.centres_sub")} writeRoles={ADMIN}
      createLabel={t("ws.scm.new_centre")} emptyIcon={Warehouse} emptyTitle={t("ws.scm.no_centres")} emptyText={t("ws.scm.no_centres_text")}
      fields={[
        { name: "name", label: t("ws.f.name"), required: true },
        { name: "district", label: t("ws.f.district") },
        { name: "location_note", label: t("ws.f.location_note"), type: "textarea" },
      ]}
      columns={[
        { key: "name", label: t("ws.f.name") },
        { key: "district", label: t("ws.f.district") },
        { key: "manager_name", label: t("ws.f.manager"), render: (r) => r.manager_name || "—" },
        { key: "location_note", label: t("ws.f.location_note"), render: (r) => r.location_note || "—" },
      ]} />
  );
}

function Customers() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="customers" title={t("ws.nav.customers")} description={t("ws.scm.customers_sub")} writeRoles={FIELD} deletable
      createLabel={t("ws.scm.new_customer")} emptyIcon={Building2} emptyTitle={t("ws.scm.no_customers")} emptyText={t("ws.scm.no_customers_text")}
      defaults={{ country: "UG" }}
      fields={[
        { name: "name", label: t("ws.f.company"), required: true },
        { name: "contact_person", label: t("ws.f.contact_person") },
        { name: "phone", label: t("ws.f.phone"), type: "tel" },
        { name: "email", label: t("ws.f.email"), type: "email" },
        { name: "district", label: t("ws.f.district") },
        { name: "country", label: t("ws.f.country") },
        { name: "notes", label: t("ws.f.notes"), type: "textarea" },
      ]}
      columns={[
        { key: "name", label: t("ws.f.company"), render: (r) => (<>{r.name}<span className="sub">{r.contact_person}</span></>) },
        { key: "phone", label: t("ws.f.phone"), render: (r) => (<>{r.phone || "—"}<span className="sub">{r.email}</span></>) },
        { key: "district", label: t("ws.f.district"), render: (r) => [r.district, r.country].filter(Boolean).join(", ") || "—" },
      ]} />
  );
}

function Transporters() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="transporters" title={t("ws.nav.transporters")} description={t("ws.scm.transporters_sub")} writeRoles={FIELD} deletable
      createLabel={t("ws.scm.new_transporter")} emptyIcon={Truck} emptyTitle={t("ws.scm.no_transporters")} emptyText={t("ws.scm.no_transporters_text")}
      fields={[
        { name: "company_or_driver", label: t("ws.f.company_or_driver"), required: true },
        { name: "phone", label: t("ws.f.phone"), type: "tel", required: true },
        { name: "vehicle_type", label: t("ws.f.vehicle_type") },
        { name: "plate_number", label: t("ws.f.plate") },
        { name: "capacity_kg", label: t("ws.f.capacity_kg"), type: "number" },
      ]}
      columns={[
        { key: "company_or_driver", label: t("ws.f.company_or_driver"), render: (r) => (<>{r.company_or_driver}<span className="sub">{r.phone}</span></>) },
        { key: "vehicle_type", label: t("ws.f.vehicle_type"), render: (r) => (<>{r.vehicle_type || "—"}<span className="sub">{r.plate_number}</span></>) },
        { key: "capacity_kg", label: t("ws.f.capacity_kg"), num: true, render: (r) => (r.capacity_kg ? num(r.capacity_kg) : "—") },
      ]} />
  );
}

function Inspections() {
  const { t } = useI18n();
  const results = [["pass", t("ws.status.pass")], ["conditional", t("ws.status.conditional")], ["fail", t("ws.status.fail")]];
  return (
    <ResourcePage endpoint="inspections" title={t("ws.nav.inspections")} description={t("ws.scm.inspections_sub")} writeRoles={FIELD}
      createLabel={t("ws.scm.new_inspection")} emptyIcon={ShieldCheck} emptyTitle={t("ws.scm.no_inspections")} emptyText={t("ws.scm.no_inspections_text")}
      editable={false} defaults={{ result: "pass", grade: "A" }}
      fields={[
        { name: "batch", label: t("ws.f.batch"), type: "ref", ref: "batches", refLabel: (b) => `${b.batch_code} · ${b.crop_name}`, required: true, full: true },
        { name: "inspector_name", label: t("ws.f.inspector"), hint: t("ws.f.inspector_hint") },
        { name: "grade", label: t("ws.f.grade"), type: "select", options: ["A", "B", "C"] },
        { name: "moisture_pct", label: t("ws.f.moisture"), type: "number", step: "0.1" },
        { name: "foreign_matter_pct", label: t("ws.f.foreign_matter"), type: "number", step: "0.1" },
        { name: "result", label: t("ws.f.result"), type: "select", options: results },
        { name: "notes", label: t("ws.f.notes"), type: "textarea" },
      ]}
      columns={[
        { key: "inspected_at", label: t("ws.date"), render: (r) => date(r.inspected_at) },
        { key: "batch_code", label: t("ws.f.batch"), render: (r) => (<>{r.batch_code}<span className="sub">{r.crop_name}</span></>) },
        { key: "grade", label: t("ws.f.grade") },
        { key: "moisture_pct", label: t("ws.f.moisture"), num: true, render: (r) => (r.moisture_pct ? `${r.moisture_pct}%` : "—") },
        { key: "result", label: t("ws.f.result"), render: (r) => <StatusBadge status={r.result} /> },
        { key: "inspector_display", label: t("ws.f.inspector") },
      ]} />
  );
}

/* ── inputs ───────────────────────────────────────────── */
function Inputs() {
  const { t } = useI18n();
  const [tab, setTab] = useState("items");
  const sub = <Tabs value={tab} onChange={setTab} options={[["items", t("ws.scm.input_items")], ["stock", t("ws.scm.input_stock")], ["dist", t("ws.scm.input_dist")]]} />;
  const itemLabel = (i) => `${i.name} (${i.unit})`;
  if (tab === "items") {
    return (
      <ResourcePage key="items" subnav={sub} endpoint="input-items" title={t("ws.nav.inputs")} description={t("ws.scm.inputs_sub")} writeRoles={ADMIN}
        createLabel={t("ws.scm.new_item")} emptyIcon={Sprout} emptyTitle={t("ws.scm.no_items")} emptyText={t("ws.scm.no_items_text")}
        defaults={{ category: "seed", unit: "kg", is_active: true }}
        fields={[
          { name: "name", label: t("ws.f.name"), required: true },
          { name: "category", label: t("ws.f.category"), type: "select", options: ["seed", "fertilizer", "agrochemical", "tool", "packaging", "other"].map((c) => [c, t(`ws.input.${c}`)]) },
          { name: "unit", label: t("ws.f.unit") },
          { name: "unit_cost", label: t("ws.f.unit_cost"), type: "number" },
          { name: "is_active", label: t("ws.f.active"), type: "check" },
        ]}
        columns={[
          { key: "name", label: t("ws.f.name"), render: (r) => (<>{r.name}<span className="sub">{t(`ws.input.${r.category}`)}</span></>) },
          { key: "unit_cost", label: t("ws.f.unit_cost"), num: true, render: (r) => `${ugx(r.unit_cost)}/${r.unit}` },
          { key: "stock", label: t("ws.scm.in_stock"), num: true, render: (r) => (<span style={r.stock <= 0 ? { color: "var(--danger)" } : undefined}>{num(r.stock)} {r.unit}</span>) },
          { key: "is_active", label: t("ws.status"), render: (r) => (r.is_active ? <Badge tone="ok">{t("ws.f.active")}</Badge> : <Badge>{t("ws.hidden")}</Badge>) },
        ]} />
    );
  }
  if (tab === "stock") {
    return (
      <ResourcePage key="stock" subnav={sub} endpoint="input-stock" title={t("ws.nav.inputs")} description={t("ws.scm.stock_sub")} writeRoles={FIELD}
        createLabel={t("ws.scm.new_movement")} emptyIcon={Sprout} emptyTitle={t("ws.scm.no_movements")} emptyText={t("ws.scm.no_movements_text")}
        editable={false} defaults={{ kind: "receipt" }} searchable={false}
        fields={[
          { name: "item", label: t("ws.f.item"), type: "ref", ref: "input-items", refLabel: itemLabel, required: true, full: true },
          { name: "kind", label: t("ws.f.movement"), type: "select", options: [["receipt", t("ws.scm.receipt")], ["adjustment", t("ws.scm.adjustment")]], required: true },
          { name: "quantity", label: t("ws.f.quantity"), type: "number", required: true, hint: t("ws.scm.qty_sign_hint") },
          { name: "centre", label: t("ws.f.centre"), type: "ref", ref: "centres" },
          { name: "note", label: t("ws.f.notes"), type: "textarea" },
        ]}
        columns={[
          { key: "created_at", label: t("ws.date"), render: (r) => dateTime(r.created_at) },
          { key: "item_name", label: t("ws.f.item"), render: (r) => (<>{r.item_name}<span className="sub">{r.centre_name}</span></>) },
          { key: "kind", label: t("ws.f.movement"), render: (r) => t(`ws.scm.${r.kind}`) },
          { key: "quantity", label: t("ws.f.quantity"), num: true, render: (r) => (<span style={{ color: r.quantity < 0 ? "var(--danger)" : "var(--ok)" }}>{r.quantity > 0 ? "+" : ""}{num(r.quantity)} {r.item_unit}</span>) },
          { key: "created_by_name", label: t("ws.by") },
        ]} />
    );
  }
  return (
    <ResourcePage key="dist" subnav={sub} endpoint="input-distributions" title={t("ws.nav.inputs")} description={t("ws.scm.dist_sub")} writeRoles={FIELD}
      createLabel={t("ws.scm.new_distribution")} emptyIcon={Sprout} emptyTitle={t("ws.scm.no_distributions")} emptyText={t("ws.scm.no_distributions_text")}
      editable={false} defaults={{ on_credit: true }}
      fields={[
        { name: "item", label: t("ws.f.item"), type: "ref", ref: "input-items", refLabel: itemLabel, required: true },
        { name: "quantity", label: t("ws.f.quantity"), type: "number", required: true },
        { name: "outgrower", label: t("ws.f.farmer"), type: "ref", ref: "outgrowers", refLabel: farmerLabel, required: true, full: true },
        { name: "centre", label: t("ws.f.centre"), type: "ref", ref: "centres" },
        { name: "project", label: t("ws.f.project"), type: "ref", ref: "projects", refLabel: (p) => p.title },
        { name: "on_credit", label: t("ws.f.on_credit"), type: "check", full: true },
      ]}
      columns={[
        { key: "distributed_at", label: t("ws.date"), render: (r) => date(r.distributed_at) },
        { key: "outgrower_name", label: t("ws.f.farmer") },
        { key: "item_name", label: t("ws.f.item"), render: (r) => `${r.item_name} · ${num(r.quantity)} ${r.item_unit}` },
        { key: "total_value", label: t("ws.f.value"), num: true, render: (r) => ugx(r.total_value) },
        { key: "credit_balance", label: t("ws.scm.credit_left"), num: true, render: (r) => (r.on_credit ? ugx(r.credit_balance) : t("ws.scm.free")) },
      ]} />
  );
}

function InputCredit() {
  const { t } = useI18n();
  const { base } = useOrg();
  const { data, loading, error, reload } = useFetch(`${base}/input-credit/`);
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.nav.input_credit")} description={t("ws.scm.credit_sub")} />
      {loading && !data ? <Skeleton /> : error ? <ErrorNote error={error} onRetry={reload} /> : (
        <>
          <div className="ws-grid k4">
            <Kpi label={t("ws.scm.outstanding")} value={ugx(data.total_outstanding)} tone="wait" sub={t("ws.scm.farmers_owing", { n: data.farmers.length })} />
          </div>
          <Card pad={false}>
            <Table rowKey="outgrower" rows={data.farmers} columns={[
              { key: "name", label: t("ws.f.farmer"), render: (r) => (<>{r.name}<span className="sub">{r.phone} · {r.district}</span></>) },
              { key: "items", label: t("ws.scm.distributions"), num: true },
              { key: "issued", label: t("ws.scm.issued"), num: true, render: (r) => ugx(r.issued) },
              { key: "outstanding", label: t("ws.scm.outstanding"), num: true, render: (r) => <b>{ugx(r.outstanding)}</b> },
            ]} empty={<Empty icon={CreditCard} title={t("ws.scm.no_credit")} text={t("ws.scm.no_credit_text")} />} />
          </Card>
        </>
      )}
    </div>
  );
}

function FarmerMap() {
  const { t } = useI18n();
  const { base, to } = useOrg();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useFetch(`${base}/map/`);
  const max = useMemo(() => Math.max(1, ...((data?.district_counts || []).map((d) => d.n))), [data]);
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.nav.map")} description={t("ws.scm.map_sub")} />
      {loading && !data ? <Skeleton /> : error ? <ErrorNote error={error} onRetry={reload} /> : (
        <div className="ws-grid aside">
          <Card pad={false}>
            {data.farmers.length ? (
              <MapContainer center={[1.3733, 32.2903]} zoom={7} scrollWheelZoom={false} style={{ height: "min(480px, 60dvh)", width: "100%", zIndex: 0 }}>
                <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
                {data.farmers.map((f) => (
                  <Marker key={f.id} position={[f.lat, f.lng]}>
                    <Popup><b>{f.name}</b><br />{f.district} · {f.crop || "—"}{f.acreage ? ` · ${f.acreage} ${t("ws.acres")}` : ""}</Popup>
                  </Marker>
                ))}
              </MapContainer>
            ) : <Empty icon={MapPin} title={t("ws.scm.no_gps")} text={t("ws.scm.no_gps_text")}
              action={<Button size="sm" variant="primary" onClick={() => navigate(to("scm/farmers"))}>{t("ws.nav.farmers")}</Button>} />}
          </Card>
          <Card title={t("ws.scm.by_district")}>
            <div className="ws-stack" style={{ gap: 12 }}>
              {data.district_counts.map((d) => (
                <div key={d.district}>
                  <div className="ws-row" style={{ justifyContent: "space-between" }}><span>{d.district || "—"}</span><b className="ws-num">{num(d.n)}</b></div>
                  <Bar value={d.n} max={max} />
                </div>
              ))}
              {!data.district_counts.length && <span className="ws-muted">{t("ws.scm.no_farmers")}</span>}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
