import React from "react";
import { REGIONS } from "../data/regions";
import { priceFor, usePriceRegion, useRegionalPrices } from "../data/regionalPrices";
import { useI18n } from "../context/I18nContext";
import { PopSelect } from "./PopSelect";

/** Choose which region's prices the page shows. Every picker on the page moves together. */
export function RegionPicker({ className = "", style, align }) {
  const { t } = useI18n();
  const [region, setRegion] = usePriceRegion();
  // Older callers pass the native select's class; the pill has its own look.
  const cls = className.split(/\s+/).filter((c) => c && c !== "ws-select" && c !== "region-pick").join(" ");
  return (
    <PopSelect
      className={`region-pick ${cls}`}
      style={style}
      align={align}
      value={region}
      onChange={setRegion}
      label={t("prices.region_pick")}
      options={REGIONS.map((r) => [r, t(`common.region_${r}`)])}
    />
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
