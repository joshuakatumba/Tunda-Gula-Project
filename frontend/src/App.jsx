import React, { useState, useEffect, useCallback, useMemo, Suspense } from "react";
import "./styles/tundagula.css";
import "./styles/topbar-brand.css";
import "./styles/details.css";
import { Toaster, toast } from "sonner";
import { typeLabel } from "./utils/helpers";
import { useAuth } from "./context/AuthContext";
import { useI18n } from "./context/I18nContext";
import { api } from "./api/client";
import { ENDPOINTS } from "./api/endpoints";
import { PriceRail } from "./components/PriceRail";
import { MobileNav } from "./components/MobileNav";
import { BottomNav } from "./components/BottomNav";
import { ProfileModal } from "./components/ProfileModal";
import { User, LayoutGrid, Store } from "./icons";
import { AccountMenu } from "./components/AccountMenu";
import { LanguageMenu } from "./components/LanguageMenu";
import { UpgradeSheet } from "./components/UpgradeSheet";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { routeName, setActivityEnabled, track } from "./utils/activity";
import SiteLayout, { useSite } from "./public/SiteLayout";
const Landing = React.lazy(() => import("./landing/Landing"));
const Auth = React.lazy(() => import("./auth/Auth"));
const BuyerApp = React.lazy(() => import("./buyer/BuyerApp"));
const SellerApp = React.lazy(() => import("./seller/SellerApp"));
const AdminApp = React.lazy(() => import("./admin/AdminApp"));
const LazyFallback = () => (
  <div className="shell" style={{ padding: "24px 16px" }}>
    <div className="skeleton" style={{ width: 180, height: 26, marginBottom: 20 }} />
    <div style={{ display: "grid", gap: 14, gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))" }}>
      {[1, 2, 3, 4].map((i) => (
        <div key={i} className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="skeleton" style={{ height: 120, borderRadius: 0 }} />
          <div style={{ padding: 12, display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="skeleton" style={{ width: "70%", height: 14 }} />
            <div className="skeleton" style={{ width: "45%", height: 12 }} />
          </div>
        </div>
      ))}
    </div>
  </div>
);
import { Button } from "./components/ui/Button";
function LegacyApp() {
  const navigate = useNavigate();
  const { user, logout, loading: authLoading } = useAuth();
  const { t } = useI18n();
  const [screen, setScreen] = useState("landing");
  const [auth, setAuth] = useState(null);
  const [tab, setTab] = useState("browse");
  const [listings, setListings] = useState([]);
  const [plans, setPlans] = useState([]);
  const [orders, setOrders] = useState([]);
  const [pending, setPending] = useState([]);
  const [disputes, setDisputes] = useState([]);
  const [commission, setCommission] = useState(7);
  const [depositDefault, setDepositDefault] = useState(30);
  const [sms, setSms] = useState([
    { to: "Seller \xB7 David Ssemakula", text: "Order ORD-5514 paid. 200 kg sweet potatoes for Kampala Fresh Mart. Call 0772\u2022\u2022882." },
    { to: "Buyer \xB7 Nakato Catering", text: "Green peppers harvest moved to 12 Aug. Your 180 kg reservation stands." }
  ]);
  const [profileOpen, setProfileOpen] = useState(false);
  useEffect(() => {
    document.documentElement.removeAttribute("data-theme");
    localStorage.removeItem("tg-theme");
  }, []);
  const say = (m, type = "default") => {
    if (type === "error") toast.error(m, { duration: 3000 });
    else if (type === "success") toast.success(m, { duration: 2500 });
    else toast(m, { duration: 2500 });
  };
  const pushSms = (to, text) => setSms((s) => [{ to, text }, ...s].slice(0, 8));
  const [dataLoading, setDataLoading] = useState(false);
  const fetchData = useCallback(async () => {
    setDataLoading(true);
    try {
      const listingsRes = await api.get(ENDPOINTS.listings);
      const apiListings = listingsRes.results || listingsRes;
      if (Array.isArray(apiListings)) {
        setListings(apiListings.map((l) => ({
          id: `L-${l.id}`,
          seller: l.seller_name,
          sellerId: `S-${l.seller}`,
          sellerType: "",
          district: l.district,
          cat: l.category,
          name: l.name,
          qty: l.quantity,
          unit: l.unit,
          price: l.price,
          rating: l.seller_rating || 0,
          ratings: l.seller_rating_count || 0,
          verified: l.seller_verified,
          top: l.seller_rating >= 4.5 && l.seller_rating_count >= 5,
          voice: l.voice_duration || 0,
          photos: l.photo_count || 0,
          thumbnail: l.thumbnail || null,
          photos_data: l.photos || [],
          ref: Math.round(l.price * 1.06),
          note: l.description || ""
        })));
      }
    } catch {
    }
    try {
      const plansRes = await api.get(ENDPOINTS.plans);
      const apiPlans = plansRes.results || plansRes;
      if (Array.isArray(apiPlans)) {
        setPlans(apiPlans.map((p) => ({
          id: `H-${p.id}`,
          seller: p.seller_name,
          sellerId: `S-${p.seller}`,
          district: p.district,
          cat: p.category,
          name: p.name,
          planted: p.date_planted,
          harvest: p.expected_harvest,
          qty: p.quantity,
          reserved: p.reserved,
          unit: p.unit,
          price: p.price,
          deposit: p.deposit_percentage
        })));
      }
    } catch {
    }
    if (!user) return;
    try {
      const ordersRes = await api.get(ENDPOINTS.orders);
      const apiOrders = ordersRes.results || ordersRes;
      if (Array.isArray(apiOrders)) {
        setOrders(apiOrders.map((o) => ({
          id: `ORD-${o.id}`,
          type: o.order_type,
          buyer: o.buyer_name,
          buyerId: `B-${o.buyer}`,
          sellerId: `S-${o.seller}`,
          seller: o.seller_name,
          item: o.item_name,
          qty: o.quantity,
          unit: o.unit,
          price: o.price_per_unit,
          status: o.status,
          mode: o.delivery_mode || "Motorcycle",
          paid: true,
          provider: "MTN",
          rated: !!o.rating,
          stars: o.rating?.stars,
          buyerStars: o.buyer_rating?.stars,
          placed: o.placed_at,
          depositPct: o.deposit_percentage,
          thumbnail: o.thumbnail || null,
          cat: o.category || "Vegetables"
        })));
      }
    } catch {
    }
    if (user.role === "admin") {
      try {
        const pendingRes = await api.get(ENDPOINTS.pending);
        const apiPending = pendingRes.results || pendingRes;
        if (Array.isArray(apiPending)) {
          setPending(apiPending.map((s) => ({
            id: `S-${s.id}`,
            name: s.name,
            type: s.seller_type,
            nin: s.nin,
            phone: s.phone,
            district: s.district,
            ninMatch: s.nin_match,
            otp: s.otp_verified,
            gps: s.gps_pinned,
            submitted: s.verification_submitted_at
          })));
        }
      } catch {
      }
      try {
        const disputesRes = await api.get(ENDPOINTS.disputes);
        const apiDisputes = disputesRes.results || disputesRes;
        if (Array.isArray(apiDisputes)) {
          setDisputes(apiDisputes.map((d) => ({
            id: `D-${d.id}`,
            order: `ORD-${d.order}`,
            raisedBy: `${d.raised_by_role} \xB7 ${d.raised_by_name}`,
            reason: d.reason,
            value: d.value,
            opened: d.opened_at,
            status: d.status
          })));
        }
      } catch {
      }
      try {
        const settings = await api.get(ENDPOINTS.settings);
        if (settings.commission_rate) setCommission(Number(settings.commission_rate));
        if (settings.default_deposit_percentage) setDepositDefault(settings.default_deposit_percentage);
      } catch {
      }
    }
    setDataLoading(false);
  }, [user]);
  useEffect(() => {
    if (authLoading) return;
    if (user) {
      setScreen("app");
      setTab(user.role === "buyer" ? "browse" : user.role === "seller" ? "home" : "overview");
      fetchData();
    } else {
      setScreen("landing");
    }
  }, [user, authLoading, fetchData]);
  useEffect(() => {
    if (screen === "landing") track("page", "/");
    else if (screen === "app" && user && user.role !== "admin") track("page", `app/${tab}`);
  }, [screen, tab, user]);
  const handleTabChange = (newTab) => {
    setTab(newTab);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const signIn = (u) => {
    setAuth(null);
    const displayName = u?.name || user?.name || "";
    say(t("toast.welcome", { name: displayName }), "success");
  };
  const signOut = () => {
    logout();
    setScreen("landing");
    say(t("nav.logged_out"));
  };
  const SIDEBAR_NAV = {
    buyer: [
      { id: "browse", label: t("nav.browse"), icon: "bx-store-alt" },
      { id: "myorders", label: t("nav.myorders"), icon: "bx-receipt" },
      { id: "preorders", label: t("nav.harvest"), icon: "bx-calendar" }
    ],
    seller: [
      { id: "listings", label: t("nav.listings"), icon: "bx-store-alt" },
      { id: "stock", label: t("nav.stock"), icon: "bx-box" },
      { id: "sorders", label: t("nav.orders"), icon: "bx-package" },
      { id: "home", label: t("nav.overview"), icon: "bx-home-alt-2" },
      { id: "records", label: t("nav.records"), icon: "bx-book-open" },
      { id: "prices", label: t("nav.prices"), icon: "bx-line-chart" },
      { id: "insights", label: t("nav.insights"), icon: "bx-map" }
    ],
    admin: [
      { id: "verify", label: t("nav.verify"), icon: "bx-check-shield" },
      { id: "disputes", label: t("nav.disputes"), icon: "bx-error-circle" },
      { id: "overview", label: t("nav.overview"), icon: "bx-pie-chart-alt-2" },
      { id: "acontrol", label: t("nav.control"), icon: "bx-grid-alt" },
      { id: "accounts", label: t("nav.accounts"), icon: "bx-group" },
      { id: "orgs", label: t("nav.orgs"), icon: "bx-buildings" },
      { id: "aactivity", label: t("nav.activity"), icon: "bx-search" },
      { id: "adelivery", label: t("nav.delivery"), icon: "bx-map" },
      { id: "areports", label: t("nav.reports"), icon: "bx-bar-chart-alt-2" }
    ]
  };
  const BOTTOM_NAV = {
    buyer: {
      tabs: [
        { id: "browse", label: t("nav.browse"), icon: "bx-store-alt" },
        { id: "myorders", label: t("nav.myorders"), icon: "bx-receipt" },
        { id: "preorders", label: t("nav.harvest"), icon: "bx-calendar" }
      ]
    },
    seller: {
      tabs: [
        { id: "home", label: t("nav.home"), icon: "bx-home-alt-2" },
        { id: "listings", label: t("nav.sell"), icon: "bx-store-alt" },
        { id: "sorders", label: t("nav.orders"), icon: "bx-package" },
        { id: "records", label: t("nav.money"), icon: "bx-wallet" }
      ],
      moreTabs: [
        { id: "stock", label: t("nav.stock"), icon: "bx-box" },
        { id: "payouts", label: t("nav.payouts"), icon: "bx-receipt" },
        { id: "prices", label: t("nav.prices"), icon: "bx-line-chart" },
        { id: "insights", label: t("nav.insights"), icon: "bx-map" }
      ]
    },
    admin: {
      tabs: [
        { id: "verify", label: t("nav.verify"), icon: "bx-check-shield" },
        { id: "disputes", label: t("nav.disputes"), icon: "bx-error-circle" },
        { id: "overview", label: t("nav.overview"), icon: "bx-pie-chart-alt-2" },
        { id: "accounts", label: t("nav.accounts"), icon: "bx-group" }
      ],
      moreTabs: [
        { id: "acontrol", label: t("nav.control"), icon: "bx-grid-alt" },
        { id: "orgs", label: t("nav.orgs"), icon: "bx-buildings" },
        { id: "aactivity", label: t("nav.activity"), icon: "bx-search" },
        { id: "adelivery", label: t("nav.delivery"), icon: "bx-map" },
        { id: "areports", label: t("nav.reports"), icon: "bx-bar-chart-alt-2" }
      ]
    }
  };
  const session = user ? {
    ...user,
    type: user.seller_type || user.buyer_type || null
  } : null;
  const ctx = useMemo(
    () => ({
      listings,
      setListings,
      plans,
      setPlans,
      orders,
      setOrders,
      pending,
      setPending,
      disputes,
      setDisputes,
      commission,
      setCommission,
      depositDefault,
      setDepositDefault,
      say,
      pushSms,
      sms,
      t,
      session,
      fetchData,
      dataLoading
    }),
    [listings, plans, orders, pending, disputes, commission, depositDefault, sms, t, session, fetchData, dataLoading]
  );
  const roleLabel = session ? (session.role === "admin" ? t("nav.role.admin") : session.role === "seller" ? t("nav.role.seller") : t("nav.role.buyer")) : "";
  if (authLoading) {
    return (
      <div className="tg" style={{ background: "#ffffff", minHeight: "100dvh" }}>
        <LazyFallback />
      </div>
    );
  }
  return <div className="tg">{screen === "landing" ? <Suspense fallback={<LazyFallback />}><Landing t={t} signedIn={!!session} onJoin={(role) => setAuth({ mode: "join", role })} onLogin={() => setAuth({ mode: "login" })} /></Suspense> : <><header className="topbar"><div className="topbar-in"><button className="brand-btn" onClick={() => setScreen(session ? "app" : "landing")}><div className="brand">Tunda<span>Gula</span></div><div className="tagline desktop-only">{t("nav.tagline")}</div></button>{screen === "landing" && <nav className="topbar-nav desktop-only">{[["how", t("nav.how")], ["who", t("nav.who")], ["prices", t("nav.prices")]].map(([id, label]) => <a key={id} href={"#" + id}>{label}</a>)}<Link to="/platform">{t("site.solutions")}</Link><Link to="/market">{t("site.marketplace")}</Link><Link to="/pricing">{t("site.pricing")}</Link></nav>}<div className="topbar-actions"><LanguageMenu /><span className="tb-divider desktop-only" />{session ? <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}>{session.role !== "admin" && <Link to="/app" className="tb-ctl" style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "0 12px", fontWeight: 600, fontSize: 13, textDecoration: "none" }} title={t("site.workspace")}><LayoutGrid size={16} /><span className="desktop-only">{t("site.workspace")}</span></Link>}<Link to="/market" className="tb-ctl tb-text desktop-only">{t("site.marketplace")}</Link><AccountMenu
    userName={session.name}
    onLogout={signOut}
    items={[
      { id: "profile", label: t("nav.profile"), icon: User, onSelect: () => setProfileOpen(true) },
      ...(session.role === "admin" ? [] : [{ id: "workspace", label: t("site.workspace"), icon: LayoutGrid, onSelect: () => navigate("/app") }]),
      { id: "market", label: t("site.marketplace"), icon: Store, onSelect: () => navigate("/market") },
    ]}
  /><MobileNav
    tabs={SIDEBAR_NAV[session.role]}
    activeTab={tab}
    onTabChange={handleTabChange}
  /></div> : <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}><Button variant="text" className="btn-header" onClick={() => setAuth({ mode: "login" })} style={{ color: "var(--color-paper)", textDecoration: "none" }}>{t("nav.login")}</Button><Button variant="primary" className="btn-header" style={{ backgroundColor: "var(--color-lime-voltage)", color: "var(--color-forest-ink)" }} onClick={() => setAuth({ mode: "join" })}>{t("nav.join")}</Button></div>}</div></div></header><PriceRail t={t} /></>}{screen === "app" && session && <div className="app-layout"><div className="shell main-content">{dataLoading && listings.length === 0 && orders.length === 0 ? <LazyFallback /> : <Suspense fallback={<LazyFallback />}>{session.role === "buyer" && <BuyerApp tab={tab} onTabChange={handleTabChange} {...ctx} />}{session.role === "seller" && <SellerApp tab={tab} onTabChange={handleTabChange} {...ctx} />}{session.role === "admin" && <AdminApp tab={tab} {...ctx} />}</Suspense>}</div>{BOTTOM_NAV[session.role] && <BottomNav
    tabs={BOTTOM_NAV[session.role].tabs}
    moreTabs={BOTTOM_NAV[session.role].moreTabs}
    activeId={tab}
    onChange={handleTabChange}
  />}</div>}<Suspense fallback={null}>{auth && <Auth init={auth} onClose={() => setAuth(null)} onDone={signIn} say={say} />}</Suspense>{profileOpen && session && <ProfileModal user={session} onClose={() => setProfileOpen(false)} onLogout={signOut} say={say} />}</div>;
}

