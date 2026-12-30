import React, { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  Heart, ImageOff, MapPin, MessageSquare, Minus, Plus, QrCode, ShieldCheck, ShoppingCart, Trash2, UserPlus, Bookmark,
  FileText, Eye, Megaphone, ChevronLeft, Check, X, Wallet,
} from "../icons";
import "../styles/cart.css";
import { PhotoHero } from "./PhotoHero";
import { toast } from "sonner";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { useSite } from "./SiteLayout";
import { FormModal } from "../workspace/ResourcePage";
import { FeeNote } from "../components/FeeNote";
import { PriceCompare } from "../components/RegionPicker";
import { sendRecTap } from "../utils/recs";
import { districtsOf, useRegions } from "../data/regions";
import { RatingBadge } from "../components/RatingBadge";
import {
  asList, Badge, Button, Card, clean, Empty, ErrorNote, Input, Pager, Seg, Select, Skeleton, Table, date, num, plusDays,
  ugx, useFetch,
} from "../workspace/ui";

const CATEGORIES = ["Fruits", "Vegetables", "Cereals", "Legumes", "Tubers"];
const INCOTERMS = ["EXW", "FCA", "FOB", "CIF", "DAP", "DDP"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DELIVERY = ["Motorcycle", "Motor truck", "Pickup"];

export function ProductCard({ p, onOpen }) {
  const { t } = useI18n();
  return (
    <Link to={`/market/p/${p.slug}`} className="mk-card" onClick={onOpen ? () => onOpen(p) : undefined}>
      <div className="mk-img">{p.thumbnail ? <img src={p.thumbnail} alt="" loading="lazy" /> : <ImageOff size={28} />}</div>
      <div className="mk-body">
        <div className="ws-row" style={{ gap: 4 }}>
          {p.is_featured && <Badge tone="brand">{t("ws.featured")}</Badge>}
          {p.certifications?.length > 0 && <Badge tone="ok">{p.certifications[0]}</Badge>}
        </div>
        <div className="mk-name">{p.name}</div>
        <div className="mk-price">{p.price_on_request ? t("ws.on_request") : <>{ugx(p.price)} <small> {t("per", { unit: p.unit })}</small></>}</div>
        {!p.price_on_request && <PriceCompare name={p.name} unit={p.unit} price={p.price} region={p.region} className="mk-meta" />}
        <div className="mk-meta">{t("mk.moq", { n: num(p.min_order_qty), unit: p.unit })} · {p.incoterm}</div>
        <div className="mk-meta" style={{ marginTop: "auto", paddingTop: 8 }}>{p.seller_name}{p.seller_verified && <ShieldCheck size={14} className="mk-verified" aria-label={t("mk.verified")} />} · {p.district}</div>
      </div>
    </Link>
  );
}

/* ── marketplace home + search ────────────────────────── */
export function MarketHome() {
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const rails = useFetch("/trade/rails/");
  const forYou = useFetch("/recs/for-you/");
  const filters = Object.fromEntries(params.entries());
  const searching = ["q", "category", "incoterm", "certified", "verified", "region", "district", "month", "sort", "page"].some((k) => filters[k]);
  const page = Number(filters.page || 1);
  const qs = new URLSearchParams(clean(filters)).toString();
  const results = useFetch(searching ? `/trade/products/?${qs}` : null);
  const [q, setQ] = useState(filters.q || "");
  const set = (k, v) => { const n = { ...filters, [k]: v }; if (!v) delete n[k]; if (k !== "page") delete n.page; setParams(n); };
  const regions = useRegions();
  const setRegion = (v) => {
    const n = { ...filters, region: v };
    if (!v) delete n.region;
    if (n.district && v && !districtsOf(regions, v).includes(n.district)) delete n.district;
    delete n.page;
    setParams(n);
  };

  return (
    <>
    <PhotoHero img="/images/stall.jpg" size="sm" title={t("mk.title")} text={t("ph.market.text")}>
      <Link to="/market/requests" className="ws-btn secondary"><Megaphone size={16} /> {t("mk.post_request")}</Link>
    </PhotoHero>
    <section className="site-sec" style={{ paddingTop: 32 }}>
      <form className="ws-row" style={{ marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); set("q", q.trim()); }}>
        <div style={{ flex: "1 1 320px" }}><Input className="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("mk.search_ph")} aria-label={t("mk.search_ph")} /></div>
        <div style={{ flex: "1 0 170px", maxWidth: 200 }}><Select value={filters.sort || ""} options={[["", t("mk.sort_new")], ["price", t("mk.sort_price_asc")], ["-price", t("mk.sort_price_desc")], ["popular", t("mk.sort_popular")]]} onChange={(e) => set("sort", e.target.value)} aria-label={t("mk.sort")} /></div>
        <Button variant="primary" onClick={() => set("q", q.trim())}>{t("ws.search")}</Button>
      </form>
      <div className="ws-row" style={{ marginBottom: 24 }}>
        <Seg value={filters.category || ""} onChange={(v) => set("category", v)} options={[["", t("ws.all")], ...CATEGORIES.map((c) => [c, t(`cat.${c}`)])]} />
        <PlaceFilter regions={regions} region={filters.region || ""} district={filters.district || ""} setRegion={setRegion} setDistrict={(v) => set("district", v)} />
        <div style={{ flex: "1 1 150px", maxWidth: 200 }}><Select value={filters.incoterm || ""} placeholder={t("mk.any_incoterm")} options={INCOTERMS} onChange={(e) => set("incoterm", e.target.value)} aria-label="Incoterm" /></div>
        <div style={{ flex: "1 1 150px", maxWidth: 200 }}><Select value={filters.month || ""} placeholder={t("mk.any_month")} options={MONTHS.map((m, i) => [String(i + 1), m])} onChange={(e) => set("month", e.target.value)} aria-label={t("mk.available_in")} /></div>
        <label className="ws-check"><input type="checkbox" checked={filters.certified === "1"} onChange={(e) => set("certified", e.target.checked ? "1" : "")} /> {t("mk.certified")}</label>
        <label className="ws-check"><input type="checkbox" checked={filters.verified === "1"} onChange={(e) => set("verified", e.target.checked ? "1" : "")} /> {t("mk.verified")}</label>
      </div>

      {searching ? (
        results.loading && !results.data ? <Skeleton rows={6} /> : results.error ? <ErrorNote error={results.error} onRetry={results.reload} /> : (
          <>
            <p className="ws-muted">{t("mk.n_results", { n: num(results.data?.count || 0) })}</p>
            {asList(results.data).length ? <div className="mk-grid">{asList(results.data).map((p) => <ProductCard key={p.id} p={p} />)}</div>
              : <Card><Empty title={t("mk.no_results")} text={t("mk.no_results_d")} action={<Link to="/market/requests" className="ws-btn primary sm">{t("mk.post_request")}</Link>} /></Card>}
            <Pager data={results.data} page={page} setPage={(n) => set("page", String(n))} pageSize={24} />
          </>
        )
      ) : rails.loading ? <Skeleton rows={6} /> : rails.error ? <ErrorNote error={rails.error} onRetry={rails.reload} /> : (
        <div className="ws-stack" style={{ gap: 48 }}>
          {forYou.data?.items?.length > 0 && <Rail title={t("mk.for_you")} items={forYou.data.items}
            onOpen={(p) => sendRecTap(forYou.data.rec_id, p)} />}
          {rails.data.featured.length > 0 && <Rail title={t("mk.featured")} items={rails.data.featured} />}
          <Rail title={t("mk.new")} items={rails.data.new} empty />
          {rails.data.open_requests > 0 && (
            <div className="ws-alert"><Megaphone size={16} style={{ marginTop: 2 }} /><span>{t("mk.open_requests", { n: rails.data.open_requests })}</span><Link to="/market/requests" className="ws-btn secondary sm">{t("mk.see_requests")}</Link></div>
          )}
        </div>
      )}
    </section>
    </>
  );
}

