import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Loader2, Lock, Mic, Square } from "../icons";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { canRecord, useRecorder } from "../workspace/vici/useVoice";
import { openUpgrade } from "./UpgradeSheet";
import { Field } from "./Field";
import { Modal } from "./Modal";
import { Button } from "./ui/Button";

/**
 * "Speak, and the records update themselves" (Premium).
 * Speak (or type) → Sunbird writes it down → the server reads it with plain rules → a confirm card →
 * one tap saves. Nothing is saved without the card.
 */

const KINDS = ["sale", "expense", "harvest", "loss", "stock"];
const CATEGORIES = ["seeds", "fertilizer", "labor", "transport", "other"];
const SPOKEN = [["lg", "Luganda"], ["en", "English"], ["sw", "Kiswahili"], ["nyn", "Runyankore"]];
const todayIso = () => new Date().toISOString().slice(0, 10);
const ugx = (n) => `UGX ${Number(n).toLocaleString("en-UG")}`;
const qs = (org) => (org ? `?org=${encodeURIComponent(org)}` : "");

/** May this person speak records here? Also their products and, for an organization, its money book. */
export function useSpokenRecords(org, changed, skip = false) {
  const [state, setState] = useState(null);
  const load = useCallback(() => {
    if (skip) return;
    api.get(`/vici/records/${qs(org)}`).then(setState).catch(() => setState({ allowed: false }));
  }, [org, skip]);
  useEffect(() => { load(); }, [load, changed]);
  return { ...(state || {}), ready: !!state, reload: load };
}

/** The mic button. org: the organization's slug, or nothing for a farmer's own records. */
export function SpeakRecord({ org = "", access: given, onSaved }) {
  const { t, lang } = useI18n();
  const own = useSpokenRecords(org, undefined, !!given);
  const access = given || own;
  const [open, setOpen] = useState(false);
  if (!access.ready || access.why?.code === "role") return null;

  if (!access.allowed) {
    const upgrade = () => openUpgrade(access.why);
    return (
      <Button variant="outline" size="sm" onClick={upgrade} title={t(org ? "stock.speak_upgrade_org" : "stock.speak_upgrade")}>
        <Lock size={14} /> {t("stock.speak")}
      </Button>
    );
  }
  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        <Mic size={14} /> {t("stock.speak")}
      </Button>
      {open && (
        <SpeakModal org={org} voice={access.voice} startLang={SPOKEN.some(([c]) => c === lang) ? lang : "lg"}
          products={access.products || []} onClose={() => setOpen(false)}
          onSaved={() => { access.reload?.(); onSaved?.(); }} />
      )}
    </>
  );
}

