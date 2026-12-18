import { useEffect, useState } from "react";
import { api } from "../../api/client";

const OFF = { chat: false, translate: false, voice: false };
let cached = null;

/** Which Vici features this server has switched on. Asked once, and again on return to the tab while it is off. */
export function useViciStatus() {
  const [status, setStatus] = useState(OFF);
  useEffect(() => {
    let alive = true;
    const ask = () => {
      cached = cached || api.get("/vici/status/");
      cached.then((s) => { if (!s.chat) cached = null; if (alive) setStatus(s); }).catch(() => { cached = null; });
    };
    ask();
    // Switched on, or back after an outage: show it without a page reload.
    const back = () => !document.hidden && !cached && ask();
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => { alive = false; document.removeEventListener("visibilitychange", back); window.removeEventListener("focus", back); };
  }, []);
  return status;
}

/** The message to show for a failed Vici request. */
export const viciError = (err, fallback = "vici.err_unavailable") => {
  if (err.data?.code === "plan_limit") return "vici.err_limit";
  if (err.data?.code === "platform_limit") return "vici.err_today";
  return err.status === 429 ? "vici.err_busy" : fallback;
};