/** Region first, then district; the district list only shows districts of the chosen region. */
export function PlaceFilter({ regions, region, district, setRegion, setDistrict }) {
  const { t } = useI18n();
  return (
    <>
      <div style={{ flex: "1 1 150px", maxWidth: 200 }}><Select value={region} placeholder={t("common.any_region")} options={regions.map((r) => [r.slug, t(`common.region_${r.slug}`)])} onChange={(e) => setRegion(e.target.value)} aria-label={t("common.region")} /></div>
      <div style={{ flex: "1 1 150px", maxWidth: 200 }}><Select value={district} placeholder={t("common.any_district")} options={districtsOf(regions, region)} onChange={(e) => setDistrict(e.target.value)} aria-label={t("ws.f.district")} /></div>
    </>
  );
}

function Rail({ title, items, empty, onOpen }) {
  const { t } = useI18n();
  return (
    <div>
      <h2 className="ws-h2" style={{ fontSize: 20 }}>{title}</h2>
      {items.length ? <div className="mk-grid">{items.map((p) => <ProductCard key={p.id} p={p} onOpen={onOpen} />)}</div>
        : empty && <Card><Empty title={t("mk.empty")} text={t("mk.empty_d")} /></Card>}
    </div>
  );
}

/* ── product page ─────────────────────────────────────── */
export function ProductPage() {
  const { t } = useI18n();
  const { slug } = useParams();
  const navigate = useNavigate();
  const { requireAuth, refreshCart } = useSite();
  const { data: p, loading, error, reload } = useFetch(`/trade/products/${slug}/`);
  const [img, setImg] = useState(0);
  const [qty, setQty] = useState(0);
  const [modal, setModal] = useState(null);
  useEffect(() => { if (p) setQty(p.min_order_qty || 1); }, [p]);

  if (loading && !p) return <section className="site-sec"><Skeleton rows={8} /></section>;
  if (error) return <section className="site-sec"><ErrorNote error={error.status === 404 ? { message: t("mk.not_found") } : error} onRetry={reload} /></section>;
  const photos = [p.thumbnail, ...(p.photos || [])].filter(Boolean);
  const v = p.viewer || {};
  const toggle = (url, okKey) => requireAuth(async () => {
    try { await api.post(url); toast.success(t(okKey)); reload(); } catch (e) { toast.error(e.message); }
  });
  const addToCart = () => requireAuth(async () => {
    try { await api.post("/trade/cart/", { listing: p.id, quantity: qty }); toast.success(t("mk.added")); refreshCart(); reload(); } catch (e) { toast.error(e.message); }
  });

  return (
    <section className="site-sec" style={{ paddingTop: 32 }}>
      <div className="ws-small ws-muted" style={{ marginBottom: 16 }}><Link to="/market" className="ws-link-btn">{t("site.marketplace")}</Link> / {p.category}</div>
      <div className="ws-grid c2" style={{ gap: 48, alignItems: "start" }}>
        <div>
          <div className="mk-img" style={{ borderRadius: 14, border: "1px solid var(--g-200)" }}>{photos[img] ? <img src={photos[img]} alt={p.name} /> : <ImageOff size={40} />}</div>
          {photos.length > 1 && (
            <div className="ws-row" style={{ marginTop: 8 }}>
              {photos.map((ph, i) => <button key={i} onClick={() => setImg(i)} style={{ width: 64, height: 48, padding: 0, border: i === img ? "2px solid var(--brand)" : "1px solid var(--g-200)", borderRadius: 8, overflow: "hidden", cursor: "pointer" }}><img src={ph} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} /></button>)}
            </div>
          )}
        </div>
        <div className="ws-stack" style={{ gap: 16 }}>
          <div className="ws-row">{p.is_featured && <Badge tone="brand">{t("ws.featured")}</Badge>}{(p.certifications || []).map((c) => <Badge key={c} tone="ok">{c}</Badge>)}<Badge>{t("ws.f.grade")} {p.grade}</Badge></div>
          <h1 className="site-h2">{p.name}</h1>
          <div className="mk-price" style={{ fontSize: 24 }}>{p.price_on_request ? t("ws.on_request") : <>{ugx(p.price)} <small> {t("per", { unit: p.unit })}</small></>}</div>
          {!p.price_on_request && <PriceCompare name={p.name} unit={p.unit} price={p.price} region={p.region} />}
          <dl className="ws-dl">
            <dt>{t("mk.available")}</dt><dd>{num(p.quantity)} {p.unit}</dd>
            <dt>{t("ws.f.moq")}</dt><dd>{num(p.min_order_qty)} {p.unit}</dd>
            <dt>{t("ws.f.incoterm")}</dt><dd>{p.incoterm}</dd>
            <dt>{t("mk.origin")}</dt><dd>{p.district}, {p.source_country}</dd>
            <dt>{t("ws.f.seasonality")}</dt><dd>{p.seasonality_months?.length ? p.seasonality_months.map((m) => MONTHS[m - 1]).join(", ") : t("mk.all_year")}</dd>
            {p.trace_code && <><dt>{t("site.trace")}</dt><dd><Link to={`/trace/${p.trace_code}`} className="ws-link-btn"><QrCode size={14} style={{ verticalAlign: -2 }} /> {p.trace_code}</Link></dd></>}
          </dl>
          {v.is_seller ? <div className="ws-alert">{t("mk.your_product")}</div> : (
            <>
              {!p.price_on_request && (
                <div className="ws-row" style={{ flexWrap: "nowrap" }}>
                  <Button icon={Minus} onClick={() => setQty((q) => Math.max(p.min_order_qty, q - p.min_order_qty))} aria-label={t("mk.less")} />
                  <Input type="number" value={qty} min={p.min_order_qty} max={p.quantity} onChange={(e) => setQty(Number(e.target.value))} style={{ width: 120, textAlign: "center" }} aria-label={t("ws.f.quantity")} />
                  <Button icon={Plus} onClick={() => setQty((q) => Math.min(p.quantity, q + p.min_order_qty))} aria-label={t("mk.more")} />
                  <span className="ws-muted">{p.unit} · <b className="ws-num" style={{ color: "var(--g-900)" }}>{ugx(qty * p.price)}</b></span>
                </div>
              )}
              <div className="ws-row">
                <Button variant="primary" icon={FileText} onClick={() => requireAuth(() => setModal("rfq"))}>{t("mk.request_quote")}</Button>
                {!p.price_on_request && <Button variant="secondary" icon={ShoppingCart} onClick={addToCart}>{v.in_cart ? t("mk.add_more") : t("mk.add_to_cart")}</Button>}
              </div>
              <p className="ws-small ws-muted" style={{ margin: 0 }}>{t("q.how_it_works")}</p>
              <div className="ws-row">
                {["interested", "sample", "question"].map((k) => <Button key={k} size="sm" variant="ghost" onClick={() => requireAuth(() => setModal(k))}>{t(`ws.inquiry.${k}`)}</Button>)}
              </div>
            </>
          )}
          <div className="ws-row ws-muted ws-small"><Eye size={14} /> {t("ws.dash.views", { n: num(p.views) })} · <Heart size={14} /> {num(p.likes)}
            {!v.is_seller && <Button size="sm" variant="ghost" icon={Heart} onClick={() => toggle(`/trade/products/${p.slug}/like/`, v.liked ? "mk.unliked" : "mk.liked")} style={v.liked ? { color: "var(--danger)" } : undefined}>{v.liked ? t("mk.liked_btn") : t("mk.like")}</Button>}
          </div>
        </div>
      </div>

      <div className="ws-grid c2" style={{ marginTop: 48, gap: 24, alignItems: "start" }}>
        <div className="ws-stack" style={{ gap: 24 }}>
          {p.description && <Card title={t("ws.f.description")}><p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{p.description}</p></Card>}
          {p.specs?.length > 0 && (
            <Card title={t("ws.f.specs")}>
              <dl className="ws-dl">{p.specs.map((s) => <React.Fragment key={s.position}><dt>{s.label}</dt><dd>{s.value}</dd></React.Fragment>)}</dl>
            </Card>
          )}
        </div>
        <Card title={t("mk.supplier")}>
          <div className="ws-stack" style={{ gap: 8 }}>
            <div className="ws-row"><b style={{ fontSize: 16 }}>{p.seller.name}</b>{p.seller.is_verified && <Badge tone="ok"><ShieldCheck size={12} /> {t("ws.verified")}</Badge>}<RatingBadge rating={p.seller.rating} who="seller" /></div>
            <div className="ws-small ws-muted"><MapPin size={12} style={{ verticalAlign: -1 }} /> {p.seller.district || "—"} · {t("mk.since", { y: p.seller.member_since })} · {t("mk.n_products", { n: p.seller.products })} · {t("mk.n_followers", { n: p.seller.followers })}</div>
            {p.seller.description && <p style={{ margin: 0 }}>{p.seller.description}</p>}
            {!v.is_seller && (
              <div className="ws-row" style={{ marginTop: 8 }}>
                <Button size="sm" icon={UserPlus} variant={v.following ? "primary" : "secondary"} onClick={() => toggle(`/trade/suppliers/${p.seller.id}/follow/`, v.following ? "mk.unfollowed" : "mk.followed")}>{v.following ? t("mk.following") : t("mk.follow")}</Button>
                <Button size="sm" icon={Bookmark} variant={v.saved ? "primary" : "secondary"} onClick={() => toggle(`/trade/suppliers/${p.seller.id}/saved/`, v.saved ? "mk.unsaved" : "mk.saved")}>{v.saved ? t("mk.saved_btn") : t("mk.save")}</Button>
                <Button size="sm" icon={MessageSquare} variant="ghost" onClick={() => requireAuth(() => setModal("question"))}>{t("mk.contact")}</Button>
              </div>
            )}
          </div>
        </Card>
      </div>

      {p.related?.length > 0 && <div style={{ marginTop: 48 }}><Rail title={t("mk.related")} items={p.related} /></div>}

      {modal === "rfq" && <FormModal title={t("mk.request_quote_for", { x: p.name })} onClose={() => setModal(null)} submitLabel={t("mk.send_rfq")}
        initial={{ quantity: p.min_order_qty, comment: "" }}
        fields={[
          { name: "quantity", label: t("mk.qty_unit", { unit: p.unit }), type: "number", required: true, hint: t("mk.moq", { n: num(p.min_order_qty), unit: p.unit }), full: true },
          { name: "comment", label: t("mk.rfq_comment"), type: "textarea", hint: t("mk.rfq_comment_hint") },
        ]}
        onSubmit={async (vals) => {
          await api.post("/trade/quotation-requests/", { listing: p.id, ...clean(vals) });
          toast.success(t("mk.rfq_sent"), { action: { label: t("q.my_quotes"), onClick: () => navigate("/market/quotes") } });
        }} />}
      {modal && modal !== "rfq" && <FormModal title={`${t(`ws.inquiry.${modal}`)} · ${p.name}`} onClose={() => setModal(null)} submitLabel={t("ws.msg.send")}
        initial={{ message: "" }}
        fields={[
          { name: "message", label: t("mk.message"), type: "textarea", required: modal === "question", hint: t(`mk.inq_hint_${modal}`) },
        ]}
        onSubmit={async (vals) => {
          await api.post("/trade/inquiries/", { kind: modal, listing: p.id, ...clean(vals) });
          toast.success(t("mk.inquiry_sent"), { action: { label: t("ws.nav.messages"), onClick: () => navigate("/app") } });
        }} />}
    </section>
  );
}

