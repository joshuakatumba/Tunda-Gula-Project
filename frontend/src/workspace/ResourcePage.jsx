import React, { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Plus, Pencil, Trash2, Lock } from "../icons";
import { toast } from "sonner";
import { api } from "../api/client";
import { useI18n } from "../context/I18nContext";
import { useOrg } from "./Shell";
import {
  asList, Button, Card, Check, clean, Confirm, Empty, Field, Input, Modal, PageHeader, Pager, Select, Table,
  Textarea, useFetch, useForm,
} from "./ui";

/** Options for a foreign-key select, loaded from an org endpoint. */
export function useRefOptions(endpoint, labelOf) {
  const { base } = useOrg();
  const url = endpoint && (endpoint.startsWith("/") ? endpoint : `${base}/${endpoint}`);
  const { data } = useFetch(url ? `${url}${url.includes("?") ? "&" : "?"}page_size=200` : null);
  return useMemo(() => asList(data).map((r) => [String(r.id), labelOf(r)]), [data, labelOf]);
}

function RefSelect({ field, ...p }) {
  const { t } = useI18n();
  const options = useRefOptions(field.ref, field.refLabel || ((r) => r.name || r.title || r.full_name || r.id));
  return <Select options={options} placeholder={field.required ? t("ws.choose") : t("ws.none")} {...p} />;
}

/**
 * Form generated from field config:
 * {name, label, type: text|number|date|email|tel|select|textarea|check|ref|url, options, ref, refLabel, required, hint, full}
 */
