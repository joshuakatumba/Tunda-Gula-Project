export const Input = ({ label, style, ...props }) => {
  return <div style={{ display: "flex", flexDirection: "column", gap: "8px", width: "100%" }}>{label && <label style={{
    fontFamily: "var(--font-inter)",
    fontWeight: 500,
    fontSize: "13px",
    color: "var(--color-slate)"
  }}>{label}</label>}<input
    style={{
      fontFamily: "var(--font-inter)",
      fontSize: "16px",
      fontWeight: 400,
      minHeight: "48px",
      padding: "12px 16px",
      borderRadius: "var(--radius-inputs)",
      border: "1px solid rgba(0, 0, 0, 0.1)",
      backgroundColor: "var(--color-paper)",
      color: "var(--color-charcoal)",
      transition: "border-color 160ms var(--ease-link), box-shadow 160ms var(--ease-link)",
      ...style
    }}
    {...props}
  /></div>;
};
