import React, { useCallback, useEffect, useRef, useState } from "react";
import { X, Loader2, Inbox, ChevronLeft, ChevronRight } from "../icons";
import { toast } from "sonner";
import { api } from "../api/client";
import "./workspace.css";
import { useI18n } from "../context/I18nContext";
import { Skeleton as Shapes, SkeletonShape } from "../components/ui/Skeleton";
import { useSheet } from "../hooks/useSheet";
import { Sheet as TapSheet } from "../components/Sheet";
import { TapCard, Facts } from "../components/TapCard";

/* ── formatting ─────────────────────────────────────────── */
export const num = (v) => (v === null || v === undefined || v === "" ? "—" : Number(v).toLocaleString("en-UG"));
export const ugx = (v) => (v === null || v === undefined ? "—" : `UGX ${Number(v).toLocaleString("en-UG")}`);
export const date = (v) => (v ? new Date(v).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—");
export const dateTime = (v) => (v ? new Date(v).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
export const today = () => new Date().toISOString().slice(0, 10);
export const plusDays = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
export const asList = (res) => (Array.isArray(res) ? res : res?.results || []);

const TONES = {
  ok: ["paid", "approved", "active", "delivered", "pass", "accepted", "completed", "open", "verified", "sent"],
  warn: ["pending", "pending_payment", "under_review", "conditional", "quoted", "new", "placed"],
  danger: ["failed", "declined", "rejected", "fail", "cancelled", "suspended", "withdrawn", "expired"],
  info: ["assigned", "submitted", "closed", "reserved", "in_transit", "picked_up", "out_for_delivery"],
};
export function toneFor(status) {
  for (const [tone, list] of Object.entries(TONES)) if (list.includes(status)) return tone;
  return "";
}

/* ── data hooks ─────────────────────────────────────────── */
/** Sent on window when Vici saves a record, so the page on screen shows it. */
export const DATA_CHANGED = "tg-data-changed";

export function useFetch(path, deps = []) {
  const [state, setState] = useState({ data: null, loading: !!path, error: null });
  const seq = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const id = ++seq.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await api.get(path);
      if (id === seq.current) setState({ data, loading: false, error: null });
    } catch (e) {
      if (id === seq.current) setState({ data: null, loading: false, error: e });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    window.addEventListener(DATA_CHANGED, load);
    return () => window.removeEventListener(DATA_CHANGED, load);
  }, [load]);
  return { ...state, reload: load };
}

/** Form state with server-side field errors mapped onto inputs. */
export function useForm(initial) {
  const [values, setValues] = useState(initial);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => {
    const v = e?.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e;
    setValues((s) => ({ ...s, [k]: v }));
    if (errors[k]) setErrors((s) => ({ ...s, [k]: undefined }));
  };
  const submit = async (fn) => {
    setBusy(true);
    setErrors({});
    try {
      return await fn(values);
    } catch (e) {
      const data = e.data || {};
      const fieldErrors = {};
      for (const [k, v] of Object.entries(data)) if (k !== "detail" && k !== "code") fieldErrors[k] = Array.isArray(v) ? String(v[0]) : typeof v === "string" ? v : JSON.stringify(v);
      setErrors(fieldErrors);
      throw e;
    } finally {
      setBusy(false);
    }
  };
  return { values, setValues, set, errors, busy, submit };
}

/** Strip empty strings so optional numeric/date fields are omitted rather than rejected. */
export function clean(values) {
  const out = {};
  for (const [k, v] of Object.entries(values)) if (v !== "" && v !== undefined && v !== null) out[k] = v;
  return out;
}

function useLockScroll() {
  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = prev; };
  }, []);
}

function useEsc(onClose) {
  useEffect(() => {
    const h = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
}

/* ── primitives ─────────────────────────────────────────── */
export function Button({ variant = "secondary", size, icon: Icon, loading, children, className = "", ...rest }) {
  const cls = ["ws-btn", variant, size, !children && Icon ? "icon" : "", className].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} disabled={loading || rest.disabled} {...rest}>
      {loading ? <Loader2 size={16} className="spin" /> : Icon ? <Icon size={16} /> : null}
      {children}
    </button>
  );
}

