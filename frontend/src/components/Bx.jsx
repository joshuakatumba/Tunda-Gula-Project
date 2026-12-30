import {
  BookOpen, Building2, Calendar, ChartColumn, ChartPie, CircleAlert, House, LayoutGrid, MapPin, Package, ReceiptText, RefreshCw, Search, ShieldCheck,
  SlidersHorizontal, Store, Trash2, TrendingUp, Users, Wallet, Warehouse, X,
} from "../icons";

// Icon names the menus use, drawn from the app's own bundle so they appear without a second download.
const ICONS = {
  "bx-bar-chart-alt-2": ChartColumn, "bx-book-open": BookOpen, "bx-buildings": Building2, "bx-calendar": Calendar, "bx-check-shield": ShieldCheck, "bx-error-circle": CircleAlert,
  "bx-grid-alt": LayoutGrid, "bxs-grid-alt": LayoutGrid, "bx-group": Users, "bx-home-alt-2": House, "bx-line-chart": TrendingUp, "bx-map": MapPin, "bx-package": Package,
  "bx-pie-chart-alt-2": ChartPie, "bx-receipt": ReceiptText, "bx-refresh": RefreshCw, "bx-search": Search, "bx-slider-alt": SlidersHorizontal,
  "bx-store-alt": Store, "bx-trash": Trash2, "bx-box": Warehouse, "bx-wallet": Wallet, "bx-x": X,
};

export const Bx = ({ name, size = 20, ...rest }) => {
  const Icon = ICONS[name];
  return Icon ? <Icon size={size} aria-hidden="true" {...rest} /> : null;
};

/** A menu tab's icon: a name from the list above, or an icon component. */
export const TabIcon = ({ icon, size = 20 }) => {
  if (typeof icon === "string") return <Bx name={icon} size={size} />;
  const Icon = icon;
  return Icon ? <Icon size={size} aria-hidden="true" /> : null;
};
