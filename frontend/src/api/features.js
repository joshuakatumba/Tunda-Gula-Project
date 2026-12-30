import { useEffect, useState } from "react";
import { api } from "./client";

/**
 * Switches for features that are built but not offered yet (financing, ussd).
 * The server decides (GET /public/features/). Everything stays hidden until it answers,
 * so nobody sees a button that does nothing.
 */
const OFF = { financing: false, ussd: false, loaded: false };
let cached = null;
let pending = null;

function load() {
  if (!pending) {
    pending = api.get("/public/features/")
      .then((f) => { cached = { ...OFF, ...f, loaded: true }; return cached; })
      .catch(() => { pending = null; return OFF; });
  }
  return pending;
}

export function useFeatures() {
  const [flags, setFlags] = useState(cached || OFF);
  useEffect(() => {
    if (cached) return undefined;
    let live = true;
    load().then((f) => live && setFlags(f));
    return () => { live = false; };
  }, []);
  return flags;
}