const PublicPages = {
  Platform: React.lazy(() => import("./public/Home")),
  Pricing: React.lazy(() => import("./public/Pages").then((m) => ({ default: m.Pricing }))),
  Solution: React.lazy(() => import("./public/Pages").then((m) => ({ default: m.Solution }))),
  Trace: React.lazy(() => import("./public/Pages").then((m) => ({ default: m.TracePage }))),
  National: React.lazy(() => import("./public/Pages").then((m) => ({ default: m.National }))),
  MarketHome: React.lazy(() => import("./public/Market").then((m) => ({ default: m.MarketHome }))),
  Product: React.lazy(() => import("./public/Market").then((m) => ({ default: m.ProductPage }))),
  Cart: React.lazy(() => import("./public/Market").then((m) => ({ default: m.Cart }))),
  Requests: React.lazy(() => import("./public/Market").then((m) => ({ default: m.PublicRequests }))),
  Quotes: React.lazy(() => import("./public/Market").then((m) => ({ default: m.MyQuotes }))),
  Prices: React.lazy(() => import("./public/Prices")),
};
const OrgPicker = React.lazy(() => import("./workspace/OrgPicker"));
const Shell = React.lazy(() => import("./workspace/Shell"));

const Public = ({ children }) => <SiteLayout><Suspense fallback={<LazyFallback />}>{children}</Suspense></SiteLayout>;

