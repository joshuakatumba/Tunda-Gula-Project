import React, { useEffect, useState } from "react";
import { Check, Pencil, RotateCcw, X } from "../../icons";
import { useI18n } from "../../context/I18nContext";
import { Button } from "../ui";
import { CATEGORIES, MONEY_KINDS, RECORD_KINDS, STOCK_KINDS, missingOf, productOf, recordLine, savedLine, todayIso, tooMuch } from "./record";

/** Work Vici has prepared. Nothing is saved until the person confirms here or says yes. */
export function ActionCard({ action, onConfirm, onCancel, onUndo, onEdit }) {
  if (action.kind === "record") return <RecordCard action={action} onConfirm={onConfirm} onCancel={onCancel} onUndo={onUndo} onEdit={onEdit} />;
  return <CreateCard action={action} onConfirm={onConfirm} onCancel={onCancel} />;
}

function CreateCard({ action, onConfirm, onCancel }) {
  const { t } = useI18n();
  const { what, rows, status, error } = action;
  return (
    <div className="vici-card" role="group" aria-label={t(`vici.do_${what}`)}>
      <b>{t(`vici.do_${what}`)}</b>
      <dl>
        {rows.map(([key, value]) => (
          <div key={key} className={key === "to_pay" ? "sum" : undefined}><dt>{t(`vici.row_${key}`)}</dt><dd translate="no">{value}</dd></div>
        ))}
      </dl>
      {what === "farmer" && status !== "saved" && <p className="vici-note">{t("vici.consent_note")}</p>}
      {error && <div className="ws-alert danger" role="alert">{error}</div>}
      {status === "saved" && <div className="vici-done"><Check size={16} />{t("vici.saved")}</div>}
      {status === "cancelled" && <div className="ws-muted">{t("vici.cancelled")}</div>}
      {(!status || status === "saving") && (
        <div className="vici-card-acts">
          <Button variant="primary" icon={Check} loading={status === "saving"} onClick={onConfirm}>{t("vici.confirm")}</Button>
          <Button variant="ghost" icon={X} disabled={status === "saving"} onClick={onCancel}>{t("vici.cancel")}</Button>
        </div>
      )}
    </div>
  );
}

/** Seconds left to undo, counting down; 0 when the time is up. */
function useLeft(until) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!until || until <= Date.now()) return undefined;
    const id = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(id);
  }, [until]);
  return until ? Math.max(0, Math.ceil((until - now) / 1000)) : 0;
}

/**
 * A farm record read from what was said: one line, one big Save, and Change.
 * After saving: the stock left, and Undo for 10 seconds.
 */
function RecordCard({ action, onConfirm, onCancel, onUndo, onEdit }) {
  const i18n = useI18n();
  const { t } = i18n;
  const { record: r, status, error, result, undoUntil } = action;
  const [editing, setEditing] = useState(false);
  const product = productOf(action);
  const missing = missingOf(r);
  const over = tooMuch(r, product);
  const left = useLeft(status === "saved" ? undoUntil : null);
  const open = !status || status === "saving";

  return (
    <div className="vici-card vici-rec" role="group" aria-label={t("vici.rec_title")}>
      <p className="vici-rec-line" translate="no">{recordLine(r, product, i18n)}</p>
      {open && r.future && <p className="vici-note">{t("vici.rec_future")}</p>}
      {open && !r.future && missing.length > 0 && <p className="vici-note">{t("vici.rec_missing")}</p>}
      {open && over && <p className="vici-note warn">{t("stock.too_much")}</p>}
      {open && editing && <RecordEditor action={action} onEdit={onEdit} onCancel={onCancel} />}
      {error && <div className="ws-alert danger" role="alert">{error}</div>}
      {(status === "saved" || status === "undoing") && (
        <div className="vici-rec-saved">
          <div className="vici-done" role="status"><Check size={16} />{savedLine(result, i18n)}</div>
          {(left > 0 || status === "undoing") && (
            <Button variant="ghost" icon={RotateCcw} loading={status === "undoing"} onClick={onUndo}>{t("vici.rec_undo")} ({left})</Button>
          )}
        </div>
      )}
      {status === "undone" && <div className="ws-muted" role="status">{t("vici.rec_undone")}</div>}
      {status === "cancelled" && <div className="ws-muted">{t("vici.cancelled")}</div>}
      {open && (
        <div className="vici-rec-acts">
          <Button variant="primary" className="vici-rec-save" icon={Check} loading={status === "saving"}
            disabled={status === "saving" || missing.length > 0 || over} onClick={onConfirm}>{t("common.save")}</Button>
          <Button variant="ghost" icon={editing ? Check : Pencil} disabled={status === "saving"}
            onClick={() => { if (editing && r.future) onEdit({ future: false }); setEditing(!editing); }} aria-expanded={editing}>
            {t(editing ? "vici.rec_done" : "vici.rec_change")}
          </Button>
        </div>
      )}
    </div>
  );
}

