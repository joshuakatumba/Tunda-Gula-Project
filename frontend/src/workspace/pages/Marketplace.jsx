import React, { useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ExternalLink, ImagePlus, Megaphone, Package, ShoppingCart, Star, FileText, Check as CheckIcon, X } from "../../icons";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { SELLER } from "../nav";
import ResourcePage, { FormModal, PlanLock } from "../ResourcePage";
import { FeeNote } from "../../components/FeeNote";
import Stock from "./Stock";
import Insights from "../../components/Insights";
import { RatingBadge } from "../../components/RatingBadge";
import {
  asList, Badge, Button, Card, clean, Empty, ErrorNote, Kpi, MiniChart, Modal, PageHeader, Pager, Skeleton, StatusBadge,
  Table, Tabs, date, num, plusDays, ugx, useFetch,
} from "../ui";

const CATEGORIES = ["Fruits", "Vegetables", "Cereals", "Legumes", "Tubers"];
const UNITS = ["kg", "bag", "bunch", "head", "tray"];
const INCOTERMS = ["EXW", "FCA", "FOB", "CIF", "DAP", "DDP"];
const DELIVERY = ["Motorcycle", "Motor truck", "Pickup"];

export default function Marketplace() {
  const { section } = useParams();
  if (section === "products") return <Products />;
  if (section === "stock") return <Stock />;
  if (section === "orders") return <Orders />;
  if (section === "quotations") return <Quotations />;
  if (section === "requests") return <BuyerRequests />;
  if (section === "insights") return <MarketInsights />;
  return <Analytics />;
}

/* ── where and when to sell (Premium) ─────────────────── */
function MarketInsights() {
  const { t } = useI18n();
  const { slug } = useOrg();
  return (
    <>
      <PageHeader title={t("ins.title")} description={t("ins.lead")} />
      <Insights org={slug} />
    </>
  );
}

