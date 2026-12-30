export const Button = ({ variant = "primary", size = "md", block = false, children, style, ...props }) => {
  const isSm = size === "sm";
  const baseStyle = {
    fontFamily: "var(--font-inter)",
    fontWeight: 500,
    fontSize: isSm ? "14px" : "15px",
    cursor: "pointer",
    display: block ? "flex" : "inline-flex",
    width: block ? "100%" : "auto",
    minHeight: "44px",
    alignItems: "center",
    justifyContent: "center",
    gap: "6px",
    transition: "transform 120ms var(--ease-link), opacity 160ms var(--ease-link), background-color 160ms var(--ease-link), box-shadow 160ms var(--ease-link)"
  };
  const variants = {
    primary: {
      backgroundColor: "var(--tg-ink)",
      color: "var(--tg-ink-text)",
      borderRadius: "999px",
      padding: isSm ? "0 18px" : "0 24px",
      border: "none"
    },
    outline: {
      backgroundColor: "var(--surface-card)",
      color: "var(--text-primary)",
      borderRadius: "999px",
      padding: isSm ? "0 18px" : "0 24px",
      border: "none",
      boxShadow: "inset 0 0 0 1px rgba(0, 0, 0, 0.08), 0 1px 2px rgba(0, 0, 0, 0.04)"
    },
    text: {
      backgroundColor: "transparent",
      color: "var(--color-obsidian)",
      borderRadius: "999px",
      padding: isSm ? "0 12px" : "0 16px",
      border: "none"
    }
  };
  return <button
    style={{ ...baseStyle, ...variants[variant], ...style, opacity: props.disabled ? 0.5 : 1 }}
    {...props}
  >{children}</button>;
};
