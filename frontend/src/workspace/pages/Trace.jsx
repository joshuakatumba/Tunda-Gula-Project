import React, { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Boxes, Route, QrCode, Printer, Lock as LockIcon, Store, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import QRCode from "qrcode";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { ADMIN, FIELD, SELLER } from "../nav";
import ResourcePage, { FormModal } from "../ResourcePage";
import {
  asList, Badge, Bar, Button, Card, Confirm, Drawer, Empty, ErrorNote, Input, Modal, PageHeader, Pager, Skeleton,
  StatusBadge, Table, date, dateTime, num, useFetch,
} from "../ui";

export default function Trace() {
  const { section } = useParams();
  return section === "shipments" ? <Shipments /> : <Batches />;
}

export const traceUrl = (code) => `${window.location.origin}/trace/${encodeURIComponent(code)}`;

function useQr(code, size = 240) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!code) return;
    QRCode.toDataURL(traceUrl(code), { width: size, margin: 1, color: { dark: "#163300", light: "#ffffff" } }).then(setSrc).catch(() => setSrc(""));
  }, [code, size]);
  return src;
}

function LabelModal({ batch, orgName, onClose }) {
  const { t } = useI18n();
  const qr = useQr(batch.batch_code, 320);
  return (
    <Modal title={t("ws.tr.label")} onClose={onClose} footer={<>
      <Button onClick={onClose}>{t("ws.close")}</Button>
      <Button variant="primary" icon={Printer} onClick={() => window.print()}>{t("ws.tr.print")}</Button>
    </>}>
      <div className="print-area" style={{ display: "flex", gap: 24, alignItems: "center", border: "1px dashed var(--g-300)", borderRadius: 12, padding: 24 }}>
        {qr ? <img src={qr} alt={batch.batch_code} width={160} height={160} /> : <div className="ws-skel" style={{ width: 160, height: 160 }} />}
        <div>
          <div className="ws-label">{orgName}</div>
          <div style={{ fontSize: 20, fontWeight: 700, margin: "4px 0" }}>{batch.crop_name}</div>
          <div className="ws-num" style={{ fontFamily: "ui-monospace, monospace", fontSize: 16 }}>{batch.batch_code}</div>
          <div className="ws-muted" style={{ marginTop: 8 }}>{t("ws.f.grade")} {batch.grade} · {num(batch.total_kg)} kg · {t("ws.tr.n_farmers", { n: batch.farmer_count })}</div>
          <div className="ws-small ws-muted" style={{ marginTop: 8 }}>{t("ws.tr.scan")}</div>
        </div>
      </div>
    </Modal>
  );
}

