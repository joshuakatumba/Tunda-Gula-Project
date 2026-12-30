import React, { createContext, Suspense, useContext, useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  ChevronDown, Menu, X, User, Users, QrCode, Store, Landmark, FolderKanban, Truck, Building, ShoppingCart, LayoutGrid,
} from "../icons";
import { api } from "../api/client";
import { useFeatures } from "../api/features";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { Button } from "../workspace/ui";
import { PriceRail } from "../components/PriceRail";
import { AccountMenu } from "../components/AccountMenu";
import { LanguageMenu } from "../components/LanguageMenu";
import "../workspace/workspace.css";

const Auth = React.lazy(() => import("../auth/Auth"));

export const SOL_IMG = { "supply-chain": "/images/beans.jpg", traceability: "/images/produce.jpg", marketplace: "/images/stall.jpg", financing: "/images/tomato-farmer.jpg", projects: "/images/cassava.jpg", services: "/images/harvest.jpg", government: "/images/field.jpg" };

export const SOLUTIONS = [
  { slug: "supply-chain", icon: Users, tone: "leaf" },
  { slug: "traceability", icon: QrCode, tone: "sky" },
  { slug: "marketplace", icon: Store, tone: "clay" },
  { slug: "financing", icon: Landmark, tone: "gold" },
  { slug: "projects", icon: FolderKanban, tone: "plum" },
  { slug: "services", icon: Truck },
  { slug: "government", icon: Building },
];

/** Solutions to show: financing stays off the site until a real lender is behind it. */
export function useSolutions() {
  const { financing } = useFeatures();
  return financing ? SOLUTIONS : SOLUTIONS.filter((s) => s.slug !== "financing");
}

const SiteCtx = createContext(null);
export const useSite = () => useContext(SiteCtx);

