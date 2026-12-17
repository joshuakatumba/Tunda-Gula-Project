import { useState } from "react";
import { LogOut, Loader2 } from "lucide-react";
import { Modal } from "./Modal";
import { Field } from "./Field";
import { Button } from "./ui/Button";
import { openUpgrade, useAccountPlan } from "./UpgradeSheet";
import { useAuth } from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { formatApiError } from "../utils/errorHandler";

export const ProfileModal = ({ user, onClose, onLogout, say }) => {
  const { updateProfile } = useAuth();
  const { t } = useI18n();
  const plan = useAccountPlan();
  const [name, setName] = useState(user?.name || "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busyName, setBusyName] = useState(false);
  const [busyPass, setBusyPass] = useState(false);
  const [error, setError] = useState("");

  const saveName = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusyName(true);
    setError("");
    try {
      await updateProfile({ name: name.trim() });
      say?.(t("profile.saved"), "success");
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusyName(false);
    }
  };

  const savePassword = async (e) => {
    e.preventDefault();
    if (!newPassword) return;
    setBusyPass(true);
    setError("");
    try {
      await updateProfile({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      say?.(t("profile.password_saved"), "success");
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusyPass(false);
    }
  };

  return (
    <Modal title={t("nav.profile")} onClose={onClose}>
      {error && (
        <div style={{ color: "var(--color-alarm-red)", background: "#FCE8E8", padding: "10px 14px", borderRadius: "var(--radius-cards)", fontSize: 13 }}>
          {error}
        </div>
      )}

      {plan && !plan.unlimited && (
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
          <span>{t("limit.your_plan")} <b>{t(`limit.plan_${plan.plan}`)}</b>{plan.plan === "pro" && plan.paid_until ? ` · ${t("limit.until", { date: plan.paid_until })}` : ""}</span>
          {plan.plan !== "pro" && <Button variant="outline" size="sm" onClick={() => { onClose(); setTimeout(openUpgrade, 60); }}>{t(plan.upgrade_requested ? "limit.waiting" : "limit.get_more")}</Button>}
        </div>
      )}

      <form onSubmit={saveName}>
        <Field label={t("auth.name")}>
          <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
            <input value={name} onChange={(e) => setName(e.target.value)} style={{ flex: 1 }} />
            <Button type="submit" variant="primary" size="sm" disabled={!name.trim() || name.trim() === user?.name || busyName}>
              {busyName ? <Loader2 size={14} className="spin" /> : t("common.save")}
            </Button>
          </div>
        </Field>
      </form>

      <div className="rule" style={{ margin: "2px 0" }} />

      <form onSubmit={savePassword} className="stack" style={{ gap: 8 }}>
        <Field label={t("profile.current_password")}>
          <input type="password" value={currentPassword} placeholder="••••••••" onChange={(e) => setCurrentPassword(e.target.value)} />
        </Field>
        <Field label={t("profile.new_password")}>
          <input type="password" value={newPassword} placeholder="••••••••" onChange={(e) => setNewPassword(e.target.value)} />
        </Field>
        <Button type="submit" variant="outline" size="sm" block disabled={!newPassword || newPassword.length < 6 || busyPass}>
          {busyPass ? <Loader2 size={14} className="spin" /> : t("profile.update_password")}
        </Button>
      </form>

      <div className="rule" style={{ margin: "2px 0" }} />

      <Button
        variant="outline"
        size="sm"
        block
        style={{ borderColor: "var(--color-alarm-red)", color: "var(--color-alarm-red)" }}
        onClick={() => {
          onClose();
          onLogout();
        }}
      >
        <LogOut size={15} /> {t("nav.logout")}
      </Button>
    </Modal>
  );
};
