/** Number colors by meaning: money gold, waiting clay, losses red, information sky. */
export const TONE_COLOR = {
  money: "var(--color-gold)",
  wait: "var(--color-clay)",
  loss: "var(--color-tomato)",
  info: "var(--color-sky)",
};

/** Money amounts ("UGX ...") are gold unless a tone is given. */
export const valueTone = (value, tone) => tone || (typeof value === "string" && value.startsWith("UGX") ? "money" : null);

export const Stat = ({ label, value, sub, tone }) => {
  const color = TONE_COLOR[valueTone(value, tone)];
  return <div
  style={{
    background: "var(--color-paper)",
    border: "1px solid var(--color-fog)",
    borderRadius: "var(--radius-cards)",
    padding: "var(--card-pad)",
    boxShadow: "var(--shadow-subtle)",
    display: "flex",
    flexDirection: "column",
    justifyContent: "center"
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
}}>{value}</div>{sub && <div style={{
  fontFamily: "var(--font-inter)",
  fontSize: "12px",
  color: "var(--color-pebble)"
}}>{sub}</div>}</div>;
};