export default function SiteLayout({ children }) {
  const { t } = useI18n();
  const { user, logout } = useAuth();
  const solutions = useSolutions();
  const navigate = useNavigate();
  const loc = useLocation();
  const [mega, setMega] = useState(false);
  const [mobile, setMobile] = useState(false);
  const [auth, setAuth] = useState(null);
  const [cartCount, setCartCount] = useState(0);
  const afterAuth = useRef(null);
  const megaRef = useRef(null);

  useEffect(() => { setMega(false); setMobile(false); window.scrollTo(0, 0); }, [loc.pathname]);
  useEffect(() => {
    if (!user) { setCartCount(0); return; }
    api.get("/trade/summary/").then((s) => setCartCount(s.cart_items || 0)).catch(() => {});
  }, [user, loc.pathname]);
  useEffect(() => {
    if (!mega) return;
    const h = (e) => megaRef.current && !megaRef.current.contains(e.target) && setMega(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [mega]);

  /** Ask the visitor to sign in, then run `then` (e.g. navigate to the workspace). */
  const requireAuth = (then, mode = "login") => {
    if (user) { then?.(); return; }
    afterAuth.current = then;
    setAuth({ mode });
  };
  const say = (m, type) => (type === "error" ? toast.error(m) : type === "success" ? toast.success(m) : toast(m));
  const ctx = { requireAuth, user, refreshCart: () => api.get("/trade/summary/").then((s) => setCartCount(s.cart_items || 0)).catch(() => {}) };

  return (
    <SiteCtx.Provider value={ctx}>
      <div className="site">
        <header className="topbar site-head">
          <div className="topbar-in">
            <Link to="/" className="brand-btn"><div className="brand">Tunda<span>Gula</span></div><div className="tagline desktop-only">{t("nav.tagline")}</div></Link>
            <nav className={`site-nav ${mobile ? "open" : ""}`} aria-label={t("site.nav")}>
              <div ref={megaRef}>
                <button className={mega ? "on" : ""} onClick={() => setMega((m) => !m)} aria-expanded={mega}>{t("site.solutions")} <ChevronDown size={14} /></button>
                {mega && (
                  <div className="site-mega">
                    <div className="site-mega-in">
                      <Link to="/platform">
                        <div className="ic"><LayoutGrid size={18} /></div>
                        <div><b>{t("site.overview")}</b><small>{t("site.sol_title")}</small></div>
                      </Link>
                      {solutions.map((s) => (
                        <Link key={s.slug} to={`/solutions/${s.slug}`} data-tone={s.tone} title={t(`site.sol.${s.slug}.short`)}>
                          <div className="ic"><s.icon size={18} /></div>
                          <div><b>{t(`site.sol.${s.slug}.name`)}</b><small>{t(`site.sol.${s.slug}.short`)}</small></div>
                        </Link>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              <NavLink to="/market" className={({ isActive }) => (isActive ? "on" : "")}>{t("site.marketplace")}</NavLink>
              <NavLink to="/prices" className={({ isActive }) => (isActive ? "on" : "")}>{t("site.prices")}</NavLink>
              <NavLink to="/pricing" className={({ isActive }) => (isActive ? "on" : "")}>{t("site.pricing")}</NavLink>
              <NavLink to="/trace" className={({ isActive }) => (isActive ? "on" : "")}>{t("site.trace")}</NavLink>
            </nav>
            <div className="topbar-actions">
              <LanguageMenu />
              <span className="tb-divider desktop-only" />
              {user && (
                <Link to="/market/cart" className="tb-ctl tb-icon" style={{ position: "relative" }} aria-label={t("site.cart")} title={t("site.cart")}>
                  <ShoppingCart size={19} />{cartCount > 0 && <b className="ws-badge" style={{ position: "absolute", top: -4, right: -6, height: 18, padding: "0 6px", background: "var(--color-lime-voltage)", color: "var(--color-forest-ink)" }}>{cartCount}</b>}
                </Link>
              )}
              {user ? (
                <>
                  <AccountMenu
                    userName={user.name}
                    onLogout={() => { logout(); navigate("/"); }}
                    items={[
                      { id: "account", label: t("site.my_account"), icon: User, onSelect: () => navigate("/") },
                      { id: "cart", label: t("site.cart"), icon: ShoppingCart, onSelect: () => navigate("/market/cart") },
                    ]}
                  />
                  <Link to="/app" className="ws-btn accent sm"><LayoutGrid size={16} /> <span className="hide-sm">{t("site.workspace")}</span></Link>
                </>
              ) : (
                <>
                  <Button variant="ghost" size="sm" className="hide-sm" style={{ color: "var(--color-paper)" }} onClick={() => setAuth({ mode: "login" })}>{t("nav.login")}</Button>
                  <Button variant="accent" size="sm" onClick={() => requireAuth(() => navigate("/app"), "join")}>{t("site.get_started")}</Button>
                </>
              )}
              <button className="tb-ctl tb-icon site-burger" onClick={() => setMobile((m) => !m)} aria-label={t("ws.open_menu")}>{mobile ? <X size={19} /> : <Menu size={19} />}</button>
            </div>
          </div>
        </header>
        <PriceRail />
        <main className="site-main page-fade" key={loc.pathname}>{children}</main>
        <SiteFooter />
        <Suspense fallback={null}>
          {auth && <Auth init={auth} say={say} onClose={() => { setAuth(null); afterAuth.current = null; }}
            onDone={() => { setAuth(null); const next = afterAuth.current; afterAuth.current = null; next?.(); }} />}
        </Suspense>
      </div>
    </SiteCtx.Provider>
  );
}

function SiteFooter() {
  const { t } = useI18n();
  const solutions = useSolutions();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const subscribe = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { await api.post("/public/newsletter/", { email }); toast.success(t("site.subscribed")); setEmail(""); } catch (err) { toast.error(err.message); } finally { setBusy(false); }
  };
  return (
    <footer className="site-foot">
      <div className="site-foot-in">
        <div>
          <div className="brand">Tunda<span>Gula</span></div>
          <p style={{ maxWidth: 360, fontSize: 14 }}>{t("site.footer_about")}</p>
          <form onSubmit={subscribe} className="ws-row" style={{ marginTop: 16, flexWrap: "nowrap", maxWidth: 380 }}>
            <input className="ws-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder={t("site.newsletter_ph")} aria-label={t("site.newsletter_ph")} />
            <Button variant="accent" loading={busy} onClick={subscribe}>{t("site.subscribe")}</Button>
          </form>
        </div>
        <div>
          <h4>{t("site.solutions")}</h4>
          <Link to="/platform">{t("site.overview")}</Link>
          {solutions.slice(0, 5).map((s) => <Link key={s.slug} to={`/solutions/${s.slug}`}>{t(`site.sol.${s.slug}.name`)}</Link>)}
        </div>
        <div>
          <h4>{t("site.platform")}</h4>
          <Link to="/market">{t("site.marketplace")}</Link>
          <Link to="/market/requests">{t("site.buyer_requests")}</Link>
          <Link to="/trace">{t("site.trace")}</Link>
          <Link to="/pricing">{t("site.pricing")}</Link>
        </div>
        <div>
          <h4>{t("site.company")}</h4>
          <Link to="/solutions/government">{t("site.sol.government.name")}</Link>
          <a href="/#demo">{t("site.book_demo")}</a>
        </div>
      </div>
      <div className="site-foot-bottom">© {new Date().getFullYear()} TundaGula · {t("site.made_in")}</div>
    </footer>
  );
}