function SpeakModal({ org, voice, startLang, products, onClose, onSaved }) {
  const { t } = useI18n();
  const [spoken, setSpoken] = useState(startLang);
  const [text, setText] = useState("");
  const [reading, setReading] = useState(false);
  const [record, setRecord] = useState(null);
  const [list, setList] = useState(products);

  const read = async (words) => {
    const said = (words ?? text).trim();
    if (!said) return;
    setText(said);
    setReading(true);
    try {
      const res = await api.post("/vici/records/draft/", { text: said, org });
      setList(res.products || []);
      setRecord({ ...res.record, product_other: res.record.listing ? "" : res.record.product });
    } catch (err) {
      toast.error(err.message);
    } finally {
      setReading(false);
    }
  };

  const rec = useRecorder({ lang: spoken, org, onText: (said) => read(said), onError: (key) => toast.error(t(key)) });
  const canSpeak = voice && canRecord();

  if (record) {
    return <ConfirmCard org={org} heard={text} start={record} products={list} onBack={() => setRecord(null)}
      onClose={onClose} onSaved={onSaved} />;
  }
  const busy = rec.state === "transcribing" || reading;
  return (
    <Modal title={t("stock.speak")} onClose={onClose}>
      <p style={{ margin: 0, fontSize: 14, color: "var(--color-slate)" }}>{t("stock.speak_hint")}</p>
      {canSpeak ? (
        <>
          <Field label={t("stock.speak_language")}>
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              {SPOKEN.map(([code, name]) => (
                <button key={code} type="button" className="btn-sm" onClick={() => setSpoken(code)} aria-pressed={spoken === code}
                  style={spoken === code ? { borderColor: "var(--color-forest-ink)", background: "var(--color-linen-mist)", fontWeight: 700 } : undefined}>
                  {name}
                </button>
              ))}
            </div>
          </Field>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8, padding: "8px 0" }}>
            <button type="button" disabled={busy} onClick={rec.state === "recording" ? rec.stop : rec.start}
              aria-label={t("stock.speak")}
              style={{ width: 72, height: 72, borderRadius: "50%", border: "none", cursor: busy ? "default" : "pointer",
                background: rec.state === "recording" ? "var(--color-alarm-red)" : "var(--color-forest-ink)", color: "var(--color-paper)",
                display: "flex", alignItems: "center", justifyContent: "center" }}>
              {busy ? <Loader2 size={28} className="spin" /> : rec.state === "recording" ? <Square size={26} /> : <Mic size={30} />}
            </button>
            <span role="status" style={{ fontSize: 13, color: "var(--color-slate)" }}>
              {rec.state === "recording" ? t("stock.speak_listening") : busy ? t("stock.speak_writing") : ""}
            </span>
          </div>
        </>
      ) : (
        <p style={{ margin: 0, fontSize: 13, color: "var(--color-slate)" }}>{t("stock.speak_no_voice")}</p>
      )}
      <Field label={t("stock.speak_type")}>
        <textarea rows={2} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)}
          placeholder="Twakozeyo emitwalo kkumi" />
      </Field>
      <Button variant="primary" block disabled={busy || !text.trim()} onClick={() => read()}>
        {reading ? <Loader2 size={15} className="spin" /> : t("stock.speak_read")}
      </Button>
    </Modal>
  );
}

