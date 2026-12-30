import React from "react";

/**
 * Two icons in one place; changing `on` crossfades them with a blur.
 *   <IconSwap on={copied} a={<Copy size={16} />} b={<Check size={16} />} />
 * a shows while on is false, b while it is true.
 */
export function IconSwap({ on, a, b, className = "", ...rest }) {
  return (
    <span className={`tg-swap ${className}`} {...rest}>
      <span data-on={String(!on)} aria-hidden={on}>{a}</span>
      <span data-on={String(!!on)} aria-hidden={!on}>{b}</span>
    </span>
  );
}