/* ── products ─────────────────────────────────────────── */
function Products() {
  const { t } = useI18n();
  const { base, has } = useOrg();
  const fileRef = useRef(null);
  const [uploadFor, setUploadFor] = useState(null);
  const reloadRef = useRef(() => {});

  const fields = [
    { name: "name", label: t("ws.f.product_name"), required: true, full: true },
    { name: "category", label: t("ws.f.category"), type: "select", options: CATEGORIES, required: true },
    { name: "grade", label: t("ws.f.grade"), type: "select", options: ["A", "B", "C"] },
    { name: "quantity", label: t("ws.f.available_qty"), type: "number", required: true },
    { name: "unit", label: t("ws.f.unit"), type: "select", options: UNITS, required: true },
    { name: "price", label: t("ws.f.price_per_unit"), type: "number", hint: t("ws.f.price_hint") },
    { name: "min_order_qty", label: t("ws.f.moq"), type: "number" },
    { name: "price_on_request", label: t("ws.f.price_on_request"), type: "check", full: true },
    { name: "incoterm", label: t("ws.f.incoterm"), type: "select", options: INCOTERMS, hint: t("ws.f.incoterm_hint") },
    { name: "district", label: t("ws.f.district"), hint: t("ws.f.district_hint") },
    { name: "source_country", label: t("ws.f.country"), hint: t("ws.f.country_hint") },
    { name: "certifications", label: t("ws.f.certifications"), hint: t("ws.f.certifications_hint") },
    { name: "seasonality_months", label: t("ws.f.seasonality"), type: "months", hint: t("ws.f.seasonality_hint") },
    { name: "description", label: t("ws.f.description"), type: "textarea" },
    { name: "specs", label: t("ws.f.specs"), type: "specs", hint: t("ws.f.specs_hint") },
    { name: "is_active", label: t("ws.f.visible"), type: "check", full: true },
  ];
  const toPayload = (v) => {
    const out = clean(v);
    out.certifications = String(v.certifications || "").split(",").map((s) => s.trim()).filter(Boolean);
    out.specs = (v.specs || []).filter((s) => s.label && s.value);
    out.seasonality_months = v.seasonality_months || [];
    out.price = v.price_on_request && !v.price ? 0 : Number(v.price || 0);
    return out;
  };
  const fromRow = (r) => ({ ...r, certifications: (r.certifications || []).join(", "), specs: r.specs || [], seasonality_months: r.seasonality_months || [] });

  const onFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !uploadFor) return;
    const fd = new FormData();
    fd.append("thumbnail", file);
    try {
      await api.upload(`${base}/products/${uploadFor.id}/`, fd, "PATCH");
      toast.success(t("ws.photo_saved"));
      reloadRef.current();
    } catch (err) {
      toast.error(err.message);
    }
  };

  return (
    <>
      <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={onFile} />
      <ResourcePage
        endpoint="products" title={t("ws.nav.products")} description={t("ws.mk.products_sub")}
        feature="marketplace_selling" writeRoles={SELLER} createLabel={t("ws.quick.product")} emptyIcon={Package}
        emptyTitle={t("ws.mk.no_products")} emptyText={t("ws.mk.no_products_text")} deletable
        defaults={{ is_active: true, unit: "kg", incoterm: "EXW", source_country: "UG", min_order_qty: 1, seasonality_months: [], specs: [] }}
        fields={fields} toPayload={toPayload} fromRow={fromRow}
        filters={[{ name: "status", label: t("ws.all_statuses"), options: [["active", t("ws.visible")], ["hidden", t("ws.hidden")]] }]}
        columns={[
          { key: "name", label: t("ws.f.product_name"), render: (r) => (<>{r.name}<span className="sub">{r.category} · {t("ws.f.grade")} {r.grade}{r.batch_code ? ` · ${r.batch_code}` : ""}</span></>) },
          { key: "price", label: t("ws.f.price"), num: true, render: (r) => (r.price_on_request ? t("ws.on_request") : `${ugx(r.price)}/${r.unit}`) },
          { key: "quantity", label: t("ws.f.available_qty"), num: true, render: (r) => `${num(r.quantity)} ${r.unit}` },
          { key: "views_count", label: t("ws.views"), num: true, render: (r) => num(r.views_count) },
          { key: "status", label: t("ws.status"), render: (r) => (<div className="ws-row">{r.is_active ? <Badge tone="ok">{t("ws.visible")}</Badge> : <Badge>{t("ws.hidden")}</Badge>}{r.is_featured && <Badge tone="brand"><Star size={12} /> {t("ws.featured")}</Badge>}</div>) },
        ]}
        rowActions={(r, reload) => {
          reloadRef.current = reload;
          return (
            <>
              {r.slug && r.is_active && <Link to={`/market/p/${r.slug}`} target="_blank" className="ws-btn ghost sm icon" title={t("ws.view_public")} aria-label={t("ws.view_public")}><ExternalLink size={16} /></Link>}
              <Button size="sm" variant="ghost" icon={ImagePlus} title={t("ws.upload_photo")} aria-label={t("ws.upload_photo")} onClick={() => { setUploadFor(r); fileRef.current?.click(); }} />
              {has("featured_products") && !r.is_featured && r.is_active && (
                <Button size="sm" variant="ghost" icon={Star} title={t("ws.feature")} aria-label={t("ws.feature")} onClick={async () => {
                  try { await api.post(`${base}/products/${r.id}/feature/`); toast.success(t("ws.featured_toast")); reload(); } catch (e) { toast.error(e.message); }
                }} />
              )}
            </>
          );
        }}
      />
    </>
  );
}

