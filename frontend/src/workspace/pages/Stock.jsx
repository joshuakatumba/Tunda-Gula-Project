import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Minus, Plus, Warehouse } from "../../icons";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { SELLER } from "../nav";
import { SpeakRecord, useSpokenRecords } from "../../components/SpeakRecord";
import {
  asList, Badge, Button, Card, Empty, Field, Input, Kpi, Modal, PageHeader, Pager, Select, Table, date, dateTime, num, ugx, useFetch,
} from "../ui";

/** The cooperative's stock: what is left of each product, buttons to add or remove stock, and the stock book. */
export default function Stock() {
  const { t } = useI18n();
  const { base, can, to, slug } = useOrg();
  const spoken = useSpokenRecords(slug);
  const [page, setPage] = useState(1);
  const [product, setProduct] = useState("");
  const [bookPage, setBookPage] = useState(1);
  const [moving, setMoving] = useState(null); // { product, kind }
  const list = useFetch(`${base}/stock/?page=${page}`);
  const book = useFetch(`${base}/stock/movements/?page=${bookPage}${product ? `&product=${product}` : ""}`);
  const rows = asList(list.data);
  const canMove = can(SELLER);
  const reason = (m) => (m.reason === "harvest" ? t("ws.stock.added") : t(`stock.reason.${m.reason}`));

  const columns = [
    { key: "name", label: t("ws.f.product_name"), render: (p) => (<>{p.name}<span className="sub">{p.category} · {t("ws.f.grade")} {p.grade}</span></>) },
    { key: "stock_left", label: t("stock.left"), num: true, render: (p) => <strong>{num(p.stock_left)} {p.unit}</strong> },
    { key: "is_active", label: t("ws.status"), render: (p) => (p.is_active ? (p.stock_left > 0 ? <Badge tone="ok">{t("ws.visible")}</Badge> : <Badge tone="danger">{t("stock.none_left_short")}</Badge>) : <Badge>{t("ws.hidden")}</Badge>) },
    { key: "last_change_at", label: t("ws.stock.last_change"), render: (p) => dateTime(p.last_change_at) },
  ];
  if (canMove) {
    columns.push({
      key: "_actions", label: "", render: (p) => (
        <div className="ws-row">
          <Button size="sm" variant="primary" icon={Plus} onClick={() => setMoving({ product: p, kind: "harvest" })}>{t("ws.stock.add")}</Button>
          <Button size="sm" icon={Minus} disabled={p.stock_left === 0} onClick={() => setMoving({ product: p, kind: "loss" })}>{t("stock.record_loss")}</Button>
        </div>
      ),
    });
  }

  const bookColumns = [
    { key: "created_at", label: t("ws.date"), render: (m) => dateTime(m.created_at) },
    { key: "product_name", label: t("ws.f.product_name") },
    { key: "quantity", label: t("ws.stock.change"), num: true, render: (m) => (
      <strong style={{ color: m.direction === "in" ? "var(--ws-ok, #1a7f37)" : "var(--ws-danger, #b42318)" }}>
        {m.direction === "in" ? "+" : "−"}{num(m.quantity)} {m.unit}
      </strong>) },
    { key: "reason", label: t("ws.stock.what"), render: (m) => (<>{reason(m)}{m.note && <span className="sub">{m.note}</span>}</>) },
    { key: "balance_after", label: t("stock.left"), num: true, render: (m) => `${num(m.balance_after)} ${m.unit}` },
    { key: "created_by_name", label: t("ws.stock.by"), render: (m) => m.created_by_name || "—" },
  ];

  return (
    <>
      <PageHeader title={t("ws.nav.stock")} description={t("ws.stock.sub")}
        actions={<SpeakRecord org={slug} access={spoken} onSaved={() => { list.reload(); book.reload(); }} />} />
      <Card pad={false}>
        <Table columns={columns} rows={rows} loading={list.loading} error={list.error} onRetry={list.reload}
          empty={<Empty icon={Warehouse} title={t("stock.empty")} text={t("ws.stock.empty_text")}
            action={canMove && <Link className="ws-btn primary sm" to={to("marketplace/products?new=1")}>{t("ws.quick.product")}</Link>} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>

      <Card title={t("ws.stock.book")} pad={false} action={
        <Select value={product} placeholder={t("ws.stock.all_products")} aria-label={t("ws.f.product_name")}
          options={rows.map((p) => [String(p.id), p.name])}
          onChange={(e) => { setProduct(e.target.value); setBookPage(1); }} />
      }>
        <Table columns={bookColumns} rows={asList(book.data)} loading={book.loading} error={book.error} onRetry={book.reload}
          empty={<Empty icon={Warehouse} title={t("ws.stock.book_empty")} />} />
        <Pager data={book.data} page={bookPage} setPage={setBookPage} />
      </Card>

      {spoken.book && <MoneyBook book={spoken.book} />}

      {moving && <MoveModal {...moving} base={base} onClose={() => setMoving(null)}
        onDone={() => { list.reload(); book.reload(); }} />}
    </>
  );
}

function MoveModal({ product, kind, base, onClose, onDone }) {
  const { t } = useI18n();
  const [qty, setQty] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const n = Number(qty);
  const tooMuch = kind === "loss" && n > product.stock_left;
  const ok = Number.isInteger(n) && n > 0 && !tooMuch;
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`${base}/stock/${product.id}/${kind}/`, { quantity: n, note: note.trim() });
      toast.success(t(kind === "harvest" ? "stock.saved_in" : "stock.saved_loss"));
      onDone();
      onClose();
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={`${t(kind === "harvest" ? "ws.stock.add" : "stock.record_loss")} · ${product.name}`} onClose={onClose}
      footer={<>
        <Button onClick={onClose}>{t("ws.cancel")}</Button>
        <Button variant="primary" loading={busy} disabled={!ok} onClick={save}>{t("ws.save")}</Button>
      </>}>
      <p className="ws-muted" style={{ marginTop: 0 }}>{t("stock.you_have", { qty: num(product.stock_left), unit: product.unit })}</p>
      <Field label={t(kind === "harvest" ? "ws.stock.how_much_in" : "stock.how_much_lost", { unit: product.unit })}
        error={tooMuch ? t("stock.too_much") : undefined}>
        <Input type="number" inputMode="numeric" min="1" step="1" autoFocus value={qty} onChange={(e) => setQty(e.target.value)} />
      </Field>
      <Field label={t("stock.note")}>
        <Input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)}
          placeholder={t(kind === "harvest" ? "ws.stock.note_in_hint" : "stock.note_loss_hint")} />
      </Field>
      {kind === "harvest" && <p className="ws-muted" style={{ marginBottom: 0 }}>{t("ws.stock.collections_note")}</p>}
    </Modal>
  );
}

