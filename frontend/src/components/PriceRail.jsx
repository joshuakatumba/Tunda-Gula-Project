import React, { useState, useEffect } from "react";
import { REF_PRICES } from "../data/refPrices";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { useRegionalPrices, usePriceRegion } from "../data/regionalPrices";
import { RegionPicker } from "./RegionPicker";
import { TrendingUp, TrendingDown, Minus } from "../icons";

const SECONDS_PER_ITEM = 4;

/** The price belt: crop, price, and whether it is rising or falling. It keeps moving. */
export const PriceRail = () => {
  const { t, tp } = useI18n();
  const [prices, setPrices] = useState(REF_PRICES);
  const [paused, setPaused] = useState(false);
  const regional = useRegionalPrices();
  const [region] = usePriceRegion();

  useEffect(() => {
    let alive = true;
    const load = () =>
      api
        .get(ENDPOINTS.prices)
        .then((data) => {
          if (!alive) return;
          const items = Array.isArray(data) ? data : data.results || [];
          if (items.length > 0) {
            setPrices(items.map((p) => ({ name: p.name, unit: p.unit, price: p.price, move: p.week_change ?? 0 })));
          }
        })
        .catch(() => {});
    load();
    const timer = setInterval(load, 30000);
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      alive = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  // The chosen region's prices when we have them; the national ones otherwise.
  // A regional price takes its direction from the national weekly change of the same crop.
  const moveOf = (name) => prices.find((p) => p.name?.toLowerCase() === name?.toLowerCase())?.move ?? 0;
  const inRegion = (regional || [])
    .filter((r) => r.prices[region])
    .map((r) => ({ name: r.crop, unit: r.unit, price: r.prices[region].price, move: moveOf(r.crop) }));
  const shown = (inRegion.length ? inRegion : prices).filter((p) => p.price != null);

  // Each half of the loop holds at least ten items, so the belt never shows a gap.
  const reps = shown.length ? Math.ceil(10 / shown.length) : 0;
  const half = Array.from({ length: reps }, () => shown).flat();
  const duration = `${Math.max(30, half.length * SECONDS_PER_ITEM)}s`;

  const trend = (move) => {
    if (move > 0) return <span className="c-trend up" role="img" aria-label={t("prices.rising")}><TrendingUp size={16} weight="bold" /></span>;
    if (move < 0) return <span className="c-trend down" role="img" aria-label={t("prices.falling")}><TrendingDown size={16} weight="bold" /></span>;
    return <span className="c-trend" role="img" aria-label={t("prices.steady")}><Minus size={16} weight="bold" /></span>;
  };
  const renderItems = (prefix) =>
    half.map((p, i) => (
      <div className="chalk" key={`${prefix}-${p.name}-${p.unit}-${i}`}>
        <span className="c-name">{tp(p.name)}</span>
        <span className="c-price">{Number(p.price).toLocaleString()}</span>
        {trend(p.move)}
      </div>
    ));

  return (
    <div className="rail">
      <div className="rail-tag">
        <RegionPicker className="rail-region" />
      </div>
      <div
        className={`rail-marquee ${paused ? "is-paused" : ""}`}
        role="region"
        aria-label={t("rail.live")}
        onPointerUp={(e) => e.pointerType !== "mouse" && setPaused((v) => !v)}
      >
        <div className="rail-track" style={{ "--rail-dur": duration }}>
          <div className="rail-content">{renderItems("a")}</div>
          <div className="rail-content" aria-hidden="true">
            {renderItems("b")}
          </div>
        </div>
      </div>
    </div>
  );
};
