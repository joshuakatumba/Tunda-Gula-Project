import React, { createContext, Suspense, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ChevronDown, ChevronsUpDown, Lock, Menu, PanelLeftClose, PanelLeftOpen, Plus, Search, Store, Check,
  Scale, User, UserPlus, Package, Megaphone, Route as RouteIcon, ArrowRight,
} from "../icons";
import { api } from "../api/client";
import { useFeatures } from "../api/features";
import { useI18n } from "../context/I18nContext";
import { useAuth } from "../context/AuthContext";
import { NAV, SETTINGS_ITEM, TABS, visibleItems } from "./nav";
import { asList, Button, Skeleton } from "./ui";
import { PriceRail } from "../components/PriceRail";
import { AccountMenu } from "../components/AccountMenu";
import { LanguageMenu } from "../components/LanguageMenu";
import { BottomNav } from "../components/BottomNav";
import Vici from "./vici/Vici";

const OrgCtx = createContext(null);
export const useOrg = () => useContext(OrgCtx);

const Dashboard = React.lazy(() => import("./pages/Dashboard"));
const Messages = React.lazy(() => import("./pages/Messages"));
const Marketplace = React.lazy(() => import("./pages/Marketplace"));
const Supply = React.lazy(() => import("./pages/Supply"));
const Trace = React.lazy(() => import("./pages/Trace"));
const Finance = React.lazy(() => import("./pages/Finance"));
const Projects = React.lazy(() => import("./pages/Projects"));
const Services = React.lazy(() => import("./pages/Services"));
const Reports = React.lazy(() => import("./pages/Reports"));
const SettingsPage = React.lazy(() => import("./pages/Settings"));

function initials(name = "") {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "TG";
}

export function OrgLogo({ org }) {
  return <div className="ws-org-logo" style={org?.brand_color ? { background: org.brand_color } : undefined}>
    {org?.logo ? <img src={org.logo} alt="" /> : initials(org?.name)}
  </div>;
}