function SignInGate() {
  const { requireAuth } = useSite();
  const { t } = useI18n();
  useEffect(() => { requireAuth(() => {}); }, []);
  return (
    <section className="site-sec">
      <h1 className="site-h2">{t("site.signin_title")}</h1>
      <p className="site-lead">{t("site.signin_lead")}</p>
      <div className="ws-row" style={{ marginTop: 24 }}><button className="ws-btn primary" onClick={() => requireAuth(() => {})}>{t("nav.login")}</button></div>
    </section>
  );
}

/** Workspace routes need a signed-in user; visitors get the sign-in dialog on the public layout. */
function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <LazyFallback />;
  if (!user) return <Public><SignInGate /></Public>;
  return <Suspense fallback={<LazyFallback />}>{children}</Suspense>;
}



/** Counts which pages are opened, by route pattern. The admin's own use is not counted. */
function ActivityTracker() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const isAdmin = user?.role === "admin";
  useEffect(() => { setActivityEnabled(!isAdmin); }, [isAdmin]);
  useEffect(() => { if (!isAdmin && pathname !== "/") track("page", routeName(pathname)); }, [pathname, isAdmin]);
  return null;
}

export default function App() {
  return (
    <>
      <ActivityTracker />
      <Routes>
        <Route path="/app" element={<RequireAuth><Public><OrgPicker /></Public></RequireAuth>} />
        <Route path="/app/:orgSlug/*" element={<RequireAuth><Shell /></RequireAuth>} />
        <Route path="/platform" element={<Public><PublicPages.Platform /></Public>} />
        <Route path="/pricing" element={<Public><PublicPages.Pricing /></Public>} />
        <Route path="/solutions/:slug" element={<Public><PublicPages.Solution /></Public>} />
        <Route path="/trace" element={<Public><PublicPages.Trace /></Public>} />
        <Route path="/trace/:code" element={<Public><PublicPages.Trace /></Public>} />
        <Route path="/market" element={<Public><PublicPages.MarketHome /></Public>} />
        <Route path="/market/p/:slug" element={<Public><PublicPages.Product /></Public>} />
        <Route path="/market/cart" element={<Public><PublicPages.Cart /></Public>} />
        <Route path="/market/quotes" element={<Public><PublicPages.Quotes /></Public>} />
        <Route path="/market/requests" element={<Public><PublicPages.Requests /></Public>} />
        <Route path="/national" element={<Public><PublicPages.National /></Public>} />
        <Route path="/prices" element={<Public><PublicPages.Prices /></Public>} />
        <Route path="/" element={<LegacyApp />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <UpgradeSheet />
      <Toaster
        position="top-center"
        duration={2500}
        visibleToasts={1}
        toastOptions={{ unstyled: true, classNames: { toast: "tg-toast", title: "tg-toast-title" } }}
      />
    </>
  );
}