/* ── cart ─────────────────────────────────────────────── */
export function Cart() {
  const { t } = useI18n();
  const { user, requireAuth, refreshCart } = useSite();
  const navigate = useNavigate();
  const { data, loading, error, reload } = useFetch(user ? "/trade/cart/" : null);
  const orgs = useFetch(user ? "/org/" : null);
  const [buyerOrg, setBuyerOrg] = useState("");
  const [busy, setBusy] = useState(false);
  const [placed, setPlaced] = useState(null);

  if (!user) return <section className="site-sec"><Card><Empty icon={ShoppingCart} title={t("mk.cart_signin")} action={<Button variant="primary" onClick={() => requireAuth(() => {})}>{t("nav.login")}</Button>} /></Card></section>;
  if (error) return <section className="site-sec"><ErrorNote error={error} onRetry={reload} /></section>;
  if (placed) {
    return (
      <section className="site-sec">
        <Card>
          <Empty icon={FileText} title={t("q.requested_title", { n: placed.count })} text={t("q.requested_text")}
            action={<div className="ws-row"><Link to="/market/quotes" className="ws-btn primary sm">{t("q.my_quotes")}</Link><Link to="/market" className="ws-btn secondary sm">{t("mk.keep_shopping")}</Link></div>} />
        </Card>
      </section>
    );
  }
  const update = async (item, quantity) => {
    try { await api.patch(`/trade/cart/${item.id}/`, { quantity }); reload(); } catch (e) { toast.error(e.message); }
  };
  const remove = async (item) => { await api.delete(`/trade/cart/${item.id}/`); reload(); refreshCart(); };
  const checkout = async () => {
    setBusy(true);
    try {
      const res = await api.post("/trade/cart/checkout/", buyerOrg ? { buyer_org: buyerOrg } : {});
      setPlaced(res);
      refreshCart();
    } catch (e) { toast.error(e.message); } finally { setBusy(false); }
  };
  const orgOptions = asList(orgs.data).map((o) => [o.slug, o.name]);

  if (!data) return <section className="site-sec"><Skeleton rows={6} /></section>;
  const items = (data.sellers || []).flatMap((g) => g.items.map((i) => ({ ...i, seller: g.seller })));
  return (
    <section className="site-sec cart" style={{ paddingTop: 32 }}>
      <div className="cart-head">
        <button className="cart-back" onClick={() => navigate(-1)} aria-label={t("ws.back")}><ChevronLeft size={20} /></button>
        <h1>{t("site.cart")}</h1>
        <span>{t("mk.cart_count", { n: items.length })}</span>
      </div>
      {!data.count ? <Card><Empty icon={ShoppingCart} title={t("mk.cart_empty")} action={<Link to="/market" className="ws-btn primary sm">{t("ws.browse_market")}</Link>} /></Card> : (
        <div className="cart-grid">
          <ul className="cart-list">
            {items.map((i) => {
              const min = Number(i.product.min_order_qty) || 1;
              return (
                <li key={i.id} className="cart-item">
                  <Link to={`/market/p/${i.product.slug}`} className="cart-img">{i.product.thumbnail ? <img src={i.product.thumbnail} alt="" onError={(e) => { e.currentTarget.style.display = "none"; }} /> : <ImageOff size={20} />}</Link>
                  <div className="cart-info">
                    <Link to={`/market/p/${i.product.slug}`} className="cart-name">{i.product.name}</Link>
                    <span className="cart-tag">{i.product.unit}</span>
                    <b className="cart-price">{ugx(i.line_total)}</b>
                  </div>
                  <div className="cart-qty">
                    <button onClick={() => (i.quantity - 1 < min ? remove(i) : update(i, i.quantity - 1))} aria-label={i.quantity - 1 < min ? t("ws.delete") : "-"}>{i.quantity - 1 < min ? <Trash2 size={16} /> : <Minus size={16} />}</button>
                    <span>{i.quantity}</span>
                    <button onClick={() => update(i, i.quantity + 1)} aria-label="+"><Plus size={16} /></button>
                  </div>
                </li>
              );
            })}
          </ul>
          <div className="cart-side">
            <div className="cart-sum">
              {orgOptions.length > 0 && <label className="ws-field"><span>{t("mk.buy_as")}</span><Select value={buyerOrg} placeholder={t("mk.myself")} onChange={(e) => setBuyerOrg(e.target.value)} options={orgOptions} /></label>}
              <div className="cart-line"><span>{t("mk.sellers_n", { n: data.sellers.length })}</span><span className="cart-pill">{t("mk.agreed_later")}</span></div>
              <div className="cart-line cart-total"><span>{t("q.estimate")}</span><b>{ugx(data.total)}</b></div>
              <p className="ws-small ws-muted" style={{ margin: 0 }}>{t("q.cart_hint")}</p>
            </div>
            <button className="cart-go" disabled={busy} onClick={checkout}>{busy ? "…" : t("q.request_quotes")}</button>
          </div>
        </div>
      )}
    </section>
  );
}

