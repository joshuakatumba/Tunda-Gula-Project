import React, { useState } from "react";
import { Link, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { FolderKanban, ArrowLeft, FileDown, UserPlus, CalendarPlus } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../api/client";
import { useI18n } from "../../context/I18nContext";
import { useOrg } from "../Shell";
import { FIELD, PROJECT } from "../nav";
import ResourcePage, { FormModal } from "../ResourcePage";
import {
  asList, Badge, Bar, Button, Card, clean, Empty, ErrorNote, Kpi, PageHeader, Skeleton, Table, Tabs, date, num, today, ugx,
  useFetch,
} from "../ui";

export default function Projects() {
  return (
    <Routes>
      <Route index element={<ProjectList />} />
      <Route path=":projectId" element={<ProjectDetail />} />
    </Routes>
  );
}

const projectFields = (t) => [
  { name: "title", label: t("ws.pr.title"), required: true, full: true },
  { name: "donor_or_partner", label: t("ws.pr.partner") },
  { name: "budget_ugx", label: t("ws.pr.budget"), type: "number" },
  { name: "start_date", label: t("ws.pr.start"), type: "date", required: true },
  { name: "end_date", label: t("ws.pr.end"), type: "date" },
  { name: "target_farmers", label: t("ws.pr.target"), type: "number" },
  { name: "status", label: t("ws.status"), type: "select", options: [["active", t("ws.status.active")], ["completed", t("ws.status.completed")]] },
  { name: "description", label: t("ws.f.description"), type: "textarea" },
];

function ProjectList() {
  const { t } = useI18n();
  const navigate = useNavigate();
  return (
    <ResourcePage endpoint="projects" title={t("ws.nav.projects")} description={t("ws.pr.sub")} writeRoles={PROJECT} feature="projects_create"
      createLabel={t("ws.pr.new")} emptyIcon={FolderKanban} emptyTitle={t("ws.pr.none")} emptyText={t("ws.pr.none_text")}
      editable={false} defaults={{ start_date: today(), status: "active" }} fields={projectFields(t)}
      onRowClick={(p) => navigate(String(p.id))}
      columns={[
        { key: "title", label: t("ws.pr.title"), render: (p) => (<>{p.title}<span className="sub">{p.donor_or_partner || "—"}{p.is_owner ? "" : ` · ${t("ws.pr.shared_by", { org: p.owner_name })}`}</span></>) },
        { key: "progress", label: t("ws.pr.reach"), render: (p) => (<div style={{ minWidth: 140 }}><Bar value={p.participant_count} max={p.target_farmers || p.participant_count || 1} /><span className="sub">{num(p.participant_count)} / {num(p.target_farmers || 0)} {t("ws.pr.farmers")}</span></div>) },
        { key: "trained_count", label: t("ws.pr.trained"), num: true },
        { key: "dates", label: t("ws.pr.period"), render: (p) => `${date(p.start_date)} – ${p.end_date ? date(p.end_date) : "…"}` },
        { key: "status", label: t("ws.status"), render: (p) => <Badge tone={p.status === "active" ? "ok" : ""}>{t(`ws.status.${p.status}`)}</Badge> },
      ]} />
  );
}

function ProjectDetail() {
  const { t } = useI18n();
  const { projectId } = useParams();
  const { base, can, to } = useOrg();
  const proj = useFetch(`${base}/projects/${projectId}/`);
  const parts = useFetch(`${base}/projects/${projectId}/participants/`);
  const acts = useFetch(`${base}/projects/${projectId}/activities/`);
  const [tab, setTab] = useState("participants");
  const [adding, setAdding] = useState(false);
  const [logging, setLogging] = useState(false);
  const [editing, setEditing] = useState(false);

  if (proj.loading && !proj.data) return <Skeleton rows={8} />;
  if (proj.error) return <ErrorNote error={proj.error} onRetry={proj.reload} />;
  const p = proj.data;
  const editable = p.is_owner && can(PROJECT);
  const toggle = async (row, k) => {
    try {
      await api.post(`${base}/projects/${projectId}/participants/`, { outgrower: row.outgrower, trained: row.trained, inputs_received: row.inputs_received, notes: row.notes, [k]: !row[k] });
      parts.reload(); proj.reload();
    } catch (e) { toast.error(e.message); }
  };
  const download = async () => {
    try { await api.download(`${base}/projects/${projectId}/report.csv`, `project-${projectId}-report.csv`); } catch (e) { toast.error(e.message); }
  };

  return (
    <div className="ws-stack" style={{ gap: 24 }}>
      <div><Link to={to("projects")} className="ws-link-btn"><ArrowLeft size={14} style={{ verticalAlign: -2 }} /> {t("ws.nav.projects")}</Link></div>
      <PageHeader title={p.title} description={p.description || p.donor_or_partner}
        actions={<>
          <Button icon={FileDown} onClick={download}>{t("ws.pr.report")}</Button>
          {editable && <Button onClick={() => setEditing(true)}>{t("ws.edit")}</Button>}
        </>} />
      <div className="ws-grid k4">
        <Kpi label={t("ws.pr.reach")} value={`${num(p.participant_count)} / ${num(p.target_farmers || 0)}`} sub={t("ws.pr.farmers")} />
        <Kpi label={t("ws.pr.trained")} value={num(p.trained_count)} />
        <Kpi label={t("ws.pr.budget")} value={p.budget_ugx ? ugx(p.budget_ugx) : "—"} sub={p.donor_or_partner} />
        <Kpi label={t("ws.pr.period")} value={date(p.start_date)} sub={p.end_date ? t("ws.pr.until", { d: date(p.end_date) }) : t("ws.pr.open_ended")} />
      </div>
      <div>
        <Tabs value={tab} onChange={setTab} options={[["participants", t("ws.pr.participants")], ["activities", t("ws.pr.activities")]]} />
        {tab === "participants" ? (
          <Card pad={false}>
            {can(FIELD) && <div className="ws-toolbar"><Button size="sm" icon={UserPlus} onClick={() => setAdding(true)}>{t("ws.pr.add_farmer")}</Button></div>}
            <Table rows={parts.data || []} loading={parts.loading} error={parts.error} onRetry={parts.reload}
              columns={[
                { key: "outgrower_name", label: t("ws.f.farmer"), render: (r) => (<>{r.outgrower_name}<span className="sub">{r.outgrower_district}</span></>) },
                { key: "trained", label: t("ws.pr.trained"), render: (r) => <input type="checkbox" checked={r.trained} disabled={!can(FIELD)} onChange={() => toggle(r, "trained")} aria-label={t("ws.pr.trained")} /> },
                { key: "inputs_received", label: t("ws.pr.inputs"), render: (r) => <input type="checkbox" checked={r.inputs_received} disabled={!can(FIELD)} onChange={() => toggle(r, "inputs_received")} aria-label={t("ws.pr.inputs")} /> },
                { key: "notes", label: t("ws.f.notes"), render: (r) => r.notes || "—" },
                { key: "updated_at", label: t("ws.updated_on"), render: (r) => date(r.updated_at) },
              ]}
              empty={<Empty icon={UserPlus} title={t("ws.pr.no_participants")} text={t("ws.pr.no_participants_text")} />} />
          </Card>
        ) : (
          <Card pad={false}>
            {can(PROJECT) && <div className="ws-toolbar"><Button size="sm" icon={CalendarPlus} onClick={() => setLogging(true)}>{t("ws.pr.log_activity")}</Button></div>}
            <Table rows={asList(acts.data)} loading={acts.loading} error={acts.error} onRetry={acts.reload}
              columns={[
                { key: "date", label: t("ws.date"), render: (a) => date(a.date) },
                { key: "title", label: t("ws.pr.activity"), render: (a) => (<>{a.title}<span className="sub">{t(`ws.pr.kind_${a.kind}`)} · {a.location || "—"}</span></>) },
                { key: "attendee_count", label: t("ws.pr.attendees"), num: true },
                { key: "notes", label: t("ws.f.notes"), render: (a) => a.notes || "—" },
              ]}
              empty={<Empty icon={CalendarPlus} title={t("ws.pr.no_activities")} text={t("ws.pr.no_activities_text")} />} />
          </Card>
        )}
      </div>
      {adding && <FormModal title={t("ws.pr.add_farmer")} onClose={() => setAdding(false)}
        initial={{ outgrower: "", trained: false, inputs_received: false, notes: "" }}
        fields={[
          { name: "outgrower", label: t("ws.f.farmer"), type: "ref", ref: "outgrowers", refLabel: (r) => `${r.full_name} · ${r.district}`, required: true, full: true },
          { name: "trained", label: t("ws.pr.trained"), type: "check" },
          { name: "inputs_received", label: t("ws.pr.inputs"), type: "check" },
          { name: "notes", label: t("ws.f.notes"), type: "textarea" },
        ]}
        onSubmit={async (v) => { await api.post(`${base}/projects/${projectId}/participants/`, clean(v)); toast.success(t("ws.saved")); parts.reload(); proj.reload(); }} />}
      {logging && <FormModal title={t("ws.pr.log_activity")} onClose={() => setLogging(false)}
        initial={{ kind: "training", title: "", date: today(), location: "", notes: "" }}
        fields={[
          { name: "kind", label: t("ws.pr.kind"), type: "select", options: ["training", "input_distribution", "field_visit", "meeting", "other"].map((k) => [k, t(`ws.pr.kind_${k}`)]), required: true },
          { name: "date", label: t("ws.date"), type: "date", required: true },
          { name: "title", label: t("ws.pr.activity"), required: true, full: true },
          { name: "location", label: t("ws.pr.location"), full: true },
          { name: "notes", label: t("ws.f.notes"), type: "textarea" },
        ]}
        onSubmit={async (v) => { await api.post(`${base}/projects/${projectId}/activities/`, clean(v)); toast.success(t("ws.saved")); acts.reload(); }} />}
      {editing && <FormModal title={t("ws.edit_x", { x: p.title })} onClose={() => setEditing(false)} fields={projectFields(t)}
        initial={Object.fromEntries(projectFields(t).map((f) => [f.name, p[f.name] ?? ""]))}
        onSubmit={async (v) => { await api.patch(`${base}/projects/${projectId}/`, clean(v)); toast.success(t("ws.saved")); proj.reload(); }} />}
    </div>
  );
}
