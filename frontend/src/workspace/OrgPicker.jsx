import React, { useEffect, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Building2, Plus, ArrowRight } from "../icons";
import { toast } from "sonner";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { useAuth } from "../context/AuthContext";
import { AutoForm } from "./ResourcePage";
import { OrgLogo } from "./Shell";
import { asList, Button, Card, Empty, ErrorNote, Skeleton, useForm } from "./ui";

const ORG_TYPES = ["cooperative", "exporter", "processor", "ngo", "input_supplier", "transporter", "financier", "service_provider", "government"];

export default function OrgPicker() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { user } = useAuth();
  // Only farmers and cooperatives (sellers) create organizations; buyers buy with their own account.
  const canCreate = user?.role === "seller";
  const [params] = useSearchParams();
  const [orgs, setOrgs] = useState(null);
  const [error, setError] = useState(null);
  const [creatingWanted, setCreating] = useState(params.get("new") === "1");
  const creating = canCreate && creatingWanted;
  const form = useForm({ name: "", org_type: "cooperative", district: "", phone: "" });

  const load = () => api.get("/org/").then((r) => setOrgs(asList(r))).catch(setError);
  useEffect(() => { load(); }, []);

  if (error) return <div className="ws ws-plain"><ErrorNote error={error} onRetry={load} /></div>;
  if (!orgs) return <div className="ws ws-plain"><Skeleton rows={6} /></div>;
  if (orgs.length === 1 && !creating && (!canCreate || params.get("new") !== "1")) return <Navigate to={`/app/${orgs[0].slug}/dashboard`} replace />;

  const create = async () => {
    try {
      const org = await form.submit((v) => api.post("/org/", v));
      toast.success(t("ws.org_created"));
      navigate(`/app/${org.slug}/dashboard`);
    } catch (e) { toast.error(e.message); }
  };

  return (
    <div className="ws ws-plain" style={{ placeItems: "start center", padding: "48px 16px" }}>
      <div style={{ width: "100%", maxWidth: 640 }} className="ws-stack">
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 700 }}>{creating ? t("ws.new_org") : t("ws.choose_org")}</h1>
          <p className="ws-muted" style={{ margin: "4px 0 0" }}>{creating ? t("ws.new_org_sub") : t("ws.choose_org_sub")}</p>
        </div>
        {creating ? (
          <Card>
            <AutoForm form={form} fields={[
              { name: "name", label: t("ws.st.org_name"), required: true, full: true },
              { name: "org_type", label: t("ws.st.org_type"), type: "select", options: ORG_TYPES.map((o) => [o, t(`ws.orgtype.${o}`)]), required: true },
              { name: "district", label: t("ws.f.district") },
              { name: "phone", label: t("ws.f.phone"), type: "tel", full: true },
            ]} />
            <p className="ws-small ws-muted">{t("ws.starter_note")}</p>
            <div className="ws-row" style={{ marginTop: 16 }}>
              <Button variant="primary" loading={form.busy} onClick={create}>{t("ws.create_org")}</Button>
              {orgs.length > 0 && <Button variant="ghost" onClick={() => setCreating(false)}>{t("ws.cancel")}</Button>}
            </div>
          </Card>
        ) : (
          <Card pad={false}>
            {orgs.length ? (
              <div className="ws-list">
                {orgs.map((o) => (
                  <Link key={o.slug} to={`/app/${o.slug}/dashboard`} className="ws-list-item click">
                    <OrgLogo org={o} />
                    <div className="main"><div className="t">{o.name}</div><div className="s">{t(`ws.orgtype.${o.org_type}`)} · {t(`org.plan_${o.plan}`)} · {t(`org.role_${o.my_role}`)}</div></div>
                    <ArrowRight size={16} color="var(--g-400)" />
                  </Link>
                ))}
                {canCreate && <button className="ws-list-item click" style={{ border: 0, borderTop: "1px solid var(--g-100)", background: "none", font: "inherit", width: "100%", textAlign: "left" }} onClick={() => setCreating(true)}>
                  <div className="ws-org-logo" style={{ background: "var(--g-100)", color: "var(--g-600)" }}><Plus size={16} /></div>
                  <div className="main"><div className="t">{t("ws.new_org")}</div></div>
                </button>}
              </div>
            ) : canCreate
              ? <Empty icon={Building2} title={t("ws.no_orgs")} text={t("ws.no_orgs_text")} action={<Button variant="primary" onClick={() => setCreating(true)}>{t("ws.create_org")}</Button>} />
              : <Empty icon={Building2} title={t("ws.org_sellers_only_title")} text={t("ws.org_sellers_only")} />}
          </Card>
        )}
        <Link to="/market" className="ws-link-btn">{t("ws.or_browse")}</Link>
      </div>
    </div>
  );
}