/* ── public buyer requests ────────────────────────────── */
export function PublicRequests() {
  const { t } = useI18n();
  const { user, requireAuth } = useSite();
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [quoting, setQuoting] = useState(null);
  const regions = useRegions();
  const [place, setPlace] = useState({ region: "", district: "" });
  const placeQs = new URLSearchParams(clean(place)).toString();
  const list = useFetch(user ? `/trade/buyer-requests/?page=${page}${placeQs ? `&${placeQs}` : ""}` : null);
  const setRegion = (region) => { setPage(1); setPlace((p) => ({ region, district: region && !districtsOf(regions, region).includes(p.district) ? "" : p.district })); };
  const setDistrict = (district) => { setPage(1); setPlace((p) => ({ ...p, district })); };
  return (
    <>
    <PhotoHero img="/images/farmers.jpg" size="sm" title={t("site.buyer_requests")} text={t("ph.requests.text")}>
      <Button variant="primary" icon={Megaphone} onClick={() => requireAuth(() => setCreating(true))}>{t("mk.post_request")}</Button>
    </PhotoHero>
    <section className="site-sec" style={{ paddingTop: 32 }}>
      {!user ? <Card><Empty icon={Megaphone} title={t("mk.requests_signin")} text={t("mk.requests_signin_d")} action={<Button variant="primary" onClick={() => requireAuth(() => {})}>{t("nav.login")}</Button>} /></Card> : (
        <>
        <div className="ws-row" style={{ marginBottom: 16 }}><PlaceFilter regions={regions} region={place.region} district={place.district} setRegion={setRegion} setDistrict={setDistrict} /></div>
        <Card pad={false}>
          <Table rows={asList(list.data)} loading={list.loading} error={list.error} onRetry={list.reload}
            columns={[
              { key: "product_name", label: t("ws.f.product_name"), render: (r) => (<>{r.product_name}<span className="sub">{r.buyer_name} · {r.category}</span></>) },
              { key: "quantity", label: t("ws.f.quantity"), num: true, render: (r) => `${num(r.quantity)} ${r.unit}` },
              { key: "target_price", label: t("ws.f.target_price"), num: true, render: (r) => (r.target_price ? ugx(r.target_price) : "—") },
              { key: "district", label: t("ws.f.delivery_district"), render: (r) => r.district || "—" },
              { key: "deadline", label: t("ws.f.deadline"), render: (r) => date(r.deadline) },
              { key: "_actions", label: "", render: (r) => (r.is_mine ? <Badge tone="brand">{t("mk.yours", { n: r.quotation_count })}</Badge> : <Button size="sm" variant="primary" onClick={() => setQuoting(r)}>{t("ws.send_quote")}</Button>) },
            ]}
            empty={<Empty icon={Megaphone} title={t("ws.mk.no_board")} text={t("ws.mk.no_board_text")} />} />
          <Pager data={list.data} page={page} setPage={setPage} pageSize={24} />
        </Card>
        </>
      )}
      {creating && <FormModal title={t("mk.post_request")} onClose={() => setCreating(false)} submitLabel={t("ws.post")}
        initial={{ product_name: "", category: "Cereals", quantity: "", unit: "kg", district: "", target_price: "", deadline: plusDays(14), notes: "" }}
        fields={[
          { name: "product_name", label: t("ws.f.product_name"), required: true, full: true },
          { name: "category", label: t("ws.f.category"), type: "select", options: CATEGORIES, required: true },
          { name: "deadline", label: t("ws.f.deadline"), type: "date", required: true },
          { name: "quantity", label: t("ws.f.quantity"), type: "number", required: true },
          { name: "unit", label: t("ws.f.unit"), type: "select", options: ["kg", "bag", "bunch", "head", "tray"], required: true },
          { name: "target_price", label: t("ws.f.target_price"), type: "number" },
          { name: "district", label: t("ws.f.delivery_district") },
          { name: "notes", label: t("ws.f.requirements"), type: "textarea" },
        ]}
        onSubmit={async (v) => { await api.post("/trade/buyer-requests/", clean(v)); toast.success(t("ws.request_posted")); list.reload(); }} />}
      {quoting && <FormModal title={t("ws.quote_for", { x: quoting.product_name })} onClose={() => setQuoting(null)} submitLabel={t("ws.send_quote")}
        initial={{ unit_price: "", quantity: quoting.quantity, valid_until: plusDays(14), incoterm: "EXW", notes: "" }}
        fields={[
          { name: "unit_price", label: t("ws.f.price_per_unit"), type: "number", required: true },
          { name: "quantity", label: t("ws.f.quantity"), type: "number" },
          { name: "valid_until", label: t("ws.f.valid_until"), type: "date", required: true },
          { name: "incoterm", label: t("ws.f.incoterm"), type: "select", options: INCOTERMS },
          { name: "notes", label: t("ws.f.notes"), type: "textarea" },
        ]}
        note={(v) => <FeeNote total={(Number(v.unit_price) || 0) * (Number(v.quantity) || quoting.quantity)} />}
        onSubmit={async (v) => { await api.post(`/trade/buyer-requests/${quoting.id}/respond/`, clean(v)); toast.success(t("ws.quote_sent")); list.reload(); }} />}
    </section>
    </>
  );
}


