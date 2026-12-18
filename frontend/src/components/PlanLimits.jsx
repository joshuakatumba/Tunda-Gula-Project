import { useI18n } from "../context/I18nContext";

/** What a plan allows, as figures. Things the plan does not include are left out. */
export function PlanLimits({ limits }) {
  const { t } = useI18n();
  return (
    <dl className="plan-limits">
      {Object.entries(limits).filter(([, n]) => n > 0).map(([metric, n]) => (
        <div key={metric}><dt>{t(`limit.${metric}`)}</dt><dd>{Number(n).toLocaleString("en-UG")}</dd></div>
      ))}
    </dl>
  );
}
