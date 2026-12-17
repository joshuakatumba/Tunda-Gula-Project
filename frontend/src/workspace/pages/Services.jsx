import React, { useState } from "react";
import { useParams } from "react-router-dom";
import { Wrench, Inbox, Search } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { ADMIN } from "../nav";
import ResourcePage, { FormModal } from "../ResourcePage";
import {
  asList, Badge, Button, Card, clean, Empty, ErrorNote, Input, PageHeader, Pager, Seg, Skeleton, StatusBadge, Table,
  Tabs, date, num, plusDays, ugx, useFetch,
} from "../ui";

export const SERVICE_CATS = ["transport", "storage", "quality", "mechanization", "spraying", "processing", "advisory", "other"];
const UNITS = ["trip", "kg", "hour", "day", "acre", "quote"];

export default function Services() {
  const { section } = useParams();
  if (section === "requests") return <Received />;
  if (section === "directory") return <Directory />;
  return <Mine />;
}

export const priceLabel = (t, s) => (s.price_unit === "quote" || !s.price ? t("ws.on_request") : `${ugx(s.price)} / ${t(`ws.sv.unit_${s.price_unit}`)}`);

function Mine() {
  const { t } = useI18n();
  return (
    <ResourcePage endpoint="services" title={t("ws.nav.services")} description={t("ws.sv.mine_sub")} writeRoles={ADMIN} deletable
      createLabel={t("ws.sv.new")} emptyIcon={Wrench} emptyTitle={t("ws.sv.none")} emptyText={t("ws.sv.none_text")}
      searchable={false} defaults={{ category: "transport", price_unit: "trip", is_active: true }}
      fields={[
        { name: "title", label: t("ws.sv.title"), required: true, full: true },
        { name: "category", label: t("ws.f.category"), type: "select", options: SERVICE_CATS.map((c) => [c, t(`ws.sv.cat_${c}`)]), required: true },
        { name: "district", label: t("ws.f.district"), required: true },
        { name: "price", label: t("ws.sv.price"), type: "number" },
        { name: "price_unit", label: t("ws.sv.per"), type: "select", options: UNITS.map((u) => [u, t(`ws.sv.unit_${u}`)]) },
        { name: "is_active", label: t("ws.sv.listed"), type: "check", full: true },
        { name: "description", label: t("ws.f.description"), type: "textarea" },
      ]}
      columns={[
        { key: "title", label: t("ws.sv.title"), render: (s) => (<>{s.title}<span className="sub">{t(`ws.sv.cat_${s.category}`)} · {s.district}</span></>) },
        { key: "price", label: t("ws.sv.price"), num: true, render: (s) => priceLabel(t, s) },
        { key: "is_active", label: t("ws.status"), render: (s) => (s.is_active ? <Badge tone="ok">{t("ws.sv.listed")}</Badge> : <Badge>{t("ws.hidden")}</Badge>) },
      ]} />
  );
}

const NEXT = { new: ["accepted", "declined"], accepted: ["completed", "declined"] };

