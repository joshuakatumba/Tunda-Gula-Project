/*
 * Pre-rendering, the cheap way: when a finger or mouse rests on a link, or the keyboard
 * reaches it, start loading the code for that page so the tap opens it at once.
 * The imports are the same ones the router uses, so the browser fetches each chunk once.
 */
const ROUTES = [
  [/^\/app\/[^/]+\/dashboard/, () => import("../workspace/pages/Dashboard")],
  [/^\/app\/[^/]+\/messages/, () => import("../workspace/pages/Messages")],
  [/^\/app\/[^/]+\/marketplace\//, () => import("../workspace/pages/Marketplace")],
  [/^\/app\/[^/]+\/scm\//, () => import("../workspace/pages/Supply")],
  [/^\/app\/[^/]+\/trace\//, () => import("../workspace/pages/Trace")],
  [/^\/app\/[^/]+\/finance\//, () => import("../workspace/pages/Finance")],
  [/^\/app\/[^/]+\/projects/, () => import("../workspace/pages/Projects")],
  [/^\/app\/[^/]+\/services\//, () => import("../workspace/pages/Services")],
  [/^\/app\/[^/]+\/reports/, () => import("../workspace/pages/Reports")],
  [/^\/app\/[^/]+\/settings/, () => import("../workspace/pages/Settings")],
  [/^\/app\/[^/]+/, () => import("../workspace/Shell")],
  [/^\/app\/?$/, () => import("../workspace/OrgPicker")],
  [/^\/platform/, () => import("../public/Home")],
  [/^\/(pricing|solutions|trace|national)/, () => import("../public/Pages")],
  [/^\/market/, () => import("../public/Market")],
  [/^\/prices/, () => import("../public/Prices")],
];

const done = new Set();

/** Start loading the page behind a path. Safe to call many times. */
export function prefetchPath(path) {
  if (!path || typeof path !== "string") return;
  const hit = ROUTES.find(([re]) => re.test(path));
  if (!hit || done.has(hit[0])) return;
  done.add(hit[0]);
  hit[1]().catch(() => done.delete(hit[0]));
}

/** Watch every internal link on the page (hover, focus, touch start). Returns a remover. */
export function installPrefetch() {
  if (typeof window === "undefined") return () => {};
  const conn = navigator.connection;
  if (conn && (conn.saveData || /(^|-)2g$/.test(conn.effectiveType || ""))) return () => {}; // keep data for slow phones
  const onIntent = (e) => {
    const a = e.target?.closest?.("a[href]");
    if (!a || a.target === "_blank" || a.origin !== window.location.origin) return;
    prefetchPath(a.pathname);
  };
  const opts = { passive: true, capture: true };
  document.addEventListener("pointerover", onIntent, opts);
  document.addEventListener("focusin", onIntent, opts);
  document.addEventListener("touchstart", onIntent, opts);
  return () => {
    document.removeEventListener("pointerover", onIntent, opts);
    document.removeEventListener("focusin", onIntent, opts);
    document.removeEventListener("touchstart", onIntent, opts);
  };
}
