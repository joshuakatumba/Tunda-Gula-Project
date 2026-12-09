export const Button = ({ variant = "primary", size = "md", block = false, children, style, ...props }) => {
  const isSm = size === "sm";
  const baseStyle = {
    fontFamily: "var(--font-inter)",
    fontWeight: 500,
    fontSize: isSm ? "13.5px" : "14.5px",
    cursor: "pointer",
    display: block ? "flex" : "inline-flex",
    width: block ? "100%" : "auto",
    minHeight: isSm ? "34px" : "38px",
    alignItems: "center",
    justifyContent: "center",
    gap: "6px",
    transition: "transform 0.12s ease, opacity 0.15s ease, background-color 0.15s ease"
  };
  const variants = {
    primary: {
      backgroundColor: "var(--color-forest-ink)",
      color: "var(--color-paper)",
      borderRadius: "var(--radius-buttons)",
      padding: isSm ? "6px 14px" : "8px 20px",
      border: "none"
    },
    outline: {
      backgroundColor: "var(--color-paper)",
      color: "var(--color-obsidian)",
      borderRadius: "var(--radius-buttons)",
      padding: isSm ? "6px 14px" : "8px 20px",
      border: "1px solid var(--border-subtle)"
    },
    text: {
      backgroundColor: "transparent",
      color: "var(--color-obsidian)",
      borderRadius: "var(--radius-buttons)",
      padding: isSm ? "6px 10px" : "8px 12px",
      border: "none"
    }
  };
  return <button
    style={{ ...baseStyle, ...variants[variant], ...style, opacity: props.disabled ? 0.5 : 1 }}
    {...props}
  >{children}</button>;
};
