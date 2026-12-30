import React from "react";

/* A list card that shows one line. Tapping it opens the details (see AdminDisputes).
   A dot marks something waiting for the person. */
export function TapCard({ title, dot = false, dotLabel, onClick, style }) {
  return (
    <button type="button" className="card tg-tap-card" onClick={onClick} style={style}>
      <span className="tg-tap-title">{title}</span>
      {dot && <span className="tg-tap-dot" aria-label={dotLabel} />}
    </button>
  );
}

/* The label/value rows inside a details sheet. Empty values are left out. */
export function Facts({ rows }) {
  return (
    <dl className="tg-facts">
      {rows.filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false).map(([k, v], i) => (
        <div key={i}><dt>{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  );
}
