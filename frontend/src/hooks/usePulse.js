import { useCallback, useRef } from "react";

/** A short ring around an element to say "done". */
export function pulse(el) {
  if (!el || !el.classList) return;
  el.classList.remove("tg-pulse");
  void el.offsetWidth; // restart the animation
  el.classList.add("tg-pulse");
  el.addEventListener("animationend", () => el.classList.remove("tg-pulse"), { once: true });
}

/** const [ref, fire] = usePulse(); <button ref={ref}> ... fire() after a successful save. */
export function usePulse() {
  const ref = useRef(null);
  const fire = useCallback(() => pulse(ref.current), []);
  return [ref, fire];
}
