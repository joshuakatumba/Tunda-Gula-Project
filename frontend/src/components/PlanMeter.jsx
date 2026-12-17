import { useI18n } from "../context/I18nContext";
import { openUpgrade, useAccountPlan } from "./UpgradeSheet";

/** "3 of 5" for one limit of my plan, with the way to a bigger plan. Hidden for staff, who have no limits. */
export function PlanMeter({ metric, changed }) {
  const { t } = useI18n();
  const plan = useAccountPlan(changed);
  const use = plan?.usage?.[metric];
  if (!use || plan.unlimited) return null;
  return (
    <div className={`plan-meter ${use.used >= use.limit ? "full" : ""}`}>
      <span>{t(`limit.${metric}`)} <b>{t("limit.of", { used: use.used, limit: use.limit })}</b></span>
      <progress value={Math.min(use.used, use.limit)} max={use.limit || 1} aria-label={t(`limit.${metric}`)} />
      {plan.plan !== "pro" && <button type="button" onClick={() => openUpgrade()}>{t(plan.upgrade_requested ? "limit.waiting" : "limit.get_more")}</button>}
    </div>
  );
}
