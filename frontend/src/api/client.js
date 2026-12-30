import { visitorId } from "../utils/activity";
const API_URL = import.meta.env.VITE_API_URL || (typeof window !== "undefined" ? "/api/v1" : "http://localhost:8000/api/v1");
let onUnauthorized = null;
let onTokenRefresh = null;
let onPlanLimit = null;
let onTooFast = null;
let isRefreshing = false;
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}
export function setTokenRefreshHandler(handler) {
  onTokenRefresh = handler;
}
/** handler(data) opens the upgrade screen and returns the message to show in its place. */
export function setPlanLimitHandler(handler) {
  onPlanLimit = handler;
}
/** handler(seconds) returns the message for a person who must wait before trying again. */
export function setTooFastHandler(handler) {
  onTooFast = handler;
}
function failure(res, data, fallback) {
  const wait = Number(res.headers.get("retry-after"));
  if (res.status === 429 && wait && onTooFast) data.detail = onTooFast(wait);
  if ((data.code === "plan_limit" || data.code === "plan_feature_required") && onPlanLimit) data.detail = onPlanLimit(data) || data.detail;
  const err = new Error(data.detail || data.error || firstFieldError(data) || fallback);
  err.data = data;
  err.status = res.status;
  return err;
}
const PUBLIC_PATHS = ["/accounts/login/", "/accounts/google/", "/accounts/register/", "/accounts/otp/request/", "/accounts/otp/verify/", "/market/prices/", "/public/", "/org/trace/"];
async function request(path, options) {
  const isPublic = PUBLIC_PATHS.some((p) => path.startsWith(p));
  const token = isPublic ? null : localStorage.getItem("tg_token");
  const headers = {
    "Content-Type": "application/json",
    ...token ? { Authorization: `Token ${token}` } : { "X-Visitor-Id": visitorId() }
  };
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      ...headers,
      ...options?.headers ?? {}
    }
  });
  if (res.status === 401 && !isPublic) {
    const data2 = await res.json().catch(() => ({}));
    if (data2.code === "token_expired" && onTokenRefresh && !isRefreshing) {
      isRefreshing = true;
      const refreshed = await onTokenRefresh();
      isRefreshing = false;
      if (refreshed) {
        return request(path, options);
      }
    }
    localStorage.removeItem("tg_token");
    localStorage.removeItem("tg_token_expires_at");
    if (onUnauthorized) onUnauthorized();
    throw new Error("Unauthorized");
  }
  if (res.status === 204) return {};
  const contentType = res.headers.get("content-type") || "";
  let data = {};
  if (contentType.includes("application/json")) {
    try {
      data = await res.json();
    } catch {
      data = {};
    }
  } else {
    if (!res.ok) {
      const err = new Error(`Server returned ${res.status}: ${res.statusText || "Service unavailable"}`);
      err.status = res.status;
      throw err;
    }
  }
  if (!res.ok) throw failure(res, data, "Request failed");
  return data;
}
function firstFieldError(data) {
  if (!data || typeof data !== "object") return "";
  for (const value of Object.values(data)) {
    if (typeof value === "string") return value;
    if (Array.isArray(value) && typeof value[0] === "string") return value[0];
  }
  return "";
}
/** A fresh id for one user action. The server replays its answer if the same action arrives twice. */
export function newIdempotencyKey() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  const b = new Uint8Array(16);
  (typeof crypto !== "undefined" && crypto.getRandomValues ? crypto.getRandomValues(b) : b.forEach((_, i) => { b[i] = Math.random() * 256; }));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
/* POST and PATCH carry an Idempotency-Key, one per call. A retry of the same call (after a
   token refresh) keeps its key, so a double tap or a flaky network never does the work twice.
   Pass opts.idempotencyKey to reuse a key across your own retries. */
const keyed = (opts) => ({ "Idempotency-Key": opts?.idempotencyKey || newIdempotencyKey() });
export const api = {
  get: (path) => request(path),
  post: (path, body, opts) => request(path, { method: "POST", body: body ? JSON.stringify(body) : void 0, headers: keyed(opts) }),
  patch: (path, body, opts) => request(path, { method: "PATCH", body: body ? JSON.stringify(body) : void 0, headers: keyed(opts) }),
  delete: (path) => request(path, { method: "DELETE" }),
  /** Multipart upload (files). Lets the browser set the multipart boundary. */
  upload: async (path, formData, method = "POST") => {
    const token = localStorage.getItem("tg_token");
    const res = await fetch(`${API_URL}${path}`, {
      method,
      body: formData,
      headers: { ...token ? { Authorization: `Token ${token}` } : {}, ...method === "POST" || method === "PATCH" ? keyed() : {} }
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw failure(res, data, "Upload failed");
    return data;
  },
  /** POST JSON and get the binary response (e.g. speech audio) as a Blob. */
  blob: async (path, body) => {
    const token = localStorage.getItem("tg_token");
    const res = await fetch(`${API_URL}${path}`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json", ...token ? { Authorization: `Token ${token}` } : {} }
    });
    if (!res.ok) throw failure(res, await res.json().catch(() => ({})), "Request failed");
    return res.blob();
  },
  /** Download an authenticated file (e.g. CSV) and trigger a browser save. */
  download: async (path, filename) => {
    const token = localStorage.getItem("tg_token");
    const res = await fetch(`${API_URL}${path}`, {
      headers: token ? { Authorization: `Token ${token}` } : {}
    });
    if (!res.ok) throw new Error(res.status === 403 ? "You are not allowed to export this." : "Export failed. Please try again.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1e3);
  }
};