/** Money the cooperative recorded by voice: totals and the latest lines. */
function MoneyBook({ book }) {
  const { t } = useI18n();
  const columns = [
    { key: "date", label: t("ws.date"), render: (r) => date(r.date) },
    { key: "what", label: t("stock.speak_what"), render: (r) => (<>{r.type === "income" ? t("stock.speak_kind_sale") : t("stock.speak_kind_expense")}
      <span className="sub">{[r.what, r.quantity ? `${num(r.quantity)} ${r.unit}` : "", r.category && r.category !== "other" ? t(`seller.exp_${r.category}`) : ""].filter(Boolean).join(" · ")}</span></>) },
    { key: "amount", label: t("stock.speak_money"), num: true, render: (r) => (
      <strong style={{ color: r.type === "income" ? "var(--ws-ok, #1a7f37)" : "var(--ws-danger, #b42318)" }}>{r.type === "income" ? "+" : "−"}{ugx(r.amount)}</strong>) },
    { key: "by", label: t("ws.stock.by"), render: (r) => r.by || "—" },
  ];
  return (
    <Card title={t("stock.speak_book")} pad={false}>
      <div className="ws-row" style={{ padding: 16, gap: 16, flexWrap: "wrap" }}>
        <Kpi label={t("stock.speak_money_in")} value={ugx(book.income)} />
        <Kpi label={t("stock.speak_money_out")} value={ugx(book.expenses)} />
        <Kpi label={t("seller.net_profit")} value={ugx(book.net)} />
      </div>
      <Table columns={columns} rows={book.lines.map((r) => ({ ...r, key: `${r.type}${r.id}` }))} rowKey="key"
        empty={<Empty icon={Warehouse} title={t("stock.speak_book_empty")} text={t("stock.speak_hint")} />} />
    </Card>
  );
}
