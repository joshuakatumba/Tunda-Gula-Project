import { useEffect, useRef } from "react";

/**
 * Predictive back: an open sheet owns one history entry, so the phone's Back button
 * (or the browser's) closes the sheet first instead of leaving the page.
 * Removing the entry is deferred: React may unmount and remount the same sheet at once
 * (StrictMode, fast refresh), and an immediate history.back() would close the new one.
 */
export function useBackToClose(onClose, enabled = true) {
  const onCloseRef = useRef(onClose);
  useEffect(() => { onCloseRef.current = onClose; }, [onClose]);
  const idRef = useRef(`s${Math.random().toString(36).slice(2)}`);
  const pendingRef = useRef(null);
  useEffect(() => {
    if (!enabled) return undefined;
    const id = idRef.current;
    if (pendingRef.current) { clearTimeout(pendingRef.current); pendingRef.current = null; }
    if (window.history.state?.modal !== id) window.history.pushState({ ...window.history.state, modal: id }, "");
    const onPop = (e) => { if (e.state?.modal !== id) onCloseRef.current?.(); };
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener("popstate", onPop);
      pendingRef.current = setTimeout(() => {
        pendingRef.current = null;
        if (window.history.state?.modal === id) window.history.back();
      }, 0);
    };
  }, [enabled]);
}

/** Stop the page behind a sheet from scrolling. */
export function useLockScroll(enabled = true) {
  useEffect(() => {
    if (!enabled) return undefined;
    const b = document.body.style.overflow;
    const h = document.documentElement.style.overflow;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = b;
      document.documentElement.style.overflow = h;
    };
  }, [enabled]);
}

const SCROLLERS = ".modal-b, .ws-modal-b, .drawer-content, .tg-sheet-body, [data-scroll]";

/**
 * Swipe down to dismiss on phones. The sheet follows the finger; past ~120px (or a quick
 * flick) it slides away and onClose runs. Pulling up gives a little and springs back.
 * Only starts when the sheet's own content is scrolled to the top.
 */
export function useSwipeToDismiss(ref, onClose, { enabled = true, maxWidth = 768 } = {}) {
  const onCloseRef = useRef(onClose);
  useEffect(() => { onCloseRef.current = onClose; }, [onClose]);
  useEffect(() => {
    const el = ref.current;
    if (!el || !enabled) return undefined;
    let startY = 0;
    let startX = 0;
    let startT = 0;
    let dy = 0;
    let state = "idle"; // idle | maybe | drag
    const narrow = () => window.matchMedia(`(max-width: ${maxWidth}px)`).matches;

    const onStart = (e) => {
      if (e.touches.length !== 1 || !narrow()) return;
      if (e.target.closest("input, textarea, select, [contenteditable], [data-no-swipe], .leaflet-container")) return;
      const scroller = e.target.closest(SCROLLERS);
      if (scroller && el.contains(scroller) && scroller.scrollTop > 0) return;
      startY = e.touches[0].clientY;
      startX = e.touches[0].clientX;
      startT = performance.now();
      dy = 0;
      state = "maybe";
    };
    const onMove = (e) => {
      if (state === "idle") return;
      const y = e.touches[0].clientY - startY;
      const x = e.touches[0].clientX - startX;
      if (state === "maybe") {
        if (Math.abs(x) > Math.abs(y) || Math.abs(y) < 6) { if (Math.abs(x) > 10) state = "idle"; return; }
        if (y < 0) { state = "idle"; return; } // scrolling content up
        state = "drag";
        el.classList.add("tg-dragging");
      }
      e.preventDefault();
      dy = y;
      const shown = dy >= 0 ? dy : -Math.pow(-dy, 0.7); // rubber band past the top edge
      el.style.transform = `translate3d(0, ${shown}px, 0)`;
    };
    const onEnd = () => {
      if (state !== "drag") { state = "idle"; return; }
      state = "idle";
      el.classList.remove("tg-dragging");
      const speed = dy / Math.max(1, performance.now() - startT);
      el.style.transition = "transform 240ms var(--ease-height)";
      if (dy > 120 || (dy > 32 && speed > 0.5)) {
        el.style.transform = "translate3d(0, 110%, 0)";
        setTimeout(() => onCloseRef.current?.(), 180);
      } else {
        el.style.transform = "";
        setTimeout(() => { el.style.transition = ""; }, 260);
      }
    };
    el.addEventListener("touchstart", onStart, { passive: true });
    el.addEventListener("touchmove", onMove, { passive: false });
    el.addEventListener("touchend", onEnd);
    el.addEventListener("touchcancel", onEnd);
    return () => {
      el.removeEventListener("touchstart", onStart);
      el.removeEventListener("touchmove", onMove);
      el.removeEventListener("touchend", onEnd);
      el.removeEventListener("touchcancel", onEnd);
    };
  }, [ref, enabled, maxWidth]);
}

/** Esc closes. */
export function useEscape(onClose, enabled = true) {
  const onCloseRef = useRef(onClose);
  useEffect(() => { onCloseRef.current = onClose; }, [onClose]);
  useEffect(() => {
    if (!enabled) return undefined;
    const h = (e) => { if (e.key === "Escape") onCloseRef.current?.(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [enabled]);
}

/** Everything a sheet needs: back closes it, swipe down closes it, Esc closes it, the page holds still. */
export function useSheet(ref, onClose, { back = true, swipe = true, escape = true, lock = true } = {}) {
  useBackToClose(onClose, back);
  useSwipeToDismiss(ref, onClose, { enabled: swipe });
  useEscape(onClose, escape);
  useLockScroll(lock);
}
