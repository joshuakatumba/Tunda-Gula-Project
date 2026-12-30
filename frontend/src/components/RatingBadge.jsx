import React from "react";
import { useI18n } from "../context/I18nContext";

/**
 * Average stars and how many finished orders they come from, for a buyer or a seller.
 * Only the average and the count are ever shown to the other side (rule T7).
 */
export function RatingBadge({ rating, who = "buyer", style }) {
  const { t } = useI18n();
  const count = rating?.count || 0;
  const text = count > 0 ? t("q.rating", { avg: rating.avg, count }) : t(who === "seller" ? "q.new_seller" : "q.new_buyer");
  return (
    <span
      title={count > 0 ? t("q.rating_hint", { count }) : undefined}
      style={{ fontSize: 13, fontWeight: count > 0 ? 600 : 400, color: count > 0 ? "var(--color-forest-ink, #2f5d3a)" : "var(--color-slate, #6b7280)", whiteSpace: "nowrap", ...style }}
    >
      {text}
    </span>
  );
}

export default RatingBadge;
