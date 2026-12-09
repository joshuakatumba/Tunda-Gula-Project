export const Head = ({ title, lede, action }) => <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", flexWrap: "wrap", gap: "16px" }}><div style={{ minWidth: 0 }}><h1 style={{
  fontFamily: "var(--font-display)",
  fontSize: "var(--fs-display)",
  fontWeight: 600,
  letterSpacing: "-0.02em",
  lineHeight: 1.2,
  color: "var(--color-obsidian)",
  margin: 0
}}>{title}</h1>{lede && <p style={{ marginTop: "8px", margin: 0, color: "var(--color-slate)", fontSize: "var(--fs-body)" }}>{lede}</p>}</div>{action && <div>{action}</div>}</div>;
