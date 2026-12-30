import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Loader2, Plus, Minus, History } from "../icons";
import { Head } from "../components/Head";
import { Field } from "../components/Field";
import { Modal } from "../components/Modal";
import { Button } from "../components/ui/Button";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { formatApiError } from "../utils/errorHandler";
import { SpeakRecord } from "../components/SpeakRecord";

const asList = (res) => (Array.isArray(res) ? res : res?.results || []);
const when = (v) => (v ? new Date(v).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "");

/** One line of the stock book: "+20 kg Harvest · 3 Jan". */
export function MovementLine({ m, unit, harvestLabel }) {
  const { t, tu } = useI18n();
  const isIn = m.direction === "in";
  const label = m.reason === "harvest" && harvestLabel ? harvestLabel : t(`stock.reason.${m.reason}`);
  return (
    <div className="between" style={{ fontSize: 13, padding: "6px 0", borderBottom: "1px solid var(--color-fog)", gap: 8 }}>
      <span style={{ minWidth: 0 }}>
        {label}
        <span style={{ color: "var(--color-slate)" }}> · {when(m.created_at)}</span>
      </span>
      <strong style={{ color: isIn ? "var(--color-forest-ink)" : "var(--color-alarm-red)", whiteSpace: "nowrap" }}>
        {isIn ? "+" : "−"}{m.quantity.toLocaleString()} {tu(unit)}
      </strong>
    </div>
  );
}

/** The "Add harvest" / "Record a loss" box. kind is "harvest" or "loss". */
export function StockMoveModal({ product, kind, title, onClose, onSave }) {
  const { t, tu, tp } = useI18n();
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const n = Number(qty);
  const tooMuch = kind === "loss" && n > product.stock_left;
  const ok = Number.isInteger(n) && n > 0 && !tooMuch;
  const save = async () => {
    setBusy(true);
    try {
      await onSave({ quantity: n, note: note.trim() });
      onClose();
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={`${title} · ${tp(product.name)}`}
      onClose={onClose}
      footer={
        <Button variant="primary" block disabled={busy || !ok} onClick={save}>
          {busy ? <Loader2 size={15} className="spin" /> : t("common.save")}
        </Button>
      }
    >
      <div style={{ fontSize: 13, color: "var(--color-slate)" }}>
        {t("stock.you_have", { qty: product.stock_left.toLocaleString(), unit: tu(product.unit) })}
      </div>
      <Field label={t(kind === "harvest" ? "stock.how_much_in" : "stock.how_much_lost", { unit: tu(product.unit) })}>
        <input type="number" inputMode="numeric" min="1" step="1" autoFocus value={qty}
          onChange={(e) => setQty(e.target.value)} placeholder="10" />
      </Field>
      {tooMuch && <div style={{ fontSize: 13, color: "var(--color-alarm-red)" }}>{t("stock.too_much")}</div>}
      <Field label={t("stock.note")}>
        <input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
          placeholder={t(kind === "harvest" ? "stock.note_in_hint" : "stock.note_loss_hint")} />
      </Field>
    </Modal>
  );
}

export default function SellerStock({ say, onOpenListings, onChanged }) {
  const { t, tu, tp } = useI18n();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [moving, setMoving] = useState(null); // { product, kind }
  const [open, setOpen] = useState(null); // product id whose history is shown
  const [history, setHistory] = useState([]);

  const load = useCallback(async () => {
    try {
      setRows(asList(await api.get(ENDPOINTS.stock)));
    } catch (err) {
      toast.error(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const showHistory = async (p) => {
    if (open === p.id) { setOpen(null); return; }
    setOpen(p.id);
    setHistory([]);
    try {
      setHistory(asList(await api.get(ENDPOINTS.stockMovements(p.id))));
    } catch (err) {
      toast.error(formatApiError(err));
    }
  };

  const save = async ({ quantity, note }) => {
    const { product, kind } = moving;
    const url = kind === "harvest" ? ENDPOINTS.stockHarvest(product.id) : ENDPOINTS.stockLoss(product.id);
    const res = await api.post(url, { quantity, note });
    setRows((rs) => rs.map((r) => (r.id === product.id ? { ...r, ...res.product } : r)));
    if (open === product.id) setHistory((h) => [res.movement, ...h]);
    say?.(t(kind === "harvest" ? "stock.saved_in" : "stock.saved_loss"), "success");
    onChanged?.();
  };

  return (
    <>
      <Head title={t("stock.title")} lede={t("stock.lede")} action={<SpeakRecord onSaved={() => { load(); onChanged?.(); }} />} />
      {loading ? (
        <div className="card" style={{ padding: 24, textAlign: "center", color: "var(--color-slate)" }}>{t("common.loading")}</div>
      ) : rows.length === 0 ? (
        <div className="card" style={{ textAlign: "center", padding: "40px 20px" }}>
          <h2 style={{ fontSize: 17, fontWeight: 700, margin: "0 0 8px" }}>{t("stock.empty")}</h2>
          <p style={{ margin: "0 0 14px", color: "var(--color-slate)", fontSize: 14 }}>{t("stock.empty_text")}</p>
          {onOpenListings && <Button variant="primary" onClick={onOpenListings}>{t("seller.add_listing")}</Button>}
        </div>
      ) : (
        <div className="stack" style={{ gap: 12 }}>
          {rows.map((p) => (
            <div key={p.id} className="card" style={{ padding: 14 }}>
              <div className="between" style={{ alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 16, fontWeight: 700 }}>{tp(p.name)}</div>
                  {!p.is_active && <div style={{ fontSize: 12, color: "var(--color-slate)" }}>{t("stock.hidden")}</div>}
                </div>
                <div style={{ textAlign: "right" }}>
                  <div style={{ fontSize: 12, color: "var(--color-slate)" }}>{t("stock.left")}</div>
                  <div style={{ fontSize: 22, fontWeight: 700, color: p.stock_left > 0 ? "var(--color-obsidian)" : "var(--color-alarm-red)" }}>
                    {p.stock_left.toLocaleString()} <span style={{ fontSize: 14, fontWeight: 500 }}>{tu(p.unit)}</span>
                  </div>
                </div>
              </div>
              {p.stock_left === 0 && <div style={{ fontSize: 13, color: "var(--color-alarm-red)", marginTop: 4 }}>{t("stock.none_left")}</div>}
              <div className="row" style={{ gap: 8, marginTop: 12, flexWrap: "wrap" }}>
                <Button variant="primary" size="sm" onClick={() => setMoving({ product: p, kind: "harvest" })}>
                  <Plus size={14} /> {t("stock.add_harvest")}
                </Button>
                <Button variant="outline" size="sm" disabled={p.stock_left === 0} onClick={() => setMoving({ product: p, kind: "loss" })}>
                  <Minus size={14} /> {t("stock.record_loss")}
                </Button>
                <Button variant="outline" size="sm" onClick={() => showHistory(p)} aria-expanded={open === p.id}>
                  <History size={14} /> {t("stock.history")}
                </Button>
              </div>
              {open === p.id && (
                <div style={{ marginTop: 10 }}>
                  {history.length === 0
                    ? <div style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("common.loading")}</div>
                    : history.map((m) => <MovementLine key={m.id} m={m} unit={p.unit} />)}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {moving && (
        <StockMoveModal
          product={moving.product}
          kind={moving.kind}
          title={t(moving.kind === "harvest" ? "stock.add_harvest" : "stock.record_loss")}
          onClose={() => setMoving(null)}
          onSave={save}
        />
      )}
    </>
  );
}
