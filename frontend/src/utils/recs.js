// "For you": tell the server a recommended product was opened. Never blocks and never shows an error.
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";

export function sendRecTap(recId, item) {
  if (!recId || !item || item.slot === undefined) return;
  try {
    api.post(ENDPOINTS.recTap, { rec: recId, slot: item.slot, listing: item.id }).catch(() => {});
  } catch {
    // never let this reach the page
  }
}