/* ── my quotes: accept a quote, then pay (money is held until delivery) ── */
const PAY_PROVIDERS = [["MTN", "MTN Mobile Money"], ["Airtel", "Airtel Money"]];

export function MyQuotes() {
  const { t } = useI18n();
  const { user, requireAuth } = useSite();
  const [tab, setTab] = useState("quotes");
  const quotes = useFetch(user ? "/trade/quotations/" : null);
  const reqs = useFetch(user && tab === "requests" ? "/trade/quotation-requests/" : null);
  const orgs = useFetch(user ? "/org/" : null);
  const [accepting, setAccepting] = useState(null);
  const [paying, setPaying] = useState(null);

  if (!user) return <section className="site-sec"><Card><Empty icon={FileText} title={t("q.signin")} action={<Button variant="primary" onClick={() => requireAuth(() => {})}>{t("nav.login")}</Button>} /></Card></section>;
  const orgOptions = asList(orgs.data).map((o) => [o.slug, o.name]);
  const decline = async (q) => {
    try { await api.post(`/trade/quotations/${q.id}/decline/`); toast.success(t("q.declined")); quotes.reload(); } catch (e) { toast.error(e.message); }
  };
  const cancel = async (r) => {
    try { await api.post(`/trade/quotation-requests/${r.id}/cancel/`); reqs.reload(); } catch (e) { toast.error(e.message); }
  };
  const list = asList(quotes.data);

  return (
    <section className="site-sec" style={{ paddingTop: 32 }}>
      <div className="cart-head"><h1>{t("q.my_quotes")}</h1></div>
      <Seg value={tab} onChange={setTab} options={[["quotes", t("q.tab_quotes")], ["requests", t("q.tab_requests")]]} />
      <div style={{ marginTop: 16 }}>
        {tab === "quotes" && (quotes.error ? <ErrorNote error={quotes.error} onRetry={quotes.reload} /> : !quotes.data ? <Skeleton rows={4} /> : !list.length
          ? <Card><Empty icon={FileText} title={t("q.none")} text={t("q.none_text")} action={<Link to="/market" className="ws-btn primary sm">{t("ws.browse_market")}</Link>} /></Card>
          : <ul className="quote-list">{list.map((q) => (
            <li key={q.id} className={`quote-card q-${q.status}${q.is_expired ? " q-expired" : ""}`}>
              <div className="quote-main">
                <b className="quote-name">{q.product_name}</b>
                <span className="ws-small ws-muted">{q.seller_name} · <RatingBadge rating={q.seller_rating} who="seller" style={{ fontSize: "inherit" }} /></span>
                <span className="ws-small">{num(q.quantity)} {q.unit} · {ugx(q.unit_price)} {t("per", { unit: q.unit })}</span>
                <span className="ws-small ws-muted">{q.is_expired && q.status === "pending" ? t("q.expired") : t("ws.valid_until_d", { d: date(q.valid_until) })}</span>
              </div>
              <div className="quote-side">
                <b className="quote-total ws-num">{ugx(q.total)}</b>
                {q.status === "pending" && !q.is_expired && (
                  <div className="ws-row">
                    <Button size="sm" variant="ghost" icon={X} onClick={() => decline(q)}>{t("ws.decline")}</Button>
                    <Button size="sm" variant="primary" icon={Check} onClick={() => setAccepting(q)}>{t("q.accept")}</Button>
                  </div>
                )}
                {q.status === "accepted" && q.order && <PayButton orderId={q.order} onPay={setPaying} />}
                {q.status !== "pending" && q.status !== "accepted" && <Badge>{t(`q.status_${q.status}`)}</Badge>}
              </div>
            </li>
          ))}</ul>)}
        {tab === "requests" && (reqs.error ? <ErrorNote error={reqs.error} onRetry={reqs.reload} /> : !reqs.data ? <Skeleton rows={4} /> : !asList(reqs.data).length
          ? <Card><Empty icon={FileText} title={t("q.no_requests")} /></Card>
          : <ul className="quote-list">{asList(reqs.data).map((r) => (
            <li key={r.id} className="quote-card">
              <div className="quote-main">
                <b className="quote-name">{r.product_name}</b>
                <span className="ws-small ws-muted">{r.seller_name}</span>
                <span className="ws-small">{num(r.quantity)} {r.unit} · {date(r.created_at)}</span>
              </div>
              <div className="quote-side">
                <Badge tone={r.status === "quoted" ? "brand" : undefined}>{t(`q.req_${r.status}`)}</Badge>
                {(r.status === "open" || r.status === "quoted") && <Button size="sm" variant="ghost" onClick={() => cancel(r)}>{t("ws.cancel")}</Button>}
              </div>
            </li>
          ))}</ul>)}
      </div>

      {accepting && <FormModal title={t("q.accept_title", { x: accepting.product_name })} onClose={() => setAccepting(null)} submitLabel={t("q.accept")}
        intro={<p className="ws-muted" style={{ margin: 0 }}>{t("q.accept_intro", { total: ugx(accepting.total) })}</p>}
        initial={{ delivery_mode: "Motor truck", buyer_org: "" }}
        fields={[
          { name: "delivery_mode", label: t("ws.f.delivery_mode"), type: "select", options: DELIVERY, required: true },
          ...(orgOptions.length ? [{ name: "buyer_org", label: t("mk.buy_as"), type: "select", options: orgOptions, placeholder: t("mk.myself") }] : []),
        ]}
        onSubmit={async (v) => {
          const res = await api.post(`/trade/quotations/${accepting.id}/accept/`, clean(v));
          quotes.reload();
          setPaying(res.order);
        }} />}
      {paying && <PayModal order={paying} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); quotes.reload(); }} />}
    </section>
  );
}