/* ── orders ───────────────────────────────────────────── */
function Orders() {
  const { t } = useI18n();
  const { base, can } = useOrg();
  const [tab, setTab] = useState("sales");
  const [page, setPage] = useState(1);
  const [rating, setRating] = useState(null);
  const list = useFetch(`${base}/${tab === "sales" ? "sales-orders" : "purchase-orders"}/?page=${page}`);
  const rows = asList(list.data);
  const move = async (o, step) => {
    try { await api.post(`${base}/sales-orders/${o.id}/${step}/`); toast.success(t("ws.updated")); list.reload(); } catch (e) { toast.error(e.message); }
  };
  const columns = [
    { key: "id", label: "#", render: (o) => `ORD-${o.id}` },
    { key: "item_name", label: t("ws.f.product_name"), render: (o) => (<>{o.item_name}<span className="sub">{tab === "sales" ? o.buyer_name : o.seller_name}</span></>) },
    { key: "quantity", label: t("ws.f.quantity"), num: true, render: (o) => `${num(o.quantity)} ${o.unit}` },
    { key: "total", label: t("ws.total"), num: true, render: (o) => ugx(o.total) },
    { key: "status", label: t("ws.status"), render: (o) => <StatusBadge status={o.status} /> },
    { key: "placed_at", label: t("ws.date"), render: (o) => date(o.placed_at) },
  ];
  if (tab === "sales" && can(SELLER)) {
    columns.push({
      key: "_actions", label: "", render: (o) => (
        o.status === "placed" ? <Button size="sm" variant="primary" onClick={() => move(o, "accept")}>{t("ws.accept")}</Button>
          : o.status === "accepted" ? <Button size="sm" onClick={() => move(o, "dispatch")}>{t("ws.dispatch")}</Button>
            : o.status === "delivered" ? (o.buyer_rating
              ? <span className="ws-small ws-muted">{t("seller.rate_buyer_done", { stars: o.buyer_rating.stars })}</span>
              : <Button size="sm" icon={Star} onClick={() => setRating(o)}>{t("seller.rate_buyer")}</Button>) : null
      ),
    });
  }
  return (
    <>
      <PageHeader title={t("ws.nav.orders")} description={t("ws.mk.orders_sub")} />
      <Tabs value={tab} onChange={(v) => { setTab(v); setPage(1); }} options={[["sales", t("ws.mk.sales")], ["purchases", t("ws.mk.purchases")]]} />
      <Card pad={false}>
        <Table columns={columns} rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
          empty={<Empty icon={ShoppingCart} title={t(tab === "sales" ? "ws.mk.no_sales" : "ws.mk.no_purchases")} text={t(tab === "sales" ? "ws.mk.no_sales_text" : "ws.mk.no_purchases_text")}
            action={tab === "purchases" && <Link className="ws-btn primary sm" to="/market">{t("ws.browse_market")}</Link>} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>
      {rating && <FormModal title={t("seller.rate_buyer_title")} onClose={() => setRating(null)} submitLabel={t("seller.rate_buyer_submit")}
        intro={<><b>ORD-{rating.id} · {rating.item_name} · {rating.buyer_name}</b><p className="ws-small ws-muted" style={{ margin: "8px 0 0" }}>{t("seller.rate_buyer_hint")}</p></>}
        initial={{ stars: "", comment: "" }}
        fields={[
          { name: "stars", label: t("seller.rate_buyer_stars"), type: "select", required: true, full: true,
            options: [5, 4, 3, 2, 1].map((n) => [String(n), t(`seller.stars_${n}`)]) },
          { name: "comment", label: t("seller.rate_buyer_comment"), type: "textarea", hint: t("seller.rate_buyer_private") },
        ]}
        onSubmit={async (v) => {
          await api.post(`${base}/sales-orders/${rating.id}/rate-buyer/`, { stars: Number(v.stars), comment: v.comment || "" });
          toast.success(t("seller.rate_buyer_saved"));
          list.reload();
        }} />}
    </>
  );
}

/* ── quotations ───────────────────────────────────────── */
export function QuoteModal({ title, defaults = {}, onSubmit, onClose }) {
  const { t } = useI18n();
  return (
    <FormModal title={title} onClose={onClose} submitLabel={t("ws.send_quote")}
      initial={{ unit_price: "", quantity: defaults.quantity || "", valid_until: plusDays(14), incoterm: "EXW", notes: "" }}
      fields={[
        { name: "unit_price", label: t("ws.f.price_per_unit"), type: "number", required: true },
        { name: "quantity", label: t("ws.f.quantity"), type: "number" },
        { name: "valid_until", label: t("ws.f.valid_until"), type: "date", required: true },
        { name: "incoterm", label: t("ws.f.incoterm"), type: "select", options: INCOTERMS },
        { name: "notes", label: t("ws.f.notes"), type: "textarea" },
      ]}
      note={(v) => <FeeNote total={(Number(v.unit_price) || 0) * (Number(v.quantity) || Number(defaults.quantity) || 0)} />}
      onSubmit={(v) => onSubmit(clean(v))} />
  );
}

function Quotations() {
  const { t } = useI18n();
  const { base, slug, can } = useOrg();
  const [tab, setTab] = useState("received");
  const [quoting, setQuoting] = useState(null);
  const [accepting, setAccepting] = useState(null);
  const path = {
    received: `${base}/quotation-requests/`,
    sent: "/trade/quotations/?box=sent",
    mine: "/trade/quotations/",
    asked: "/trade/quotation-requests/?box=sent",
  }[tab];
  const list = useFetch(path);
  const rows = asList(list.data);

  const act = async (url, body) => {
    try { await api.post(url, body); toast.success(t("ws.updated")); list.reload(); } catch (e) { toast.error(e.message); }
  };

  const reqCols = [
    { key: "product_name", label: t("ws.f.product_name"), render: (r) => (<>{r.product_name}<span className="sub">{tab === "received" ? <>{r.buyer_name} · <RatingBadge rating={r.buyer_rating} who="buyer" style={{ fontSize: "inherit" }} /></> : r.seller_name}</span></>) },
    { key: "quantity", label: t("ws.f.quantity"), num: true, render: (r) => `${num(r.quantity)} ${r.unit}` },
    { key: "comment", label: t("ws.f.notes"), render: (r) => r.comment || "—" },
    { key: "status", label: t("ws.status"), render: (r) => <StatusBadge status={r.status} /> },
    { key: "created_at", label: t("ws.date"), render: (r) => date(r.created_at) },
    {
      key: "_actions", label: "", render: (r) => tab === "received" ? (can(SELLER) && ["open", "quoted"].includes(r.status) && (
        <div className="ws-row" style={{ justifyContent: "flex-end" }}>
          <Button size="sm" variant="primary" onClick={() => setQuoting(r)}>{t("ws.quote")}</Button>
          {r.status === "open" && <Button size="sm" variant="ghost" onClick={() => act(`/trade/quotation-requests/${r.id}/decline/`)}>{t("ws.decline")}</Button>}
        </div>
      )) : (["open", "quoted"].includes(r.status) && <Button size="sm" variant="ghost" onClick={() => act(`/trade/quotation-requests/${r.id}/cancel/`)}>{t("ws.cancel_request")}</Button>),
    },
  ];
  const quoteCols = [
    { key: "product_name", label: t("ws.f.product_name"), render: (q) => (<>{q.product_name}<span className="sub">{tab === "sent" ? q.buyer_name : <>{q.seller_name} · <RatingBadge rating={q.seller_rating} who="seller" style={{ fontSize: "inherit" }} /></>}</span></>) },
    { key: "quantity", label: t("ws.f.quantity"), num: true, render: (q) => `${num(q.quantity)} ${q.unit}` },
    { key: "unit_price", label: t("ws.f.price_per_unit"), num: true, render: (q) => ugx(q.unit_price) },
    { key: "total", label: t("ws.total"), num: true, render: (q) => ugx(q.total) },
    { key: "valid_until", label: t("ws.f.valid_until"), render: (q) => (<>{date(q.valid_until)}{q.is_expired && q.status === "pending" && <span className="sub">{t("ws.status.expired")}</span>}</>) },
    { key: "status", label: t("ws.status"), render: (q) => <StatusBadge status={q.is_expired && q.status === "pending" ? "expired" : q.status} /> },
    {
      key: "_actions", label: "", render: (q) => q.status !== "pending" ? (q.order ? <span className="ws-small ws-muted">ORD-{q.order}</span> : null) : tab === "mine" ? (
        !q.is_expired && <div className="ws-row" style={{ justifyContent: "flex-end" }}>
          <Button size="sm" variant="primary" icon={CheckIcon} onClick={() => setAccepting(q)}>{t("ws.accept")}</Button>
          <Button size="sm" variant="ghost" icon={X} onClick={() => act(`/trade/quotations/${q.id}/decline/`)}>{t("ws.decline")}</Button>
        </div>
      ) : <Button size="sm" variant="ghost" onClick={() => act(`/trade/quotations/${q.id}/withdraw/`)}>{t("ws.withdraw")}</Button>,
    },
  ];
  const isReq = tab === "received" || tab === "asked";
  return (
    <>
      <PageHeader title={t("ws.nav.quotations")} description={t("ws.mk.quotes_sub")} />
      <Tabs value={tab} onChange={setTab} options={[["received", t("ws.mk.q_received")], ["sent", t("ws.mk.q_sent")], ["mine", t("ws.mk.q_to_me")], ["asked", t("ws.mk.q_asked")]]} />
      <Card pad={false}>
        <Table columns={isReq ? reqCols : quoteCols} rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
          empty={<Empty icon={FileText} title={t("ws.mk.no_quotes")} text={t(`ws.mk.no_quotes_${tab}`)} />} />
      </Card>
      {quoting && <QuoteModal title={t("ws.quote_for", { x: quoting.product_name })} defaults={quoting} onClose={() => setQuoting(null)}
        onSubmit={async (v) => { await api.post(`/trade/quotation-requests/${quoting.id}/quote/`, v); toast.success(t("ws.quote_sent")); list.reload(); }} />}
      {accepting && <FormModal title={t("ws.accept_quote")} onClose={() => setAccepting(null)} submitLabel={t("ws.place_order")}
        initial={{ delivery_mode: "Motor truck" }}
        fields={[{ name: "delivery_mode", label: t("ws.f.delivery_mode"), type: "select", options: DELIVERY, required: true, full: true }]}
        onSubmit={async (v) => {
          await api.post(`/trade/quotations/${accepting.id}/accept/`, { ...v, buyer_org: slug });
          toast.success(t("ws.order_placed", { total: ugx(accepting.total) }));
          list.reload();
        }} />}
    </>
  );
}

/* ── buyer requests ───────────────────────────────────── */
function BuyerRequests() {
  const { t } = useI18n();
  const { slug, can } = useOrg();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("board");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(params.get("new") === "1");
  const [responding, setResponding] = useState(null);
  const [viewing, setViewing] = useState(null);
  const list = useFetch(`/trade/buyer-requests/?page=${page}${tab === "mine" ? "&mine=1" : ""}`);
  const rows = asList(list.data);
  const closeNew = () => { setCreating(false); if (params.get("new")) { params.delete("new"); setParams(params, { replace: true }); } };

  return (
    <>
      <PageHeader title={t("ws.nav.buyer_requests")} description={t("ws.mk.requests_sub")}
        actions={<Button variant="primary" icon={Megaphone} onClick={() => setCreating(true)}>{t("ws.quick.request")}</Button>} />
      <Tabs value={tab} onChange={(v) => { setTab(v); setPage(1); }} options={[["board", t("ws.mk.req_board")], ["mine", t("ws.mk.req_mine")]]} />
      <Card pad={false}>
        <Table rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
          columns={[
            { key: "product_name", label: t("ws.f.product_name"), render: (r) => (<>{r.product_name}<span className="sub">{r.buyer_name} · {r.category}</span></>) },
            { key: "quantity", label: t("ws.f.quantity"), num: true, render: (r) => `${num(r.quantity)} ${r.unit}` },
            { key: "target_price", label: t("ws.f.target_price"), num: true, render: (r) => (r.target_price ? `${ugx(r.target_price)}/${r.unit}` : "—") },
            { key: "district", label: t("ws.f.delivery_district"), render: (r) => r.district || "—" },
            { key: "deadline", label: t("ws.f.deadline"), render: (r) => date(r.deadline) },
            { key: "quotation_count", label: t("ws.quotes"), num: true },
            {
              key: "_actions", label: "", render: (r) => r.is_mine ? (
                <div className="ws-row" style={{ justifyContent: "flex-end" }}>
                  <Button size="sm" onClick={() => setViewing(r)}>{t("ws.view_quotes")}</Button>
                  {r.status === "open" && <Button size="sm" variant="ghost" onClick={async () => { await api.post(`/trade/buyer-requests/${r.id}/close/`); list.reload(); }}>{t("ws.close")}</Button>}
                </div>
              ) : can(SELLER) && <Button size="sm" variant="primary" onClick={() => setResponding(r)}>{t("ws.send_quote")}</Button>,
            },
          ]}
          empty={<Empty icon={Megaphone} title={t(tab === "mine" ? "ws.mk.no_my_requests" : "ws.mk.no_board")} text={t(tab === "mine" ? "ws.mk.no_my_requests_text" : "ws.mk.no_board_text")}
            action={<Button variant="primary" size="sm" onClick={() => setCreating(true)}>{t("ws.quick.request")}</Button>} />} />
        <Pager data={list.data} page={page} setPage={setPage} pageSize={24} />
      </Card>
      {creating && <FormModal title={t("ws.quick.request")} onClose={closeNew} submitLabel={t("ws.post")}
        initial={{ product_name: "", category: "Cereals", quantity: "", unit: "kg", district: "", target_price: "", deadline: plusDays(14), notes: "" }}
        fields={[
          { name: "product_name", label: t("ws.f.product_name"), required: true, full: true },
          { name: "category", label: t("ws.f.category"), type: "select", options: CATEGORIES, required: true },
          { name: "deadline", label: t("ws.f.deadline"), type: "date", required: true },
          { name: "quantity", label: t("ws.f.quantity"), type: "number", required: true },
          { name: "unit", label: t("ws.f.unit"), type: "select", options: UNITS, required: true },
          { name: "target_price", label: t("ws.f.target_price"), type: "number", hint: t("ws.f.target_price_hint") },
          { name: "district", label: t("ws.f.delivery_district") },
          { name: "notes", label: t("ws.f.requirements"), type: "textarea" },
        ]}
        onSubmit={async (v) => { await api.post("/trade/buyer-requests/", { ...clean(v), buyer_org: slug }); toast.success(t("ws.request_posted")); setTab("mine"); list.reload(); }} />}
      {responding && <QuoteModal title={t("ws.quote_for", { x: responding.product_name })} defaults={responding} onClose={() => setResponding(null)}
        onSubmit={async (v) => { await api.post(`/trade/buyer-requests/${responding.id}/respond/`, { ...v, seller_org: slug }); toast.success(t("ws.quote_sent")); list.reload(); }} />}
      {viewing && <RequestQuotes req={viewing} onClose={() => { setViewing(null); list.reload(); }} />}
    </>
  );
}

function RequestQuotes({ req, onClose }) {
  const { t } = useI18n();
  const { slug } = useOrg();
  const { data, loading, error, reload } = useFetch(`/trade/buyer-requests/${req.id}/quotations/`);
  const accept = async (q) => {
    try {
      await api.post(`/trade/quotations/${q.id}/accept/`, { buyer_org: slug, delivery_mode: "Motor truck" });
      toast.success(t("ws.order_placed", { total: ugx(q.total) }));
      reload();
    } catch (e) { toast.error(e.message); }
  };
  return (
    <FormModalShell title={t("ws.quotes_for", { x: req.product_name })} onClose={onClose}>
      {loading ? <Skeleton /> : error ? <ErrorNote error={error} onRetry={reload} /> : (data || []).length ? (
        <div className="ws-list">
          {data.map((q) => (
            <div key={q.id} className="ws-list-item" style={{ paddingLeft: 0, paddingRight: 0 }}>
              <div className="main">
                <div className="t">{q.seller_name} <RatingBadge rating={q.seller_rating} who="seller" /></div>
                <div className="s">{ugx(q.unit_price)} {t("per", { unit: q.unit })} · {num(q.quantity)} {q.unit} · {q.incoterm} · {t("ws.valid_until_d", { d: date(q.valid_until) })}</div>
                {q.notes && <div className="s">{q.notes}</div>}
              </div>
              <b className="ws-num">{ugx(q.total)}</b>
              {q.status === "pending" && !q.is_expired ? <Button size="sm" variant="primary" onClick={() => accept(q)}>{t("ws.accept")}</Button> : <StatusBadge status={q.is_expired && q.status === "pending" ? "expired" : q.status} />}
            </div>
          ))}
        </div>
      ) : <Empty title={t("ws.mk.no_quotes")} text={t("ws.mk.no_quotes_yet")} />}
    </FormModalShell>
  );
}

function FormModalShell({ title, onClose, children }) {
  return <Modal title={title} onClose={onClose} wide>{children}</Modal>;
}

/* ── analytics ────────────────────────────────────────── */
function Analytics() {
  const { t } = useI18n();
  const { base, has } = useOrg();
  const { data, loading, error, reload } = useFetch(has("analytics") ? `${base}/marketplace/analytics/` : null);
  if (!has("analytics")) {
    return <><PageHeader title={t("ws.nav.analytics")} description={t("ws.mk.analytics_sub")} /><PlanLock feature="analytics" whole /></>;
  }
  if (loading && !data) return <Skeleton rows={8} />;
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <PageHeader title={t("ws.nav.analytics")} description={t("ws.mk.analytics_sub")} />
      <div className="ws-grid k4">
        <Kpi label={t("ws.mk.k_views")} value={num(data.views_total)} sub={t("ws.mk.k_products", { n: data.products_active })} />
        <Kpi label={t("ws.mk.k_interest")} value={num(data.inquiries_30d + data.quotation_requests_30d)} sub={t("ws.mk.k_interest_sub", { i: data.inquiries_30d, q: data.quotation_requests_30d })} />
        <Kpi label={t("ws.mk.k_orders")} value={num(data.orders_30d)} sub={data.interest_to_order_pct === null ? t("ws.last_30") : t("ws.mk.k_conversion", { p: data.interest_to_order_pct })} />
        <Kpi label={t("ws.mk.k_delivered")} value={ugx(data.delivered_value_30d)} sub={t("ws.mk.k_pipeline", { v: ugx(data.pipeline_value_30d) })} />
      </div>
      <div className="ws-grid c2">
        <Card title={t("ws.mk.orders_by_month")}>
          <MiniChart data={data.orders_by_month.map((m) => ({ ...m, label: m.month.slice(5) }))} labelKey="label" valueKey="orders" />
        </Card>
        <Card title={t("ws.mk.top_products")} pad={false}>
          <Table rows={data.top_products} columns={[
            { key: "name", label: t("ws.f.product_name") },
            { key: "views", label: t("ws.views"), num: true, render: (p) => num(p.views) },
            { key: "rfqs", label: t("ws.mk.rfqs"), num: true },
            { key: "orders", label: t("ws.nav.orders"), num: true },
          ]} empty={<Empty icon={Package} title={t("ws.mk.no_products")} text={t("ws.mk.no_products_text")} />} />
        </Card>
      </div>
    </div>
  );
}
