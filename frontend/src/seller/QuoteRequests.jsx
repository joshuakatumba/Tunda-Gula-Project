import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { ugx } from "../utils/helpers";
import { formatApiError } from "../utils/errorHandler";
import { Modal } from "../components/Modal";
import { Field } from "../components/Field";
import { Button } from "../components/ui/Button";
import { Badge } from "../components/Badge";
import { FeeNote } from "../components/FeeNote";
import { RatingBadge } from "../components/RatingBadge";

const plusDays = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const input = { width: "100%", height: 48, padding: "0 14px", borderRadius: 12, border: "1px solid var(--border-subtle, #dde2d8)", font: "inherit", fontSize: 16 };

/** A farmer's incoming quote requests: send a price or say no. Every sale starts here (rule Q2). */
export default function QuoteRequests({ say }) {
  const { t } = useI18n();
  const [rows, setRows] = useState(null);
  const [quoting, setQuoting] = useState(null);
  const [form, setForm] = useState({ unit_price: "", quantity: "", valid_until: plusDays(7) });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get("/trade/quotation-requests/?box=received")
      .then((d) => setRows((d.results || d || []).filter((r) => r.status === "open" || r.status === "quoted")))
      .catch(() => setRows([]));
  }, []);
  useEffect(() => { load(); }, [load]);

  const open = (r) => { setQuoting(r); setForm({ unit_price: "", quantity: r.quantity, valid_until: plusDays(7) }); };
  const send = async () => {
    setBusy(true);
    try {
      await api.post(`/trade/quotation-requests/${quoting.id}/quote/`, {
        unit_price: Number(form.unit_price), quantity: Number(form.quantity) || quoting.quantity, valid_until: form.valid_until,
      });
      say?.(t("ws.quote_sent"), "success");
      setQuoting(null);
      load();
    } catch (e) { say?.(formatApiError(e), "error"); } finally { setBusy(false); }
  };
  const decline = async (r) => {
    try { await api.post(`/trade/quotation-requests/${r.id}/decline/`); load(); } catch (e) { say?.(formatApiError(e), "error"); }
  };

  if (!rows || rows.length === 0) return null;
  const total = (Number(form.unit_price) || 0) * (Number(form.quantity) || quoting?.quantity || 0);
  return (
    <section style={{ marginBottom: 20 }}>
      <h2 style={{ fontSize: 17, margin: "0 0 10px" }}>{t("q.farmer_title", { n: rows.length })}</h2>
      <div className="stack" style={{ gap: 10 }}>
        {rows.map((r) => (
          <div className="card" key={r.id} style={{ padding: 14 }}>
            <div className="between" style={{ alignItems: "center", gap: 8 }}>
              <div>
                <b>{r.product_name}</b>
                <div style={{ fontSize: 14, color: "var(--color-slate)" }}>{r.quantity} {r.unit} · {r.buyer_name}</div>
                <RatingBadge rating={r.buyer_rating} who="buyer" />
                {r.comment && <div style={{ fontSize: 14, marginTop: 4 }}>{r.comment}</div>}
              </div>
              {r.status === "quoted" ? <Badge tone="accent">{t("q.req_quoted")}</Badge> : null}
            </div>
            <div className="row" style={{ gap: 8, marginTop: 10 }}>
              <Button size="sm" onClick={() => open(r)}>{t("q.send_price")}</Button>
              {r.status === "open" && <Button size="sm" variant="outline" onClick={() => decline(r)}>{t("ws.decline")}</Button>}
            </div>
          </div>
        ))}
      </div>
      {quoting && (
        <Modal title={t("ws.quote_for", { x: quoting.product_name })} onClose={() => setQuoting(null)}
          footer={<Button block disabled={busy || !(Number(form.unit_price) > 0)} onClick={send}>{busy ? "…" : t("ws.send_quote")}</Button>}>
          <div className="stack" style={{ gap: 14 }}>
            <Field label={t("ws.f.price_per_unit")}><input style={input} type="number" inputMode="numeric" min="1" value={form.unit_price} onChange={(e) => setForm({ ...form, unit_price: e.target.value })} /></Field>
            <Field label={t("ws.f.quantity")}><input style={input} type="number" inputMode="numeric" min="1" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} /></Field>
            <Field label={t("ws.f.valid_until")}><input style={input} type="date" value={form.valid_until} onChange={(e) => setForm({ ...form, valid_until: e.target.value })} /></Field>
            {total > 0 && <div style={{ fontSize: 14, color: "var(--color-slate)" }}>{t("mk.total")}: {ugx(total)}</div>}
            <FeeNote total={total} />
          </div>
        </Modal>
      )}
    </section>
  );
}