export default function Shell() {
  const flags = useFeatures();
  const { orgSlug } = useParams();
  const { t } = useI18n();
  const { logout, user } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  const [org, setOrg] = useState(null);
  const [orgError, setOrgError] = useState(null);
  const [summary, setSummary] = useState({});
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("tg-ws-collapsed") === "1");
  const [navOpen, setNavOpen] = useState(false);
  const [closedGroups, setClosedGroups] = useState(() => JSON.parse(localStorage.getItem("tg-ws-groups") || "[]"));
  const [palette, setPalette] = useState(false);
  const [quick, setQuick] = useState(false);
  const [switcher, setSwitcher] = useState(false);

  const loadOrg = useCallback(async () => {
    try {
      setOrg(await api.get(`/org/${orgSlug}/`));
      setOrgError(null);
    } catch (e) {
      setOrgError(e);
    }
  }, [orgSlug]);

  useEffect(() => { setOrg(null); loadOrg(); }, [loadOrg]);
  useEffect(() => {
    let alive = true;
    const tick = () => api.get("/trade/summary/").then((s) => alive && setSummary(s)).catch(() => {});
    tick();
    const id = setInterval(tick, 60000);
    return () => { alive = false; clearInterval(id); };
  }, []);
  useEffect(() => { setNavOpen(false); setQuick(false); setSwitcher(false); }, [loc.pathname]);
  useEffect(() => {
    const h = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette(true); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  const ctx = useMemo(() => org && ({
    org,
    slug: org.slug,
    role: org.my_role,
    base: `/org/${org.slug}`,
    to: (p) => `/app/${org.slug}/${p}`,
    can: (roles) => roles.includes(org.my_role),
    has: (feature) => (org.features || []).includes(feature),
    reloadOrg: loadOrg,
    summary,
  }), [org, loadOrg, summary]);

  if (orgError) {
    return (
      <div className="ws ws-plain" style={{ placeItems: "center", minHeight: "100dvh" }}>
        <div className="ws-card" style={{ maxWidth: 420 }}>
          <h2 className="ws-h2">{t("ws.org_not_found")}</h2>
          <p className="ws-muted">{t("ws.org_not_found_text")}</p>
          <Button variant="primary" onClick={() => navigate("/app")}>{t("ws.choose_org")}</Button>
        </div>
      </div>
    );
  }
  if (!ctx) return <div className="ws ws-plain"><Skeleton rows={6} /></div>;

  const groups = visibleItems(org, flags);
  const allItems = groups.flatMap((g) => g.items.map((i) => ({ ...i, group: g.label })));
  const current = allItems.find((i) => loc.pathname.startsWith(`/app/${org.slug}/${i.path}`)) ||
    (loc.pathname.includes("/settings") ? SETTINGS_ITEM : null);
  // Phone bottom bar: four tabs, everything else under More in its colored section.
  const tabs = TABS.filter((tab) => allItems.some((i) => i.path === tab.path));
  const asTab = (i) => ({ id: i.path, label: t(i.label), icon: i.icon });
  const moreSections = groups
    .map((g) => ({ id: g.id, label: g.label && t(g.label), tone: g.tone, tabs: g.items.filter((i) => !tabs.some((tab) => tab.path === i.path)).map(asTab) }))
    .concat({ id: "settings", tabs: [asTab(SETTINGS_ITEM)] })
    .filter((sec) => sec.tabs.length);
  const toggleGroup = (id) => {
    const next = closedGroups.includes(id) ? closedGroups.filter((g) => g !== id) : [...closedGroups, id];
    setClosedGroups(next);
    localStorage.setItem("tg-ws-groups", JSON.stringify(next));
  };
  const toggleCollapse = () => {
    localStorage.setItem("tg-ws-collapsed", collapsed ? "0" : "1");
    setCollapsed(!collapsed);
  };

  const NavItem = ({ item }) => {
    const locked = item.feature && !ctx.has(item.feature);
    const count = item.badge ? summary[item.badge] : 0;
    return (
      <NavLink to={item.path} className={({ isActive }) => `ws-link ${isActive ? "active" : ""}`} title={collapsed ? t(item.label) : undefined}>
        <item.icon size={18} />
        <span>{t(item.label)}</span>
        {locked ? <Lock size={14} className="lock" /> : count ? <b className="count">{count}</b> : null}
      </NavLink>
    );
  };

  return (
    <OrgCtx.Provider value={ctx}>
      <div className={`ws ${collapsed ? "collapsed" : ""} ${navOpen ? "nav-open" : ""}`} onClick={(e) => navOpen && e.target === e.currentTarget && setNavOpen(false)}>
        <header className="topbar ws-top">
          <div className="topbar-in">
            <button className="tb-ctl tb-icon ws-mobile-only" onClick={() => setNavOpen(true)} aria-label={t("ws.open_menu")}><Menu size={19} /></button>
            <Link to="/" className="brand-btn"><div className="brand">Tunda<span>Gula</span></div><div className="tagline desktop-only">{t("nav.tagline")}</div></Link>
            <div className="ws-crumbs ws-desk-only">
              {current?.group && <span>{t(current.group)}</span>}
              {current?.group && <span>/</span>}
              <b translate={current ? undefined : "no"}>{current ? t(current.label) : org.name}</b>
            </div>
            <div className="topbar-actions">
              <button className="ws-search" onClick={() => setPalette(true)} aria-label={t("ws.search")}>
                <Search size={16} /><span>{t("ws.search_placeholder")}</span><kbd>Ctrl K</kbd>
              </button>
              <div style={{ position: "relative" }}>
                <Button variant="accent" size="sm" icon={Plus} className="tb-create" onClick={() => setQuick((q) => !q)} aria-expanded={quick}>
                  <span className="ws-desk-only">{t("ws.create")}</span>
                </Button>
                {quick && <QuickCreate onClose={() => setQuick(false)} />}
              </div>
              <Vici key={org.slug} org={org} />
              <LanguageMenu />
              <span className="tb-divider desktop-only" />
              <AccountMenu
                userName={user?.name}
                onLogout={() => { logout(); navigate("/"); }}
                items={[
                  { id: "account", label: t("site.my_account"), icon: User, onSelect: () => navigate("/") },
                  { id: "settings", label: t(SETTINGS_ITEM.label), icon: SETTINGS_ITEM.icon, onSelect: () => navigate(`/app/${org.slug}/settings`) },
                  { id: "market", label: t("site.marketplace"), icon: Store, onSelect: () => navigate("/market") },
                ]}
              />
            </div>
          </div>
        </header>
        <PriceRail />
        <div className="ws-body">
          <aside className="ws-side" aria-label={t("ws.nav.label")}>
            <div className="ws-side-top" style={{ position: "relative" }}>
              <button className="ws-org-btn" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); setSwitcher((s) => (s ? false : collapsed && window.innerWidth > 900 ? r : true)); }} aria-expanded={!!switcher}>
                <OrgLogo org={org} />
                <div style={{ minWidth: 0 }}>
                  <div className="ws-org-name" translate="no">{org.name}</div>
                  <div className="ws-org-plan">{t(`org.plan_${org.plan}`)} · {t(`org.role_${org.my_role}`)}</div>
                </div>
                {!collapsed && <ChevronsUpDown size={16} style={{ marginLeft: "auto", color: "var(--g-400)" }} />}
              </button>
              <button className="ws-fold ws-desk-only" onClick={toggleCollapse} aria-label={t(collapsed ? "ws.expand" : "ws.collapse")} title={t(collapsed ? "ws.expand" : "ws.collapse")} aria-pressed={collapsed}>{collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}</button>
              {switcher && <OrgSwitcher current={org.slug} anchor={typeof switcher === "object" ? switcher : null} onClose={() => setSwitcher(false)} />}
            </div>
            <nav className="ws-nav">
              {groups.map((g) => {
                const closed = g.label && closedGroups.includes(g.id) && !collapsed;
                return (
                  <div className="ws-group" key={g.id} data-tone={g.tone}>
                    {g.label && (
                      <button className={`ws-group-h ${closed ? "closed" : ""}`} onClick={() => toggleGroup(g.id)} aria-expanded={!closed}>
                        <span>{t(g.label)}</span><ChevronDown size={14} className="chev" />
                      </button>
                    )}
                    {!closed && g.items.map((i) => <NavItem key={i.path} item={i} />)}
                  </div>
                );
              })}
            </nav>
            <div className="ws-side-foot">
              <NavItem item={SETTINGS_ITEM} />
              <Link to="/market" className="ws-link"><Store size={18} /><span>{t("ws.nav.public_market")}</span></Link>
            </div>
          </aside>

            <main className="ws-content page-fade" key={loc.pathname}>
              {org.plan_status === "pending_payment" && (
                <div className="ws-alert warn" style={{ marginBottom: 16 }}>
                  <span>{t("org.plan_pending", { plan: t(`org.plan_${org.requested_plan}`) })}</span>
                </div>
              )}
              <Suspense fallback={<Skeleton rows={6} />}>
                <Routes>
                  <Route index element={<Navigate to="dashboard" replace />} />
                  <Route path="dashboard" element={<Dashboard />} />
                  <Route path="messages" element={<Messages />} />
                  <Route path="marketplace/:section" element={<Marketplace />} />
                  <Route path="scm/:section" element={<Supply />} />
                  <Route path="trace/:section" element={<Trace />} />
                  {flags.financing && <Route path="finance/:section" element={<Finance />} />}
                  <Route path="projects/*" element={<Projects />} />
                  <Route path="services/:section" element={<Services />} />
                  <Route path="reports" element={<Reports />} />
                  <Route path="settings/:section" element={<SettingsPage />} />
                  <Route path="settings" element={<Navigate to="general" replace />} />
                  <Route path="*" element={<Navigate to="dashboard" replace />} />
                </Routes>
              </Suspense>
            </main>
        </div>
        <BottomNav
          tabs={tabs.map(asTab)}
          sections={moreSections}
          activeId={current?.path}
          onChange={(path) => navigate(ctx.to(path))}
        />
        {palette && <CommandPalette items={allItems.concat(SETTINGS_ITEM)} onClose={() => setPalette(false)} />}
      </div>
    </OrgCtx.Provider>
  );
}

