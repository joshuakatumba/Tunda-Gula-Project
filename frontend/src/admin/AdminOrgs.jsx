import { useEffect, useState } from "react";
import { Head } from "../components/Head";
import { Badge } from "../components/Badge";
import { Modal } from "../components/Modal";
import { Stat } from "../components/Stat";
import { ResponsiveTable } from "../components/ResponsiveTable";
import { api } from "../api/client";
import { ENDPOINTS } from "../api/endpoints";
import { formatApiError } from "../utils/errorHandler";
import { ugx } from "../utils/helpers";
import { useI18n } from "../context/I18nContext";
import { REGIONS } from "../data/regions";
import ReasonModal from "./ReasonModal";

const mono = { fontVariantNumeric: "tabular-nums" }; // numbers line up, same font as the text
const muted = { textAlign: "center", color: "var(--color-slate)", padding: 24 };

// The platform owners' read-only view of every organization. Opening one is
// written in that organization's own activity log, which its owner can read.
export default function AdminOrgs({ say }) {
  const { t } = useI18n();
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [region, setRegion] = useState("");
  const [open, setOpen] = useState(null);
  const [verifying, setVerifying] = useState(null);
  const [reload, setReload] = useState(0);

  const verify = async (reason) => {
    const org = verifying;
    try {
      await api.post(ENDPOINTS.controlOrgVerify(org.slug), { verified: !org.is_verified, reason });
      say(t(org.is_verified ? "toast.org_unverified" : "toast.org_verified", { name: org.name }), "success");
      setVerifying(null);
      setReload((n) => n + 1);
    } catch (e) {
      say(formatApiError(e), "error");
    }
  };

  useEffect(() => {
    const id = setTimeout(() => {
      const qs = new URLSearchParams({ ...(q ? { q } : {}), ...(region ? { region } : {}) }).toString();
      api.get(ENDPOINTS.platformOrgs + (qs ? `?${qs}` : ""))
        .then((d) => setRows(Array.isArray(d) ? d : d.results || []))
        .catch((e) => { setRows([]); say(formatApiError(e), "error"); });
    }, 250);
    return () => clearTimeout(id);
  }, [q, region, reload]);

  const columns = [
    { key: "name", label: t("admin.col_org"), render: (r) => <strong>{r.name}</strong> },
    { key: "org_type", label: t("admin.col_type"), render: (r) => t(`ws.orgtype.${r.org_type}`) },
    { key: "district", label: t("admin.col_district") },
    { key: "plan", label: t("admin.col_plan"), render: (r) => t(`org.plan_${r.plan}`) },
    { key: "members", label: t("admin.col_members"), render: (r) => <span style={mono}>{r.members}</span> },
    { key: "farmers", label: t("admin.col_farmers"), render: (r) => <span style={mono}>{r.farmers}</span> },
    { key: "sales", label: t("admin.org_sales"), render: (r) => <span style={mono}>{ugx(r.sales || 0)}</span> },
    { key: "payouts", label: t("admin.org_payouts"), render: (r) => <span style={mono}>{ugx(r.payouts || 0)}</span> },
    { key: "activity", label: t("admin.org_how_active"), render: (r) => <Badge tone={r.activity === "busy" ? "b-green" : r.activity === "some" ? "default" : "b-red"}>{t(`admin.org_activity_${r.activity || "quiet"}`)}</Badge> },
    { key: "is_verified", label: t("admin.col_status"), render: (r) => <Badge tone={r.is_verified ? "b-green" : "default"}>{r.is_verified ? t("admin.status_verified") : t("admin.status_unverified")}</Badge> },
    { key: "action", label: t("admin.col_action"), render: (r) => <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      <button className="btn-sm" onClick={() => setOpen(r.slug)}>{t("admin.org_open")}</button>
      <button className="btn-sm" onClick={() => setVerifying(r)}>{r.is_verified ? t("admin.org_unverify") : t("admin.org_verify")}</button>
    </div> },
  ];

  return <>
    <Head title={t("admin.orgs_title")} />
    <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("admin.orgs_search")}
      aria-label={t("admin.orgs_search")} style={{ width: "100%", maxWidth: 360, marginBottom: 16 }} />
    <select value={region} onChange={(e) => setRegion(e.target.value)} aria-label={t("common.region")}
      style={{ maxWidth: 200, marginBottom: 16, marginLeft: 8 }}>
      <option value="">{t("common.any_region")}</option>
      {REGIONS.map((r) => <option key={r} value={r}>{t(`common.region_${r}`)}</option>)}
    </select>
    <div className="card" style={{ padding: 0 }}>
      {rows === null ? <div style={muted}>{t("common.loading")}</div>
        : rows.length === 0 ? <div style={muted}>{t("admin.orgs_none")}</div>
        : <ResponsiveTable columns={columns} data={rows} keyField="slug" title={(r) => r.name} />}
    </div>
    {open && <OrgLook slug={open} onClose={() => setOpen(null)} say={say} />}
    {verifying && <ReasonModal
      title={`${verifying.is_verified ? t("admin.org_unverify") : t("admin.org_verify")}: ${verifying.name}`}
      note={t(verifying.is_verified ? "admin.org_unverify_note" : "admin.org_verify_note")}
      onClose={() => setVerifying(null)}
      onConfirm={verify}
    />}
  </>;
}

function OrgLook({ slug, onClose, say }) {
  const { t } = useI18n();
  const [org, setOrg] = useState(null);

  useEffect(() => {
    api.get(ENDPOINTS.platformOrg(slug)).then(setOrg).catch((e) => { say(formatApiError(e), "error"); onClose(); });
  }, [slug]);

  return <Modal title={org ? org.name : t("common.loading")} onClose={onClose} wide>
    
    {!org ? <div style={muted}>{t("common.loading")}</div> : <>
      <div style={{ color: "var(--color-slate)", marginBottom: 16 }}>
        {t(`ws.orgtype.${org.org_type}`)} · {org.district} · {t(`org.plan_${org.plan}`)}
      </div>
      <div className="grid g2">
        <Stat label={t("admin.col_farmers")} value={org.farmers} />
        <Stat label={t("admin.org_collections")} value={ugx(org.collections.value)} sub={`${org.collections.kg} kg`} />
        <Stat label={t("admin.org_sales")} value={ugx(org.sales.value)} />
        <Stat label={t("admin.org_payouts")} value={ugx(org.payouts || 0)} />
        <Stat label={t("admin.org_products")} value={org.products} />
      </div>
      <h3 className="admin-look-h">{t("admin.col_members")}</h3>
      <ul className="admin-look-list">
        {org.team.map((m, i) => <li key={i}><span>{m.name}</span><span className="muted">{t(`org.role_${m.role}`)}</span></li>)}
      </ul>
      <h3 className="admin-look-h">{t("admin.org_activity")}</h3>
      {org.recent_activity.length === 0 ? <p className="muted">{t("admin.org_no_activity")}</p> :
        <ul className="admin-look-list">
          {org.recent_activity.map((e, i) => <li key={i}><span>{e.summary || e.action}</span><span className="muted" style={mono}>{new Date(e.at).toLocaleDateString()}</span></li>)}
        </ul>}
    </>}
  </Modal>;
}
