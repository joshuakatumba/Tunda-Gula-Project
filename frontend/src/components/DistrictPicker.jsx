import { useEffect, useState } from "react";
import { Field } from "./Field";
import { Select } from "./ui/Select";
import { useI18n } from "../context/I18nContext";
import { districtsOf, regionOf, useRegions } from "../data/regions";

/** Pick a region first, then a district of that region. Only the district is saved; the server works out the region. */
export function DistrictPicker({ value, onChange, label, grid = true }) {
  const { t } = useI18n();
  const regions = useRegions();
  const [region, setRegion] = useState("");
  useEffect(() => { if (regions.length && value) setRegion((r) => r || regionOf(regions, value)); }, [regions, value]);
  const pickRegion = (r) => {
    setRegion(r);
    if (value && !districtsOf(regions, r).includes(value)) onChange("");
  };
  return (
    <>
      <Field label={t("common.region")}>
        <Select value={region} onChange={pickRegion} placeholder={t("ws.choose")} grid={grid}
          options={regions.map((r) => ({ value: r.slug, label: t(`common.region_${r.slug}`) }))} />
      </Field>
      <Field label={label}>
        <Select value={value} onChange={onChange} placeholder={t("ws.choose")} grid={grid}
          options={districtsOf(regions, region)} />
      </Field>
    </>
  );
}
