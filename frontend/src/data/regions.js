// Uganda's four regions and their districts. The list comes from the backend
// (GET /regions/, backend/regions/districts.py), so there is only one list to keep up to date.
import { useEffect, useState } from "react";
import { api } from "../api/client";

export const REGIONS = ["central", "eastern", "northern", "western"];

let cache = null;
let pending = null;

function load() {
  if (cache) return Promise.resolve(cache);
  if (!pending) {
    pending = api.get("/regions/")
      .then((data) => { cache = Array.isArray(data) ? data : []; return cache; })
      .catch((e) => { pending = null; throw e; });
  }
  return pending;
}

/** [{ slug, name, districts: [...] }], or [] while loading. */
export function useRegions() {
  const [regions, setRegions] = useState(cache || []);
  useEffect(() => {
    let live = true;
    if (!cache) load().then((r) => live && setRegions(r)).catch(() => {});
    return () => { live = false; };
  }, []);
  return regions;
}

/** Districts of one region, or of all regions when none is chosen; alphabetical. */
export function districtsOf(regions, region) {
  const list = region ? regions.filter((r) => r.slug === region) : regions;
  return list.flatMap((r) => r.districts).sort((a, b) => a.localeCompare(b));
}

/** The region slug a district belongs to, or "" when it is not in the list. */
export function regionOf(regions, district) {
  const d = (district || "").trim().toLowerCase();
  const hit = regions.find((r) => r.districts.some((x) => x.toLowerCase() === d));
  return hit ? hit.slug : "";
}