function Received() {
  const { t } = useI18n();
  const { base, can } = useOrg();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [responding, setResponding] = useState(null);
  const list = useFetch(`${base}/service-requests/?page=${page}${status ? `&status=${status}` : ""}`);
  return (
    <>
      <PageHeader title={t("ws.nav.service_requests")} description={t("ws.sv.received_sub")} />
      <div style={{ marginBottom: 16 }}>
        <Seg value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={[["", t("ws.all")], ...["new", "accepted", "completed", "declined"].map((s) => [s, t(`ws.status.${s}`)])]} />
      </div>
      <Card pad={false}>
        <Table rows={asList(list.data)} loading={list.loading} error={list.error} onRetry={list.reload}
          columns={[
            { key: "created_at", label: t("ws.date"), render: (r) => date(r.created_at) },
            { key: "service_title", label: t("ws.sv.service"), render: (r) => (<>{r.service_title}<span className="sub">{r.requester_name}{r.requester_phone ? ` · ${r.requester_phone}` : ""}</span></>) },
            { key: "message", label: t("ws.sv.message"), render: (r) => (<>{r.message}{r.preferred_date && <span className="sub">{t("ws.sv.preferred", { d: date(r.preferred_date) })}</span>}</>) },
            { key: "status", label: t("ws.status"), render: (r) => <StatusBadge status={r.status} /> },
            {
              key: "_actions", label: "", render: (r) => can(ADMIN) && NEXT[r.status] && (
                <div className="ws-row" style={{ justifyContent: "flex-end" }}>
                  {NEXT[r.status].map((s) => <Button key={s} size="sm" variant={s === "declined" ? "ghost" : "primary"} onClick={() => setResponding({ r, s })}>{t(`ws.sv.to_${s}`)}</Button>)}
                </div>
              ),
            },
          ]}
          empty={<Empty icon={Inbox} title={t("ws.sv.no_requests")} text={t("ws.sv.no_requests_text")} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>
      {responding && <FormModal title={t(`ws.sv.to_${responding.s}`)} onClose={() => setResponding(null)} submitLabel={t("ws.confirm")}
        initial={{ response_note: "" }}
        fields={[{ name: "response_note", label: t("ws.sv.note_to_requester"), type: "textarea" }]}
        onSubmit={async (v) => { await api.post(`${base}/service-requests/${responding.r.id}/respond/`, { status: responding.s, ...v }); toast.success(t("ws.updated")); list.reload(); }} />}
    </>
  );
}

export function ServiceRequestModal({ service, onClose }) {
  const { t } = useI18n();
  return (
    <FormModal title={t("ws.sv.request_x", { x: service.title })} onClose={onClose} submitLabel={t("ws.sv.send_request")}
      initial={{ message: "", preferred_date: plusDays(3) }}
      intro={<p className="ws-muted" style={{ margin: 0 }}>{service.provider_name} · {service.district} · {priceLabel(t, service)}</p>}
      fields={[
        { name: "message", label: t("ws.sv.what_you_need"), type: "textarea", required: true },
        { name: "preferred_date", label: t("ws.sv.preferred_date"), type: "date" },
      ]}
      onSubmit={async (v) => { await api.post(`/org/services/${service.id}/request/`, { ...clean(v), service: service.id }); toast.success(t("ws.sv.request_sent")); }} />
  );
}

function Directory() {
  const { t } = useI18n();
  const [tab, setTab] = useState("browse");
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [requesting, setRequesting] = useState(null);
  const list = useFetch(tab === "browse"
    ? `/org/services/?page=${page}${cat ? `&category=${cat}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`
    : `/org/service-requests/mine/?page=${page}`);
  const rows = asList(list.data);
  return (
    <>
      <PageHeader title={t("ws.nav.service_directory")} description={t("ws.sv.dir_sub")} />
      <Tabs value={tab} onChange={(v) => { setTab(v); setPage(1); }} options={[["browse", t("ws.sv.browse")], ["mine", t("ws.sv.my_requests")]]} />
      {tab === "browse" ? (
        <>
          <div className="ws-row" style={{ marginBottom: 16 }}>
            <Input className="search" style={{ maxWidth: 280 }} placeholder={t("ws.search_list")} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label={t("ws.search_list")} />
            <Seg value={cat} onChange={(v) => { setCat(v); setPage(1); }} options={[["", t("ws.all")], ...SERVICE_CATS.map((c) => [c, t(`ws.sv.cat_${c}`)])]} />
          </div>
          {list.loading && !rows.length ? <Skeleton /> : list.error ? <ErrorNote error={list.error} onRetry={list.reload} /> : rows.length ? (
            <div className="ws-grid c3">
              {rows.map((s) => (
                <Card key={s.id}>
                  <div className="ws-stack" style={{ gap: 8 }}>
                    <div className="ws-row"><Badge tone="info">{t(`ws.sv.cat_${s.category}`)}</Badge>{s.provider_verified && <Badge tone="ok">{t("ws.verified")}</Badge>}</div>
                    <div style={{ fontWeight: 600, fontSize: 16 }}>{s.title}</div>
                    <div className="ws-muted ws-small">{s.provider_name} · {s.district}</div>
                    {s.description && <p style={{ margin: 0 }}>{s.description}</p>}
                    <div className="ws-row" style={{ justifyContent: "space-between", marginTop: 8 }}>
                      <b className="ws-num">{priceLabel(t, s)}</b>
                      <Button size="sm" variant="primary" onClick={() => setRequesting(s)}>{t("ws.sv.request")}</Button>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          ) : <Card><Empty icon={Search} title={t("ws.sv.no_services")} text={t("ws.sv.no_services_text")} /></Card>}
        </>
      ) : (
        <Card pad={false}>
          <Table rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
            columns={[
              { key: "created_at", label: t("ws.date"), render: (r) => date(r.created_at) },
              { key: "service_title", label: t("ws.sv.service"), render: (r) => (<>{r.service_title}<span className="sub">{r.provider_name}</span></>) },
              { key: "status", label: t("ws.status"), render: (r) => (<><StatusBadge status={r.status} />{r.response_note && <span className="sub">{r.response_note}</span>}</>) },
            ]}
            empty={<Empty icon={Inbox} title={t("ws.sv.no_my_requests")} text={t("ws.sv.no_my_requests_text")} />} />
        </Card>
      )}
      <Pager data={list.data} page={page} setPage={setPage} />
      {requesting && <ServiceRequestModal service={requesting} onClose={() => setRequesting(null)} />}
    </>
  );
}
