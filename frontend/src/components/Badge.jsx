// Tones: b-green done, b-maize waiting (clay), b-red loss or problem, b-gold money, b-sky information.
const TONES = {
  "b-maize": ["var(--color-clay-soft)", "var(--color-clay)"],
  "b-clay": ["var(--color-clay-soft)", "var(--color-clay)"],
  "b-red": ["var(--color-tomato-soft)", "var(--color-tomato)"],
  "b-gold": ["var(--color-gold-soft)", "var(--color-gold)"],
  "b-sky": ["var(--color-sky-soft)", "var(--color-sky)"],
};

export const Badge = ({ tone = "default", variant, children, style, ...props }) => {
  let bg = "var(--color-fog)";
  let color = "var(--color-charcoal)";
  if (variant === "inverted" || tone === "inverted") {
    bg = "var(--color-obsidian)";
    color = "var(--color-paper)";
  } else if (variant === "accent" || tone === "b-green" || tone === "accent") {
    bg = "var(--color-leaf-soft)";
    color = "var(--color-leaf)";
  } else if (TONES[tone]) {
    [bg, color] = TONES[tone];
  }
  return <span
    style={{
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
      fontFamily: "var(--font-inter)",
      fontWeight: 500,
      fontSize: "var(--fs-caption)",
      borderRadius: "var(--radius-tags)",
      padding: "4px 12px",
      whiteSpace: "nowrap",
      backgroundColor: bg,
      color,
      lineHeight: "1.4",
      ...style
    }}
    {...props}
  >{children}</span>;
};