function BatchDrawer({ batch, onClose, onChanged }) {
  const { t } = useI18n();
  const { base, org, can, has, to } = useOrg();
  const events = useFetch(`${base}/batches/${batch.id}/events/`);
  const inspections = useFetch(`${base}/inspections/?batch=${batch.id}`);
  const [label, setLabel] = useState(false);
  const [closing, setClosing] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const qr = useQr(batch.batch_code, 160);

  return (
    <Drawer title={batch.batch_code} onClose={onClose} footer={<>
      {can(ADMIN) && !batch.is_closed && <Button icon={LockIcon} onClick={() => setClosing(true)}>{t("ws.tr.close_batch")}</Button>}
      {can(SELLER) && batch.remaining_kg > 0 && (has("marketplace_selling")
        ? <Button variant="primary" icon={Store} onClick={() => setPublishing(true)}>{t("ws.tr.publish")}</Button>
        : <a className="ws-btn secondary" href={to("settings/billing")}>{t("ws.tr.publish_locked")}</a>)}
    </>}>
      <div className="ws-stack" style={{ gap: 24 }}>
        <div className="ws-row" style={{ gap: 16, alignItems: "flex-start", flexWrap: "nowrap" }}>
          {qr && <img src={qr} alt="" width={96} height={96} className="ws-qr" />}
          <div className="ws-stack" style={{ gap: 4 }}>
            <div style={{ fontSize: 18, fontWeight: 700 }}>{batch.crop_name}</div>
            <div className="ws-row">{batch.is_closed ? <Badge>{t("ws.tr.closed")}</Badge> : <Badge tone="ok">{t("ws.tr.open")}</Badge>}<Badge>{t("ws.f.grade")} {batch.grade}</Badge></div>
            <div className="ws-row" style={{ marginTop: 8 }}>
              <Button size="sm" icon={QrCode} onClick={() => setLabel(true)}>{t("ws.tr.label")}</Button>
              <a className="ws-btn ghost sm" href={traceUrl(batch.batch_code)} target="_blank" rel="noreferrer"><ExternalLink size={16} /> {t("ws.tr.public_page")}</a>
            </div>
          </div>
        </div>
        <dl className="ws-dl">
          <dt>{t("ws.f.centre")}</dt><dd>{batch.centre_name || "—"}</dd>
          <dt>{t("ws.tr.total")}</dt><dd className="ws-num">{num(batch.total_kg)} kg</dd>
          <dt>{t("ws.tr.remaining")}</dt><dd><Bar value={batch.remaining_kg} max={batch.total_kg} /><span className="ws-small ws-muted">{num(batch.remaining_kg)} kg</span></dd>
          <dt>{t("ws.tr.farmers")}</dt><dd>{num(batch.farmer_count)}</dd>
          <dt>{t("ws.tr.started")}</dt><dd>{date(batch.created_at)}</dd>
        </dl>
        <div>
          <h3 className="ws-h2">{t("ws.tr.timeline")}</h3>
          {events.loading && !events.data ? <Skeleton rows={3} /> : events.error ? <ErrorNote error={events.error} onRetry={events.reload} /> : (
            <ul className="ws-timeline">
              {(events.data || []).map((e, i) => (
                <li key={i}><div className="t">{t(`ws.event.${e.kind}`)}</div><div>{e.summary}</div><div className="s">{dateTime(e.created_at)}{e.is_public === false ? ` · ${t("ws.tr.internal")}` : ""}</div></li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3 className="ws-h2">{t("ws.nav.inspections")}</h3>
          {asList(inspections.data).length ? asList(inspections.data).map((i) => (
            <div key={i.id} className="ws-row" style={{ padding: "8px 0", borderTop: "1px solid var(--g-100)" }}>
              <StatusBadge status={i.result} /><span>{t("ws.f.grade")} {i.grade}{i.moisture_pct ? ` · ${i.moisture_pct}% ${t("ws.tr.moisture")}` : ""}</span>
              <span className="ws-spacer" /><span className="ws-small ws-muted">{date(i.inspected_at)}</span>
            </div>
          )) : <p className="ws-muted" style={{ margin: 0 }}>{t("ws.tr.no_inspections")}{can(FIELD) && <> · <a className="ws-link-btn" href={to("scm/inspections?new=1")}>{t("ws.scm.new_inspection")}</a></>}</p>}
        </div>
      </div>
      {label && <LabelModal batch={batch} orgName={org.name} onClose={() => setLabel(false)} />}
      {closing && <Confirm title={t("ws.tr.close_batch")} text={t("ws.tr.close_confirm")} confirmLabel={t("ws.tr.close_batch")}
        onConfirm={async () => { await api.post(`${base}/batches/${batch.id}/close/`); toast.success(t("ws.updated")); onChanged(); onClose(); }} onClose={() => setClosing(false)} />}
      {publishing && <FormModal title={t("ws.tr.publish")} onClose={() => setPublishing(false)} submitLabel={t("ws.tr.publish")}
        initial={{ quantity: batch.remaining_kg, price: "" }}
        fields={[
          { name: "quantity", label: t("ws.tr.publish_qty"), type: "number", required: true, hint: t("ws.tr.max_kg", { n: num(batch.remaining_kg) }) },
          { name: "price", label: t("ws.f.price_per_kg"), type: "number", required: true },
        ]}
        onSubmit={async (v) => { await api.post(`${base}/batches/${batch.id}/publish/`, { quantity: Number(v.quantity), price: Number(v.price) }); toast.success(t("ws.tr.published")); onChanged(); }} />}
    </Drawer>
  );
}

function Batches() {
  const { t } = useI18n();
  const { base } = useOrg();
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const list = useFetch(`${base}/batches/?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const rows = asList(list.data);
  const openId = params.get("open");
  const open = rows.find((b) => String(b.id) === openId);
  return (
    <>
      <PageHeader title={t("ws.nav.batches")} description={t("ws.tr.batches_sub")} />
      <Card pad={false}>
        <div className="ws-toolbar"><Input className="search" style={{ maxWidth: 320 }} placeholder={t("ws.tr.search")} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label={t("ws.tr.search")} /></div>
        <Table rows={rows} loading={list.loading} error={list.error} onRetry={list.reload} onRowClick={(b) => setParams({ open: String(b.id) })}
          columns={[
            { key: "batch_code", label: t("ws.f.batch"), render: (b) => (<span style={{ fontFamily: "ui-monospace, monospace" }}>{b.batch_code}</span>) },
            { key: "crop_name", label: t("ws.f.crop"), render: (b) => (<>{b.crop_name}<span className="sub">{b.centre_name}</span></>) },
            { key: "total_kg", label: t("ws.tr.total"), num: true, render: (b) => `${num(b.total_kg)} kg` },
            { key: "remaining_kg", label: t("ws.tr.remaining"), num: true, render: (b) => `${num(b.remaining_kg)} kg` },
            { key: "farmer_count", label: t("ws.tr.farmers"), num: true },
            { key: "is_closed", label: t("ws.status"), render: (b) => (b.is_closed ? <Badge>{t("ws.tr.closed")}</Badge> : <Badge tone="ok">{t("ws.tr.open")}</Badge>) },
            { key: "created_at", label: t("ws.tr.started"), render: (b) => date(b.created_at) },
          ]}
          empty={<Empty icon={Boxes} title={t("ws.tr.no_batches")} text={t("ws.tr.no_batches_text")} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>
      {open && <BatchDrawer batch={open} onClose={() => setParams({})} onChanged={list.reload} />}
    </>
  );
}

const FLOW = ["assigned", "picked_up", "in_transit", "delivered"];

function Shipments() {
  const { t } = useI18n();
  const { base, can } = useOrg();
  const [moving, setMoving] = useState(null);
  const [key, setKey] = useState(0);
  const next = (s) => FLOW[FLOW.indexOf(s) + 1];
  return (
    <>
      <ResourcePage key={key} endpoint="shipments" title={t("ws.nav.shipments")} description={t("ws.tr.shipments_sub")} writeRoles={FIELD}
        createLabel={t("ws.quick.shipment")} emptyIcon={Route} emptyTitle={t("ws.tr.no_shipments")} emptyText={t("ws.tr.no_shipments_text")}
        editable={false}
        filters={[{ name: "status", label: t("ws.all_statuses"), options: FLOW.map((s) => [s, t(`logistics.status_${s}`)]) }]}
        fields={[
          { name: "transporter", label: t("ws.f.transporter"), type: "ref", ref: "transporters", refLabel: (r) => `${r.company_or_driver} · ${r.plate_number || r.phone}`, required: true, full: true },
          { name: "batch", label: t("ws.f.batch"), type: "ref", ref: "batches?available=1", refLabel: (b) => `${b.batch_code} · ${b.crop_name} · ${num(b.remaining_kg)} kg` },
          { name: "origin", label: t("ws.f.origin"), required: true },
          { name: "destination", label: t("ws.f.destination"), required: true },
          { name: "notes", label: t("ws.f.notes"), type: "textarea" },
        ]}
        columns={[
          { key: "id", label: "#", render: (s) => `SHP-${s.id}` },
          { key: "route", label: t("ws.tr.route"), render: (s) => (<>{s.origin} → {s.destination}<span className="sub">{s.batch_code || (s.order ? `ORD-${s.order}` : "")}</span></>) },
          { key: "transporter_name", label: t("ws.f.transporter") },
          { key: "status", label: t("ws.status"), render: (s) => <StatusBadge status={s.status} label={t(`logistics.status_${s.status}`)} /> },
          { key: "dispatched_at", label: t("ws.tr.dispatched"), render: (s) => (s.delivered_at ? (<>{dateTime(s.dispatched_at)}<span className="sub">{t("ws.tr.delivered_to", { who: s.received_by, d: dateTime(s.delivered_at) })}</span></>) : dateTime(s.dispatched_at)) },
        ]}
        rowActions={(s) => can(FIELD) && next(s.status) && <Button size="sm" variant={next(s.status) === "delivered" ? "primary" : "secondary"} onClick={() => setMoving(s)}>{t(`ws.tr.to_${next(s.status)}`)}</Button>}
      />
      {moving && (next(moving.status) === "delivered" ? (
        <FormModal title={t("ws.tr.proof")} onClose={() => setMoving(null)} submitLabel={t("ws.tr.to_delivered")}
          initial={{ received_by: "", delivery_note: "" }}
          fields={[
            { name: "received_by", label: t("ws.tr.received_by"), required: true, full: true },
            { name: "delivery_note", label: t("ws.tr.delivery_note"), type: "textarea", hint: t("ws.tr.delivery_note_hint") },
          ]}
          onSubmit={async (v) => { await api.post(`${base}/shipments/${moving.id}/status/`, { status: "delivered", ...v }); toast.success(t("ws.updated")); setKey((k) => k + 1); }} />
      ) : (
        <Confirm title={t(`ws.tr.to_${next(moving.status)}`)} text={t("ws.tr.move_confirm", { id: `SHP-${moving.id}`, s: t(`logistics.status_${next(moving.status)}`) })}
          confirmLabel={t("ws.confirm")} onClose={() => setMoving(null)}
          onConfirm={async () => { await api.post(`${base}/shipments/${moving.id}/status/`, { status: next(moving.status) }); toast.success(t("ws.updated")); setKey((k) => k + 1); }} />
      ))}
    </>
  );
}
