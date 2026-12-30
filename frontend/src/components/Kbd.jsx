import React from "react";

/** A small keycap hint for a shortcut, shown on desktops only: <Kbd>/</Kbd> */
export function Kbd({ children, className = "", ...rest }) {
  return <kbd className={`tg-kbd ${className}`} aria-hidden="true" {...rest}>{children}</kbd>;
}
