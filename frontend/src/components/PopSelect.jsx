import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "../icons";

/**
 * A pill that opens a small rounded list: the custom replacement for a native <select>.
 * options: [[value, label], ...] or plain values. Arrow keys, Home/End, Enter, Esc, outside click.
 * While open the rest of the page dims and blurs a little, so only the list is in focus.
 */
export function PopSelect({ value, onChange, options = [], label, className = "", align = "left", icon = null, style }) {
  const opts = options.map((o) => (Array.isArray(o) ? o : [o, o]));
  const selected = Math.max(0, opts.findIndex(([v]) => v === value));
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(selected);
  const [pos, setPos] = useState(null);
  const btnRef = useRef(null);
  const listRef = useRef(null);
  const id = useId().replace(/:/g, "");

  const place = useCallback(() => {
    const b = btnRef.current?.getBoundingClientRect();
    if (!b) return;
    const width = Math.max(220, b.width);
    let left = align === "right" ? b.right - width : b.left;
    left = Math.min(Math.max(8, left), window.innerWidth - width - 8);
    setPos({ top: Math.round(b.bottom + 8), left: Math.round(left) });
  }, [align]);

  useLayoutEffect(() => {
    if (!open) return undefined;
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  useEffect(() => {
    if (!open) return undefined;
    setActive(selected);
    listRef.current?.focus({ preventScroll: true });
    const outside = (e) => {
      if (!btnRef.current?.contains(e.target) && !listRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) btnRef.current?.focus({ preventScroll: true });
  };
  const choose = (i) => {
    const v = opts[i]?.[0];
    if (v !== undefined && v !== value) onChange?.(v);
    close();
  };

  const onListKey = (e) => {
    const n = opts.length;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % n); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + n) % n); }
    else if (e.key === "Home") { e.preventDefault(); setActive(0); }
    else if (e.key === "End") { e.preventDefault(); setActive(n - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(active); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") close(false);
  };
  const onBtnKey = (e) => {
    if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) { e.preventDefault(); setOpen(true); }
  };

  return (
    <div className={`tg-pop ${open ? "is-open" : ""} ${className}`} style={style}>
      <button
        ref={btnRef}
        type="button"
        className="tg-pop-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={id}
        aria-label={label}
        title={label}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={onBtnKey}
      >
        {icon}
        <span>{opts[selected]?.[1]}</span>
        <ChevronDown className="chev" size={16} aria-hidden="true" />
      </button>
      <div className={`tg-pop-stage ${open ? "is-open" : ""}`} aria-hidden="true" />
      <ul
        ref={listRef}
        id={id}
        role="listbox"
        tabIndex={-1}
        aria-label={label}
        aria-activedescendant={open ? `${id}-${active}` : undefined}
        aria-hidden={!open}
        className={`tg-pop-panel tg-morph ${open ? "is-open" : ""}`}
        style={pos ? { "--pop-top": `${pos.top}px`, "--pop-left": `${pos.left}px` } : undefined}
        onKeyDown={onListKey}
      >
        {opts.map(([v, l], i) => (
          <li
            key={String(v)}
            id={`${id}-${i}`}
            role="option"
            aria-selected={v === value}
            className={`tg-pop-item ${open && i === active ? "is-active" : ""}`}
            onPointerEnter={() => setActive(i)}
            onClick={() => choose(i)}
          >
            <span>{l}</span>
            <span className="tick" aria-hidden="true">{v === value && <Check size={16} weight="bold" />}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
