import { useState, useCallback, useMemo, useEffect, useRef } from "react";
import { dshort } from "../utils/helpers";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { formatApiError } from "../utils/errorHandler";
import { clearCache } from "../utils/apiCache";
import Marketplace from "./Marketplace";
import ListingDetail from "./ListingDetail";
import PreOrders from "./PreOrders";
import MyOrders from "./MyOrders";
import PreorderModal from "./PreorderModal";
import RateModal from "./RateModal";
import { useNavigate } from "react-router-dom";
import { useI18n } from "../context/I18nContext";
export default function BuyerApp(props) {
  const { tab, onTabChange, listings, setListings, plans, setPlans, orders, setOrders, commission, say, pushSms, session, fetchData } = props;
  const { t, tp, tu } = useI18n();
  const navigate = useNavigate();
  const [open, setOpen] = useState(null);
  const [cart, setCart] = useState([]);
  const [preordering, setPreordering] = useState(null);
  const [rating, setRating] = useState(null);
  const [f, setF] = useState({ q: "", cat: "All", region: "All", district: "All", max: "", minRating: 0, sort: "relevance" });
  useEffect(() => {
    setOpen(null);
  }, [tab]);
  const myOrders = useMemo(() => orders.filter((o) => o.buyerId === `B-${session?.id}` || o.buyerId === "B-01"), [orders, session?.id]);
  const cartTotal = useMemo(() => cart.reduce((s, c) => s + c.qty * c.price, 0), [cart]);
  const addToCart = useCallback((l, qty) => {
    setCart((c) => {
      const has = c.find((x) => x.id === l.id);
      return has ? c.map((x) => x.id === l.id ? { ...x, qty: x.qty + qty } : x) : [...c, { ...l, qty }];
    });
    say(t("toast.added_basket", { qty, unit: tu(l.unit), name: tp(l.name) }), "success");
  }, [say, t, tp, tu]);
  // Buying goes through Request a quote (rule Q2): one request per product. The seller confirms the price,
  // the buyer accepts it and pays on the My quotes page.
  // One tap sends once; a product the seller refuses (for example below the minimum order) stays in the basket
  // with its reason shown, and the ones already sent leave it, so trying again never asks twice.
  const sending = useRef(false);
  const requestQuotes = useCallback(async () => {
    if (sending.current || !cart.length) return;
    sending.current = true;
    const failed = [];
    let sent = 0;
    for (const c of cart) {
      try {
        await api.post("/trade/quotation-requests/", { listing: Number(String(c.id).replace("L-", "")), quantity: c.qty });
        sent += 1;
      } catch (err) {
        failed.push(c);
        say(`${tp(c.name)}: ${formatApiError(err)}`, "error");
      }
    }
    sending.current = false;
    setCart(failed);
    if (sent) say(t("q.requested_title", { n: sent }), "success");
    if (!failed.length) {
      setOpen(null);
      navigate("/market/quotes");
    }
  }, [cart, say, t, tp, navigate]);
  const raiseDispute = useCallback(async (o, reason) => {
    try {
      const orderId = Number(String(o.id).replace("ORD-", "").replace("PRE-", ""));
      await api.post(ENDPOINTS.disputes, {
        order: orderId,
        reason,
        value: o.qty * o.price,
      });
      say(t("toast.dispute_submitted"), "success");
      if (fetchData) await fetchData();
    } catch (err) {
      say(formatApiError(err), "error");
      throw err;
    }
  }, [fetchData, say, t]);
  const placePreorder = useCallback(async (plan, qty, provider) => {
    try {
      const planId = String(plan.id).replace("H-", "");
      const res = await api.post(ENDPOINTS.preorder, {
        harvest_plan: Number(planId) || void 0,
        item_name: `${plan.name} (harvest ${dshort(plan.harvest)})`,
        quantity: qty,
        unit: plan.unit,
        price_per_unit: plan.price,
        deposit_percentage: plan.deposit
      });
      const depositAmount = Math.round(qty * plan.price * plan.deposit / 100);
      const buyerPhone = session?.phone || "0772000000";
      if (res && res.id) {
        await api.post(ENDPOINTS.initiate, {
          order: res.id,
          provider,
          phone: buyerPhone,
          amount: depositAmount
        });
      }
      setPreordering(null);
      say(t("toast.deposit_paid", { qty, unit: tu(plan.unit) }), "success");
      clearCache();
      if (fetchData) await fetchData();
      if (onTabChange) onTabChange("myorders");
    } catch (err) {
      say(formatApiError(err), "error");
    }
  }, [session, fetchData, say, onTabChange, t, tu]);
  const confirmReceipt = useCallback(async (o) => {
    try {
      const orderId = o.id.replace("ORD-", "");
      await api.post(ENDPOINTS.orderDeliver(orderId));
      if (fetchData) await fetchData();
      setRating(o);
    } catch (err) {
      say(formatApiError(err), "error");
    }
  }, [fetchData, say]);
  const handleRate = useCallback(async (data) => {
    try {
      const orderId = String(rating.id).replace("ORD-", "").replace("PRE-", "");
      const stars = typeof data === "number" ? data : data.stars;
      const comment = typeof data === "object" ? data.comment || "" : "";
      await api.post(ENDPOINTS.orderRate(orderId), { stars, comment });
      if (fetchData) await fetchData();
      setRating(null);
      say(t("toast.rated"), "success");
    } catch (err) {
      say(formatApiError(err), "error");
    }
  }, [rating, say, fetchData, t]);
  const openedListing = useMemo(() => {
    if (!open) return null;
    return listings.find((x) => x.id === open) || open;
  }, [open, listings]);
  const otherListings = useMemo(() => {
    if (!openedListing) return [];
    return listings.filter((x) => x.sellerId === openedListing.sellerId && x.id !== openedListing.id);
  }, [openedListing, listings]);
  return <>{tab === "browse" && (openedListing ? <ListingDetail
    l={openedListing}
    other={otherListings}
    onBack={() => setOpen(null)}
    onAdd={addToCart}
    onOpen={setOpen}
    cart={cart}
    cartTotal={cartTotal}
    onCheckout={requestQuotes}
  /> : <Marketplace
    f={f}
    setF={setF}
    onOpen={setOpen}
    onAdd={addToCart}
    cart={cart}
    cartTotal={cartTotal}
    onCheckout={requestQuotes}
  />)}{tab === "preorders" && <PreOrders plans={plans} t={t} onPreorder={setPreordering} />}{tab === "myorders" && <MyOrders orders={myOrders} onConfirm={confirmReceipt} onRate={setRating} onDispute={raiseDispute} />}{preordering && <PreorderModal plan={preordering} onClose={() => setPreordering(null)} onPay={placePreorder} />}{rating && <RateModal order={rating} onClose={() => setRating(null)} onSubmit={handleRate} />}</>;
}
