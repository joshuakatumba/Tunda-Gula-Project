import React, { useState, useEffect } from "react";
import { REF_PRICES } from "../data/refPrices";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { useI18n } from "../context/I18nContext";
import { useRegionalPrices, usePriceRegion } from "../data/regionalPrices";
import { RegionPicker } from "./RegionPicker";
import { TrendingUp, TrendingDown } from "../icons";

const shortDate = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "");

export const PriceRail = () => {
  const { t, tp, tu } = useI18n();
  const [prices, setPrices] = useState(REF_PRICES);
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
            setPrices(
              items.map((p) => ({
                name: p.name,
                unit: p.unit,
                price: p.price,
                move: p.week_change ?? 0,
                source: p.source,
                date: p.updated_at ? p.updated_at.slice(0, 10) : "",
              }))
            );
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

  // The chosen region's prices when we have them; the national reference prices otherwise.
  const inRegion = (regional || [])
    .filter((r) => r.prices[region])
    .map((r) => ({ name: r.crop, unit: r.unit, move: 0, ...r.prices[region], source: r.prices[region].source_label }));
  const shown = inRegion.length ? inRegion : prices;

  const blockItems = [...shown, ...shown];
  const renderItems = (prefix) =>
    blockItems.map((p, i) => (
      <div className="chalk" key={`${prefix}-${p.name}-${p.unit}-${i}`}>
        <div className="c-name">
          {tp(p.name)} {t("per", { unit: tu(p.unit) })}
        </div>
        <div className="c-price">
          {p.price.toLocaleString()}{" "}
          {p.move !== 0 && (
            <span className={`c-move ${p.move > 0 ? "up" : "down"}`}>
              {p.move > 0 ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
              {Math.abs(p.move)}%
            </span>
          )}
        </div>
        {(p.source || p.date) && (
          <div className="c-src">
            {[p.source, shortDate(p.date), p.is_estimate ? t("prices.estimate") : null].filter(Boolean).join(" · ")}
          </div>
        )}
      </div>
    ));

  return (
    <div className="rail">
      <div className="rail-tag">
        <span className="hide-sm">{t("rail.live")}</span>
        <RegionPicker className="rail-region" />
      </div>
      <div className="rail-marquee">
        <div className="rail-track">
          <div className="rail-content">{renderItems("a")}</div>
          <div className="rail-content" aria-hidden="true">
            {renderItems("b")}
          </div>
        </div>
      </div>
    </div>
  );
};