function useOutside(ref, onClose) {
  useEffect(() => {
    const h = (e) => ref.current && !ref.current.contains(e.target) && onClose();
    const k = (e) => e.key === "Escape" && onClose();
    setTimeout(() => document.addEventListener("mousedown", h));
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [ref, onClose]);
}

const menuStyle = { position: "absolute", top: "calc(100% + 4px)", zIndex: 70, background: "var(--surface-card)", color: "var(--text-secondary)", border: "1px solid var(--border-subtle)", borderRadius: "var(--r-lg)", boxShadow: "var(--sh-2)", padding: 8, minWidth: 260 };

function OrgSwitcher({ current, onClose, anchor }) {
  const { user } = useAuth();
  const { t } = useI18n();
  const ref = useRef(null);
  const [orgs, setOrgs] = useState(null);
  useOutside(ref, onClose);
  useEffect(() => { api.get("/org/").then((r) => setOrgs(asList(r))).catch(() => setOrgs([])); }, []);
  return (
    <div ref={ref} style={anchor ? { ...menuStyle, position: "fixed", top: anchor.top, left: anchor.right + 8, right: "auto", width: 280, maxHeight: `calc(100dvh - ${anchor.top + 16}px)`, overflowY: "auto" } : { ...menuStyle, left: 8, right: 8, minWidth: 0 }}>
      <div className="ws-cmd-sec">{t("ws.your_orgs")}</div>
      {!orgs ? <Skeleton rows={2} /> : orgs.map((o) => (
        <Link key={o.slug} to={`/app/${o.slug}/dashboard`} className="ws-cmd-item" onClick={onClose}>
          <OrgLogo org={o} /><span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }} translate="no">{o.name}</span>
          {o.slug === current && <Check size={16} style={{ marginLeft: "auto", color: "var(--brand)" }} />}
        </Link>
      ))}
      {user?.role === "seller" && <div style={{ borderTop: "1px solid var(--g-100)", marginTop: 8, paddingTop: 8 }}>
        <Link to="/app?new=1" className="ws-cmd-item" onClick={onClose}><Plus size={16} /> {t("ws.new_org")}</Link>
      </div>}
    </div>
  );
}

