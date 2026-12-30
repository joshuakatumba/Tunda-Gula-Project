// Page and feature use, sent to the server in small batches. Never blocks the page and never
// shows an error: if a batch cannot be sent it is dropped. The admin's own use is not sent.
const API_URL = import.meta.env.VITE_API_URL || "/api/v1";
const VISITOR_KEY = "tg_visitor";
const FLUSH_MS = 15000;
const BATCH = 20;
const MAX_PER_LOAD = 300;
const REPEAT_MS = 3000;

let queue = [];
let timer = null;
let sent = 0;
let enabled = true;
let last = { key: "", at: 0 };

/** A random id for a visitor who is not signed in, kept in this browser only. */
export function visitorId() {
  try {
    let id = localStorage.getItem(VISITOR_KEY);
    if (!id || !/^[A-Za-z0-9-]{8,64}$/.test(id)) {
      id = (crypto.randomUUID ? crypto.randomUUID() : `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`);
      localStorage.setItem(VISITOR_KEY, id);
    }
    return id;
  } catch {
    return "";
  }
}

/** Switched off for the admin, whose use is not customer behaviour. */
export function setActivityEnabled(on) {
  enabled = on;
  if (!on) queue = [];
}

/** A route pattern, not the address itself: ids and slugs are replaced so no one's details are kept. */
export function routeName(pathname) {
  const parts = (pathname || "/").split("/").filter(Boolean);
  const out = parts.map((p, i) => {
    const prev = parts[i - 1];
    if (prev === "p" && parts[0] === "market") return ":slug";
    if (prev === "trace" && i === 1) return ":code";
    if (prev === "app" && i === 1) return ":org";
    return /\d/.test(p) ? ":id" : p;
  });
  return ("/" + out.join("/")).slice(0, 80);
}

function token() {
  try { return localStorage.getItem("tg_token"); } catch { return null; }
}

function flush(leaving = false) {
  clearTimeout(timer);
  timer = null;
  if (!queue.length) return;
  const events = queue.splice(0, BATCH);
  const t = token();
  try {
    fetch(`${API_URL}/activity/events/`, {
      method: "POST",
      keepalive: leaving,
      headers: {
        "Content-Type": "application/json",
        ...(t ? { Authorization: `Token ${t}` } : { "X-Visitor-Id": visitorId() }),
      },
      body: JSON.stringify({ events }),
    }).catch(() => {});
  } catch {
    // never let this reach the page
  }
  if (queue.length) timer = setTimeout(flush, FLUSH_MS);
}

/** Record that a page was opened ("page") or a feature was used ("feature"). */
export function track(kind, name) {
  if (!enabled || !name || sent >= MAX_PER_LOAD) return;
  const key = `${kind}|${name}`;
  const now = Date.now();
  if (key === last.key && now - last.at < REPEAT_MS) return;
  last = { key, at: now };
  sent += 1;
  queue.push({ kind, name: String(name).slice(0, 80) });
  if (queue.length >= BATCH) flush();
  else if (!timer) timer = setTimeout(flush, FLUSH_MS);
}

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => flush(true));
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(true); });
}