/** Title and actions only: a description or subtitle passed in is not shown. */
export function PageHeader({ title, actions, children }) {
  return (
    <div className="ws-page-h">
      <div>
        <h1>{title}</h1>
        {children}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export const Card = ({ title, action, children, pad = true, className = "" }) => (
  <section className={`ws-card ${pad ? "" : "pad-0"} ${className}`}>
    {title && (
      <div className="ws-card-h" style={pad ? { padding: 0 } : undefined}>
        <h3>{title}</h3>
        {action}
      </div>
    )}
    {children}
  </section>
);

/** tone: money (gold), wait (clay), loss (red), info (sky). Amounts in UGX are money unless told otherwise. */
/** Label and value only; `sub` is not shown. */
export const Kpi = ({ label, value, tone }) => (
  <div className="ws-kpi">
    <div className="ws-label">{label}</div>
    <div className={`v ${tone || (typeof value === "string" && value.startsWith("UGX") ? "money" : "")}`}>{value}</div>
  </div>
);

export const Badge = ({ tone, children }) => <span className={`ws-badge ${tone || ""}`}>{children}</span>;

export function StatusBadge({ status, label }) {
  const { t } = useI18n();
  if (!status) return null;
  const key = `ws.status.${status}`;
  const txt = label || (t(key) !== key ? t(key) : status.replaceAll("_", " "));
  return <Badge tone={toneFor(status)}>{txt}</Badge>;
}

/** Errors show under the field; hints do not. */
export function Field({ label, error, children, full }) {
  return (
    <label className={`ws-field ${full ? "full" : ""} ${error ? "has-error" : ""}`}>
      {label && <span>{label}</span>}
      {children}
      {error ? <em>{error}</em> : null}
    </label>
  );
}

export const Input = ({ bad, className = "", ...p }) => <input className={`ws-input ${bad ? "bad" : ""} ${className}`} {...p} />;
export const Textarea = (p) => <textarea className="ws-textarea" {...p} />;
export function Select({ options = [], placeholder, ...p }) {
  return (
    <select className="ws-select" {...p}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, o];
        return <option key={v} value={v}>{l}</option>;
      })}
    </select>
  );
}
export const Check = ({ label, ...p }) => (
  <label className="ws-check"><input type="checkbox" {...p} /> <span>{label}</span></label>
);

export function Modal({ title, onClose, children, footer, wide }) {
  const { t } = useI18n();
  const sheetRef = useRef(null);
  // Back closes it, a swipe down closes it on phones, Esc closes it, the page behind holds still.
  useSheet(sheetRef, onClose);
  return (
    <div className="ws-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={sheetRef} className={`ws-modal ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="ws-modal-h">
          <h2>{title}</h2>
          <Button variant="ghost" size="sm" icon={X} onClick={onClose} aria-label={t("ws.close")} />
        </div>
        <div className="ws-modal-b">{children}</div>
        {footer && <div className="ws-modal-f">{footer}</div>}
      </div>
    </div>
  );
}

export function Drawer({ title, onClose, children, footer }) {
  const { t } = useI18n();
  useLockScroll();
  useEsc(onClose);
  return (
    <>
      <div className="ws-drawer-overlay" onClick={onClose} />
      <aside className="ws-drawer" role="dialog" aria-modal="true" aria-label={title}>
        <div className="ws-modal-h">
          <h2>{title}</h2>
          <Button variant="ghost" size="sm" icon={X} onClick={onClose} aria-label={t("ws.close")} />
        </div>
        <div className="ws-modal-b">{children}</div>
        {footer && <div className="ws-modal-f">{footer}</div>}
      </aside>
    </>
  );
}

export function Confirm({ title, text, confirmLabel, danger, onConfirm, onClose }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose} footer={<>
      <Button onClick={onClose}>{t("ws.cancel")}</Button>
      <Button variant={danger ? "danger" : "primary"} loading={busy} onClick={async () => {
        setBusy(true);
        try { await onConfirm(); onClose(); } catch (e) { toast.error(e.message); } finally { setBusy(false); }
      }}>{confirmLabel}</Button>
    </>}>
      <p style={{ margin: 0 }}>{text}</p>
    </Modal>
  );
}

/** Icon, title and an optional action; explanatory `text` is not shown. */
export function Empty({ icon: Icon = Inbox, title, action }) {
  return (
    <div className="ws-empty">
      <div className="ic"><Icon size={20} /></div>
      <div>
        <h3>{title}</h3>
        {action}
      </div>
    </div>
  );
}

/**
 * Loading placeholder shaped like what is coming: shape = "lines" (default), "list", "cards",
 * "stats", "detail", "table", "chat" or "form". Skeleton.List, Skeleton.Cards ... work too.
 */
export function Skeleton({ rows = 4, shape = "lines", ...rest }) {
  return <SkeletonShape shape={shape} rows={rows} {...rest} />;
}
Object.assign(Skeleton, { List: Shapes.List, Cards: Shapes.Cards, Stats: Shapes.Stats, Detail: Shapes.Detail, Table: Shapes.Table, Chat: Shapes.Chat, Form: Shapes.Form, Lines: Shapes.Lines });

export function ErrorNote({ error, onRetry }) {
  const { t } = useI18n();
  if (!error) return null;
  return (
    <div className="ws-alert danger" style={{ margin: 16 }}>
      <span>{error.status === 403 ? t("ws.err_forbidden") : error.message || t("ws.err_load")}</span>
      {onRetry && <Button size="sm" onClick={onRetry}>{t("ws.retry")}</Button>}
    </div>
  );
}

/**
 * Data table. columns: [{key, label, render?(row), num?, width?}]
 */
const NOT_TITLE = /^(_|id$|at$|date$|.*_at$|.*_date$)/;

/* On wide screens a table. On a phone each row is one line (its main column); tapping it opens a
   small sheet with the other columns and the row's actions. `title(row)` and `dot(row)` override the
   line and mark rows waiting for the person. Tables with a selection column stay tables. */