const QUICK = [
  { label: "ws.quick.purchase", icon: Scale, to: "scm/collections?new=1" },
  { label: "ws.quick.farmer", icon: UserPlus, to: "scm/farmers?new=1" },
  { label: "ws.quick.product", icon: Package, to: "marketplace/products?new=1", feature: "marketplace_selling" },
  { label: "ws.quick.request", icon: Megaphone, to: "marketplace/requests?new=1" },
  { label: "ws.quick.shipment", icon: RouteIcon, to: "trace/shipments?new=1" },
];

function QuickCreate({ onClose }) {
  const { t } = useI18n();
  const { to, has } = useOrg();
  const ref = useRef(null);
  const navigate = useNavigate();
  useOutside(ref, onClose);
  return (
    <div ref={ref} className="ws-quick" style={{ ...menuStyle, right: 0 }}>
      {QUICK.filter((q) => !q.feature || has(q.feature)).map((q) => (
        <button key={q.label} className="ws-cmd-item" style={{ width: "100%", border: 0, background: "none", font: "inherit", textAlign: "left" }}
          onClick={() => { onClose(); navigate(to(q.to)); }}>
          <q.icon size={16} /> {t(q.label)}
        </button>
      ))}
    </div>
  );
}

function CommandPalette({ items, onClose }) {
  const { t } = useI18n();
  const { base, to } = useOrg();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [remote, setRemote] = useState([]);
  const [sel, setSel] = useState(0);

  useEffect(() => {
    if (q.trim().length < 2) { setRemote([]); return; }
    const id = setTimeout(() => api.get(`${base}/search/?q=${encodeURIComponent(q.trim())}`).then(setRemote).catch(() => setRemote([])), 200);
    return () => clearTimeout(id);
  }, [q, base]);

  const needle = q.trim().toLowerCase();
  const pages = items.filter((i) => !needle || t(i.label).toLowerCase().includes(needle)).slice(0, 8)
    .map((i) => ({ key: i.path, icon: i.icon, label: t(i.label), sub: i.group ? t(i.group) : "", path: i.path }));
  const actions = QUICK.filter((a) => !needle || t(a.label).toLowerCase().includes(needle))
    .map((a) => ({ key: a.to, icon: a.icon, label: t(a.label), sub: t("ws.action"), path: a.to }));
  const records = remote.map((r) => ({ key: `${r.type}-${r.id}`, icon: ArrowRight, label: r.label, sub: `${t(`ws.type.${r.type}`)} · ${r.sub || ""}`, path: r.path }));
  const all = [...records, ...pages, ...actions];
  const go = (row) => { onClose(); navigate(to(row.path)); };

  const onKey = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(all.length - 1, s + 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
    if (e.key === "Enter" && all[sel]) go(all[sel]);
    if (e.key === "Escape") onClose();
  };
  let idx = -1;
  const section = (title, rows) => rows.length > 0 && (
    <>
      <div className="ws-cmd-sec">{title}</div>
      {rows.map((r) => {
        idx += 1;
        const i = idx;
        return (
          <div key={r.key} className={`ws-cmd-item ${sel === i ? "on" : ""}`} onMouseEnter={() => setSel(i)} onClick={() => go(r)}>
            <r.icon size={16} /><span>{r.label}</span><span className="s">{r.sub}</span>
          </div>
        );
      })}
    </>
  );
  return (
    <div className="ws-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="ws-cmd" role="dialog" aria-modal="true" aria-label={t("ws.search")}>
        <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} onKeyDown={onKey} placeholder={t("ws.palette_placeholder")} />
        <div className="ws-cmd-list">
          {section(t("ws.records"), records)}
          {section(t("ws.pages"), pages)}
          {section(t("ws.actions"), actions)}
          {!all.length && <div className="ws-muted" style={{ padding: 16 }}>{t("ws.no_results")}</div>}
        </div>
      </div>
    </div>
  );
}

export { NAV };
