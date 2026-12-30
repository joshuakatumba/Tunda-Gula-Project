// Crop prices per region (GET /market/regional/) and the one region the whole page shows.
// Changing the region anywhere changes it everywhere on the page, and it is remembered.
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { REGIONS } from "./regions";

const KEY = "tg-price-region";
const EVENT = "tg-price-region";

let cache = null;
let cachedAt = 0;
let pending = null;

function load() {
  if (cache && Date.now() - cachedAt < 5 * 60 * 1000) return Promise.resolve(cache);
  if (!pending) {
    pending = api.get("/market/regional/")
      .then((d) => { cache = Array.isArray(d?.crops) ? d.crops : []; cachedAt = Date.now(); return cache; })
      .finally(() => { pending = null; });
  }
  return pending;
}

/** [{ crop, unit, prices: { central: { price, date, source, source_label, is_estimate } } }], null while loading. */
export function useRegionalPrices() {
  const [rows, setRows] = useState(cache);
  useEffect(() => {
    let live = true;
    load().then((r) => live && setRows(r)).catch(() => live && setRows((x) => x || []));
    return () => { live = false; };
  }, []);
  return rows;
}

function stored() {
  try {
    const v = localStorage.getItem(KEY);
    return REGIONS.includes(v) ? v : "";
  } catch {
    return "";
  }
}

/** [region, setRegion]. Starts from the saved choice, else the user's own district's region, else Central. */
export function usePriceRegion() {
  let user = null;
  try { user = useAuth().user; } catch { user = null; } // also used outside the auth provider
  const own = REGIONS.includes(user?.region) ? user.region : "";
  const [region, setState] = useState(() => stored() || own || "central");
  useEffect(() => {
    if (!stored() && own) setState(own);
  }, [own]);
  useEffect(() => {
    const on = (e) => setState(e.detail);
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  const set = (r) => {
    if (!REGIONS.includes(r)) return;
    try { localStorage.setItem(KEY, r); } catch { /* private mode: still works for this page */ }
    window.dispatchEvent(new CustomEvent(EVENT, { detail: r }));
  };
  return [region, set];
}

// Same crop names as backend/market_data/crops.py, so a listing called "Fresh tomatoes" finds "Tomatoes".
const CROPS = [
  ["Maize", ["maize", "corn"], ["flour", "meal", "bran", "posho"]],
  ["Beans", ["bean"], ["flour", "soy", "coffee"]],
  ["Cassava", ["cassava"], ["flour", "meal", "chips", "dry", "dried"]],
  ["Millet", ["millet"], ["flour"]],
  ["Sorghum", ["sorghum"], ["flour"]],
  ["Rice", ["rice"], []],
  ["Matooke", ["matooke", "matoke", "plantain", "banana"], ["sweet banana", "ndizi"]],
  ["Tomatoes", ["tomato"], ["paste"]],
  ["Onions", ["onion"], []],
  ["Irish potatoes", ["irish potato", "potatoes", "potato"], ["sweet"]],
  ["Sweet potatoes", ["sweet potato"], []],
  ["Cabbage", ["cabbage"], []],
  ["Groundnuts", ["groundnut", "peanut"], ["paste", "butter"]],
  ["Simsim", ["simsim", "sesame"], []],
  ["Pineapples", ["pineapple"], []],
  ["Avocados", ["avocado"], []],
  ["Mangoes", ["mango"], []],
  ["Oranges", ["orange"], []],
  ["Coffee", ["coffee"], ["instant"]],
];

export function cropOf(name) {
  const s = ` ${String(name || "").toLowerCase().replace(/[^a-z]+/g, " ").trim()} `;
  const hit = CROPS.find(([, words, unless]) => words.some((w) => s.includes(` ${w}`)) && !unless.some((u) => s.includes(u)));
  return hit ? hit[0] : null;
}

/** The regional price entry for a product name and unit in a region, or null. */
export function priceFor(rows, name, region, unit) {
  const crop = cropOf(name);
  if (!rows || !crop || !region) return null;
  const u = String(unit || "kg").toLowerCase();
  const row = rows.find((r) => r.crop === crop && r.unit === u && r.prices[region]);
  return row ? { ...row.prices[region], unit: row.unit, crop } : null;
}