/** The card: every field can be changed; "Yes, save" is the only thing that writes. */
function ConfirmCard({ org, heard, start, products, onBack, onClose, onSaved }) {
  const { t, tp, tu } = useI18n();
  const [r, setR] = useState({
    kind: start.kind || "", amount: start.amount ? String(start.amount) : "", quantity: start.quantity ? String(start.quantity) : "",
    listing: start.listing ? String(start.listing) : "", product_other: start.product_other || "", category: start.category || "other",
    date: start.date || todayIso(),
  });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setR((v) => ({ ...v, [k]: e.target ? e.target.value : e }));
  const product = products.find((p) => String(p.id) === r.listing);
  const amount = Number(r.amount) || 0;
  const qty = Number(r.quantity) || 0;
  const money = r.kind === "sale" || r.kind === "expense";
  const stockKind = r.kind === "harvest" || r.kind === "loss" || r.kind === "stock";
  const goesOut = r.kind === "loss" || r.kind === "sale";
  const tooMuch = product && goesOut && qty > product.stock_left;
  const okQty = !r.quantity || (Number.isInteger(qty) && qty > 0);
  const ok = r.kind && okQty && !tooMuch && (money ? amount > 0 : qty > 0 && !!product);
  const saidUnit = start.unit_differs ? start.unit : "";

  const day = r.date === todayIso() ? t("stock.speak_today")
    : r.date === new Date(Date.now() - 864e5).toISOString().slice(0, 10) ? t("stock.speak_yesterday")
      : new Date(r.date).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const name = product ? tp(product.name) : r.product_other;
  const parts = [];
  if (qty) parts.push(`${qty.toLocaleString("en-UG")} ${product ? tu(product.unit) : ""} ${name || ""}`.replace(/\s+/g, " ").trim());
  else if (name) parts.push(name);
  if (r.kind === "expense" && r.category !== "other") parts.push(t(`seller.exp_${r.category}`));
  if (money && amount) parts.push(ugx(amount));
  parts.push(day);
  const summary = r.kind ? `${t(`stock.speak_kind_${r.kind}`)}: ${parts.join(", ")}.` : t("stock.speak_unclear");

  const save = async () => {
    setBusy(true);
    try {
      await api.post("/vici/records/save/", {
        org, kind: r.kind, date: r.date,
        amount: money && amount ? amount : null,
        quantity: qty || null,
        listing: product ? product.id : null,
        product: product ? product.name : r.product_other.trim(),
        unit: product ? product.unit : "",
        category: r.kind === "expense" ? r.category : "",
      });
      toast.success(t("stock.speak_saved"));
      onSaved?.();
      onClose();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  const chip = (on) => (on ? { borderColor: "var(--color-forest-ink)", background: "var(--color-linen-mist)", fontWeight: 700 } : undefined);
  return (
    <Modal title={t("stock.speak_check")} onClose={onClose} footer={
      <div className="row" style={{ gap: 8, width: "100%" }}>
        <Button variant="outline" onClick={onBack}>{t("common.back")}</Button>
        <Button variant="primary" block disabled={busy || !ok} onClick={save}>
          {busy ? <Loader2 size={15} className="spin" /> : t("stock.speak_save")}
        </Button>
      </div>
    }>
      <div style={{ fontSize: 13, color: "var(--color-slate)" }}>
        {t("stock.speak_heard")}: <em>“{heard}”</em>
      </div>
      <div className="card" style={{ padding: 12, fontSize: 16, fontWeight: 600, lineHeight: 1.4 }} role="status">
        {summary} {r.kind && t("stock.speak_save_q")}
      </div>

      <Field label={t("stock.speak_what")}>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          {KINDS.map((k) => (
            <button key={k} type="button" className="btn-sm" aria-pressed={r.kind === k} style={chip(r.kind === k)}
              onClick={() => setR((v) => ({ ...v, kind: k }))}>{t(`stock.speak_kind_${k}`)}</button>
          ))}
        </div>
      </Field>

      {money && (
        <Field label={t("stock.speak_money")}>
          <input type="number" inputMode="numeric" min="1" step="1" value={r.amount} onChange={set("amount")} placeholder="100000" />
        </Field>
      )}

      <Field label={t("stock.speak_product")}>
        <select value={r.listing} onChange={set("listing")}>
          <option value="">{stockKind ? t("stock.speak_pick_product") : t("stock.speak_product_other")}</option>
          {products.map((p) => <option key={p.id} value={String(p.id)}>{tp(p.name)} ({p.stock_left.toLocaleString("en-UG")} {tu(p.unit)})</option>)}
        </select>
      </Field>
      {!product && money && (
        <Field label={t("stock.speak_product_name")}>
          <input value={r.product_other} maxLength={120} onChange={set("product_other")} />
        </Field>
      )}

      {(stockKind || product) && (
        <Field label={`${t("stock.speak_how_many")}${product ? ` (${tu(product.unit)})` : ""}`}>
          <input type="number" inputMode="numeric" min="1" step="1" value={r.quantity} onChange={set("quantity")} />
        </Field>
      )}
      {saidUnit && product && <div style={{ fontSize: 13, color: "var(--color-alarm-red)" }}>{t("stock.speak_unit_check", { said: saidUnit, unit: tu(product.unit) })}</div>}
      {tooMuch && <div style={{ fontSize: 13, color: "var(--color-alarm-red)" }}>{t("stock.too_much")}</div>}
      {product && qty > 0 && r.kind && r.kind !== "expense" && !tooMuch && (
        <div style={{ fontSize: 13, color: "var(--color-slate)" }}>
          {t("stock.speak_stock_note", { n: `${goesOut ? "−" : "+"}${qty.toLocaleString("en-UG")}`, unit: tu(product.unit) })}
        </div>
      )}

      {r.kind === "expense" && (
        <Field label={t("stock.speak_category")}>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            {CATEGORIES.map((c) => (
              <button key={c} type="button" className="btn-sm" aria-pressed={r.category === c} style={chip(r.category === c)}
                onClick={() => setR((v) => ({ ...v, category: c }))}>{t(`seller.exp_${c}`)}</button>
            ))}
          </div>
        </Field>
      )}

      <Field label={t("stock.speak_day")}>
        <input type="date" value={r.date} max={todayIso()} onChange={set("date")} />
      </Field>
      {money && !amount && <div style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("stock.speak_need_money")}</div>}
      {stockKind && !(qty && product) && <div style={{ fontSize: 13, color: "var(--color-slate)" }}>{t("stock.speak_need_qty")}</div>}
    </Modal>
  );
}

export default SpeakRecord;