function PayButton({ orderId, onPay }) {
  const { t } = useI18n();
  const { data } = useFetch(`/orders/${orderId}/`);
  if (!data) return null;
  if (data.is_paid) return <Badge tone="ok">{t("q.paid")}</Badge>;
  return <Button size="sm" variant="primary" icon={Wallet} onClick={() => onPay(data)}>{t("q.pay", { amount: ugx(data.total + (data.delivery_fee || 0)) })}</Button>;
}

function PayModal({ order, onClose, onPaid }) {
  const { t } = useI18n();
  const { user } = useSite();
  const amount = order.total + (order.delivery_fee || 0);
  return (
    <FormModal title={t("q.pay_title")} onClose={onClose} submitLabel={t("q.pay", { amount: ugx(amount) })}
      intro={<div className="ws-stack" style={{ gap: 4 }}>
        <span>{order.item_name} · {num(order.quantity)} {order.unit}</span>
        <span className="ws-muted ws-small">{t("q.goods")} {ugx(order.total)} · {t("q.delivery")} {ugx(order.delivery_fee || 0)}</span>
        <b className="ws-num" style={{ fontSize: 20 }}>{ugx(amount)}</b>
        <span className="ws-small ws-muted">{t("q.held_note")}</span>
      </div>}
      initial={{ provider: "MTN", phone: user?.phone || "" }}
      fields={[
        { name: "provider", label: t("q.pay_with"), type: "select", options: PAY_PROVIDERS, required: true },
        { name: "phone", label: t("auth.phone"), required: true, placeholder: "0772 000 000" },
      ]}
      onSubmit={async (v) => {
        await api.post("/payments/initiate/", { order: order.id, provider: v.provider, phone: v.phone, amount });
        toast.success(t("q.pay_sent"));
        onPaid();
      }} />
  );
}