export function Table({ columns, rows, onRowClick, loading, error, onRetry, empty, rowKey = "id", title, dot }) {
  const { t } = useI18n();
  const [openKey, setOpenKey] = useState(null);
  if (loading && !rows?.length) return <Skeleton shape="table" cols={Math.min(columns?.length || 4, 6)} />;
  if (error) return <ErrorNote error={error} onRetry={onRetry} />;
  if (!rows?.length) return empty || null;
  const cell = (c, r) => (c.render ? c.render(r) : r[c.key] ?? "—");
  const phone = !columns.some((c) => c.key === "_sel");
  const titleCol = columns.find((c) => !NOT_TITLE.test(c.key)) || columns[0];
  const actionCol = columns.find((c) => c.key === "_actions");
  const titleOf = (r) => (title ? title(r) : cell(titleCol, r));
  const open = openKey != null && rows.find((r) => r[rowKey] === openKey);
  const tap = (r) => (onRowClick && !actionCol ? onRowClick(r) : setOpenKey(r[rowKey]));
  return (
    <>
      <div className={`ws-table-wrap${phone ? " tg-wide-only" : ""}`}>
        <table className="ws-table">
          <thead>
            <tr>{columns.map((c) => <th key={c.key} className={c.num ? "num" : ""} style={c.width ? { width: c.width } : undefined}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r[rowKey]} className={onRowClick ? "click" : ""} onClick={onRowClick ? () => onRowClick(r) : undefined}>
                {columns.map((c) => (
                  <td key={c.key} className={c.num ? "num" : c.key === "_actions" ? "actions" : ""} onClick={c.key === "_actions" ? (e) => e.stopPropagation() : undefined}>
                    {cell(c, r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {phone && (
        <div className="tg-phone-only tg-tap-list">
          {rows.map((r) => <TapCard key={r[rowKey]} title={titleOf(r)} dot={dot?.(r)} onClick={() => tap(r)} />)}
        </div>
      )}
      {open && (
        <TapSheet
          title={<span className="tg-sheet-title">{titleOf(open)}</span>}
          onClose={() => setOpenKey(null)}
          footer={(actionCol || onRowClick) && (
            <div className="ws-row" style={{ justifyContent: "flex-end" }} onClickCapture={(e) => { if (e.target.closest("button, a")) setOpenKey(null); }}>
              {actionCol && cell(actionCol, open)}
              {onRowClick && <Button variant="primary" onClick={() => onRowClick(open)}>{t("ws.open")}</Button>}
            </div>
          )}
        >
          <Facts rows={columns.filter((c) => c !== actionCol && (title || c !== titleCol)).map((c) => [c.label, cell(c, open)])} />
        </TapSheet>
      )}
    </>
  );
}

export function Pager({ data, page, setPage, pageSize = 50 }) {
  const { t } = useI18n();
  if (!data || Array.isArray(data) || !data.count || data.count <= pageSize) return null;
  const pages = Math.ceil(data.count / pageSize);
  return (
    <div className="ws-pager">
      <span>{t("ws.page_of", { page, pages, count: num(data.count) })}</span>
      <span className="ws-spacer" />
      <Button size="sm" icon={ChevronLeft} disabled={!data.previous} onClick={() => setPage(page - 1)} aria-label={t("ws.prev")} />
      <Button size="sm" icon={ChevronRight} disabled={!data.next} onClick={() => setPage(page + 1)} aria-label={t("ws.next")} />
    </div>
  );
}

export function Seg({ value, onChange, options }) {
  return (
    <div className="ws-seg" role="tablist">
      {options.map(([v, l]) => <button key={v} type="button" className={value === v ? "on" : ""} onClick={() => onChange(v)}>{l}</button>)}
    </div>
  );
}

export function Tabs({ value, onChange, options }) {
  const row = useRef(null);
  // On a phone the chosen tab can be past the edge; bring it into view without moving the page.
  useEffect(() => {
    const tab = row.current?.querySelector(".on");
    if (tab) row.current.scrollLeft = tab.offsetLeft - row.current.offsetLeft - 24;
  }, [value]);
  return (
    <div ref={row} className="ws-tabs" role="tablist">
      {options.map(([v, l]) => <button key={v} type="button" role="tab" aria-selected={value === v} className={value === v ? "on" : ""} onClick={() => onChange(v)}>{l}</button>)}
    </div>
  );
}

export function Bar({ value, max }) {
  const pct = max ? Math.min(100, Math.round((100 * value) / max)) : 0;
  return <div className="ws-bar" aria-label={`${pct}%`}><i style={{ width: `${pct}%` }} /></div>;
}

export function MiniChart({ data, labelKey, valueKey }) {
  const max = Math.max(1, ...data.map((d) => d[valueKey] || 0));
  return (
    <div className="ws-chart">
      {data.map((d) => (
        <div className="col" key={d[labelKey]}>
          <b>{d[valueKey] || 0}</b>
          <i style={{ height: `${(100 * (d[valueKey] || 0)) / max}%` }} />
          <small>{d[labelKey]}</small>
        </div>
      ))}
    </div>
  );
}
