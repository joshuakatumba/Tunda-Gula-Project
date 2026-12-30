import { useState } from "react";
import { Sheet } from "./Sheet";

/** Number colors by meaning: money gold, waiting clay, losses red, information sky. */
export const TONE_COLOR = {
  money: "var(--color-gold)",
  wait: "var(--color-clay)",
  loss: "var(--color-tomato)",
  info: "var(--color-sky)",
};

/** Money amounts ("UGX ...") are gold unless a tone is given. */
export const valueTone = (value, tone) => tone || (typeof value === "string" && value.startsWith("UGX") ? "money" : null);

/* A number with its label. Any extra line (`sub`) stays out of the card: tapping the card shows it. */
export const Stat = ({ label, value, sub, tone }) => {
  const [open, setOpen] = useState(false);
  const color = TONE_COLOR[valueTone(value, tone)];
  const Box = sub ? "button" : "div";
  return <><Box
  type={sub ? "button" : undefined}
  onClick={sub ? () => setOpen(true) : undefined}
  className={sub ? "tg-stat-tap" : undefined}
  style={{
    background: "var(--color-paper)",
    border: "1px solid var(--color-fog)",
    borderRadius: "var(--radius-cards)",
    padding: "var(--card-pad)",
    boxShadow: "var(--shadow-subtle)",
    display: "flex",
    flexDirection: "column",
    justifyContent: "center",
    textAlign: "left",
    font: "inherit",
    width: "100%",
    cursor: sub ? "pointer" : undefined
  }}
><div style={{
  fontFamily: "var(--font-inter)",
  fontSize: "14px",
  fontWeight: 500,
  color: "var(--color-slate)"
}}>{label}</div><div style={{
  fontFamily: "var(--font-inter)",
  fontSize: "var(--fs-stat)",
  fontWeight: color ? 600 : 700,
  color: color || "var(--color-obsidian)",
  fontVariantNumeric: "tabular-nums",
  letterSpacing: "-0.3px",
  margin: "8px 0 4px"
}}>{value}</div></Box>{open && <Sheet title={typeof label === "string" ? label : undefined} onClose={() => setOpen(false)}>
  <div style={{ fontSize: 28, fontWeight: 700, color: color || "var(--color-obsidian)", fontVariantNumeric: "tabular-nums" }}>{value}</div>
  <p style={{ margin: "8px 0 0", color: "var(--color-slate)" }}>{sub}</p>
</Sheet>}</>;
};
