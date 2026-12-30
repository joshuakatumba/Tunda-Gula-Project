/**
 * A record Vici read from what was said: its one line, what it still needs, and the line said after saving.
 * The rules match record_parser.needs() on the server; the server checks again when it saves.
 */

const todayIso = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
const daysAgo = (iso) => Math.round((new Date(todayIso()) - new Date(iso)) / 864e5);
const num = (n) => Number(n).toLocaleString("en-UG");
export const MONEY_KINDS = ["sale", "expense"];
export const STOCK_KINDS = ["harvest", "loss", "stock"];
export const RECORD_KINDS = ["harvest", "sale", "expense", "loss", "stock"];
export const CATEGORIES = ["seeds", "fertilizer", "labor", "transport", "other"];
export { todayIso };

export const productOf = (action) => (action.products || []).find((p) => p.id === action.record.listing);

/** Stock would go below zero: the server refuses it too (R3). */
export const tooMuch = (r, product) => !!product && (r.kind === "loss" || r.kind === "sale") && Number(r.quantity) > product.stock_left;

/** What must be filled in before Save works. */
export function missingOf(r) {
  if (!r.kind) return ["kind"];
  const out = [];
  if (r.future || r.date > todayIso()) out.push("date");
  if (MONEY_KINDS.includes(r.kind) && !r.amount) out.push("amount");
  if (STOCK_KINDS.includes(r.kind)) {
    if (!r.quantity) out.push("quantity");
    if (!r.listing) out.push("listing");
  }
  if (r.kind === "sale" && r.quantity && !r.listing && !r.product) out.push("product");
  return out;
}

/** "Harvest: 20 kg Tomatoes, today" in the person's language. */
export function recordLine(r, product, { t, tp, tu }) {
  const name = product ? tp(product.name) : r.product ? tp(r.product) : "";
  const unit = product ? tu(product.unit) : r.unit ? tu(r.unit) : "";
  const parts = [];
  if (r.quantity) parts.push(`${num(r.quantity)} ${unit} ${name}`.replace(/\s+/g, " ").trim());
  else if (name) parts.push(name);
  if (r.kind === "expense" && r.category && r.category !== "other") parts.push(t(`seller.exp_${r.category}`));
  if (MONEY_KINDS.includes(r.kind) && r.amount) parts.push(`UGX ${num(r.amount)}`);
  if (r.date && !r.future) {
    const ago = daysAgo(r.date);
    parts.push(ago === 0 ? t("stock.speak_today") : ago === 1 ? t("stock.speak_yesterday")
      : new Date(r.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }));
  }
  const kind = r.kind ? t(`stock.speak_kind_${r.kind}`) : t("vici.rec_unclear");
  return parts.length ? `${kind}: ${parts.join(", ")}` : kind;
}

/** "Saved. Tomatoes in stock: 140 kg." */
export function savedLine(result, { t, tp, tu }) {
  const s = result?.stock;
  if (s) return t("vici.rec_saved_stock", { product: tp(s.product), left: num(s.stock_left), unit: tu(s.unit) });
  return t("vici.rec_saved");
}