/** Change any part of the record. Every change goes back to the card; nothing is saved here. */
function RecordEditor({ action, onEdit, onCancel }) {
  const { t, tp, tu } = useI18n();
  const { record: r, products = [] } = action;
  const product = productOf(action);
  const money = MONEY_KINDS.includes(r.kind);
  const set = (key, cast = (v) => v) => (e) => onEdit({ [key]: cast(e.target.value) });
  const whole = (v) => (v === "" ? null : Math.max(0, Math.floor(Number(v))) || null);
  const pick = (e) => {
    const p = products.find((x) => String(x.id) === e.target.value);
    onEdit({ listing: p ? p.id : null, product: p ? p.name : "", unit: p ? p.unit : "" });
  };
  return (
    <div className="vici-rec-edit">
      <div className="vici-rec-kinds" role="radiogroup" aria-label={t("stock.speak_what")}>
        {RECORD_KINDS.map((k) => (
          <button key={k} type="button" role="radio" aria-checked={r.kind === k} className={r.kind === k ? "on" : ""}
            onClick={() => onEdit({ kind: k, category: k === "expense" ? r.category || "other" : "" })}>{t(`stock.speak_kind_${k}`)}</button>
        ))}
      </div>
      <label>
        <span>{t("stock.speak_product")}</span>
        <select value={r.listing ? String(r.listing) : ""} onChange={pick}>
          <option value="">{STOCK_KINDS.includes(r.kind) ? t("stock.speak_pick_product") : t("stock.speak_product_other")}</option>
          {products.map((p) => <option key={p.id} value={String(p.id)}>{tp(p.name)} ({Number(p.stock_left).toLocaleString("en-UG")} {tu(p.unit)})</option>)}
        </select>
      </label>
      {(STOCK_KINDS.includes(r.kind) || product) && (
        <label>
          <span>{t("stock.speak_how_many")}{product ? ` (${tu(product.unit)})` : ""}</span>
          <input type="number" inputMode="numeric" min="1" step="1" value={r.quantity ?? ""} onChange={set("quantity", whole)} />
        </label>
      )}
      {money && (
        <label>
          <span>{t("stock.speak_money")}</span>
          <input type="number" inputMode="numeric" min="1" step="1" value={r.amount ?? ""} onChange={set("amount", whole)} />
        </label>
      )}
      {r.kind === "expense" && (
        <label>
          <span>{t("stock.speak_category")}</span>
          <select value={r.category || "other"} onChange={set("category")}>
            {CATEGORIES.map((c) => <option key={c} value={c}>{t(`seller.exp_${c}`)}</option>)}
          </select>
        </label>
      )}
      <label>
        <span>{t("stock.speak_day")}</span>
        <input type="date" value={r.date || todayIso()} max={todayIso()} onChange={(e) => onEdit({ date: e.target.value, future: false })} />
      </label>
      <button type="button" className="vici-rec-drop" onClick={onCancel}>{t("vici.rec_drop")}</button>
    </div>
  );
}
