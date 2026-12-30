/*
 * Small behaviours every page gets without asking, installed once from main.jsx:
 *  - links start loading their page on hover or focus (prefetch)
 *  - "/" focuses the page's search
 *  - images reveal behind a soft mask when they arrive
 *  - horizontal rows give a little past their edge and spring back (rubber band)
 *  - a successful action pulses the button that started it
 */
import { toast } from "sonner";
import { installPrefetch } from "./prefetch";
import { focusSearch } from "../hooks/useShortcut";
import { pulse } from "../hooks/usePulse";

const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function installSearchKey() {
  window.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    const el = e.target;
    if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
    if (document.querySelector('[aria-modal="true"]')) return;
    if (focusSearch()) e.preventDefault();
  });
}

function installImageReveal() {
  document.addEventListener(
    "load",
    (e) => {
      const img = e.target;
      if (img?.tagName === "IMG" && !img.hasAttribute("data-loaded")) img.setAttribute("data-loaded", "");
    },
    true
  );
}

/* Rubber band: when a sideways row is already at its edge and the finger keeps pulling,
   the row follows a fraction of the way, then springs back on release. */
function installRubberBand() {
  let el = null;
  let startX = 0;
  let startY = 0;
  let edge = 0; // -1 at the start, 1 at the end
  let active = false;
  const scrollable = (node) => {
    for (let n = node; n && n !== document.body; n = n.parentElement) {
      if (n.scrollWidth > n.clientWidth + 1) {
        const ox = getComputedStyle(n).overflowX;
        if (ox === "auto" || ox === "scroll") return n;
      }
    }
    return null;
  };
  const reset = () => {
    if (!el) return;
    el.classList.remove("tg-dragging");
    el.style.transform = "";
    const done = el;
    setTimeout(() => done.classList.remove("tg-rubber"), 450);
    el = null;
    active = false;
  };
  document.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches.length !== 1 || reduced()) return;
      const n = scrollable(e.target);
      if (!n || n.closest("[data-no-rubber], .leaflet-container")) return;
      el = n;
      startX = e.touches[0].clientX;
      startY = e.touches[0].clientY;
      active = false;
    },
    { passive: true }
  );
  document.addEventListener(
    "touchmove",
    (e) => {
      if (!el) return;
      const dx = e.touches[0].clientX - startX;
      const dy = e.touches[0].clientY - startY;
      if (!active) {
        if (Math.abs(dy) > Math.abs(dx)) { el = null; return; }
        const atStart = el.scrollLeft <= 0;
        const atEnd = el.scrollLeft + el.clientWidth >= el.scrollWidth - 1;
        edge = dx > 0 && atStart ? -1 : dx < 0 && atEnd ? 1 : 0;
        if (!edge || Math.abs(dx) < 4) return;
        active = true;
        el.classList.add("tg-rubber", "tg-dragging");
      }
      if ((edge === -1 && dx < 0) || (edge === 1 && dx > 0)) { el.style.transform = ""; return; }
      const pull = Math.sign(dx) * Math.min(64, Math.pow(Math.abs(dx), 0.72));
      el.style.transform = `translate3d(${pull}px, 0, 0)`;
    },
    { passive: true }
  );
  document.addEventListener("touchend", reset, { passive: true });
  document.addEventListener("touchcancel", reset, { passive: true });
}

/* Pulse to confirm: remember what was pressed last; when a success toast follows
   within a few seconds, that button gives a short ring. */
function installSuccessPulse() {
  let last = null;
  let at = 0;
  document.addEventListener(
    "pointerdown",
    (e) => {
      const b = e.target?.closest?.("button, [role='button'], .ws-btn, .btn");
      if (b) { last = b; at = Date.now(); }
    },
    true
  );
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const b = e.target?.closest?.("button, [role='button']");
      if (b) { last = b; at = Date.now(); }
    },
    true
  );
  try {
    const original = toast.success;
    if (typeof original !== "function" || original.__tgPulse) return;
    const wrapped = (...args) => {
      if (last && Date.now() - at < 8000 && last.isConnected) pulse(last);
      last = null;
      return original(...args);
    };
    wrapped.__tgPulse = true;
    toast.success = wrapped;
  } catch {
    /* a frozen toast object: no pulse, nothing else changes */
  }
}

let installed = false;
export function installRuntime() {
  if (installed || typeof window === "undefined") return;
  installed = true;
  installPrefetch();
  installSearchKey();
  installImageReveal();
  installRubberBand();
  installSuccessPulse();
}
