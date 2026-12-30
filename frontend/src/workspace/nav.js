import {
  LayoutDashboard, MessageSquare, Package, ShoppingCart, FileText, Megaphone, BarChart3, Users, Scale, ClipboardList,
  Wallet, Warehouse, Building2, Truck, ShieldCheck, Sprout, CreditCard, Map, Boxes, Route, Landmark, Banknote, Inbox,
  FolderKanban, Wrench, Search, FileBarChart, Settings, TrendingUp,
} from "../icons";

export const ALL = ["owner", "manager", "clerk", "field_officer", "accountant", "viewer"];
export const ADMIN = ["owner", "manager"];
export const FIELD = ["owner", "manager", "clerk", "field_officer"];
export const FINANCE = ["owner", "manager", "accountant"];
export const SELLER = ["owner", "manager", "clerk"];
export const PROJECT = ["owner", "manager", "field_officer"];

/**
 * Sidebar groups. `feature` marks plan-gated write features (shown with a lock
 * when missing); `orgTypes` hides items that only apply to some organizations;
 * `flag` hides a whole group (or one item) until the server switches it on (see api/features.js).
 * `tone` is the section's color, shown only on the open page and on hover (styles/pages.css).
 */
export const NAV = [
  {
    id: "home", items: [
      { path: "dashboard", label: "ws.nav.dashboard", icon: LayoutDashboard },
      { path: "messages", label: "ws.nav.messages", icon: MessageSquare, badge: "unread_messages" },
    ],
  },
  {
    id: "marketplace", label: "ws.nav.marketplace", tone: "clay", items: [
      { path: "marketplace/products", label: "ws.nav.products", icon: Package, feature: "marketplace_selling" },
      { path: "marketplace/stock", label: "ws.nav.stock", icon: Warehouse },
      { path: "marketplace/orders", label: "ws.nav.orders", icon: ShoppingCart },
      { path: "marketplace/quotations", label: "ws.nav.quotations", icon: FileText, badge: "requests_to_quote" },
      { path: "marketplace/requests", label: "ws.nav.buyer_requests", icon: Megaphone },
      { path: "marketplace/analytics", label: "ws.nav.analytics", icon: BarChart3, roles: FINANCE, feature: "analytics" },
      { path: "marketplace/insights", label: "ws.nav.insights", icon: TrendingUp, feature: "market_insights" },
    ],
  },
  {
    id: "scm", label: "ws.nav.scm", tone: "leaf", items: [
      { path: "scm/farmers", label: "ws.nav.farmers", icon: Users },
      { path: "scm/collections", label: "ws.nav.collections", icon: Scale },
      { path: "scm/procurement", label: "ws.nav.procurement", icon: ClipboardList },
      { path: "scm/payouts", label: "ws.nav.payouts", icon: Wallet, roles: FINANCE.concat("clerk") },
      { path: "scm/centres", label: "ws.nav.centres", icon: Warehouse },
      { path: "scm/customers", label: "ws.nav.customers", icon: Building2 },
      { path: "scm/transporters", label: "ws.nav.transporters", icon: Truck },
      { path: "scm/inspections", label: "ws.nav.inspections", icon: ShieldCheck },
      { path: "scm/inputs", label: "ws.nav.inputs", icon: Sprout },
      { path: "scm/input-credit", label: "ws.nav.input_credit", icon: CreditCard, flag: "financing" },
      { path: "scm/map", label: "ws.nav.map", icon: Map },
    ],
  },
  {
    id: "trace", label: "ws.nav.trace", tone: "sky", items: [
      { path: "trace/batches", label: "ws.nav.batches", icon: Boxes },
      { path: "trace/shipments", label: "ws.nav.shipments", icon: Route },
    ],
  },
  {
    id: "finance", label: "ws.nav.finance", tone: "gold", flag: "financing", items: [
      { path: "finance/applications", label: "ws.nav.applications", icon: Landmark, roles: FINANCE },
      { path: "finance/financiers", label: "ws.nav.financiers", icon: Banknote },
      { path: "finance/products", label: "ws.nav.fin_products", icon: Package, orgTypes: ["financier"] },
      { path: "finance/received", label: "ws.nav.fin_received", icon: Inbox, orgTypes: ["financier"], roles: FINANCE },
    ],
  },
  {
    id: "more", label: "ws.nav.projects_group", tone: "plum", items: [
      { path: "projects", label: "ws.nav.projects", icon: FolderKanban },
      { path: "services/mine", label: "ws.nav.services", icon: Wrench },
      { path: "services/requests", label: "ws.nav.service_requests", icon: Inbox },
      { path: "services/directory", label: "ws.nav.service_directory", icon: Search },
      { path: "reports", label: "ws.nav.reports", icon: FileBarChart, roles: FINANCE, feature: "exports" },
    ],
  },
];

/** Phone bottom bar: Home, Farmers, Sales, Money. Tabs the person's role cannot open are left out. */
export const TABS = [
  { path: "dashboard", label: "ws.nav.home", icon: LayoutDashboard },
  { path: "scm/farmers", label: "ws.nav.farmers", icon: Users },
  { path: "marketplace/orders", label: "ws.nav.sales", icon: ShoppingCart },
  { path: "scm/payouts", label: "ws.nav.money", icon: Wallet },
];

export const SETTINGS_ITEM = { path: "settings/general", label: "ws.nav.settings", icon: Settings };

export function visibleItems(org, flags = {}) {
  const role = org?.my_role;
  return NAV.filter((g) => !g.flag || flags[g.flag]).map((g) => ({
    ...g,
    items: g.items.filter((i) => (!i.flag || flags[i.flag]) && (!i.roles || i.roles.includes(role)) && (!i.orgTypes || i.orgTypes.includes(org?.org_type))),
  })).filter((g) => g.items.length);
}
