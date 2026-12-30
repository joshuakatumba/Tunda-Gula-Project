import React from "react";
import { REGIONS } from "../data/regions";
import { priceFor, usePriceRegion, useRegionalPrices } from "../data/regionalPrices";
import { useI18n } from "../context/I18nContext";

/** Choose which region's prices the page shows. Every picker on the page moves together. */
export function RegionPicker({ className = "", style }) {
  const { t } = useI18n();
  const [region, setRegion] = usePriceRegion();
  return (
    <select className={`region-pick ${className}`} style={style} value={region} onChange={(e) => setRegion(e.target.value)}
      aria-label={t("prices.region_pick")} title={t("prices.region_pick")}>
      {REGIONS.map((r) => <option key={r} value={r}>{t(`common.region_${r}`)}</option>)}
    </select>
  );
}

/** "WFP (HDX) · 15 Oct 2026 · estimate": where a price comes from and how old it is. */
export function PriceSource({ p, className = "", style }) {
  const { t } = useI18n();
  if (!p) return null;
  const when = p.date ? new Date(`${p.date}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
  return (
    <small className={`price-src ${className}`} style={style}>
      {[p.source_label, when, p.is_estimate ? t("prices.estimate") : null].filter(Boolean).join(" · ")}
    </small>
  );
}

/** "UGX 200 below the Central price": a listing against the price in its own region. */
export function PriceCompare({ name, unit, price, region, className = "", style }) {
  const { t } = useI18n();
  const rows = useRegionalPrices();
  const ref = priceFor(rows, name, region, unit);
  if (!ref || !price) return null;
  const diff = Number(price) - ref.price;
  const where = t(`common.region_${region}`);
  const amount = `UGX ${Math.abs(diff).toLocaleString()}`;
  const text = diff === 0 ? t("prices.same_as", { region: where })
    : t(diff < 0 ? "prices.below" : "prices.above", { amount, region: where });
  return (
    <div className={`price-cmp ${diff < 0 ? "is-below" : diff > 0 ? "is-above" : ""} ${className}`} style={style}
      title={[ref.source_label, ref.date, ref.is_estimate ? t("prices.estimate") : ""].filter(Boolean).join(" · ")}>
      {text}
    </div>
  );
}
