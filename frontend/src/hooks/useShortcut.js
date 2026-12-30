import { useEffect, useRef } from "react";

const typing = (el) => !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

/**
 * Run handler when a key is pressed anywhere on the page, but never while typing.
 * key: "/" or "n" or "mod+k" (Ctrl on Windows and Linux, Cmd on a Mac).
 */
export function useShortcut(key, handler, { enabled = true, allowInInputs = false } = {}) {
  const ref = useRef(handler);
  useEffect(() => { ref.current = handler; }, [handler]);
  useEffect(() => {
    if (!enabled || !key) return undefined;
    const parts = key.toLowerCase().split("+");
    const want = parts.pop();
    const mod = parts.includes("mod");
    const shift = parts.includes("shift");
    const onKey = (e) => {
      if (e.defaultPrevented || e.isComposing) return;
      if (!allowInInputs && typing(e.target)) return;
      if (mod !== (e.ctrlKey || e.metaKey) || (!mod && e.altKey)) return;
      if (shift && !e.shiftKey) return;
      if (e.key.toLowerCase() !== want) return;
      e.preventDefault();
      ref.current?.(e);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [key, enabled, allowInInputs]);
}

/** Focus the page's search: the first visible search box, else the search button. */
export function focusSearch() {
  const visible = (el) => el && el.offsetParent !== null && !el.disabled;
  const box = [...document.querySelectorAll('[data-search], input[type="search"], input.ws-input.search, input[name="search"], input[name="q"]')].find(visible);
  if (box) { box.focus(); box.select?.(); return true; }
  const btn = [...document.querySelectorAll(".ws-search, [data-search-button]")].find(visible);
  if (btn) { btn.click(); return true; }
  return false;
}
