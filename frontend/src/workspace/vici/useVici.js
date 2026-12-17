import { useEffect, useState } from "react";
import { api } from "../../api/client";

const OFF = { chat: false, translate: false, voice: false };
let cached = null;

/** Which Vici features this server has switched on. Asked once per page load. */
export function useViciStatus() {
  const [status, setStatus] = useState(OFF);
  useEffect(() => {
    let alive = true;
    cached = cached || api.get("/vici/status/");
    cached.then((s) => alive && setStatus(s)).catch(() => { cached = null; });
    return () => { alive = false; };
  }, []);
  return status;
}

/** The message to show for a failed Vici request. */
export const viciError = (err, fallback = "vici.err_unavailable") => {
  if (err.data?.code === "plan_limit") return "vici.err_limit";
  return err.status === 429 ? "vici.err_busy" : fallback;
};
