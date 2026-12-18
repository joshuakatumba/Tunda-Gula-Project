import { useCallback, useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Check } from "lucide-react";
import { toast } from "sonner";
import { api, setPlanLimitHandler, setTooFastHandler } from "../api/client";
import { translate, useI18n } from "../context/I18nContext";
import { useAuth } from "../context/AuthContext";
import { Modal } from "./Modal";
import { Button } from "./ui/Button";

const OPEN = "tg-upgrade";
export const openUpgrade = (why = {}) => window.dispatchEvent(new CustomEvent(OPEN, { detail: { scope: "account", ...why } }));

const reason = ({ code, metric, limit, feature }) => {
  if (code === "plan_feature_required") return translate("limit.feature", { feature: feature ? translate(`ws.feature.${feature}`) : "" });
  if (metric) return translate("limit.reached", { what: translate(`limit.${metric}`), n: Number(limit).toLocaleString("en-UG") });
  return "";
};

// The server refuses anything past a plan's limit. Say so in the person's language and open the upgrade screen.
setPlanLimitHandler((data) => { openUpgrade(data); return reason(data); });

setTooFastHandler((seconds) => (seconds < 60
  ? translate("limit.wait_seconds", { n: seconds })
  : translate("limit.wait_minutes", { n: Math.ceil(seconds / 60) })));

/** My own plan as a seller or buyer. `changed` asks again, for example after a listing is added. */
export function useAccountPlan(changed) {
  const { user } = useAuth();
  const [plan, setPlan] = useState(null);
  const load = useCallback(() => { if (user) api.get("/billing/me/").then(setPlan).catch(() => {}); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load, changed]);
  return plan;
}

/** One screen for every "you have reached your limit". Mounted once, above all pages. */
export function UpgradeSheet() {
  const [why, setWhy] = useState(null);
  const { pathname } = useLocation();
  useEffect(() => {
    const show = (e) => setWhy(e.detail);
    window.addEventListener(OPEN, show);
    return () => window.removeEventListener(OPEN, show);
  }, []);
  useEffect(() => setWhy(null), [pathname]);
  if (!why) return null;
  const close = () => setWhy(null);
  const slug = pathname.match(/^\/app\/([^/]+)/)?.[1];
  return why.scope === "account" ? <AccountUpgrade why={why} onClose={close} /> : <OrgUpgrade why={why} slug={slug} onClose={close} />;
}

function OrgUpgrade({ why, slug, onClose }) {
  const { t } = useI18n();
  return (
    <Modal title={t("limit.title")} onClose={onClose}>
      <p className="limit-why">{reason(why)}</p>
      <p className="limit-text">{t("limit.org_text")}</p>
      <Link className="btn-link-primary" to={slug ? `/app/${slug}/settings/billing` : "/pricing"} onClick={onClose}>{t("ws.see_plans")}</Link>
    </Modal>
  );
}

function AccountUpgrade({ why, onClose }) {
  const { t } = useI18n();
  const [asked, setAsked] = useState(0);
  const [busy, setBusy] = useState(false);
  const plan = useAccountPlan(asked);
  const request = async () => {
    setBusy(true);
    try {
      await api.post("/billing/me/");
      setAsked((n) => n + 1);
      toast.success(t("limit.requested"));
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={t("limit.title_pro")} onClose={onClose}>
      {reason(why) && <p className="limit-why">{reason(why)}</p>}
      <ul className="limit-list">
        {Object.entries(plan?.pro_limits || {}).map(([metric, n]) => (
          <li key={metric}><Check size={16} /><span>{t(`limit.${metric}`)}</span><b>{plan.usage[metric] ? `${plan.usage[metric].limit} → ` : ""}{n}</b></li>
        ))}
        <li><Check size={16} /><span>{t("limit.more_language")}</span></li>
      </ul>
      {plan?.plan === "pro" ? <p className="limit-text">{t("limit.have_pro")}</p>
        : plan?.upgrade_requested ? <p className="limit-text" role="status">{t("limit.requested")}</p>
          : <Button variant="primary" block disabled={busy || !plan} onClick={request}>{t("limit.ask_pro")}</Button>}
    </Modal>
  );
}