export function AutoForm({ fields, form }) {
  const { values, set, errors } = form;
  return (
    <div className="ws-form">
      {fields.map((f) => {
        const common = { value: values[f.name] ?? "", onChange: set(f.name), required: f.required, name: f.name };
        let control;
        if (f.type === "check") {
          return <div key={f.name} className={f.full ? "full" : ""}><Check label={f.label} checked={!!values[f.name]} onChange={set(f.name)} />{errors[f.name] && <em className="ws-small" style={{ color: "var(--danger)" }}>{errors[f.name]}</em>}</div>;
        }
        if (f.type === "months") {
          const sel = values[f.name] || [];
          return (
            <Field key={f.name} label={f.label} hint={f.hint} error={errors[f.name]} full>
              <div className="ws-row" style={{ gap: 4 }}>
                {MONTHS.map((m, i) => {
                  const on = sel.includes(i + 1);
                  return <button type="button" key={m} className={`ws-btn sm ${on ? "primary" : "secondary"}`} aria-pressed={on}
                    onClick={() => set(f.name)(on ? sel.filter((x) => x !== i + 1) : [...sel, i + 1].sort((a, b) => a - b))}>{m}</button>;
                })}
              </div>
            </Field>
          );
        }
        if (f.type === "specs") return <SpecRows key={f.name} f={f} value={values[f.name] || []} onChange={set(f.name)} error={errors[f.name]} />;
        if (f.type === "select") control = <Select options={f.options} placeholder={f.required ? undefined : ""} {...common} />;
        else if (f.type === "ref") control = <RefSelect field={f} {...common} />;
        else if (f.type === "textarea") control = <Textarea rows={3} {...common} />;
        else control = <Input type={f.type || "text"} bad={!!errors[f.name]} min={f.type === "number" ? 0 : undefined} step={f.step} {...common} />;
        return <Field key={f.name} label={f.label + (f.required ? " *" : "")} hint={f.hint} error={errors[f.name]} full={f.full || f.type === "textarea"}>{control}</Field>;
      })}
    </div>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function SpecRows({ f, value, onChange, error }) {
  const { t } = useI18n();
  const update = (i, k, v) => onChange(value.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return (
    <Field label={f.label} hint={f.hint} error={error} full>
      <div className="ws-stack" style={{ gap: 8 }}>
        {value.map((r, i) => (
          <div key={i} className="ws-row" style={{ flexWrap: "nowrap" }}>
            <Input placeholder={t("ws.spec_label")} value={r.label} onChange={(e) => update(i, "label", e.target.value)} aria-label={t("ws.spec_label")} />
            <Input placeholder={t("ws.spec_value")} value={r.value} onChange={(e) => update(i, "value", e.target.value)} aria-label={t("ws.spec_value")} />
            <Button size="sm" variant="ghost" icon={Trash2} onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label={t("ws.delete")} />
          </div>
        ))}
        {value.length < 20 && <div><Button size="sm" icon={Plus} onClick={() => onChange([...value, { label: "", value: "" }])}>{t("ws.add_spec")}</Button></div>}
      </div>
    </Field>
  );
}

export function FormModal({ title, fields, initial, onSubmit, onClose, submitLabel, wide, intro, note }) {
  const { t } = useI18n();
  const form = useForm(initial);
  const save = async (e) => {
    e?.preventDefault();
    try {
      await form.submit(onSubmit);
      onClose();
    } catch (err) {
      toast.error(err.message);
    }
  };
  return (
    <Modal title={title} onClose={onClose} wide={wide} footer={<>
      <Button onClick={onClose}>{t("ws.cancel")}</Button>
      <Button variant="primary" loading={form.busy} onClick={save}>{submitLabel || t("ws.save")}</Button>
    </>}>
      {intro && <div style={{ marginBottom: 24 }}>{intro}</div>}
      <form onSubmit={save}><AutoForm fields={fields} form={form} /><button type="submit" hidden /></form>
      {note && note(form.values)}
    </Modal>
  );
}

export function PlanLock({ feature, whole }) {
  const { t } = useI18n();
  const { to } = useOrg();
  return (
    <div className="ws-alert warn" style={{ marginBottom: 16 }}>
      <Lock size={16} style={{ marginTop: 2 }} />
      <span>{t(whole ? "limit.feature" : "ws.plan_locked", { feature: t(`ws.feature.${feature}`) })}</span>
      <Link className="ws-btn secondary sm" to={to("settings/billing")}>{t("ws.see_plans")}</Link>
    </div>
  );
}

/**
 * Generic list + create/edit/delete page for an org resource.
 */
export default function ResourcePage({
  endpoint, title, description, columns, fields, writeRoles, feature, createLabel, emptyIcon, emptyTitle, emptyText,
  editable = true, deletable = false, toPayload = (v) => clean(v), fromRow, rowActions, filters, searchable = true,
  headerExtra, onRowClick, defaults = {}, subnav, extraQuery = "",
}) {
  const { t } = useI18n();
  const { base, can, has } = useOrg();
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [qDebounced, setQd] = useState("");
  const [filter, setFilter] = useState({});
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);

  useEffect(() => { const id = setTimeout(() => { setQd(q); setPage(1); }, 300); return () => clearTimeout(id); }, [q]);
  const qs = new URLSearchParams({ page: String(page), ...(qDebounced ? { q: qDebounced } : {}), ...clean(filter) }).toString();
  const list = useFetch(`${base}/${endpoint}/?${qs}${extraQuery}`);
  const rows = asList(list.data);
  const canWrite = writeRoles ? can(writeRoles) : true;
  const locked = feature && !has(feature);

  useEffect(() => {
    if (params.get("new") === "1" && canWrite && !locked) { setEditing({}); params.delete("new"); setParams(params, { replace: true }); }
  }, [params, setParams, canWrite, locked]);

  const blank = Object.fromEntries(fields.map((f) => [f.name, f.type === "check" ? false : ""]));
  const initial = editing?.id ? { ...blank, ...(fromRow ? fromRow(editing) : Object.fromEntries(fields.map((f) => [f.name, editing[f.name] ?? blank[f.name]]))) } : { ...blank, ...defaults };

  const save = async (values) => {
    const payload = toPayload(values);
    if (editing?.id) await api.patch(`${base}/${endpoint}/${editing.id}/`, payload);
    else await api.post(`${base}/${endpoint}/`, payload);
    toast.success(t("ws.saved"));
    list.reload();
  };

  const cols = [...columns];
  if (canWrite && !locked && (editable || deletable || rowActions)) {
    cols.push({
      key: "_actions", label: "", render: (r) => (
        <div className="ws-row" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}>
          {rowActions?.(r, list.reload)}
          {editable && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEditing(r)} aria-label={t("ws.edit")} title={t("ws.edit")} />}
          {deletable && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => setDeleting(r)} aria-label={t("ws.delete")} title={t("ws.delete")} />}
        </div>
      ),
    });
  }

  return (
    <>
      <PageHeader title={title} description={description} actions={<>
        {headerExtra}
        {canWrite && !locked && <Button variant="primary" icon={Plus} onClick={() => setEditing({})}>{createLabel}</Button>}
      </>} />
      {subnav}
      {locked && <PlanLock feature={feature} />}
      <Card pad={false}>
        {(searchable || filters) && (
          <div className="ws-toolbar">
            {searchable && <Input className="search" style={{ maxWidth: 320 }} placeholder={t("ws.search_list")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("ws.search_list")} />}
            {filters?.map((f) => (
              <div key={f.name} style={{ width: 180 }}>
                <Select options={f.options} placeholder={f.label} value={filter[f.name] || ""} onChange={(e) => { setFilter((s) => ({ ...s, [f.name]: e.target.value })); setPage(1); }} aria-label={f.label} />
              </div>
            ))}
          </div>
        )}
        <Table columns={cols} rows={rows} loading={list.loading} error={list.error} onRetry={list.reload} onRowClick={onRowClick}
          empty={<Empty icon={emptyIcon} title={q ? t("ws.no_matches") : emptyTitle} text={q ? t("ws.no_matches_text") : emptyText}
            action={!q && canWrite && !locked && <Button variant="primary" icon={Plus} onClick={() => setEditing({})}>{createLabel}</Button>} />} />
        <Pager data={list.data} page={page} setPage={setPage} />
      </Card>
      {editing && <FormModal title={editing.id ? t("ws.edit_x", { x: title }) : createLabel} fields={fields} initial={initial} onSubmit={save} onClose={() => setEditing(null)} />}
      {deleting && <Confirm title={t("ws.delete")} text={t("ws.delete_confirm")} confirmLabel={t("ws.delete")} danger
        onConfirm={async () => { await api.delete(`${base}/${endpoint}/${deleting.id}/`); toast.success(t("ws.deleted")); list.reload(); }}
        onClose={() => setDeleting(null)} />}
    </>
  );
}
